"""El carnet del staff como pase de Wallet.

Sin base de datos y sin certificados de verdad: el de Apple se firma con uno
hecho aqui mismo, y lo que se comprueba es la forma que exige el telefono —el
zip con su manifiesto de SHA-1 y la firma PKCS#7 separada— y que el pase diga
lo mismo que el carnet. Si `openssl` esta a mano, ademas se verifica la firma.
"""
import datetime
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("JWT_SECRET_KEY", "clave-solo-para-tests-" + "x" * 40)

from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402
from cryptography.hazmat.primitives.serialization import pkcs7  # noqa: E402
from cryptography.x509.oid import NameOID  # noqa: E402

from services import auth, wallet_pass  # noqa: E402


def carnet(**extra):
    return {
        "nombre": "Ana",
        "apellidos": "Gómez",
        "puesto": "Hidratación y Snacks",
        "evento": "Backyard Ultra Santo Domingo 2027",
        "tipo_sangre": "O+",
        "contacto_nombre": "María Peña",
        "contacto_relacion": "madre",
        "contacto_telefono": "809 555 1234",
        "numero": "STF-A7K2-M9P4",
        "url_verificacion": "https://backyardultrasantodomingo.com/staff/verificar/A7K2M9P4",
        "codigo": "A7K2M9P4",
        "race_code": "BYSD-2027",
    } | extra


def _certificado(nombre: str, emisor=None):
    """Un certificado para la prueba: autofirmado y con poder de CA (hace de
    WWDR), o firmado por `emisor` (hace de certificado del Pass Type ID)."""
    clave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    sujeto = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, nombre)])
    emisor_nombre, emisor_clave = (emisor[0].subject, emisor[1]) if emisor else (sujeto, clave)
    ahora = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(sujeto)
        .issuer_name(emisor_nombre)
        .public_key(clave.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(ahora - datetime.timedelta(days=1))
        .not_valid_after(ahora + datetime.timedelta(days=30))
        .add_extension(x509.BasicConstraints(ca=emisor is None, path_length=None), critical=True)
        .sign(emisor_clave, hashes.SHA256())
    )
    return cert, clave


@pytest.fixture(scope="module")
def config_apple():
    wwdr, clave_wwdr = _certificado("WWDR de prueba")
    cert, clave = _certificado("Pass Type ID de prueba", (wwdr, clave_wwdr))
    pem = lambda c: c.public_bytes(serialization.Encoding.PEM).decode()  # noqa: E731
    return {
        "pass_type_id": "pass.com.backyardultrasantodomingo.staff",
        "team_id": "TEAM123456",
        "certificado": pem(cert),
        "wwdr": pem(wwdr),
        "clave": clave.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode(),
    }


def _abrir(pkpass: bytes) -> dict:
    with zipfile.ZipFile(io.BytesIO(pkpass)) as zip_:
        return {nombre: zip_.read(nombre) for nombre in zip_.namelist()}


# ---------------- Apple Wallet ----------------


def test_el_pkpass_lleva_lo_que_exige_apple(config_apple):
    archivos = _abrir(wallet_pass.pkpass(carnet(), "A7K2M9P4", config_apple))
    for obligatorio in ("pass.json", "manifest.json", "signature", "icon.png", "icon@2x.png", "logo.png"):
        assert obligatorio in archivos, f"falta {obligatorio}"


def test_el_manifiesto_es_el_sha1_de_cada_archivo(config_apple):
    archivos = _abrir(wallet_pass.pkpass(carnet(), "A7K2M9P4", config_apple))
    manifiesto = json.loads(archivos["manifest.json"])
    assert set(manifiesto) == set(archivos) - {"manifest.json", "signature"}
    for nombre, huella in manifiesto.items():
        assert hashlib.sha1(archivos[nombre]).hexdigest() == huella


def test_la_firma_es_pkcs7_con_el_certificado_y_el_wwdr(config_apple):
    archivos = _abrir(wallet_pass.pkpass(carnet(), "A7K2M9P4", config_apple))
    certificados = pkcs7.load_der_pkcs7_certificates(archivos["signature"])
    nombres = {c.subject.rfc4514_string() for c in certificados}
    assert nombres == {"CN=Pass Type ID de prueba", "CN=WWDR de prueba"}


@pytest.mark.skipif(shutil.which("openssl") is None, reason="sin openssl")
def test_la_firma_verifica_con_openssl(config_apple):
    archivos = _abrir(wallet_pass.pkpass(carnet(), "A7K2M9P4", config_apple))
    with tempfile.TemporaryDirectory() as carpeta:
        firma = os.path.join(carpeta, "signature")
        manifiesto = os.path.join(carpeta, "manifest.json")
        wwdr = os.path.join(carpeta, "wwdr.pem")
        open(firma, "wb").write(archivos["signature"])
        open(manifiesto, "wb").write(archivos["manifest.json"])
        open(wwdr, "w").write(config_apple["wwdr"])
        resultado = subprocess.run(
            ["openssl", "smime", "-verify", "-inform", "DER", "-in", firma, "-content", manifiesto,
             "-CAfile", wwdr, "-purpose", "any"],
            capture_output=True,
        )
    assert resultado.returncode == 0, resultado.stderr.decode()


