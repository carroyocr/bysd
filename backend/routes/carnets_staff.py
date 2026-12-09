"""Carnets del staff: el suyo para cada voluntario y la tanda para imprimir.

El carnet sale del registro de voluntario (`volunteer_registrations`): uno por
persona y por evento, porque el mismo voluntario puede trabajar en la carrera
y en el campeonato y cada uno lleva su nombre de evento. El puesto es el que
mas se repite entre sus turnos asignados; mientras no tenga, dice Voluntario.

El QR del reverso lleva a una pagina publica del sitio que confirma que el
carnet es bueno. Va con un codigo al azar guardado en el registro
(`carnet_codigo`), no con el correo ni con un numero correlativo: asi nadie
puede ir probando numeros para sacar la lista del staff. Esa pagina solo dice
nombre, puesto y evento; los datos medicos se quedan en el carnet impreso.

El voluntario tiene el suyo de tres formas: el PDF digital (una cara por
pagina, sin marcas de corte), el pase de Apple Wallet y el de Google Wallet.
Los dos pases se arman en `services/wallet_pass.py` y solo se ofrecen si estan
configurados. El `.pkpass` se sirve por una direccion publica con un enlace
firmado de pocos minutos (`auth.firmar_enlace`), porque el telefono lo abre
como una pagina mas, sin cabecera de autorizacion, y es asi como iOS lo manda
a Wallet. La tanda del panel sigue siendo la de imprenta, con sus marcas.
"""
import logging
import secrets
from collections import Counter
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response, StreamingResponse

from routes.staff_account import equipo_con_correo_demostrado
from services import auth, carnet_staff, marca, rate_limit, races, wallet_pass
from services.auth import require_permission
from services.env_utils import get_env

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/staff", tags=["staff"])

SITIO = (get_env("FRONTEND_URL", "https://backyardultrasantodomingo.com") or "").rstrip("/")

# Sin 0/O, 1/I/L: el codigo tambien va impreso y alguien puede teclearlo
ALFABETO = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
LARGO_CODIGO = 8

ACTIVO = {"status": {"$ne": "cancelled"}}

# El enlace del .pkpass vale estos minutos: lo justo para que el telefono lo abra
FIN_ENLACE_WALLET = "carnet_wallet"
MINUTOS_ENLACE_WALLET = 15


def _numero(codigo: str) -> str:
    return f"STF-{codigo[:4]}-{codigo[4:]}"


async def _codigo_de(db, registro: dict) -> str:
    """El codigo del carnet de ese registro; lo crea la primera vez."""
    if registro.get("carnet_codigo"):
        return registro["carnet_codigo"]

    while True:
        codigo = "".join(secrets.choice(ALFABETO) for _ in range(LARGO_CODIGO))
        if not await db.volunteer_registrations.find_one({"carnet_codigo": codigo}, {"_id": 1}):
            break

    # Si dos descargas llegan a la vez, gana la primera y la otra lo relee
    await db.volunteer_registrations.update_one(
        {"_id": registro["_id"], "carnet_codigo": {"$exists": False}},
        {"$set": {"carnet_codigo": codigo}},
    )
    guardado = await db.volunteer_registrations.find_one({"_id": registro["_id"]}, {"carnet_codigo": 1})
    return (guardado or {}).get("carnet_codigo") or codigo


async def _puesto(db, email: str, race_code: Optional[str], evento: str) -> str:
    from routes.volunteer_registration import evento_query

    filtro = {"email_asignado": email, **evento_query(evento)}
    if race_code:
        filtro["race_code"] = race_code
    turnos = await db.volunteer_assignments.find(filtro, {"_id": 0, "puesto": 1}).to_list(200)
    puestos = Counter(t["puesto"] for t in turnos if t.get("puesto"))
    return puestos.most_common(1)[0][0] if puestos else "Voluntario"


async def _nombre_del_evento(db, race_code: Optional[str], evento: str, cache: dict) -> str:
    from routes.volunteer_registration import nombre_evento

    if race_code not in cache:
        cache[race_code] = await db.race_configurations.find_one({"code": race_code}) if race_code else None
    return nombre_evento(cache[race_code], evento)


def _uno_por_evento(registros: list) -> list:
    """El registro mas reciente de cada persona en cada evento.

    Llegan ordenados del mas nuevo al mas viejo; hay quien se registro dos
    veces y no se le van a imprimir dos carnets.
    """
    vistos = set()
    unicos = []
    for r in registros:
        llave = ((r.get("email") or "").lower(), r.get("evento") or "carrera")
        if llave not in vistos:
            vistos.add(llave)
            unicos.append(r)
    return unicos


