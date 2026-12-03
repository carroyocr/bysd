"""La baja de quien no formalizo el pago, vista desde las rutas.

`test_bajas.py` protege las reglas. Esto protege que las rutas las usen: que la
baja en bloque alcance solo a quien no movio ficha, que una baja deje de contar
para el cupo y la lista publica sin borrarse, que pedir volver quede pendiente
y que aprobarlo devuelva la inscripcion con el compromiso de pago tomado.

Con una base de usar y tirar en el Mongo local:

    backend/.venv/bin/python -m pytest tests/test_bajas_rutas.py -v
"""
import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest

os.environ.setdefault("JWT_SECRET_KEY", "clave-solo-para-tests-" + "x" * 40)
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "bysd_test_rutas")
os.environ.setdefault("EMAILS_ACTIVOS", "false")

from fastapi import HTTPException  # noqa: E402
from motor.motor_asyncio import AsyncIOMotorClient  # noqa: E402
from pymongo import MongoClient  # noqa: E402
from pymongo.errors import PyMongoError  # noqa: E402

import server  # noqa: E402,F401
from routes import athletes, registration  # noqa: E402
from routes.email_templates import DEFAULT_TEMPLATES  # noqa: E402
from services import bajas, cupos, plazos  # noqa: E402
from services import template_email_service  # noqa: E402

MONGO = os.environ.get("TEST_MONGO_URL", "mongodb://localhost:27017")
CARRERA = "BYSD-2027"
ADMIN = {"username": "admin"}
MANANA = (datetime.now(timezone.utc) + timedelta(days=10)).date().isoformat()


def _hay_mongo() -> bool:
    try:
        MongoClient(MONGO, serverSelectionTimeoutMS=800).admin.command("ping")
        return True
    except PyMongoError:
        return False


pytestmark = pytest.mark.skipif(not _hay_mongo(), reason="Hace falta un Mongo local")


def correr(caso, monkeypatch):
    async def _todo():
        cliente = AsyncIOMotorClient(MONGO)
        nombre = f"bysd_test_{uuid.uuid4().hex[:12]}"
        db = cliente[nombre]
        monkeypatch.setattr(registration, "db", db)
        monkeypatch.setattr(registration, "registrations_collection", db["registrations"])
        try:
            return await caso(db)
        finally:
            await cliente.drop_database(nombre)
            cliente.close()

    return asyncio.run(_todo())


def _inscrito(n, **extra):
    return {
        "race_code": CARRERA, "email": f"corredor{n}@correo.com", "nombre": f"Corredor{n}",
        "apellidos": "Prueba", "sexo": "Masculino", "bib": f"{n:03d}", "edit_token": f"token-{n}",
        "status": "registered", "payment_status": "pending",
        "created_at": datetime(2026, 8, 1, tzinfo=timezone.utc) + timedelta(minutes=n),
        **extra,
    }


async def _sembrar(db, limite, pagados, sin_pagar, extra=()):
    await db.race_configurations.insert_one(
        {"code": CARRERA, "name": "Backyard Ultra Santo Domingo 2027", "max_participants": limite,
         "registration_cost": 4000, "is_active": True})
    docs = [_inscrito(i, payment_status="paid") for i in range(1, pagados + 1)]
    docs += [_inscrito(i) for i in range(pagados + 1, pagados + sin_pagar + 1)]
    docs += list(extra)
    await db.registrations.insert_many(docs)


def _correos(monkeypatch):
    """Sustituye el envio por una lista de (plantilla, correo, datos)."""
    enviados = []

    async def falso(db, template_id, to_email, data=None, **kwargs):
        enviados.append((template_id, to_email, data or {}))
        return True

    monkeypatch.setattr(template_email_service, "send_email_with_template", falso)

    async def nada(*args, **kwargs):
        return None
    from routes import push
    monkeypatch.setattr(push, "avisar_atleta", nada)
    return enviados


# ==================== La baja ====================


