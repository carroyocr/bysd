"""Transferir el cupo a otro corredor.

Quien tiene el cupo asegurado y ya no puede ir se lo pasa a otra persona desde
su perfil, escribiendo el correo de esa persona. Su inscripcion queda
cancelada y el cupo —con el dorsal y lo que tenga pagado— pasa a la otra, que
queda inscrita **sin que se le pida pago** por lo que ya estaba pagado.

Lo que se transfiere es el cupo tal como esta (`CAMPOS_DEL_CUPO`): si estaba
pagado, la otra persona entra pagada; si era una cortesia, con la cortesia; si
era un abono aprobado o un compromiso de pago, con ese abono o ese compromiso,
y le toca saldar lo que faltaba. Nada mas: ni la ficha medica, ni las
respuestas del formulario, que son de cada uno.

Dos caminos, segun la otra persona ya tenga inscripcion en esa carrera o no:

- **Ya inscrita** (sin el cupo asegurado): se le aplica al momento.
- **Sin inscripcion**: la transferencia queda **pendiente**. Se le habilita la
  inscripcion a esa carrera por su correo (la misma excepcion de Inscripcion
  Extemporanea, `services/inscripcion_excepciones.py`, que vale aunque aun no
  tenga perfil) y, cuando se inscribe con ese correo, `register-race` reclama
  el cupo (`reclamar`). Mientras tanto quien transfirio puede anularla.

Tres reglas que no se pueden saltar:

- **Mientras esta pendiente, el cupo sigue en la inscripcion de quien lo
  transfiere**: cancelada, pero con su pago, su dorsal y la marca
  `transferencia.estado = pendiente`. `cupos.contar` la cuenta como asegurada,
  porque si no, cualquiera que pagara en ese rato se quedaria con un cupo que
  ya tiene duenio. Al aplicarse, esos campos se mueven (no se copian) a la
  otra inscripcion, para que el mismo pago no cuente dos veces, y quedan de
  historia en `transferencia.cupo`.
- **Solo se transfiere un cupo asegurado** y sin pagos en revision: transferir
  uno sin pagar regalaria un cupo que no es de nadie, y un pago en revision se
  aprobaria sobre una inscripcion ya cancelada.
- **El correo manda**: la transferencia es de un correo a otro, en minusculas,
  igual que las excepciones. La inscripcion nace con el correo del perfil, asi
  que solo quien entra con ese correo se queda con el cupo.
"""
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException

from services import bajas, cupos, inscripcion_excepciones as excepciones

PENDIENTE = "pendiente"
APLICADA = "aplicada"

# Lo que es del cupo y viaja con el: el pago en todas sus formas y el dorsal.
CAMPOS_DEL_CUPO = (
    "payment_status", "payment_receipt",
    "inscripcion_cortesia", "cortesia_motivo", "cortesia_por", "cortesia_fecha",
    "plazo_pago", "compromiso_pago", "bib",
)

# Estados de una inscripcion que ya esta en carrera o la termino.
EN_CARRERA = ("active", "retired", "winner")

AVISO = (
    "Vas a transferir tu cupo. Tu inscripción quedará cancelada y el cupo, con tu "
    "dorsal y lo que tengas pagado, pasará a la persona cuyo correo escribas. Cuando "
    "esa persona se inscriba, no podrás deshacerlo."
)


def ahora() -> datetime:
    return datetime.now(timezone.utc)


def pendiente(registro: dict) -> bool:
    """Si esta inscripcion transfirio su cupo y la otra persona aun no lo reclama."""
    return ((registro or {}).get("transferencia") or {}).get("estado") == PENDIENTE


def carrera_en_juego(carrera: Optional[dict]) -> Optional[str]:
    """None si en esta carrera aun se pueden transferir cupos; si no, por que no."""
    if not carrera:
        return "Carrera no encontrada"
    if carrera.get("estado") == "cerrada" or carrera.get("finished_at"):
        return "La carrera ya terminó: su cupo no se puede transferir."
    if carrera.get("started_at"):
        return "La carrera ya empezó: el cupo ya no se puede transferir."
    return None


