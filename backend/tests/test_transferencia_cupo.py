"""Transferencia de cupo entre atletas (`services/transferencias.py`).

Lo que estos tests protegen:

- que solo se transfiera un cupo asegurado, sin pagos en revision, con la
  carrera sin empezar, a otro correo, y solo confirmando el aviso;
- que a quien ya esta inscrito sin cupo asegurado se le aplique al momento,
  con el dorsal y el pago, y que lo suyo de antes (un plazo rechazado) se vaya;
- que a quien no esta inscrito se le habilite la inscripcion aunque el boton
  este apagado y, al inscribirse con ese correo, entre pagado y con el dorsal;
- que mientras esta pendiente el cupo siga contando como asegurado, y que al
  aplicarse el pago se mueva (no se copie) para no contar dos veces;
- que quien transfirio pueda anularla mientras la otra persona no se inscriba,
  y que retirar la excepcion desde el panel la anule tambien.

    backend/.venv/bin/python -m pytest tests/test_transferencia_cupo.py -v
"""
import asyncio
import os
import uuid

import pytest
from fastapi import HTTPException

os.environ.setdefault("JWT_SECRET_KEY", "clave-solo-para-tests-" + "x" * 40)
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "bysd_test_rutas")
os.environ.setdefault("EMAILS_ACTIVOS", "false")
os.environ.setdefault("RATE_LIMIT_OFF", "1")

from motor.motor_asyncio import AsyncIOMotorClient  # noqa: E402
from pymongo import MongoClient  # noqa: E402
from pymongo.errors import PyMongoError  # noqa: E402

import server  # noqa: E402
from routes import athletes, push  # noqa: E402
from services import cuentas, cupos, inscripcion_excepciones, template_email_service, transferencias  # noqa: E402
from services.auth import encode_admin_token  # noqa: E402

MONGO = os.environ.get("TEST_MONGO_URL", "mongodb://localhost:27017")
CARRERA = "BYSD-2027"
ORIGEN = "ana@correo.com"
DESTINO = "Luis@Correo.com"


def _hay_mongo() -> bool:
    try:
        MongoClient(MONGO, serverSelectionTimeoutMS=800).admin.command("ping")
        return True
    except PyMongoError:
        return False


pytestmark = pytest.mark.skipif(not _hay_mongo(), reason="Hace falta un Mongo local")

ENVIADOS = []


def correr(caso, monkeypatch):
    ENVIADOS.clear()

    async def _correo(*args, **kwargs):
        ENVIADOS.append((kwargs.get("template_id"), kwargs.get("to_email"), kwargs.get("data")))
        return True

    async def _callado(*args, **kwargs):
        return True

    monkeypatch.setattr(template_email_service, "send_email_with_template", _correo)
    monkeypatch.setattr(push, "avisar_atleta", _callado)

    async def _todo():
        cliente = AsyncIOMotorClient(MONGO)
        nombre = f"bysd_test_{uuid.uuid4().hex[:12]}"
        db = cliente[nombre]
        monkeypatch.setattr(server, "db", db)
        try:
            resultado = await caso(db)
            otras = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
            if otras:
                await asyncio.gather(*otras, return_exceptions=True)
            return resultado
        finally:
            await cliente.drop_database(nombre)
            cliente.close()

    return asyncio.run(_todo())


async def _esperar_tareas():
    otras = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
    if otras:
        await asyncio.gather(*otras, return_exceptions=True)


def _carrera(**extra):
    return {
        "code": CARRERA, "name": "Enero 2027", "date": "2027-01-23", "is_active": True,
        "estado": "inscripcion", "max_participants": 120, "registration_cost": 4000,
        "show_preregistration": False, **extra,
    }