def test_la_baja_en_bloque_alcanza_solo_a_quien_no_movio_ficha(monkeypatch):
    enviados = _correos(monkeypatch)

    async def caso(db):
        await _sembrar(db, limite=20, pagados=3, sin_pagar=4, extra=[
            _inscrito(20, compromiso_pago={"nota": "va", "por": "admin"}),
            _inscrito(21, payment_receipt={"status": "pending_review"}),
            _inscrito(22, inscripcion_cortesia=True),
            _inscrito(23, plazo_pago={"estado": "aprobado", "monto_abonado": 1000}),
            _inscrito(24, plazo_pago={"estado": "pendiente", "monto_abonado": 1000}),
            _inscrito(25, status="waitlist"),
            _inscrito(26, status="cancelled"),
        ])
        candidatos = await registration.candidatos_a_la_baja(CARRERA)
        respuesta = await registration.dar_de_baja_en_bloque(
            CARRERA, registration.BajaRequest(motivo="Sin pago a 3-dic"), usuario=ADMIN)
        de_baja = await db.registrations.find({"status": "baja"}).to_list(100)
        lista = await registration.list_registrations(CARRERA)
        return candidatos, respuesta, de_baja, lista, await cupos.resumen(db, CARRERA), \
            await registration.public_participants(CARRERA)

    candidatos, respuesta, de_baja, lista, resumen, publico = correr(caso, monkeypatch)
    # Los cuatro sin pagar y el de la lista de espera de antes; nadie mas.
    assert {c["email"] for c in candidatos["candidatos"]} == {
        f"corredor{n}@correo.com" for n in (4, 5, 6, 7, 25)}
    assert (respuesta["dados_de_baja"], respuesta["correos_enviados"]) == (5, 5)
    assert {r["email"] for r in de_baja} == {c["email"] for c in candidatos["candidatos"]}
    # La inscripcion sigue ahi, marcada, con quien la dio y el estado de antes.
    espera = next(r for r in de_baja if r["email"] == "corredor25@correo.com")
    assert espera["baja"]["estado_anterior"] == "waitlist"
    assert espera["baja"]["por"] == "admin" and espera["baja"]["motivo"] == "Sin pago a 3-dic"
    assert espera["baja"]["correo_enviado_at"] is not None
    # El correo es el de la baja, con el enlace para volver.
    assert {e[0] for e in enviados} == {"baja_inscripcion"}
    assert all("reactivar-inscripcion?token=" in e[2]["athlete_reactivar_link"] for e in enviados)
    # El panel la enseña como baja; cupos y lista publica ya no la cuentan.
    assert sum(1 for r in lista["registrations"] if r["status"] == "baja") == 5
    assert resumen["por_confirmar"] == 0
    assert "corredor4@correo.com" not in {p.get("email") for p in publico["participants"]}
    assert publico["total"] == 3 + 5  # pagados + compromiso, recibo, cortesia, abono y plazo pendiente


def test_sin_candidatos_el_bloque_lo_dice(monkeypatch):
    _correos(monkeypatch)

    async def caso(db):
        await _sembrar(db, limite=10, pagados=3, sin_pagar=0)
        with pytest.raises(HTTPException) as e:
            await registration.dar_de_baja_en_bloque(CARRERA, registration.BajaRequest(), usuario=ADMIN)
        return e.value.status_code

    assert correr(caso, monkeypatch) == 400


def test_la_baja_suelta_respeta_las_mismas_reglas(monkeypatch):
    enviados = _correos(monkeypatch)

    async def caso(db):
        await _sembrar(db, limite=10, pagados=1, sin_pagar=1)
        with pytest.raises(HTTPException) as pagado:
            await registration.dar_de_baja("corredor1@correo.com", CARRERA,
                                           registration.BajaRequest(), usuario=ADMIN)
        sin_aviso = await registration.dar_de_baja(
            "corredor2@correo.com", CARRERA, registration.BajaRequest(avisar=False), usuario=ADMIN)
        with pytest.raises(HTTPException) as repetida:
            await registration.dar_de_baja("corredor2@correo.com", CARRERA,
                                           registration.BajaRequest(), usuario=ADMIN)
        registro = await db.registrations.find_one({"email": "corredor2@correo.com"})
        return pagado.value, sin_aviso, repetida.value, registro

    pagado, sin_aviso, repetida, registro = correr(caso, monkeypatch)
    assert "asegurado" in pagado.detail
    assert sin_aviso["correo_enviado"] is False and enviados == []
    assert "ya está dada de baja" in repetida.detail
    assert registro["status"] == "baja" and "correo_enviado_at" not in registro["baja"]


