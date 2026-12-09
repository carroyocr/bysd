"""Arma, una sola vez, el JSON de `APPLE_WALLET_JSON`: lo que el backend
necesita para firmar el carnet del staff como pase de Apple Wallet.

Antes, una vez, en https://developer.apple.com/account/resources/identifiers/list/passTypeId
con la cuenta de desarrollador de la organizacion (la misma de la app):

  1. "Identifiers" -> "+" -> "Pass Type IDs" -> Continue. Descripcion
     "Carnet de staff BYSD" e identificador
     `pass.com.backyardultrasantodomingo.staff`. Register.
  2. Entra en ese Pass Type ID -> "Create Certificate". Pide un CSR: en el
     Mac, Acceso a Llaveros -> Asistente para Certificados -> Solicitar un
     certificado de una autoridad de certificacion, con tu correo, nombre
     "BYSD Pass" y "Guardar en el disco". Sube el .certSigningRequest y
     descarga el `pass.cer`.
  3. Doble clic en `pass.cer` para meterlo en el Llavero. En Acceso a
     Llaveros, "Mis certificados", busca "Pass Type ID: pass.com.backyard...",
     clic derecho -> Exportar -> formato .p12, con una contrasena. Es el
     certificado con su clave privada.
  4. Descarga el certificado WWDR G4 de Apple (el que firma los certificados
     de pases) de https://www.apple.com/certificateauthority/ ->
     "Worldwide Developer Relations - G4" (`AppleWWDRCAG4.cer`). Si Apple
     emitio tu certificado con otro WWDR, el .cer lo dice en "Emisor":
     descarga ese.
  5. El Team ID esta en https://developer.apple.com/account -> Membership
     details (diez caracteres).

Luego, en el Mac:

    cd backend
    .venv/bin/python scripts/apple_wallet_json.py pass.p12 AppleWWDRCAG4.cer ~/Proyectos/bysd-secretos/apple-wallet.json

Pide la contrasena del .p12 y el Team ID y escribe el JSON para la variable
APPLE_WALLET_JSON (dashboard de Render -> Environment, en una sola linea). Con
el tercer argumento lo guarda ademas en ese archivo, solo legible por ti, que
es la copia de ~/Proyectos/bysd-secretos/. No va al repositorio.

El certificado del Pass Type ID caduca al ano: cuando venza, repite desde el
paso 2 y cambia la variable. Los pases ya guardados en los telefonos siguen
sirviendo; solo deja de poderse firmar uno nuevo.
"""
import getpass
import json
import sys
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.serialization import pkcs12


def _leer_cer(ruta: Path) -> x509.Certificate:
    crudo = ruta.read_bytes()
    if b"-----BEGIN" in crudo:
        return x509.load_pem_x509_certificate(crudo)
    return x509.load_der_x509_certificate(crudo)


def main():
    if len(sys.argv) not in (3, 4):
        sys.exit("Uso: apple_wallet_json.py <certificado.p12> <AppleWWDRCA.cer> [salida.json]")
    ruta_p12, ruta_wwdr = Path(sys.argv[1]), Path(sys.argv[2])
    ruta_salida = Path(sys.argv[3]).expanduser() if len(sys.argv) == 4 else None
    if not ruta_p12.exists() or not ruta_wwdr.exists():
        sys.exit("No encuentro alguno de los dos archivos.")

    password = getpass.getpass("Contrasena del .p12 (vacia si no tiene): ").encode() or None
    clave, certificado, _extras = pkcs12.load_key_and_certificates(ruta_p12.read_bytes(), password)
    if clave is None or certificado is None:
        sys.exit("El .p12 no trae el certificado con su clave privada.")

    wwdr = _leer_cer(ruta_wwdr)
    if certificado.issuer != wwdr.subject:
        print(
            "AVISO: el certificado no lo emitio ese WWDR.\n"
            f"  Emisor del certificado: {certificado.issuer.rfc4514_string()}\n"
            f"  WWDR que diste:         {wwdr.subject.rfc4514_string()}\n"
            "Descarga el WWDR que corresponda o el telefono rechazara el pase.",
            file=sys.stderr,
        )

    # El Pass Type ID viene en el UID del sujeto del certificado
    uid = [a.value for a in certificado.subject if a.oid.dotted_string == "0.9.2342.19200300.100.1.1"]
    pass_type_id = uid[0] if uid else input("Pass Type ID (pass.com....): ").strip()
    team_id = input("Team ID (diez caracteres): ").strip()
    if len(team_id) != 10:
        sys.exit("El Team ID tiene diez caracteres.")

    pem = lambda c: c.public_bytes(serialization.Encoding.PEM).decode()  # noqa: E731
    salida = {
        "pass_type_id": pass_type_id,
        "team_id": team_id,
        "certificado": pem(certificado),
        "wwdr": pem(wwdr),
        "clave": clave.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode(),
    }
    print(f"\nPass Type ID: {pass_type_id}")
    print(f"Caduca:       {certificado.not_valid_after_utc:%Y-%m-%d}")
    linea = json.dumps(salida)
    if ruta_salida:
        ruta_salida.write_text(linea)
        ruta_salida.chmod(0o600)
        print(f"Guardado en: {ruta_salida}")
    print("\nAPPLE_WALLET_JSON (una sola linea):\n")
    print(linea)


if __name__ == "__main__":
    main()
