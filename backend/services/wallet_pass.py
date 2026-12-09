"""El carnet del staff como pase de Wallet: Apple Wallet (.pkpass) y Google Wallet.

Es el mismo carnet que el PDF digital —nombre, puesto, evento, numero y el QR
de verificacion; detras, el tipo de sangre y el contacto de emergencia—, pero
en la billetera del telefono, que es donde se lleva un carnet que hay que
ensenar en la puerta a las tres de la manana.

Los dos pases se arman aqui y los dos quedan apagados si falta su
configuracion: el sitio y la app preguntan (`apple_configurado`,
`google_configurado`) y solo pintan los botones de lo que hay. Sin nada
configurado el voluntario sigue teniendo el PDF.

**Apple Wallet.** Un `.pkpass` es un zip con `pass.json`, las imagenes, un
`manifest.json` con el SHA-1 de cada archivo y la firma PKCS#7 del manifiesto,
hecha con el certificado del Pass Type ID y acompanada del certificado WWDR de
Apple. Todo eso viene en `APPLE_WALLET_JSON` (ver `scripts/apple_wallet_json.py`,
que lo arma a partir del .p12 exportado del Llavero y del WWDR). La firma se
hace con `cryptography`, que ya estaba en el proyecto: no hay dependencia nueva.

**Google Wallet.** No se sube nada a Google: el enlace «Guardar en Google
Wallet» lleva dentro un JWT firmado por la cuenta de servicio del proyecto con
la clase y el objeto del pase, y Google los crea al abrirlo. Hace falta el
Issuer ID de la consola de Google Pay & Wallet (`GOOGLE_WALLET_ISSUER_ID`) y
que esa consola tenga dada de alta la cuenta de servicio del proyecto (la de
`GOOGLE_SERVICE_ACCOUNT_JSON` o `FCM_SERVICE_ACCOUNT_JSON`) como usuaria.

Aqui no se habla con la base de datos: entra el carnet ya armado (el mismo
dict de `carnet_staff`) y sale el pase, para poder probarlo sin levantar nada.
"""
import hashlib
import io
import json
import logging
import re
import time
import zipfile
from functools import lru_cache
from typing import Optional

import jwt
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.serialization import pkcs7
from PIL import Image

from services import carnet_staff, google_servicio
from services.env_utils import get_env

logger = logging.getLogger(__name__)

ORGANIZACION = "Backyard Ultra Santo Domingo"
# Las imagenes del pase de Google tienen que estar en una direccion publica:
# van contra el dominio de produccion, no contra FRONTEND_URL, igual que las
# de los correos.
SITIO_PUBLICO = "https://backyardultrasantodomingo.com"
LOGO_PUBLICO = f"{SITIO_PUBLICO}/logo-backyard-ultra.png"

# Los colores del carnet impreso, para que el pase sea el mismo carnet
FONDO = (17, 24, 39)          # OSCURO del carnet
TEXTO = (255, 255, 255)
ROTULO = (245, 185, 138)      # NARANJA_CLARO

AVISO = "Personal e intransferible · portarlo visible"


def _leer_json(nombre: str, obligatorios: tuple) -> Optional[dict]:
    crudo = get_env(nombre)
    if not crudo:
        return None
    try:
        datos = json.loads(crudo)
    except json.JSONDecodeError:
        logger.error(f"{nombre} no es JSON valido")
        return None
    faltan = [campo for campo in obligatorios if not datos.get(campo)]
    if faltan:
        logger.error(f"{nombre} esta incompleto (faltan {', '.join(faltan)})")
        return None
    return datos


# pass_type_id, team_id, certificado (PEM), clave (PEM), wwdr (PEM) y, si la
# clave va cifrada, clave_password.
_APPLE = _leer_json("APPLE_WALLET_JSON", ("pass_type_id", "team_id", "certificado", "clave", "wwdr"))
_GOOGLE_ISSUER = get_env("GOOGLE_WALLET_ISSUER_ID")


def apple_configurado() -> bool:
    return _APPLE is not None


def google_configurado() -> bool:
    return bool(_GOOGLE_ISSUER) and google_servicio.cuenta_de_servicio() is not None


def _nombre_completo(carnet: dict) -> str:
    return f"{(carnet.get('nombre') or '').strip()} {(carnet.get('apellidos') or '').strip()}".strip()


def _contacto(carnet: dict) -> str:
    contacto = carnet.get("contacto_nombre") or "—"
    if carnet.get("contacto_relacion"):
        contacto = f"{contacto} ({carnet['contacto_relacion']})"
    return contacto


# ==================== APPLE WALLET ====================