def impedimento_para_transferir(registro: dict, carrera: Optional[dict]) -> Optional[str]:
    """None si quien tiene esta inscripcion puede transferir su cupo; si no, por que no."""
    if bajas.inactiva(registro):
        return "Esta inscripción no está activa."
    if registro.get("status") in EN_CARRERA:
        return "La carrera ya empezó: el cupo ya no se puede transferir."
    fuera = carrera_en_juego(carrera)
    if fuera:
        return fuera
    if (registro.get("payment_receipt") or {}).get("status") == "pending_review" or \
            (registro.get("plazo_pago") or {}).get("estado") == "pendiente":
        return ("Tienes un pago en revisión. Espera a que lo revisemos para poder "
                "transferir tu cupo.")
    if not cupos.asegurado(registro):
        return ("Solo puedes transferir un cupo asegurado: pagado, con un abono aprobado "
                "o con un compromiso de pago acordado con la organización.")
    return None


def impedimento_del_destino(destino: Optional[dict]) -> Optional[str]:
    """None si a la inscripcion que ya tiene la otra persona en esa carrera
    (o a ninguna) se le puede aplicar el cupo; si no, por que no."""
    if not destino:
        return None
    if pendiente(destino):
        return "Esa persona está transfiriendo su propio cupo en esta carrera."
    if destino.get("status") in EN_CARRERA:
        return "Esa persona ya está en carrera."
    if bajas.inactiva(destino):
        # Cancelada o dada de baja: el cupo la devuelve a la carrera.
        return None
    if cupos.asegurado(destino):
        return "Esa persona ya tiene su cupo asegurado en esta carrera."
    if cupos.en_revision(destino):
        return ("Esa persona tiene un pago en revisión en esta carrera. Espera a que lo "
                "revisemos y vuelve a intentarlo.")
    return None


def cupo_de(registro: dict) -> dict:
    """Los campos del cupo tal como estan en la inscripcion."""
    return {k: registro[k] for k in CAMPOS_DEL_CUPO if k in registro}


def nombre_de(registro: dict) -> str:
    return f"{registro.get('nombre', '')} {registro.get('apellidos', '')}".strip()


def para_el_destino(origen: dict, destino: Optional[dict], momento: datetime) -> tuple:
    """Lo que se escribe en la inscripcion que recibe el cupo: ($set, $unset).

    Lleva el cupo de quien transfiere tal cual —lo que no traiga se quita, para
    que no quede un plazo rechazado o un comprobante viejo de la otra persona
    al lado de un pago que si entro— y la marca de donde vino.
    """
    cupo = cupo_de(origen)
    poner = {
        **cupo,
        "transferido_de": {
            "email": excepciones.normalizar(origen.get("email")),
            "nombre": nombre_de(origen),
            "registration_id": str(origen.get("_id")),
            "at": momento,
        },
        "updated_at": momento,
    }
    if destino is None or bajas.inactiva(destino) or destino.get("status") == "waitlist":
        # El cupo esta asegurado: ni lista de espera ni baja.
        poner["status"] = "registered"
    if destino is not None and bajas.de_baja(destino):
        poner["baja.reactivada_at"] = momento
        poner["baja.reactivada_por"] = "transferencia de cupo"
    quitar = {k: "" for k in CAMPOS_DEL_CUPO if k not in cupo}
    return poner, quitar


def al_aplicarse(origen: dict, momento: datetime) -> tuple:
    """Lo que se escribe en la inscripcion que transfirio al aplicarse: el cupo
    sale de ella y queda de historia. ($set, $unset)."""
    poner = {
        "transferencia.estado": APLICADA,
        "transferencia.aplicada_at": momento,
        "transferencia.cupo": cupo_de(origen),
        "updated_at": momento,
    }
    quitar = {k: "" for k in CAMPOS_DEL_CUPO if k in origen}
    return poner, quitar


# ============= CON LA BASE =============


async def _destino_en_la_carrera(database, race_code: str, correo: str) -> Optional[dict]:
    """La inscripcion de ese correo en esa carrera, viva o no (la mas reciente)."""
    return await database.registrations.find_one(
        {"race_code": race_code, "email": correo}, sort=[("created_at", -1)]
    )