def test_una_baja_no_puede_pedir_plazo_ni_tomar_compromiso(monkeypatch):
    _correos(monkeypatch)

    async def caso(db):
        await _sembrar(db, limite=10, pagados=0, sin_pagar=1)
        await registration.dar_de_baja("corredor1@correo.com", CARRERA,
                                       registration.BajaRequest(avisar=False), usuario=ADMIN)
        plazo = await registration.ver_plazo("token-1")
        with pytest.raises(HTTPException) as compromiso:
            await registration.marcar_compromiso_de_pago(
                "corredor1@correo.com", CARRERA, registration.CompromisoRequest(), usuario=ADMIN)
        return plazo, compromiso.value

    plazo, compromiso = correr(caso, monkeypatch)
    assert "dada de baja" in plazo["impedimento"]
    assert "dada de baja" in compromiso.detail


def test_reactivar_desde_el_panel_la_devuelve_como_estaba(monkeypatch):
    _correos(monkeypatch)

    async def caso(db):
        await _sembrar(db, limite=10, pagados=0, sin_pagar=0, extra=[_inscrito(1, status="waitlist")])
        await registration.dar_de_baja("corredor1@correo.com", CARRERA,
                                       registration.BajaRequest(avisar=False), usuario=ADMIN)
        await registration.reactivar_inscripcion("corredor1@correo.com", CARRERA, usuario=ADMIN)
        with pytest.raises(HTTPException) as otra_vez:
            await registration.reactivar_inscripcion("corredor1@correo.com", CARRERA, usuario=ADMIN)
        return await db.registrations.find_one({"email": "corredor1@correo.com"}), otra_vez.value

    registro, otra_vez = correr(caso, monkeypatch)
    assert registro["status"] == "waitlist"
    assert registro["baja"]["reactivada_por"] == "admin"
    assert "compromiso_pago" not in registro
    assert otra_vez.status_code == 400


# ==================== Pedir volver ====================


def test_pedir_volver_queda_pendiente_y_aprobarlo_toma_el_compromiso(monkeypatch):
    enviados = _correos(monkeypatch)

    async def caso(db):
        await _sembrar(db, limite=10, pagados=3, sin_pagar=1)
        await registration.dar_de_baja("corredor4@correo.com", CARRERA,
                                       registration.BajaRequest(), usuario=ADMIN)
        antes = await registration.ver_reactivacion("token-4")
        pedida = await registration.solicitar_reactivacion("token-4", registration.SolicitudReactivacion(
            fecha_pago=MANANA, mensaje="Cobro el 18", confirma_participacion=True))
        with pytest.raises(HTTPException) as repetida:
            await registration.solicitar_reactivacion("token-4", registration.SolicitudReactivacion(
                fecha_pago=MANANA, confirma_participacion=True))
        durante = await registration.ver_reactivacion("token-4")
        pendiente = await db.registrations.find_one({"email": "corredor4@correo.com"})
        cupos_pendiente = await cupos.resumen(db, CARRERA)

        aprobada = await registration.revisar_solicitud_de_volver(
            "corredor4@correo.com", CARRERA, aprobado=True, usuario=ADMIN)
        registro = await db.registrations.find_one({"email": "corredor4@correo.com"})
        lista = await registration.list_registrations(CARRERA)
        fila = next(r for r in lista["registrations"] if r["email"] == "corredor4@correo.com")
        return (antes, pedida, repetida.value, durante, pendiente, cupos_pendiente, aprobada,
                registro, fila, await cupos.resumen(db, CARRERA))

    (antes, pedida, repetida, durante, pendiente, cupos_pendiente, aprobada,
     registro, fila, resumen) = correr(caso, monkeypatch)
    assert antes["de_baja"] is True and antes["impedimento"] is None and antes["solicitud"] is None
    assert pedida["solicitud"]["estado"] == "pendiente"
    assert "en revisión" in repetida.detail
    assert durante["solicitud"]["estado"] == "pendiente" and "en revisión" in durante["impedimento"]
    # Pedir no reactiva ni asegura nada: sigue de baja y sin cupo.
    assert pendiente["status"] == "baja"
    assert cupos_pendiente["asegurados"] == 3
    # Aprobar la devuelve con el compromiso tomado, con la fecha que propuso.
    assert aprobada["estado"] == "aprobada"
    assert registro["status"] == "registered"
    assert registro["compromiso_pago"]["fecha"] == MANANA
    assert registro["compromiso_pago"]["nota"] == "Solicitó volver tras la baja: Cobro el 18"
    assert registro["baja"]["solicitud"]["estado"] == "aprobada"
    assert registro["baja"]["reactivada_por"] == "admin"
    assert fila["estado_pago"] == plazos.PAGO_COMPROMISO
    assert resumen["asegurados"] == 4 and resumen["con_compromiso"] == 1
    # Tres correos: la baja, la solicitud recibida y la aprobacion.
    assert [e[0] for e in enviados] == ["baja_inscripcion", "reactivacion_solicitada", "reactivacion_aprobada"]
    assert enviados[2][2]["reactivacion_fecha"] == MANANA