async def _sesion(db, email, nombre="Ana", apellidos="Pérez"):
    perfil = await db.athletes.insert_one(
        {"email": email.lower(), "nombre": nombre, "apellidos": apellidos, "email_verified": True})
    cuenta = await cuentas.crear(
        db, email=email.lower(), password="clave-de-prueba-1", nombre=nombre,
        roles=[cuentas.ATLETA], email_verified=True, athlete_profile_id=perfil.inserted_id)
    return "Bearer " + cuentas.emitir_token(cuenta), str(perfil.inserted_id)


async def _inscripcion(db, email, athlete_id=None, **extra):
    doc = {
        "race_code": CARRERA, "email": email.lower(), "nombre": "Ana", "apellidos": "Pérez",
        "status": "registered", "payment_status": "pending", "bib": "007", **extra,
    }
    if athlete_id:
        doc["athlete_id"] = athlete_id
    hecho = await db.registrations.insert_one(doc)
    return str(hecho.inserted_id)


def _transferir(sesion, reg_id, email=DESTINO, confirmo=True):
    return athletes.transferir_cupo(
        reg_id, athletes.TransferenciaCupoRequest(email=email, confirmo=confirmo), authorization=sesion)


def _inscribirse(sesion):
    return athletes.register_for_race(athletes.RaceRegistrationRequest(race_code=CARRERA), authorization=sesion)


PANEL = "Bearer " + encode_admin_token({"username": "admin@bysd.do", "is_admin": False, "permissions": ["athletes"]})

PAGADO = {"payment_status": "paid", "payment_receipt": {"status": "approved", "file_url": "/x.jpg"}}


# ==================== Sin inscripcion: queda pendiente ====================


def test_sin_inscripcion_queda_pendiente_y_al_inscribirse_entra_pagado(monkeypatch):
    async def caso(db):
        await db.race_configurations.insert_one(_carrera())
        sesion_a, id_a = await _sesion(db, ORIGEN)
        reg_a = await _inscripcion(db, ORIGEN, id_a, **PAGADO)

        respuesta = await _transferir(sesion_a, reg_a)
        assert respuesta["estado"] == "pendiente"
        assert respuesta["tiene_perfil"] is False
        await _esperar_tareas()
        plantillas = {p for p, _, _ in ENVIADOS}
        assert {"cupo_transferido_origen", "cupo_transferido_destino"} <= plantillas
        correo_b = next(d for p, _, d in ENVIADOS if p == "cupo_transferido_destino")
        assert "Crea tu perfil" in correo_b["transferencia_detalle"]
        assert "no tienes que pagar nada" in correo_b["transferencia_detalle"]

        # A queda cancelada pero con el cupo guardado y contado.
        a = await db.registrations.find_one({"email": ORIGEN})
        assert a["status"] == "cancelled"
        assert a["payment_status"] == "paid" and a["bib"] == "007"
        assert (await cupos.resumen(db, CARRERA))["asegurados"] == 1

        # Su perfil la enseña aparte, con la opcion de anular.
        mias = await athletes.get_my_races(authorization=sesion_a)
        assert mias["races"] == []
        assert mias["transferencias"][0]["estado"] == "pendiente"
        assert mias["transferencias"][0]["puede_anular"] is True

        # B crea su perfil con ese correo: ve la carrera habilitada por la
        # transferencia aunque el boton este apagado.
        sesion_b, _ = await _sesion(db, DESTINO, nombre="Luis", apellidos="Gómez")
        suyas = await athletes.get_my_races(authorization=sesion_b)
        assert suyas["inscripcion"]["habilitada"] is True
        assert suyas["inscripcion"]["transferencia"] == {"de_nombre": "Ana Pérez"}

        ENVIADOS.clear()
        inscrito = await _inscribirse(sesion_b)
        assert inscrito["transferido"] is True and inscrito["waitlisted"] is False
        assert inscrito["bib"] == "007"

        b = await db.registrations.find_one({"email": DESTINO.lower()})
        assert b["status"] == "registered"
        assert b["payment_status"] == "paid"
        assert b["payment_receipt"]["status"] == "approved"
        assert b["transferido_de"]["email"] == ORIGEN

        # El pago se movio: ya no esta en A, y cuenta una sola vez.
        a = await db.registrations.find_one({"email": ORIGEN})
        assert a["transferencia"]["estado"] == "aplicada"
        assert a["transferencia"]["registration_id"] == str(b["_id"])
        assert "payment_status" not in a and "bib" not in a
        assert a["transferencia"]["cupo"]["payment_status"] == "paid"
        assert (await cupos.resumen(db, CARRERA))["asegurados"] == 1

        await _esperar_tareas()
        assert [p for p, _, _ in ENVIADOS] == ["inscripcion_por_transferencia"]

        # Ya no se puede anular.
        with pytest.raises(HTTPException):
            await athletes.anular_transferencia_de_cupo(reg_a, authorization=sesion_a)
        mias = await athletes.get_my_races(authorization=sesion_a)
        assert mias["transferencias"][0]["estado"] == "aplicada"
        assert mias["transferencias"][0]["puede_anular"] is False
    correr(caso, monkeypatch)


