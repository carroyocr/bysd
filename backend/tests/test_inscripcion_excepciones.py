"""Inscripcion habilitada a atletas en especifico con el boton apagado.

El interruptor «Inscripcion de Atletas» cierra la inscripcion para todos; la
organizacion puede dejar entrar a correos concretos sin volver a abrirla
(`services/inscripcion_excepciones.py`). Lo que estos tests protegen:

- que con el boton apagado `register-race` rechace a quien no tiene la
  excepcion y acepte a quien si, comparando el correo en minusculas;
- que con el boton encendido las excepciones no pinten nada: todos pueden;
- que `my-races` le diga a la web y a la app si este atleta puede inscribirse
  hoy y si es por excepcion;
- que el panel (Atletas -> Perfiles, permiso `athletes`) habilite, liste y
  retire sobre la carrera publicada, sin duplicar y rechazando lo que no es un
  correo, y que la lista no salga por la ficha publica de la carrera;
- que Atletas -> Inscripcion Extemporanea elija la carrera con `race_code`, y
  que `my-races` enseñe las demas carreras habilitadas en
  `inscripciones_habilitadas` para que la web pinte «Inscribirme» en cada una.

Van contra una base de usar y tirar en el Mongo local:

    backend/.venv/bin/python -m pytest tests/test_inscripcion_excepciones.py -v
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
from routes import athletes, push, race_config  # noqa: E402
from services import cuentas, inscripcion_excepciones, template_email_service  # noqa: E402
from services.auth import encode_admin_token  # noqa: E402

MONGO = os.environ.get("TEST_MONGO_URL", "mongodb://localhost:27017")
CARRERA = "BYSD-2027"
CORREO = "Invitada@Correo.com"


def _hay_mongo() -> bool:
    try:
        MongoClient(MONGO, serverSelectionTimeoutMS=800).admin.command("ping")
        return True
    except PyMongoError:
        return False


pytestmark = pytest.mark.skipif(not _hay_mongo(), reason="Hace falta un Mongo local")


def correr(caso, monkeypatch):
    async def _callado(*args, **kwargs):
        return True

    monkeypatch.setattr(template_email_service, "send_email_with_template", _callado)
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


def _carrera(**extra):
    return {
        "code": CARRERA, "name": "Enero 2027", "date": "2027-01-23", "is_active": True,
        "estado": "inscripcion", "max_participants": 120, "registration_cost": 4000, **extra,
    }


async def _sesion(db, email=CORREO):
    """Un perfil de atleta con su cuenta; devuelve la cabecera de autorizacion."""
    perfil = await db.athletes.insert_one(
        {"email": email.lower(), "nombre": "Ana", "apellidos": "Invitada", "email_verified": True})
    cuenta = await cuentas.crear(
        db, email=email.lower(), password="clave-de-prueba-1", nombre="Ana",
        roles=[cuentas.ATLETA], email_verified=True, athlete_profile_id=perfil.inserted_id)
    return "Bearer " + cuentas.emitir_token(cuenta)


PANEL = "Bearer " + encode_admin_token({"username": "admin@bysd.do", "is_admin": False, "permissions": ["athletes"]})


def _habilitar(email, race_code=None):
    return athletes.admin_habilitar_inscripcion(
        athletes.ExcepcionInscripcion(email=email), race_code=race_code, authorization=PANEL)


def _listar(race_code=None):
    return athletes.admin_listar_inscripcion_excepciones(race_code=race_code, authorization=PANEL)


def _retirar(email, race_code=None):
    return athletes.admin_retirar_inscripcion_excepcion(email=email, race_code=race_code, authorization=PANEL)


def _inscribirse(sesion, race_code=CARRERA):
    return athletes.register_for_race(athletes.RaceRegistrationRequest(race_code=race_code), authorization=sesion)


# ==================== La regla ====================


def test_con_el_boton_apagado_solo_entra_quien_tiene_la_excepcion(monkeypatch):
    async def caso(db):
        await db.race_configurations.insert_one(_carrera(show_preregistration=False))
        sesion = await _sesion(db)

        with pytest.raises(HTTPException) as error:
            await _inscribirse(sesion)
        assert error.value.status_code == 403
        assert error.value.detail == inscripcion_excepciones.MENSAJE_CERRADA
        assert await db.registrations.count_documents({}) == 0

        # El panel escribe el correo con mayusculas y espacios: da igual.
        await inscripcion_excepciones.habilitar(db, CARRERA, "  INVITADA@correo.com ", por="admin")
        respuesta = await _inscribirse(sesion)
        assert respuesta["success"] is True
        assert await db.registrations.count_documents({"email": CORREO.lower()}) == 1
    correr(caso, monkeypatch)


def test_la_excepcion_es_de_esa_carrera_y_de_ese_correo(monkeypatch):
    async def caso(db):
        await db.race_configurations.insert_one(_carrera(show_preregistration=False))
        await inscripcion_excepciones.habilitar(db, "OTRA-CARRERA", CORREO, por="admin")
        await inscripcion_excepciones.habilitar(db, CARRERA, "otra@correo.com", por="admin")
        sesion = await _sesion(db)
        with pytest.raises(HTTPException) as error:
            await _inscribirse(sesion)
        assert error.value.status_code == 403
    correr(caso, monkeypatch)


def test_con_el_boton_encendido_todos_pueden(monkeypatch):
    async def caso(db):
        # Sin el campo (ficha antigua) el boton cuenta como encendido.
        await db.race_configurations.insert_one(_carrera())
        sesion = await _sesion(db)
        respuesta = await _inscribirse(sesion)
        assert respuesta["success"] is True
    correr(caso, monkeypatch)


# ==================== Lo que leen la web y la app ====================


def test_my_races_dice_si_puede_inscribirse_y_si_es_por_excepcion(monkeypatch):
    async def caso(db):
        await db.race_configurations.insert_one(_carrera(show_preregistration=False))
        sesion = await _sesion(db)

        cerrada = await athletes.get_my_races(authorization=sesion)
        assert cerrada["races"] == []
        assert cerrada["inscripcion"] == {"race_code": CARRERA, "habilitada": False, "por_excepcion": False}

        await inscripcion_excepciones.habilitar(db, CARRERA, CORREO, por="admin")
        habilitada = await athletes.get_my_races(authorization=sesion)
        assert habilitada["inscripcion"] == {"race_code": CARRERA, "habilitada": True, "por_excepcion": True}

        await db.race_configurations.update_one({"code": CARRERA}, {"$set": {"show_preregistration": True}})
        abierta = await athletes.get_my_races(authorization=sesion)
        assert abierta["inscripcion"] == {"race_code": CARRERA, "habilitada": True, "por_excepcion": False}
    correr(caso, monkeypatch)


# ==================== El panel ====================


def test_el_panel_habilita_lista_y_retira_sin_duplicar(monkeypatch):
    async def caso(db):
        await db.race_configurations.insert_one(_carrera(show_preregistration=False))
        await db.athletes.insert_one({"email": "con.perfil@correo.com", "nombre": "Luis", "apellidos": "Pérez"})

        await _habilitar("Con.Perfil@correo.com")
        await _habilitar("con.perfil@correo.com")
        await _habilitar("sin.perfil@correo.com")

        with pytest.raises(HTTPException) as error:
            await _habilitar("esto no es un correo")
        assert error.value.status_code == 400

        lista = await _listar()
        assert lista["race_code"] == CARRERA and lista["race_name"] == "Enero 2027"
        assert lista["abierta_a_todos"] is False
        assert [(x["email"], x["nombre"], x["tiene_perfil"], x["inscrito"]) for x in lista["excepciones"]] == [
            ("con.perfil@correo.com", "Luis Pérez", True, False),
            ("sin.perfil@correo.com", None, False, False),
        ]
        assert lista["excepciones"][0]["por"] == "admin@bysd.do"

        await _retirar("CON.PERFIL@correo.com")
        lista = await _listar()
        assert [x["email"] for x in lista["excepciones"]] == ["sin.perfil@correo.com"]

        with pytest.raises(HTTPException) as error:
            await _retirar("con.perfil@correo.com")
        assert error.value.status_code == 404
    correr(caso, monkeypatch)


def test_el_panel_trabaja_sobre_la_carrera_publicada_y_exige_el_permiso(monkeypatch):
    async def caso(db):
        await db.race_configurations.insert_many([
            _carrera(show_preregistration=False),
            _carrera(code="MUNDIAL-2026", name="Mundial", is_active=False, show_preregistration=False),
        ])
        await _habilitar(CORREO)
        assert await db.inscripcion_excepciones.find_one({"race_code": CARRERA, "email": CORREO.lower()})
        assert await db.inscripcion_excepciones.find_one({"race_code": "MUNDIAL-2026"}) is None

        sin_permiso = "Bearer " + encode_admin_token({"username": "s@bysd.do", "is_admin": False, "permissions": ["volunteers"]})
        with pytest.raises(HTTPException) as error:
            await athletes.admin_listar_inscripcion_excepciones(authorization=sin_permiso)
        assert error.value.status_code == 403
    correr(caso, monkeypatch)


# ==================== Inscripcion extemporanea: la carrera se elige ====================


def test_inscripcion_extemporanea_elige_la_carrera_con_race_code(monkeypatch):
    async def caso(db):
        await db.race_configurations.insert_many([
            _carrera(show_preregistration=False),
            _carrera(code="BYSD-2028", name="Enero 2028", date="2028-01-22", is_active=False, show_preregistration=False),
        ])
        respuesta = await _habilitar(CORREO, race_code="bysd-2028")
        assert respuesta["race_code"] == "BYSD-2028"
        assert await db.inscripcion_excepciones.find_one({"race_code": "BYSD-2028", "email": CORREO.lower()})
        assert await db.inscripcion_excepciones.find_one({"race_code": CARRERA}) is None

        lista = await _listar(race_code="BYSD-2028")
        assert lista["race_code"] == "BYSD-2028" and lista["race_name"] == "Enero 2028"
        assert [x["email"] for x in lista["excepciones"]] == [CORREO.lower()]
        # Sin race_code sigue siendo la publicada, que es lo que Perfiles espera.
        assert (await _listar())["race_code"] == CARRERA
        assert (await _listar())["excepciones"] == []

        with pytest.raises(HTTPException) as error:
            await _habilitar(CORREO, race_code="NO-EXISTE")
        assert error.value.status_code == 404

        # La excepcion deja inscribirse en esa carrera aunque no sea la publicada.
        sesion = await _sesion(db)
        with pytest.raises(HTTPException):
            await _inscribirse(sesion)  # la publicada sigue cerrada para este correo
        respuesta = await _inscribirse(sesion, race_code="BYSD-2028")
        assert respuesta["success"] is True

        assert await _retirar(CORREO, race_code="BYSD-2028")
        with pytest.raises(HTTPException) as error:
            await _retirar(CORREO)  # en la publicada nunca estuvo
        assert error.value.status_code == 404
    correr(caso, monkeypatch)


def test_my_races_ensena_las_otras_carreras_habilitadas(monkeypatch):
    async def caso(db):
        await db.race_configurations.insert_many([
            _carrera(show_preregistration=False),
            _carrera(code="BYSD-2028", name="Enero 2028", date="2028-01-22", is_active=False,
                     show_preregistration=False, registration_cost=4500),
            _carrera(code="MUNDIAL-2026", name="Mundial", date="2026-10-17", is_active=False,
                     estado="cerrada", show_preregistration=False),
        ])
        sesion = await _sesion(db)
        assert (await athletes.get_my_races(authorization=sesion))["inscripciones_habilitadas"] == []

        await inscripcion_excepciones.habilitar(db, "BYSD-2028", CORREO, por="admin")
        await inscripcion_excepciones.habilitar(db, "MUNDIAL-2026", CORREO, por="admin")  # cerrada: no se ofrece
        await inscripcion_excepciones.habilitar(db, CARRERA, CORREO, por="admin")  # la publicada va en `inscripcion`
        respuesta = await athletes.get_my_races(authorization=sesion)
        assert respuesta["inscripcion"]["habilitada"] is True
        assert respuesta["inscripciones_habilitadas"] == [{
            "race_code": "BYSD-2028", "name": "Enero 2028", "date": "2028-01-22",
            "registration_cost": 4500, "por_excepcion": True,
        }]

        # Una vez inscrito, la tarjeta desaparece.
        await _inscribirse(sesion, race_code="BYSD-2028")
        assert (await athletes.get_my_races(authorization=sesion))["inscripciones_habilitadas"] == []
    correr(caso, monkeypatch)


def test_retirar_la_excepcion_no_toca_la_inscripcion_ya_hecha(monkeypatch):
    async def caso(db):
        await db.race_configurations.insert_one(_carrera(show_preregistration=False))
        await inscripcion_excepciones.habilitar(db, CARRERA, CORREO, por="admin")
        sesion = await _sesion(db)
        await _inscribirse(sesion)

        lista = await _listar()
        assert lista["excepciones"][0]["inscrito"] is True

        await _retirar(CORREO)
        assert await db.registrations.count_documents({"email": CORREO.lower()}) == 1
    correr(caso, monkeypatch)


def test_la_lista_no_sale_por_la_ficha_publica(monkeypatch):
    async def caso(db):
        await db.race_configurations.insert_one(_carrera(show_preregistration=False))
        await inscripcion_excepciones.habilitar(db, CARRERA, CORREO, por="admin")
        activa = await race_config.get_active_race(None)
        assert CORREO.lower() not in str(activa)
        ficha = await db.race_configurations.find_one({"code": CARRERA})
        assert CORREO.lower() not in str(ficha)
    correr(caso, monkeypatch)