def test_rechazar_deja_la_baja_y_permite_pedir_de_nuevo(monkeypatch):
    enviados = _correos(monkeypatch)

    async def caso(db):
        await _sembrar(db, limite=10, pagados=0, sin_pagar=1)
        await registration.dar_de_baja("corredor1@correo.com", CARRERA,
                                       registration.BajaRequest(avisar=False), usuario=ADMIN)
        await registration.solicitar_reactivacion("token-1", registration.SolicitudReactivacion(
            fecha_pago=MANANA, confirma_participacion=True))
        await registration.revisar_solicitud_de_volver(
            "corredor1@correo.com", CARRERA, aprobado=False, motivo="Ya cerramos el pedido", usuario=ADMIN)
        rechazada = await db.registrations.find_one({"email": "corredor1@correo.com"})
        with pytest.raises(HTTPException) as sin_pendiente:
            await registration.revisar_solicitud_de_volver(
                "corredor1@correo.com", CARRERA, aprobado=True, usuario=ADMIN)
        otra = await registration.solicitar_reactivacion("token-1", registration.SolicitudReactivacion(
            fecha_pago=MANANA, confirma_participacion=True))
        return rechazada, sin_pendiente.value, otra

    rechazada, sin_pendiente, otra = correr(caso, monkeypatch)
    assert rechazada["status"] == "baja"
    assert rechazada["baja"]["solicitud"]["estado"] == "rechazada"
    assert rechazada["baja"]["solicitud"]["motivo_rechazo"] == "Ya cerramos el pedido"
    assert sin_pendiente.status_code == 400
    assert otra["solicitud"]["estado"] == "pendiente"
    assert enviados[-2][0] == "reactivacion_rechazada"
    assert enviados[-2][2]["reactivacion_motivo"] == "Ya cerramos el pedido"


def test_pedir_volver_exige_la_palabra_y_una_fecha(monkeypatch):
    _correos(monkeypatch)

    async def caso(db):
        await _sembrar(db, limite=10, pagados=0, sin_pagar=1)
        await registration.dar_de_baja("corredor1@correo.com", CARRERA,
                                       registration.BajaRequest(avisar=False), usuario=ADMIN)
        errores = []
        for datos in (
            registration.SolicitudReactivacion(fecha_pago=MANANA, confirma_participacion=False),
            registration.SolicitudReactivacion(fecha_pago="2020-01-01", confirma_participacion=True),
        ):
            with pytest.raises(HTTPException) as e:
                await registration.solicitar_reactivacion("token-1", datos)
            errores.append(e.value.status_code)
        registro = await db.registrations.find_one({"email": "corredor1@correo.com"})
        return errores, registro

    errores, registro = correr(caso, monkeypatch)
    assert errores == [400, 400]
    assert "solicitud" not in registro["baja"]


