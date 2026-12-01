"""El compromiso de pago: no ha pagado, pero va a ir.

Hay atletas que no han podido pagar y que la organizacion sabe que van. Desde
la lista de Atletas se les toma el compromiso (`POST /admin/compromiso/{email}`),
y con eso el cupo queda asegurado como con un abono sin dinero
(`services/cupos.py`): cuenta en los asegurados, sale en la lista publica y el
aviso de «tu cupo no esta garantizado» ya no le llega. Lo que protege esto:

- el compromiso no da el pago por hecho: el estado es `compromiso` y el saldo
  es el costo entero;
- no se toma a quien ya tiene el cupo asegurado, ni por encima del limite;
- se retira (`DELETE`), y el cupo vuelve a depender del pago;
- el filtro de correos «compromiso» da con ellos, y el de «por confirmar» no.

Con una base de usar y tirar en el Mongo local:

    backend/.venv/bin/python -m pytest tests/test_compromiso_pago.py -v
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
from services import cupos, plazos  # noqa: E402

MONGO = os.environ.get("TEST_MONGO_URL", "mongodb://localhost:27017")
CARRERA = "BYSD-2027"
ADMIN = {"username": "admin"}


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


def _sin_push(monkeypatch):
    async def nada(*args, **kwargs):
        return None
    from routes import push
    monkeypatch.setattr(push, "avisar_atleta", nada)


def test_tomar_el_compromiso_asegura_el_cupo_sin_dar_el_pago_por_hecho(monkeypatch):
    _sin_push(monkeypatch)

    async def caso(db):
        await _sembrar(db, limite=10, pagados=3, sin_pagar=4)
        respuesta = await registration.marcar_compromiso_de_pago(
            "corredor5@correo.com", CARRERA,
            registration.CompromisoRequest(nota="Confirmó por WhatsApp", fecha="2026-12-20"),
            usuario=ADMIN)
        registro = await db.registrations.find_one({"email": "corredor5@correo.com"})
        lista = await registration.list_registrations(CARRERA)
        fila = next(r for r in lista["registrations"] if r["email"] == "corredor5@correo.com")
        return (respuesta, registro, fila, await cupos.resumen(db, CARRERA),
                await registration.public_participants(CARRERA),
                await registration.get_payment_info_for_athlete("token-5"))

    respuesta, registro, fila, resumen, publico, info = correr(caso, monkeypatch)
    assert "asegurado" in respuesta["message"]
    # Guardado con lo acordado y quien lo tomo; el pago sigue pendiente.
    assert registro["compromiso_pago"]["nota"] == "Confirmó por WhatsApp"
    assert registro["compromiso_pago"]["fecha"] == "2026-12-20"
    assert registro["compromiso_pago"]["por"] == "admin"
    assert registro["payment_status"] == "pending"
    # El panel lo ve como compromiso, con el costo entero por pagar.
    assert fila["estado_pago"] == plazos.PAGO_COMPROMISO
    assert fila["saldo_pendiente"] == 4000.0
    # Cuenta en los cupos, y se sabe que es por su palabra.
    assert (resumen["asegurados"], resumen["con_compromiso"], resumen["por_confirmar"]) == (4, 1, 3)
    assert publico["cupos_asegurados"] == 4
    # El corredor lee que su cupo es por el compromiso y que puede pagar.
    assert info["cupo"]["situacion"] == cupos.ASEGURADO
    assert "compromiso" in info["cupo"]["mensaje"]
    assert info["impedimento"] is None


def test_con_los_cupos_llenos_el_compromiso_lo_saca_de_la_espera(monkeypatch):
    """Sin cupos que pagar, el de la lista de espera de antes sale en la lista
    publica en cuanto la organizacion le toma el compromiso."""
    _sin_push(monkeypatch)

    async def caso(db):
        await _sembrar(db, limite=10, pagados=9, sin_pagar=0, extra=[_inscrito(20, status="waitlist")])
        antes = await registration.public_participants(CARRERA)
        await registration.marcar_compromiso_de_pago(
            "corredor20@correo.com", CARRERA, registration.CompromisoRequest(), usuario=ADMIN)
        despues = await registration.public_participants(CARRERA)
        registro = await db.registrations.find_one({"email": "corredor20@correo.com"})
        return antes, despues, registro

    antes, despues, registro = correr(caso, monkeypatch)
    assert antes["total"] == 9 and antes["waitlist_total"] == 1
    assert despues["total"] == 10 and despues["waitlist_total"] == 0 and despues["cupos_completos"]
    assert registro["status"] == "registered"
    # Sin nota ni fecha tambien vale: lo que cuenta es la palabra.
    assert registro["compromiso_pago"]["nota"] == "" and registro["compromiso_pago"]["fecha"] is None


def test_no_se_toma_a_quien_ya_tiene_el_cupo_ni_por_encima_del_limite(monkeypatch):
    _sin_push(monkeypatch)

    async def caso(db):
        otros = [
            _inscrito(30, payment_status="paid", inscripcion_cortesia=True),
            _inscrito(31, plazo_pago={"estado": "aprobado", "monto_abonado": 1000}),
            _inscrito(32, compromiso_pago={"nota": "", "fecha": None, "por": "admin"}),
            _inscrito(33, status="cancelled"),
        ]
        await _sembrar(db, limite=10, pagados=2, sin_pagar=1, extra=otros)
        errores = {}
        for n in (1, 30, 31, 32, 33):
            with pytest.raises(HTTPException) as e:
                await registration.marcar_compromiso_de_pago(
                    f"corredor{n}@correo.com", CARRERA, registration.CompromisoRequest(), usuario=ADMIN)
            errores[n] = e.value.status_code
        with pytest.raises(HTTPException) as mal:
            await registration.marcar_compromiso_de_pago(
                "corredor3@correo.com", CARRERA, registration.CompromisoRequest(fecha="ayer"), usuario=ADMIN)
        errores["fecha"] = mal.value.status_code
        # Y con el limite lleno, nadie mas.
        await db.race_configurations.update_one({"code": CARRERA}, {"$set": {"max_participants": 5}})
        with pytest.raises(HTTPException) as lleno:
            await registration.marcar_compromiso_de_pago(
                "corredor3@correo.com", CARRERA, registration.CompromisoRequest(), usuario=ADMIN)
        registro = await db.registrations.find_one({"email": "corredor3@correo.com"})
        return errores, lleno.value, registro

    errores, lleno, registro = correr(caso, monkeypatch)
    assert errores == {1: 400, 30: 400, 31: 400, 32: 400, 33: 400, "fecha": 400}
    assert lleno.status_code == 409 and "límite" in lleno.detail
    assert "compromiso_pago" not in registro


def test_retirar_el_compromiso_devuelve_el_cupo_al_pago(monkeypatch):
    _sin_push(monkeypatch)

    async def caso(db):
        await _sembrar(db, limite=10, pagados=1, sin_pagar=1)
        await registration.marcar_compromiso_de_pago(
            "corredor2@correo.com", CARRERA, registration.CompromisoRequest(nota="Va"), usuario=ADMIN)
        con = await cupos.resumen(db, CARRERA)
        await registration.quitar_compromiso_de_pago("corredor2@correo.com", CARRERA)
        sin = await cupos.resumen(db, CARRERA)
        registro = await db.registrations.find_one({"email": "corredor2@correo.com"})
        with pytest.raises(HTTPException) as otra_vez:
            await registration.quitar_compromiso_de_pago("corredor2@correo.com", CARRERA)
        return con, sin, registro, otra_vez.value.status_code

    con, sin, registro, codigo = correr(caso, monkeypatch)
    assert (con["asegurados"], con["con_compromiso"]) == (2, 1)
    assert (sin["asegurados"], sin["con_compromiso"], sin["por_confirmar"]) == (1, 0, 1)
    assert "compromiso_pago" not in registro and registro["payment_status"] == "pending"
    assert codigo == 400


def test_el_filtro_de_correos_distingue_el_compromiso(monkeypatch):
    async def caso(db):
        otros = [
            _inscrito(60, compromiso_pago={"nota": "", "fecha": None, "por": "admin"}),
            # Se comprometio y despues pago: ya no es a quien se le recuerda.
            _inscrito(61, payment_status="paid", compromiso_pago={"nota": "", "fecha": None, "por": "admin"}),
            _inscrito(62, plazo_pago={"estado": "aprobado", "monto_abonado": 1000}),
            _inscrito(63, status="cancelled", compromiso_pago={"nota": "", "fecha": None, "por": "admin"}),
        ]
        await _sembrar(db, limite=170, pagados=1, sin_pagar=2, extra=otros)
        con_compromiso = athletes._inscribed_registration_query(CARRERA, None, "compromiso")
        por_confirmar = athletes._inscribed_registration_query(CARRERA, None, "por_confirmar")
        return (
            sorted([r["bib"] async for r in db.registrations.find(con_compromiso)]),
            sorted([r["bib"] async for r in db.registrations.find(por_confirmar)]),
        )

    con_compromiso, por_confirmar = correr(caso, monkeypatch)
    assert con_compromiso == ["060"]
    assert por_confirmar == ["002", "003"]