@lru_cache(maxsize=1)
def _imagenes_apple() -> dict:
    """icon y logo en 1x, 2x y 3x, a partir del logo del carnet.

    El icono va aplanado sobre el fondo del pase: Apple lo ensena en avisos y
    en la lista de pases, donde la transparencia sale negra. El logo se queda
    con su transparencia, que va sobre el propio pase.
    """
    if not carnet_staff.LOGO.exists():
        return {}
    original = Image.open(carnet_staff.LOGO).convert("RGBA")
    salida = {}

    def png(imagen: Image.Image) -> bytes:
        memoria = io.BytesIO()
        imagen.save(memoria, "PNG", optimize=True)
        return memoria.getvalue()

    for escala, sufijo in ((1, ""), (2, "@2x"), (3, "@3x")):
        lado_icono = 29 * escala
        icono = Image.new("RGBA", (lado_icono, lado_icono), FONDO + (255,))
        icono.alpha_composite(original.resize((lado_icono, lado_icono), Image.LANCZOS))
        salida[f"icon{sufijo}.png"] = png(icono.convert("RGB"))
        lado_logo = 50 * escala
        salida[f"logo{sufijo}.png"] = png(original.resize((lado_logo, lado_logo), Image.LANCZOS))
    return salida


def _rgb(color: tuple) -> str:
    return "rgb({},{},{})".format(*color)


def pass_json(carnet: dict, serial: str, config: Optional[dict] = None) -> dict:
    """El contenido de `pass.json`: un pase generico con el carnet.

    Delante, lo que se mira en la puerta: nombre, puesto, evento y numero,
    con el QR de verificacion abajo. Detras, lo que importa en una emergencia.
    """
    config = config or _APPLE or {}
    numero = carnet.get("numero") or ""
    url = carnet.get("url_verificacion") or ""
    atras = [
        {"key": "tipo_sangre", "label": "Tipo de sangre", "value": carnet.get("tipo_sangre") or "—"},
        {
            "key": "contacto",
            "label": "Contacto de emergencia",
            "value": f"{_contacto(carnet)}\n{carnet.get('contacto_telefono') or '—'}",
        },
        {"key": "numero_atras", "label": "Carnet N.º", "value": numero},
    ]
    if url:
        atras.append({"key": "verificar", "label": "Verificar este carnet", "value": url})
    atras.append({"key": "aviso", "label": "", "value": AVISO})
    atras.append({"key": "sitio", "label": "", "value": carnet_staff.SITIO})

    pase = {
        "formatVersion": 1,
        "passTypeIdentifier": config.get("pass_type_id", ""),
        "teamIdentifier": config.get("team_id", ""),
        "serialNumber": serial,
        "organizationName": ORGANIZACION,
        "description": f"Carnet de staff · {carnet.get('evento') or ORGANIZACION}",
        "logoText": ORGANIZACION,
        "foregroundColor": _rgb(TEXTO),
        "backgroundColor": _rgb(FONDO),
        "labelColor": _rgb(ROTULO),
        "sharingProhibited": True,
        "generic": {
            "headerFields": [{"key": "numero", "label": "CARNET", "value": numero}],
            "primaryFields": [{"key": "nombre", "label": "STAFF", "value": _nombre_completo(carnet)}],
            "secondaryFields": [{"key": "puesto", "label": "PUESTO", "value": carnet.get("puesto") or "Voluntario"}],
            "auxiliaryFields": [{"key": "evento", "label": "EVENTO", "value": carnet.get("evento") or ""}],
            "backFields": atras,
        },
    }
    if url:
        codigo = {
            "format": "PKBarcodeFormatQR",
            "message": url,
            "messageEncoding": "iso-8859-1",
            "altText": numero,
        }
        pase["barcodes"] = [codigo]
        pase["barcode"] = codigo   # para iOS anteriores a 9
    return pase


def _cargar_pem_cert(pem: str) -> x509.Certificate:
    return x509.load_pem_x509_certificate(pem.encode())


def firmar_manifiesto(manifiesto: bytes, config: dict) -> bytes:
    """La firma PKCS#7 (DER, separada) del manifiesto, con el certificado del
    Pass Type ID y el WWDR de Apple dentro para que el telefono pueda seguir la
    cadena."""
    certificado = _cargar_pem_cert(config["certificado"])
    wwdr = _cargar_pem_cert(config["wwdr"])
    password = (config.get("clave_password") or "").encode() or None
    clave = serialization.load_pem_private_key(config["clave"].encode(), password=password)
    return (
        pkcs7.PKCS7SignatureBuilder()
        .set_data(manifiesto)
        .add_signer(certificado, clave, hashes.SHA256())
        .add_certificate(wwdr)
        .sign(serialization.Encoding.DER, [pkcs7.PKCS7Options.DetachedSignature, pkcs7.PKCS7Options.Binary])
    )