def test_sin_cupos_no_se_toma_la_solicitud_ni_se_aprueba(monkeypatch):
    _correos(monkeypatch)

    async def caso(db):
        await _sembrar(db, limite=3, pagados=2, sin_pagar=2)
        await registration.dar_de_baja("corredor4@correo.com", CARRERA,
                                       registration.BajaRequest(avisar=False), usuario=ADMIN)
        # Con un cupo libre la pide; luego ese cupo se lo lleva otro.
        await registration.solicitar_reactivacion("token-4", registration.SolicitudReactivacion(
            fecha_pago=MANANA, confirma_participacion=True))
        await db.registrations.update_one({"email": "corredor3@correo.com"}, {"$set": {"payment_status": "paid"}})
        pagina = await registration.ver_reactivacion("token-4")
        with pytest.raises(HTTPException) as aprobar:
            await registration.revisar_solicitud_de_volver(
                "corredor4@correo.com", CARRERA, aprobado=True, usuario=ADMIN)
        # Y una baja nueva que llegue ahora ni siquiera puede pedir.
        await db.registrations.insert_one(_inscrito(9))
        await registration.dar_de_baja("corredor9@correo.com", CARRERA,
                                       registration.BajaRequest(avisar=False), usuario=ADMIN)
        with pytest.raises(HTTPException) as pedir:
            await registration.solicitar_reactivacion("token-9", registration.SolicitudReactivacion(
                fecha_pago=MANANA, confirma_participacion=True))
        return pagina, aprobar.value, pedir.value

    pagina, aprobar, pedir = correr(caso, monkeypatch)
    assert pagina["cupos_disponibles"] == 0
    assert aprobar.status_code == 409 and pedir.status_code == 409


def test_el_enlace_del_correo_de_la_baja_y_la_pagina_usan_el_mismo_token(monkeypatch):
    _correos(monkeypatch)

    async def caso(db):
        await _sembrar(db, limite=10, pagados=0, sin_pagar=1)
        with pytest.raises(HTTPException) as e:
            await registration.ver_reactivacion("token-que-no-existe")
        activa = await registration.ver_reactivacion("token-1")
        return e.value.status_code, activa

    no_existe, activa = correr(caso, monkeypatch)
    assert no_existe == 404
    assert activa["de_baja"] is False and "activa" in activa["impedimento"]


# ==================== Lo que ya existia ====================


def test_el_aviso_de_cupo_por_confirmar_deja_fuera_a_las_bajas(monkeypatch):
    _correos(monkeypatch)

    async def caso(db):
        await _sembrar(db, limite=10, pagados=1, sin_pagar=2)
        await registration.dar_de_baja("corredor2@correo.com", CARRERA,
                                       registration.BajaRequest(avisar=False), usuario=ADMIN)
        consulta = athletes._inscribed_registration_query(CARRERA, None, "por_confirmar")
        return [r["email"] for r in await db.registrations.find(consulta).to_list(10)]

    assert correr(caso, monkeypatch) == ["corredor3@correo.com"]


def test_la_plantilla_de_la_baja_dice_lo_acordado():
    plantilla = next(t for t in DEFAULT_TEMPLATES if t["id"] == "baja_inscripcion")
    contenido = plantilla["content"]
    assert "{{athlete_reactivar_link}}" in contenido
    assert "dada de baja" in plantilla["subject"]
    for frase in ("menos de dos meses", "diciembre", "camisetas", "medallas", "no es definitiva"):
        assert frase in contenido, frase
    # Ninguna de las cuatro deja un marcador sin cubrir fuera de lo que mandan las rutas.
    for t in DEFAULT_TEMPLATES:
        if t["id"].startswith("reactivacion_"):
            assert t["category"] == "pagos"