def test_mientras_esta_pendiente_nadie_mas_se_queda_el_cupo(monkeypatch):
    async def caso(db):
        await db.race_configurations.insert_one(_carrera(max_participants=1, show_preregistration=True))
        sesion_a, id_a = await _sesion(db, ORIGEN)
        reg_a = await _inscripcion(db, ORIGEN, id_a, **PAGADO)
        await _transferir(sesion_a, reg_a)

        sesion_c, _ = await _sesion(db, "carla@correo.com", nombre="Carla")
        respuesta = await _inscribirse(sesion_c)
        assert respuesta["waitlisted"] is True
    correr(caso, monkeypatch)


# ==================== Ya inscrito: se aplica al momento ====================


def test_a_quien_ya_esta_inscrito_se_le_aplica_al_momento(monkeypatch):
    async def caso(db):
        await db.race_configurations.insert_one(_carrera())
        sesion_a, id_a = await _sesion(db, ORIGEN)
        reg_a = await _inscripcion(db, ORIGEN, id_a, **PAGADO)
        await _inscripcion(db, DESTINO, bib="031", nombre="Luis", status="waitlist",
                           plazo_pago={"estado": "rechazado", "motivo": "x"})

        respuesta = await _transferir(sesion_a, reg_a)
        assert respuesta["estado"] == "aplicada"

        b = await db.registrations.find_one({"email": DESTINO.lower()})
        assert b["bib"] == "007"
        assert b["status"] == "registered"
        assert b["payment_status"] == "paid"
        assert "plazo_pago" not in b
        a = await db.registrations.find_one({"email": ORIGEN})
        assert a["status"] == "cancelled" and a["transferencia"]["estado"] == "aplicada"
        assert "payment_status" not in a
        assert (await cupos.resumen(db, CARRERA))["asegurados"] == 1
    correr(caso, monkeypatch)


def test_el_abono_viaja_con_el_cupo_y_le_toca_saldar(monkeypatch):
    async def caso(db):
        await db.race_configurations.insert_one(_carrera())
        sesion_a, id_a = await _sesion(db, ORIGEN)
        reg_a = await _inscripcion(db, ORIGEN, id_a, plazo_pago={
            "estado": "aprobado", "monto_abonado": 1500, "fecha_propuesta": "2027-01-10"})
        await _inscripcion(db, DESTINO, bib="031", nombre="Luis")

        await _transferir(sesion_a, reg_a)
        await _esperar_tareas()
        b = await db.registrations.find_one({"email": DESTINO.lower()})
        assert b["plazo_pago"]["monto_abonado"] == 1500
        assert b["payment_status"] == "pending"
        assert cupos.asegurado(b)
        correo_b = next(d for p, _, d in ENVIADOS if p == "cupo_transferido_destino")
        assert "RD$ 2,500" in correo_b["transferencia_detalle"]
    correr(caso, monkeypatch)