def test_el_pase_dice_lo_mismo_que_el_carnet(config_apple):
    pase = json.loads(_abrir(wallet_pass.pkpass(carnet(), "A7K2M9P4", config_apple))["pass.json"])
    assert pase["formatVersion"] == 1
    assert pase["passTypeIdentifier"] == "pass.com.backyardultrasantodomingo.staff"
    assert pase["teamIdentifier"] == "TEAM123456"
    assert pase["serialNumber"] == "A7K2M9P4"
    generico = pase["generic"]
    assert generico["primaryFields"][0]["value"] == "Ana Gómez"
    assert generico["secondaryFields"][0]["value"] == "Hidratación y Snacks"
    assert generico["auxiliaryFields"][0]["value"] == "Backyard Ultra Santo Domingo 2027"
    assert generico["headerFields"][0]["value"] == "STF-A7K2-M9P4"
    atras = {f["key"]: f["value"] for f in generico["backFields"]}
    assert atras["tipo_sangre"] == "O+"
    assert "María Peña (madre)" in atras["contacto"] and "809 555 1234" in atras["contacto"]
    assert pase["barcodes"][0]["format"] == "PKBarcodeFormatQR"
    assert pase["barcodes"][0]["message"] == carnet()["url_verificacion"]


def test_el_pase_es_del_color_del_carnet(config_apple):
    """Que el que mira el telefono vea el mismo carnet que el impreso."""
    pase = wallet_pass.pass_json(carnet(), "A7K2M9P4", config_apple)
    assert pase["backgroundColor"] == "rgb(17,24,39)"
    assert pase["sharingProhibited"] is True


def test_sin_configuracion_no_hay_pase_de_apple(monkeypatch):
    monkeypatch.setattr(wallet_pass, "_APPLE", None)
    assert not wallet_pass.apple_configurado()
    with pytest.raises(RuntimeError):
        wallet_pass.pkpass(carnet(), "A7K2M9P4")


# ---------------- Google Wallet ----------------


@pytest.fixture(scope="module")
def cuenta_google():
    clave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return {
        "client_email": "wallet@bysd-live.iam.gserviceaccount.com",
        "private_key": clave.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode(),
        "publica": clave.public_key(),
    }


def test_el_enlace_de_google_lleva_el_pase_firmado(cuenta_google):
    import jwt

    enlace = wallet_pass.enlace_google(carnet(), "A7K2M9P4", issuer="3388000000012345678", cuenta=cuenta_google)
    assert enlace.startswith("https://pay.google.com/gp/v/save/")
    reclamo = jwt.decode(
        enlace.rsplit("/", 1)[1], cuenta_google["publica"], algorithms=["RS256"], audience="google"
    )
    assert reclamo["typ"] == "savetowallet"
    assert reclamo["iss"] == "wallet@bysd-live.iam.gserviceaccount.com"
    assert reclamo["origins"] == ["https://backyardultrasantodomingo.com"]
    objeto = reclamo["payload"]["genericObjects"][0]
    assert objeto["id"] == "3388000000012345678.staff_A7K2M9P4"
    assert objeto["classId"] == "3388000000012345678.staff_BYSD-2027"
    assert reclamo["payload"]["genericClasses"][0]["id"] == objeto["classId"]
    assert objeto["header"]["defaultValue"]["value"] == "Ana Gómez"
    assert objeto["barcode"] == {
        "type": "QR_CODE",
        "value": carnet()["url_verificacion"],
        "alternateText": "STF-A7K2-M9P4",
    }
    cuerpos = {m["id"]: m["body"] for m in objeto["textModulesData"]}
    assert cuerpos["tipo_sangre"] == "O+"
    assert "María Peña (madre)" in cuerpos["contacto"]


def test_los_ids_de_google_no_llevan_caracteres_prohibidos():
    assert wallet_pass.clase_google_id("MUNDIAL 2026/ÑU", "1") == "1.staff_MUNDIAL_2026__U"


def test_sin_issuer_no_hay_pase_de_google(monkeypatch):
    monkeypatch.setattr(wallet_pass, "_GOOGLE_ISSUER", None)
    assert not wallet_pass.google_configurado()
    with pytest.raises(RuntimeError):
        wallet_pass.enlace_google(carnet(), "A7K2M9P4")


# ---------------- El enlace firmado del .pkpass ----------------


def test_el_enlace_firmado_vuelve_con_sus_datos():
    token = auth.firmar_enlace("carnet_wallet", {"email": "ana@x.com", "codigo": "A7K2M9P4"}, 15)
    datos = auth.leer_enlace("carnet_wallet", token)
    assert datos["email"] == "ana@x.com" and datos["codigo"] == "A7K2M9P4"


def test_el_enlace_firmado_no_vale_para_otro_fin():
    from fastapi import HTTPException

    token = auth.firmar_enlace("carnet_wallet", {"email": "ana@x.com"}, 15)
    with pytest.raises(HTTPException):
        auth.leer_enlace("otra_cosa", token)


def test_el_enlace_firmado_nunca_es_una_sesion():
    """Va en la direccion y cualquiera que la vea podria pegarlo en
    `Authorization`: no debe abrir nada."""
    from fastapi import HTTPException

    token = auth.firmar_enlace("carnet_wallet", {"email": "ana@x.com", "username": "ana@x.com"}, 15)
    with pytest.raises(HTTPException):
        auth.decodificar(token)


def test_el_enlace_caducado_se_rechaza():
    from fastapi import HTTPException

    token = auth.firmar_enlace("carnet_wallet", {"email": "ana@x.com"}, -1)
    with pytest.raises(HTTPException):
        auth.leer_enlace("carnet_wallet", token)
