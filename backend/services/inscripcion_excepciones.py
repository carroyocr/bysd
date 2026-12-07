"""Inscripcion habilitada a atletas en especifico con el boton apagado.

El interruptor «Inscripcion de Atletas» de Configuracion
(`race_configurations.show_preregistration`) abre o cierra la inscripcion
para todo el mundo. A veces la organizacion quiere dejar entrar a alguien en
concreto —un invitado, un corredor al que se le prometio el cupo, quien llego
tarde por una razon que la organizacion acepta— sin volver a abrir el boton
para todos. Eso es una *excepcion*: un correo al que la inscripcion a esa
carrera le queda habilitada aunque el boton este apagado.

Tres reglas:

- **Las excepciones viven en su propia coleccion** (`inscripcion_excepciones`),
  no en la ficha de la carrera: `/api/race-config/active` es publico y
  devuelve la ficha casi entera, y una lista de correos no puede salir por
  ahi. Una fila por carrera y correo.
- **La regla la impone el backend** (`habilitada_para`), no la pantalla:
  `register-race` rechaza a quien no la tenga con el boton apagado. La web y
  la app solo pintan lo que `my-races` les dice en `inscripcion`.
- **La excepcion es por correo, no por cuenta**: se puede habilitar a quien
  aun no ha creado su perfil, y la compara en minusculas con el correo del
  atleta al inscribirse.

Con el boton encendido las excepciones no pintan nada: todo el mundo puede.
"""
import re
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException

from services import bajas

COLECCION = "inscripcion_excepciones"

MENSAJE_CERRADA = (
    "La inscripción a esta carrera aún no está habilitada. "
    "Te avisaremos por correo cuando se abra."
)

_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalizar(email: Optional[str]) -> str:
    """El correo tal como se compara: sin espacios y en minusculas."""
    return (email or "").strip().lower()


def correo_valido(email: str) -> bool:
    return bool(_CORREO.match(email))


def abierta_a_todos(carrera: Optional[dict]) -> bool:
    """Si el boton de inscripcion esta encendido (sin el campo, lo esta)."""
    return bool(carrera) and carrera.get("show_preregistration", True) is not False


async def tiene_excepcion(database, race_code: str, email: str) -> bool:
    correo = normalizar(email)
    if not correo:
        return False
    return await database[COLECCION].find_one(
        {"race_code": race_code, "email": correo}, {"_id": 1}
    ) is not None


async def habilitada_para(database, carrera: Optional[dict], email: str) -> bool:
    """Si este correo puede inscribirse en esta carrera ahora mismo."""
    if not carrera:
        return False
    if abierta_a_todos(carrera):
        return True
    return await tiene_excepcion(database, carrera.get("code"), email)


async def estado_para(database, carrera: Optional[dict], email: str) -> dict:
    """Lo que la web y la app pintan: si puede, y si es por excepcion.

    `por_excepcion` sale True solo cuando el boton esta apagado y a este
    correo se le habilito aparte, que es cuando la pantalla tiene algo
    distinto que decir («la organización habilitó tu inscripción»).
    """
    if not carrera:
        return {"race_code": None, "habilitada": False, "por_excepcion": False}
    if abierta_a_todos(carrera):
        return {"race_code": carrera.get("code"), "habilitada": True, "por_excepcion": False}
    excepcion = await tiene_excepcion(database, carrera.get("code"), email)
    return {"race_code": carrera.get("code"), "habilitada": excepcion, "por_excepcion": excepcion}


async def exigir_habilitada(database, carrera: Optional[dict], email: str) -> None:
    """Para `register-race`: 403 si la inscripcion no esta habilitada."""
    if not await habilitada_para(database, carrera, email):
        raise HTTPException(status_code=403, detail=MENSAJE_CERRADA)


# ============= EL PANEL =============


async def _ficha(database, race_code: str, excepcion: dict) -> dict:
    """La excepcion con lo que el panel quiere ver al lado del correo."""
    correo = excepcion["email"]
    atleta = await database.athletes.find_one(
        {"email": correo}, {"_id": 0, "nombre": 1, "apellidos": 1}
    )
    inscrito = await database.registrations.find_one(
        {"race_code": race_code, "email": correo, **bajas.ACTIVA}, {"_id": 1}
    )
    return {
        "email": correo,
        "nombre": (
            f"{atleta.get('nombre', '')} {atleta.get('apellidos', '')}".strip()
            if atleta else None
        ),
        "tiene_perfil": atleta is not None,
        "inscrito": inscrito is not None,
        "por": excepcion.get("por"),
        "at": excepcion.get("at"),
    }


async def listar(database, race_code: str) -> list:
    cursor = database[COLECCION].find({"race_code": race_code}).sort("at", 1)
    return [await _ficha(database, race_code, e) async for e in cursor]


async def habilitar(database, race_code: str, email: str, por: Optional[str]) -> dict:
    """Habilita el correo en la carrera. Repetirlo no duplica ni cambia nada."""
    correo = normalizar(email)
    if not correo_valido(correo):
        raise HTTPException(status_code=400, detail="Escribe un correo válido")
    ahora = datetime.now(timezone.utc).isoformat()
    await database[COLECCION].update_one(
        {"race_code": race_code, "email": correo},
        {"$setOnInsert": {"race_code": race_code, "email": correo, "por": por, "at": ahora}},
        upsert=True,
    )
    excepcion = await database[COLECCION].find_one({"race_code": race_code, "email": correo})
    return await _ficha(database, race_code, excepcion)


async def retirar(database, race_code: str, email: str) -> bool:
    """Quita la excepcion. No toca la inscripcion si ya la hizo."""
    resultado = await database[COLECCION].delete_one(
        {"race_code": race_code, "email": normalizar(email)}
    )
    return resultado.deleted_count > 0
