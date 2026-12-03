"""La baja de quien no formalizo el pago de su inscripcion.

A menos de dos meses de la carrera la organizacion tiene que encargar lo que
lleva tiempo --camisetas, medallas-- y solo puede encargarlo para quien sabe
que va. Quien a esa altura no ha pagado, ni abonado, ni tiene un compromiso de
pago tomado, se da de baja. Pero la baja **no borra la inscripcion**: la deja
marcada (`status: "baja"`, con quien la dio, cuando y por que en `baja`) para
que, si la persona tenia una situacion especial y si va a ir, pueda pedir volver.

Pedir volver es proponer para cuando paga y confirmar que participa, desde una
pagina por token (el enlace va en el correo de la baja). La solicitud no
reactiva nada por si sola: la revisa la organizacion y, al aprobarla, la
inscripcion vuelve a su estado de antes con el **compromiso de pago** tomado
(`compromiso_pago`, el mismo que ya existe), que es lo que le asegura el cupo.

Aqui viven las reglas y nada mas: ni base de datos, ni correo. Lo que duele
equivocarse: dar de baja a quien ya habia pagado o movido ficha, o reactivar
a alguien por encima del limite de cupos.
"""
from datetime import date, datetime, timezone
from typing import Optional

from fastapi import HTTPException

BAJA = "baja"
CANCELADA = "cancelled"
# Las inscripciones que no cuentan para nada: ni cupo, ni lista publica, ni
# aviso. Donde antes se preguntaba por `cancelled` se pregunta por las dos.
INACTIVAS = (CANCELADA, BAJA)
# El filtro de Mongo que deja fuera a las inactivas.
ACTIVA = {"status": {"$nin": list(INACTIVAS)}}

# Los estados de la solicitud de volver.
PENDIENTE = "pendiente"
APROBADA = "aprobada"
RECHAZADA = "rechazada"

MENSAJE_MAXIMO = 600

# Lo que lee quien ya no esta.
MENSAJE_BAJA = (
    "Tu inscripción quedó dada de baja porque no se formalizó el pago. Si vas a "
    "participar, puedes solicitar volver proponiendo para cuándo pagas."
)


def hoy() -> date:
    return datetime.now(timezone.utc).date()


def inactiva(registro: dict) -> bool:
    return (registro or {}).get("status") in INACTIVAS


def de_baja(registro: dict) -> bool:
    return (registro or {}).get("status") == BAJA


def filtro_sin_pago_ni_acuerdo(race_code: Optional[str] = None) -> dict:
    """A quien va la baja: inscrito, sin pagar, sin cortesia, sin abono
    aprobado ni enviado, sin comprobante en revision y sin compromiso de pago.

    Es el mismo criterio del filtro «Cupo por confirmar» de Enviar Correos
    (`routes/athletes.py`), que lo toma de aqui: lo que recibe el aviso de «tu
    cupo no esta garantizado» es exactamente lo que despues se da de baja.
    Entra tambien quien venia de la lista de espera de antes.
    """
    filtro = {
        **ACTIVA,
        "payment_status": {"$ne": "paid"},
        "inscripcion_cortesia": {"$ne": True},
        "plazo_pago.estado": {"$nin": ["aprobado", "pendiente"]},
        "payment_receipt.status": {"$ne": "pending_review"},
        "compromiso_pago": {"$exists": False},
    }
    if race_code:
        filtro["race_code"] = race_code
    return filtro


def puede_darse_de_baja(registro: dict) -> Optional[str]:
    """None si se puede dar de baja; si no, por que no.

    Solo se da de baja a quien no ha movido ficha. Quien pago, abono, tiene el
    compromiso tomado o un pago en revision no entra: a ese se le atiende lo
    suyo, no se le da de baja.
    """
    from services import cupos  # aqui y no arriba: cupos importa de este modulo

    if registro.get("status") == BAJA:
        return "Esta inscripción ya está dada de baja"
    if registro.get("status") == CANCELADA:
        return "Esta inscripción está cancelada"
    if cupos.asegurado(registro):
        return "Este atleta tiene el cupo asegurado: no se da de baja"
    if cupos.en_revision(registro):
        return "Este atleta tiene un pago en revisión: revísalo antes de darle de baja"
    if (registro.get("plazo_pago") or {}).get("estado") == "pendiente":
        return "Este atleta pidió plazo y está sin revisar: revísalo antes de darle de baja"
    return None