async def _armar_carnets(db, registros: list) -> list:
    cache = {}
    marcas = {}
    carnets = []
    for r in registros:
        evento = r.get("evento") or "carrera"
        email = (r.get("email") or "").lower()
        codigo = await _codigo_de(db, r)
        # La marca que presenta esa edicion. Se lee una vez por carrera: el
        # logo son 60 KB y una tanda son doscientos carnets.
        race_code = r.get("race_code")
        if race_code not in marcas:
            marcas[race_code] = marca.logo_impreso(race_code)
        carnets.append({
            "nombre": (r.get("nombre") or "").strip(),
            "apellidos": (r.get("apellidos") or "").strip(),
            "puesto": await _puesto(db, email, r.get("race_code"), evento),
            "evento": await _nombre_del_evento(db, r.get("race_code"), evento, cache),
            "tipo_sangre": r.get("tipo_sangre"),
            "contacto_nombre": r.get("contacto_emergencia_nombre"),
            "contacto_relacion": r.get("contacto_emergencia_relacion"),
            "contacto_telefono": r.get("contacto_emergencia_telefono"),
            "numero": _numero(codigo),
            "url_verificacion": f"{SITIO}/staff/verificar/{codigo}",
            "presenting_logo": marcas[race_code],
            "presenting_etiqueta": marca.ETIQUETA if marcas[race_code] else "",
            # Para los pases de Wallet: el codigo es el numero de serie y la
            # carrera, la clase del pase
            "codigo": codigo,
            "race_code": race_code,
        })
    return carnets


def _pdf(carnets: list, nombre_archivo: str, titulo: str) -> StreamingResponse:
    return StreamingResponse(
        carnet_staff.construir_pdf(carnets, titulo),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{nombre_archivo}"'},
    )


# ==================== EL SUYO ====================


async def _registros_propios(db, email: str) -> list:
    """Los registros de los que sale el carnet de quien lo pide: uno por cada
    evento en que trabaja, y solo de su edicion mas reciente: si ya fue
    voluntario el ano pasado, ese carnet no le sirve de nada."""
    registros = await db.volunteer_registrations.find(
        {"email": email, **ACTIVO}
    ).sort("created_at", -1).to_list(20)
    if not registros:
        raise HTTPException(status_code=404, detail="No tienes un registro de staff")

    edicion = registros[0].get("race_code")
    return [r for r in _uno_por_evento(registros) if r.get("race_code") == edicion]


@router.get("/mi-perfil/carnet")
async def mi_carnet(payload: dict = Depends(equipo_con_correo_demostrado)):
    """El carnet digital de quien lo pide: una cara por pagina, al tamano de
    la tarjeta, sin marcas de corte. Si trabaja en dos eventos, los dos."""
    from server import db

    email = (payload.get("username") or "").lower()
    registros = await _registros_propios(db, email)
    carnets = await _armar_carnets(db, registros)
    return StreamingResponse(
        carnet_staff.construir_pdf_digital(carnets, "Carnet de staff"),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="carnet-staff.pdf"'},
    )


@router.get("/mi-perfil/carnet/wallet")
async def mi_carnet_en_wallet(payload: dict = Depends(equipo_con_correo_demostrado)):
    """Como llevar el carnet en la billetera del telefono.

    Devuelve que billeteras estan configuradas y, por cada carnet, la ruta del
    `.pkpass` (relativa al backend, con un enlace firmado que caduca) y la
    direccion «Guardar en Google Wallet». La web y la app pintan solo el boton
    del sistema del telefono.
    """
    from server import db

    email = (payload.get("username") or "").lower()
    registros = await _registros_propios(db, email)
    carnets = await _armar_carnets(db, registros)

    apple = wallet_pass.apple_configurado()
    google = wallet_pass.google_configurado()
    pases = []
    for carnet in carnets:
        pase = {"evento": carnet["evento"], "numero": carnet["numero"], "apple_pkpass": None, "google_url": None}
        if apple:
            token = auth.firmar_enlace(
                FIN_ENLACE_WALLET, {"email": email, "codigo": carnet["codigo"]}, MINUTOS_ENLACE_WALLET
            )
            pase["apple_pkpass"] = f"/api/staff/carnet/wallet/{token}.pkpass"
        if google:
            try:
                pase["google_url"] = wallet_pass.enlace_google(carnet, carnet["codigo"])
            except Exception as e:  # una clave mal pegada no debe tumbar el perfil
                logger.error(f"No se pudo armar el enlace de Google Wallet: {e}")
        pases.append(pase)

    return {"apple": apple, "google": google, "pases": pases}