def pkpass(carnet: dict, serial: str, config: Optional[dict] = None) -> bytes:
    """El `.pkpass` listo para servir con `application/vnd.apple.pkpass`.

    `serial` es el codigo del carnet: el mismo carnet anadido dos veces
    sustituye al anterior en vez de duplicarse.
    """
    config = config or _APPLE
    if not config:
        raise RuntimeError("Apple Wallet no esta configurado (APPLE_WALLET_JSON)")

    archivos = dict(_imagenes_apple())
    archivos["pass.json"] = json.dumps(pass_json(carnet, serial, config), ensure_ascii=False).encode("utf-8")
    manifiesto = json.dumps(
        {nombre: hashlib.sha1(contenido).hexdigest() for nombre, contenido in archivos.items()}
    ).encode("utf-8")
    archivos["manifest.json"] = manifiesto
    archivos["signature"] = firmar_manifiesto(manifiesto, config)

    memoria = io.BytesIO()
    with zipfile.ZipFile(memoria, "w", zipfile.ZIP_DEFLATED) as zip_:
        for nombre, contenido in archivos.items():
            zip_.writestr(nombre, contenido)
    return memoria.getvalue()


# ==================== GOOGLE WALLET ====================


def _id_google(texto: str) -> str:
    """Un identificador de clase u objeto: letras, numeros, punto, guion y
    guion bajo; lo demas se cambia por guion bajo."""
    return re.sub(r"[^A-Za-z0-9._-]", "_", texto or "")


def _texto(valor: str) -> dict:
    return {"defaultValue": {"language": "es", "value": valor}}


def objeto_google(carnet: dict, serial: str, issuer: Optional[str] = None) -> dict:
    """El objeto generico de Google Wallet con el carnet. La clase se declara
    dentro del mismo enlace (`enlace_google`), asi que no hay que crear nada
    antes en la consola."""
    issuer = issuer or _GOOGLE_ISSUER or ""
    numero = carnet.get("numero") or ""
    url = carnet.get("url_verificacion") or ""
    modulos = [
        {"id": "evento", "header": "Evento", "body": carnet.get("evento") or ""},
        {"id": "tipo_sangre", "header": "Tipo de sangre", "body": carnet.get("tipo_sangre") or "—"},
        {
            "id": "contacto",
            "header": "Contacto de emergencia",
            "body": f"{_contacto(carnet)} · {carnet.get('contacto_telefono') or '—'}",
        },
        {"id": "numero", "header": "Carnet N.º", "body": numero},
        {"id": "aviso", "header": "", "body": AVISO},
    ]
    objeto = {
        "id": f"{issuer}.{_id_google('staff_' + serial)}",
        "classId": clase_google_id(carnet.get("race_code"), issuer),
        "state": "ACTIVE",
        "cardTitle": _texto(ORGANIZACION),
        "header": _texto(_nombre_completo(carnet)),
        "subheader": _texto("STAFF · " + (carnet.get("puesto") or "Voluntario")),
        "logo": {"sourceUri": {"uri": LOGO_PUBLICO}, "contentDescription": _texto(ORGANIZACION)},
        "hexBackgroundColor": "#{:02x}{:02x}{:02x}".format(*FONDO),
        "textModulesData": modulos,
    }
    if url:
        objeto["barcode"] = {"type": "QR_CODE", "value": url, "alternateText": numero}
        objeto["linksModuleData"] = {
            "uris": [{"id": "verificar", "uri": url, "description": "Verificar este carnet"}]
        }
    return objeto


def clase_google_id(race_code: Optional[str], issuer: Optional[str] = None) -> str:
    issuer = issuer or _GOOGLE_ISSUER or ""
    return f"{issuer}.{_id_google('staff_' + (race_code or 'bysd'))}"


def enlace_google(carnet: dict, serial: str, issuer: Optional[str] = None, cuenta: Optional[dict] = None) -> str:
    """La direccion «Guardar en Google Wallet»: un JWT firmado por la cuenta de
    servicio con la clase y el objeto dentro."""
    issuer = issuer or _GOOGLE_ISSUER
    cuenta = cuenta or google_servicio.cuenta_de_servicio()
    if not issuer or not cuenta:
        raise RuntimeError("Google Wallet no esta configurado (GOOGLE_WALLET_ISSUER_ID y la cuenta de servicio)")

    reclamo = {
        "iss": cuenta["client_email"],
        "aud": "google",
        "typ": "savetowallet",
        "iat": int(time.time()),
        "origins": [SITIO_PUBLICO],
        "payload": {
            "genericClasses": [{"id": clase_google_id(carnet.get("race_code"), issuer)}],
            "genericObjects": [objeto_google(carnet, serial, issuer)],
        },
    }
    token = jwt.encode(reclamo, cuenta["private_key"], algorithm="RS256")
    return f"https://pay.google.com/gp/v/save/{token}"