def marca_de_baja(registro: dict, por: str, motivo: str = "", ahora: Optional[datetime] = None) -> dict:
    """Lo que se escribe en la inscripcion al darla de baja.

    Se guarda el estado de antes para poder devolverla tal cual. Una baja
    anterior ya reactivada no se pisa: la solicitud nueva arranca limpia.
    """
    ahora = ahora or datetime.now(timezone.utc)
    return {
        "status": BAJA,
        "baja": {
            "at": ahora,
            "por": por or "",
            "motivo": (motivo or "").strip(),
            "estado_anterior": registro.get("status") or "registered",
        },
        "updated_at": ahora,
    }


def puede_solicitar_reactivacion(registro: dict) -> Optional[str]:
    """None si puede pedir volver; si no, por que no.

    Se devuelve el motivo y no un booleano para que la pagina se lo explique
    al atleta en vez de esconderle el formulario sin decir nada.
    """
    if registro.get("status") != BAJA:
        if registro.get("status") == CANCELADA:
            return "Esta inscripción está cancelada."
        return "Tu inscripción está activa: no hace falta solicitar nada."
    solicitud = (registro.get("baja") or {}).get("solicitud") or {}
    if solicitud.get("estado") == PENDIENTE:
        return "Ya enviaste tu solicitud y está en revisión. Te avisamos por correo."
    return None


def revisar_solicitud(fecha_pago, mensaje, confirma_participacion, desde: Optional[date] = None) -> dict:
    """Comprueba lo que manda el atleta y devuelve lo que se guarda.

    La fecha es obligatoria y no puede ser pasada: una solicitud sin fecha no
    compromete a nada. El mensaje es opcional y corto. Y hay que decir que si
    se participa: el formulario lo pide como casilla, y aqui se vuelve a
    comprobar porque es la palabra que la organizacion toma.
    """
    desde = desde or hoy()

    if not confirma_participacion:
        raise HTTPException(status_code=400, detail="Confirma que vas a participar")

    try:
        fecha = date.fromisoformat(str(fecha_pago or "")[:10])
    except ValueError:
        raise HTTPException(status_code=400, detail="Elige la fecha en la que puedes pagar")
    if fecha < desde:
        raise HTTPException(status_code=400, detail="La fecha de pago no puede ser anterior a hoy")

    texto = (mensaje or "").strip()
    if len(texto) > MENSAJE_MAXIMO:
        raise HTTPException(
            status_code=400,
            detail=f"El mensaje no puede pasar de {MENSAJE_MAXIMO} caracteres",
        )

    return {
        "estado": PENDIENTE,
        "fecha_pago": fecha.isoformat(),
        "mensaje": texto,
        "solicitada_at": datetime.now(timezone.utc),
    }


def reactivacion(registro: dict, por: str, ahora: Optional[datetime] = None,
                 con_compromiso: bool = False) -> dict:
    """Lo que se escribe al devolver una inscripcion dada de baja.

    Vuelve al estado que tenia. Con `con_compromiso` --cuando se aprueba la
    solicitud del atleta-- se le toma ademas el compromiso de pago con la fecha
    que propuso, y como el compromiso asegura el cupo, quien estaba en la
    lista de espera de antes sale de ella.
    """
    ahora = ahora or datetime.now(timezone.utc)
    baja = registro.get("baja") or {}
    estado = baja.get("estado_anterior") or "registered"
    cambios = {
        "status": estado,
        "baja.reactivada_at": ahora,
        "baja.reactivada_por": por or "",
        "updated_at": ahora,
    }
    if con_compromiso:
        solicitud = baja.get("solicitud") or {}
        if estado == "waitlist":
            cambios["status"] = "registered"
        nota = "Solicitó volver tras la baja"
        if solicitud.get("mensaje"):
            nota = f"{nota}: {solicitud['mensaje']}"
        cambios["compromiso_pago"] = {
            "nota": nota,
            "fecha": solicitud.get("fecha_pago"),
            "por": por or "",
            "at": ahora,
        }
    return cambios


def puede_reactivar(registro: dict) -> Optional[str]:
    """None si la organizacion puede devolver esta inscripcion; si no, por que no."""
    if registro.get("status") != BAJA:
        return "Esta inscripción no está dada de baja"
    return None