@router.get("/carnet/wallet/{token}.pkpass")
async def descargar_pkpass(token: str, request: Request = None):
    """El `.pkpass` de un carnet, por el enlace firmado que da `mi_carnet_en_wallet`.

    Publica a proposito: el telefono abre la direccion sin sesion y, por el
    tipo de contenido, iOS la manda a Wallet. El enlace solo abre este carnet
    y caduca en minutos.
    """
    from server import db

    rate_limit.comprobar(
        "pkpass",
        rate_limit.ip_cliente(request),
        limite=30,
        ventana_segundos=300,
        mensaje="Demasiadas descargas. Espera un momento.",
    )
    if not wallet_pass.apple_configurado():
        raise HTTPException(status_code=404, detail="Apple Wallet no está disponible")

    datos = auth.leer_enlace(FIN_ENLACE_WALLET, token)
    registro = await db.volunteer_registrations.find_one(
        {"carnet_codigo": datos.get("codigo"), "email": datos.get("email"), **ACTIVO}
    )
    if not registro:
        raise HTTPException(status_code=404, detail="Carnet no encontrado")

    carnet = (await _armar_carnets(db, [registro]))[0]
    return Response(
        wallet_pass.pkpass(carnet, carnet["codigo"]),
        media_type="application/vnd.apple.pkpass",
        headers={"Content-Disposition": 'attachment; filename="carnet-staff.pkpass"'},
    )


# ==================== LA TANDA DEL PANEL ====================


@router.get("/carnets", dependencies=[Depends(require_permission("volunteers"))])
async def carnets_para_imprimir(
    race_code: str = Depends(races.carrera_del_panel),
    email: Optional[str] = None,
    evento: Optional[str] = None,
):
    """Los carnets de la carrera, cuatro por hoja, o solo el de una persona."""
    from server import db
    from routes.volunteer_registration import VALID_EVENTOS, evento_query

    filtro = {"race_code": race_code, **ACTIVO}
    if email:
        filtro["email"] = email.strip().lower()
    if evento in VALID_EVENTOS:
        filtro.update(evento_query(evento))

    registros = await db.volunteer_registrations.find(filtro).sort("created_at", -1).to_list(2000)
    if email and not registros:
        raise HTTPException(status_code=404, detail="Ese voluntario no tiene registro en esta carrera")

    registros = _uno_por_evento(registros)
    registros.sort(key=lambda r: f"{r.get('nombre', '')} {r.get('apellidos', '')}".strip().lower())

    carnets = await _armar_carnets(db, registros)
    sufijo = email.split("@")[0] if email else (evento or "todos")
    return _pdf(carnets, f"carnets-staff-{race_code}-{sufijo}.pdf", "Carnets de staff")


# ==================== VERIFICACION DEL QR ====================


@router.get("/carnet/verificar/{codigo}")
async def verificar_carnet(codigo: str, request: Request = None):
    """Lo que ve quien escanea el QR del carnet: si es bueno, y de quien."""
    from server import db

    rate_limit.comprobar(
        "verificar_carnet",
        rate_limit.ip_cliente(request),
        limite=60,
        ventana_segundos=300,
        mensaje="Demasiadas consultas. Espera un momento.",
    )

    codigo = (codigo or "").strip().upper().replace("-", "")
    if codigo.startswith("STF"):
        codigo = codigo[3:]
    if len(codigo) != LARGO_CODIGO:
        raise HTTPException(status_code=404, detail="Carnet no encontrado")

    registro = await db.volunteer_registrations.find_one({"carnet_codigo": codigo})
    if not registro:
        raise HTTPException(status_code=404, detail="Carnet no encontrado")

    evento = registro.get("evento") or "carrera"
    return {
        "valido": registro.get("status") != "cancelled",
        "nombre": f"{registro.get('nombre', '')} {registro.get('apellidos', '')}".strip(),
        "puesto": await _puesto(db, (registro.get("email") or "").lower(), registro.get("race_code"), evento),
        "evento": await _nombre_del_evento(db, registro.get("race_code"), evento, {}),
        "numero": _numero(codigo),
    }