async def transferir(database, origen: dict, carrera: dict, email_destino: str) -> dict:
    """Transfiere el cupo de `origen` al correo `email_destino`.

    Devuelve `{"estado": "aplicada"|"pendiente", "email": ..., "tiene_perfil": ...}`.
    """
    motivo = impedimento_para_transferir(origen, carrera)
    if motivo:
        raise HTTPException(status_code=400, detail=motivo)

    correo = excepciones.normalizar(email_destino)
    if not excepciones.correo_valido(correo):
        raise HTTPException(status_code=400, detail="Escribe un correo válido")
    if correo == excepciones.normalizar(origen.get("email")):
        raise HTTPException(status_code=400, detail="No puedes transferirte el cupo a ti mismo.")

    race_code = origen["race_code"]
    destino = await _destino_en_la_carrera(database, race_code, correo)
    motivo = impedimento_del_destino(destino)
    if motivo:
        raise HTTPException(status_code=400, detail=motivo)

    otra = await database.registrations.find_one({
        "race_code": race_code, "transferencia.estado": PENDIENTE, "transferencia.a": correo,
    }, {"_id": 1})
    if otra:
        raise HTTPException(
            status_code=409,
            detail="Ya hay un cupo transferido a ese correo esperando a que se inscriba.",
        )

    momento = ahora()
    estado = APLICADA if destino else PENDIENTE
    # Primero se cancela el origen, y solo si sigue como estaba: dos
    # transferencias a la vez del mismo cupo no pueden salir las dos.
    marcado = await database.registrations.update_one(
        {"_id": origen["_id"], **bajas.ACTIVA, "transferencia.estado": {"$ne": PENDIENTE}},
        {"$set": {
            "status": bajas.CANCELADA,
            "transferencia": {
                "a": correo,
                "estado": PENDIENTE,
                "at": momento,
                "estado_anterior": origen.get("status") or "registered",
            },
            "updated_at": momento,
        }},
    )
    if marcado.modified_count == 0:
        raise HTTPException(status_code=409, detail="Esta inscripción ya cambió. Recarga la página.")

    if destino:
        await _aplicar(database, origen, destino, momento)
    else:
        await _habilitar_al_destino(database, race_code, correo, origen, momento)

    perfil = await database.athletes.find_one({"email": correo}, {"_id": 1})
    return {"estado": estado, "email": correo, "tiene_perfil": perfil is not None}


async def _aplicar(database, origen: dict, destino: dict, momento: datetime) -> None:
    """Mueve el cupo del origen a la inscripcion del destino."""
    poner, quitar = para_el_destino(origen, destino, momento)
    cambio = {"$set": poner}
    if destino.get("transferencia"):
        # Ya habia transferido antes su propio cupo en esta carrera: esa
        # transferencia queda de historia, o el perfil seguiria pintando esta
        # inscripcion como «Cupo transferido».
        quitar["transferencia"] = ""
        cambio["$push"] = {"transferencias_hechas": destino["transferencia"]}
    if quitar:
        cambio["$unset"] = quitar
    await database.registrations.update_one({"_id": destino["_id"]}, cambio)

    poner, quitar = al_aplicarse(origen, momento)
    poner["transferencia.registration_id"] = str(destino["_id"])
    cambio = {"$set": poner}
    if quitar:
        cambio["$unset"] = quitar
    await database.registrations.update_one({"_id": origen["_id"]}, cambio)


async def _habilitar_al_destino(database, race_code: str, correo: str, origen: dict, momento) -> None:
    """La excepcion que le abre la inscripcion al destino, con la marca de la
    transferencia para que `register-race` sepa que entra con cupo."""
    await database[excepciones.COLECCION].update_one(
        {"race_code": race_code, "email": correo},
        {
            "$setOnInsert": {
                "race_code": race_code, "email": correo, "at": momento,
                "por": f"transferencia de {excepciones.normalizar(origen.get('email'))}",
                "origen": "transferencia",
            },
            "$set": {"transferencia": {
                "de": excepciones.normalizar(origen.get("email")),
                "de_nombre": nombre_de(origen),
                "registration_id": str(origen["_id"]),
                "at": momento,
            }},
        },
        upsert=True,
    )


async def origen_pendiente(database, race_code: str, email: str) -> Optional[dict]:
    """La inscripcion que esta transfiriendo su cupo a este correo, si la hay."""
    return await database.registrations.find_one({
        "race_code": race_code,
        "transferencia.estado": PENDIENTE,
        "transferencia.a": excepciones.normalizar(email),
    })


async def reclamar(database, race_code: str, email: str) -> Optional[dict]:
    """Para `register-race`: si a este correo le transfirieron un cupo en esta
    carrera, lo saca del origen y devuelve lo que la inscripcion nueva tiene
    que llevar ($set). None si no hay nada que reclamar."""
    origen = await origen_pendiente(database, race_code, email)
    if not origen:
        return None
    momento = ahora()
    poner, quitar = al_aplicarse(origen, momento)
    cambio = {"$set": poner}
    if quitar:
        cambio["$unset"] = quitar
    # Solo si sigue pendiente: si en este rato se anulo, no hay cupo.
    hecho = await database.registrations.update_one(
        {"_id": origen["_id"], "transferencia.estado": PENDIENTE}, cambio
    )
    if hecho.modified_count == 0:
        return None
    await _quitar_marca_de_la_excepcion(database, race_code, email, borrar=False)
    poner, _ = para_el_destino(origen, None, momento)
    return {"origen": origen, "campos": poner}