def test_una_baja_vuelve_a_la_carrera_con_el_cupo(monkeypatch):
    async def caso(db):
        await db.race_configurations.insert_one(_carrera())
        sesion_a, id_a = await _sesion(db, ORIGEN)
        reg_a = await _inscripcion(db, ORIGEN, id_a, **PAGADO)
        await _inscripcion(db, DESTINO, bib="031", status="baja", baja={"estado_anterior": "registered"})
        assert (await _transferir(sesion_a, reg_a))["estado"] == "aplicada"
        b = await db.registrations.find_one({"email": DESTINO.lower()})
        assert b["status"] == "registered" and b["payment_status"] == "paid"
        assert b["baja"]["reactivada_por"] == "transferencia de cupo"
    correr(caso, monkeypatch)


# ==================== Lo que no se puede ====================


def test_lo_que_no_se_puede_transferir(monkeypatch):
    async def caso(db):
        await db.race_configurations.insert_one(_carrera())
        sesion_a, id_a = await _sesion(db, ORIGEN)

        async def rechazo(reg_id, **kw):
            with pytest.raises(HTTPException) as error:
                await _transferir(sesion_a, reg_id, **kw)
            return error.value.detail

        sin_pagar = await _inscripcion(db, ORIGEN, id_a)
        assert "cupo asegurado" in await rechazo(sin_pagar)
        assert "Vas a transferir" in await rechazo(sin_pagar, confirmo=False)
        await db.registrations.delete_many({})

        en_revision = await _inscripcion(db, ORIGEN, id_a, compromiso_pago={"nota": "x"},
                                         payment_receipt={"status": "pending_review"})
        assert "pago en revisión" in await rechazo(en_revision)
        await db.registrations.delete_many({})

        pagado = await _inscripcion(db, ORIGEN, id_a, **PAGADO)
        assert "ti mismo" in await rechazo(pagado, email="ANA@correo.com")
        assert "correo válido" in await rechazo(pagado, email="no-es-correo")

        await _inscripcion(db, DESTINO, bib="031", payment_status="paid")
        assert "ya tiene su cupo asegurado" in await rechazo(pagado)

        await db.race_configurations.update_one({"code": CARRERA}, {"$set": {"started_at": "2027-01-23T07:00:00"}})
        assert "ya empezó" in await rechazo(pagado, email="otra@correo.com")

        # Nada de eso toco la inscripcion.
        a = await db.registrations.find_one({"email": ORIGEN})
        assert a["status"] == "registered" and "transferencia" not in a
    correr(caso, monkeypatch)


def test_solo_el_duenio_transfiere_su_inscripcion(monkeypatch):
    async def caso(db):
        await db.race_configurations.insert_one(_carrera())
        _, id_a = await _sesion(db, ORIGEN)
        reg_a = await _inscripcion(db, ORIGEN, id_a, **PAGADO)
        sesion_otro, _ = await _sesion(db, "otro@correo.com")
        with pytest.raises(HTTPException) as error:
            await _transferir(sesion_otro, reg_a, email="otro@correo.com")
        assert error.value.status_code == 403
    correr(caso, monkeypatch)


# ==================== Anular ====================


def test_anular_devuelve_la_inscripcion_y_cierra_la_puerta(monkeypatch):
    async def caso(db):
        await db.race_configurations.insert_one(_carrera())
        sesion_a, id_a = await _sesion(db, ORIGEN)
        reg_a = await _inscripcion(db, ORIGEN, id_a, **PAGADO)
        await _transferir(sesion_a, reg_a)

        await athletes.anular_transferencia_de_cupo(reg_a, authorization=sesion_a)
        a = await db.registrations.find_one({"email": ORIGEN})
        assert a["status"] == "registered" and a["payment_status"] == "paid"
        assert "transferencia" not in a
        assert len(a["transferencias_anuladas"]) == 1
        # La excepcion la habia abierto la transferencia: se va con ella.
        assert not await inscripcion_excepciones.tiene_excepcion(db, CARRERA, DESTINO)

        sesion_b, _ = await _sesion(db, DESTINO)
        with pytest.raises(HTTPException) as error:
            await _inscribirse(sesion_b)
        assert error.value.status_code == 403

        # Y puede volver a transferirlo.
        assert (await _transferir(sesion_a, reg_a, email="otra@correo.com"))["estado"] == "pendiente"
    correr(caso, monkeypatch)