async def anotar_destino(database, origen: dict, destino_id) -> None:
    """Tras insertar la inscripcion nueva: el origen apunta a ella."""
    await database.registrations.update_one(
        {"_id": origen["_id"]},
        {"$set": {"transferencia.registration_id": str(destino_id)}},
    )


async def aplicar_pendientes(database, email: str) -> int:
    """Aplica las transferencias pendientes a este correo en carreras donde
    ya tiene inscripcion (la hizo por otro camino que no fue `register-race`).
    Devuelve cuantas aplico."""
    correo = excepciones.normalizar(email)
    if not correo:
        return 0
    aplicadas = 0
    async for origen in database.registrations.find(
        {"transferencia.estado": PENDIENTE, "transferencia.a": correo}
    ):
        destino = await _destino_en_la_carrera(database, origen["race_code"], correo)
        if not destino or impedimento_del_destino(destino):
            continue
        hecho = await database.registrations.update_one(
            {"_id": origen["_id"], "transferencia.estado": PENDIENTE},
            {"$set": {"transferencia.estado": "aplicando"}},
        )
        if hecho.modified_count == 0:
            continue
        await _aplicar(database, origen, destino, ahora())
        await _quitar_marca_de_la_excepcion(database, origen["race_code"], correo, borrar=False)
        aplicadas += 1
    return aplicadas


async def _quitar_marca_de_la_excepcion(database, race_code: str, email: str, borrar: bool) -> None:
    """Al reclamarse o anularse la transferencia, la excepcion deja de llevarla.
    Al anular, si la excepcion la creo la transferencia, se borra entera."""
    filtro = {"race_code": race_code, "email": excepciones.normalizar(email)}
    if borrar:
        await database[excepciones.COLECCION].delete_one({**filtro, "origen": "transferencia"})
    await database[excepciones.COLECCION].update_one(filtro, {"$unset": {"transferencia": ""}})


async def anular(database, origen: dict) -> None:
    """Deshace una transferencia que la otra persona aun no reclamo: la
    inscripcion vuelve a como estaba, con su cupo."""
    if not pendiente(origen):
        raise HTTPException(
            status_code=400,
            detail="Esta transferencia ya no se puede anular: la otra persona ya se inscribió.",
        )
    transferencia = origen.get("transferencia") or {}
    momento = ahora()
    hecho = await database.registrations.update_one(
        {"_id": origen["_id"], "transferencia.estado": PENDIENTE},
        {
            "$set": {
                "status": transferencia.get("estado_anterior") or "registered",
                "updated_at": momento,
            },
            "$unset": {"transferencia": ""},
            "$push": {"transferencias_anuladas": {**transferencia, "anulada_at": momento}},
        },
    )
    if hecho.modified_count == 0:
        raise HTTPException(
            status_code=409,
            detail="Esta transferencia ya no se puede anular: la otra persona ya se inscribió.",
        )
    await _quitar_marca_de_la_excepcion(
        database, origen["race_code"], transferencia.get("a"), borrar=True
    )


async def anular_hacia(database, race_code: str, email: str) -> bool:
    """La anula desde el lado del destino (el panel retira su excepcion)."""
    origen = await origen_pendiente(database, race_code, email)
    if not origen:
        return False
    await anular(database, origen)
    return True


def para_el_perfil(registro: dict, carrera: Optional[dict]) -> dict:
    """Lo que el perfil de quien transfirio enseña de su transferencia."""
    t = registro.get("transferencia") or {}
    return {
        "registration_id": str(registro["_id"]),
        "race_code": registro.get("race_code"),
        "race_name": (carrera or {}).get("name") or registro.get("race_code"),
        "race_date": (carrera or {}).get("race_date") or (carrera or {}).get("date"),
        "a": t.get("a"),
        "estado": APLICADA if t.get("estado") == "aplicando" else t.get("estado"),
        "at": t["at"].isoformat() if hasattr(t.get("at"), "isoformat") else t.get("at"),
        "puede_anular": t.get("estado") == PENDIENTE,
    }