def test_retirar_la_excepcion_desde_el_panel_anula_la_transferencia(monkeypatch):
    async def caso(db):
        await db.race_configurations.insert_one(_carrera())
        sesion_a, id_a = await _sesion(db, ORIGEN)
        reg_a = await _inscripcion(db, ORIGEN, id_a, **PAGADO)
        await _transferir(sesion_a, reg_a)

        lista = await athletes.admin_listar_inscripcion_excepciones(race_code=CARRERA, authorization=PANEL)
        assert lista["excepciones"][0]["transferencia_de"] == "Ana Pérez"

        await athletes.admin_retirar_inscripcion_excepcion(
            email=DESTINO, race_code=CARRERA, authorization=PANEL)
        a = await db.registrations.find_one({"email": ORIGEN})
        assert a["status"] == "registered" and not transferencias.pendiente(a)
        assert not await inscripcion_excepciones.tiene_excepcion(db, CARRERA, DESTINO)
    correr(caso, monkeypatch)


def test_una_inscripcion_hecha_por_otro_camino_recibe_el_cupo_al_abrir_el_perfil(monkeypatch):
    async def caso(db):
        await db.race_configurations.insert_one(_carrera())
        sesion_a, id_a = await _sesion(db, ORIGEN)
        reg_a = await _inscripcion(db, ORIGEN, id_a, **PAGADO)
        await _transferir(sesion_a, reg_a)

        # Se inscribio sin pasar por register-race (formulario, panel).
        sesion_b, id_b = await _sesion(db, DESTINO)
        await _inscripcion(db, DESTINO, id_b, bib="040", nombre="Luis")
        suyas = await athletes.get_my_races(authorization=sesion_b)
        assert suyas["races"][0]["payment_status"] == "paid"
        assert suyas["races"][0]["bib"] == "007"
        assert suyas["races"][0]["transferido_de"] == {"nombre": "Ana Pérez"}
        a = await db.registrations.find_one({"email": ORIGEN})
        assert a["transferencia"]["estado"] == "aplicada"
    correr(caso, monkeypatch)


def test_quien_ya_transfirio_su_cupo_puede_recibir_otro(monkeypatch):
    async def caso(db):
        await db.race_configurations.insert_one(_carrera())
        sesion_a, id_a = await _sesion(db, ORIGEN)
        reg_a = await _inscripcion(db, ORIGEN, id_a, **PAGADO)
        await _inscripcion(db, DESTINO, bib="031")
        await _transferir(sesion_a, reg_a)

        # Luis se lo pasa a Carla, y Carla se lo devuelve a Ana.
        sesion_b, _ = await _sesion(db, DESTINO)
        reg_b = str((await db.registrations.find_one({"email": DESTINO.lower()}))["_id"])
        await _inscripcion(db, "carla@correo.com", bib="050")
        await _transferir(sesion_b, reg_b, email="carla@correo.com")
        sesion_c, _ = await _sesion(db, "carla@correo.com")
        reg_c = str((await db.registrations.find_one({"email": "carla@correo.com"}))["_id"])
        assert (await _transferir(sesion_c, reg_c, email=ORIGEN))["estado"] == "aplicada"

        mias = await athletes.get_my_races(authorization=sesion_a)
        assert mias["transferencias"] == []
        assert mias["races"][0]["payment_status"] == "paid"
        assert mias["races"][0]["bib"] == "007"
        a = await db.registrations.find_one({"email": ORIGEN})
        assert a["transferencias_hechas"][0]["a"] == DESTINO.lower()
        assert (await cupos.resumen(db, CARRERA))["asegurados"] == 1
    correr(caso, monkeypatch)
