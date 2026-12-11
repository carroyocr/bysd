"""
Athletes authentication and profile management
"""
from fastapi import APIRouter, HTTPException, Depends, Header, Request, UploadFile, File, Form
from pydantic import BaseModel, EmailStr
from typing import Optional, List
from datetime import datetime, timezone, timedelta
import secrets
import hashlib
import jwt
import html
import logging
import re

from services import bajas, correo_turnos, cupos, inscripcion_excepciones, rate_limit, transferencias
from services import races as carreras
from services.auth import (
    ALGORITHM,
    ATHLETE_SECRET_KEY,
    has_permission,
    require_permission,
    verify_admin_token,
)

router = APIRouter(prefix="/athletes", tags=["athletes"])

# El secreto de atleta se deriva del unico secreto del proyecto (services.auth),
# no de una variable propia con valor por defecto: asi no hay forma de que se
# quede sin configurar.
ATHLETE_JWT_SECRET = ATHLETE_SECRET_KEY
ATHLETE_JWT_ALGORITHM = ALGORITHM
ATHLETE_JWT_EXPIRATION_HOURS = 72

# Verification code expiration
CODE_EXPIRATION_MINUTES = 15

# Models
class AthleteRegisterRequest(BaseModel):
    email: EmailStr
    password: str
    nombre: str
    apellidos: str
    telefono: Optional[str] = None
    fecha_nacimiento: Optional[str] = None
    sexo: Optional[str] = None
    nacionalidad: Optional[str] = None
    ciudad_residencia: Optional[str] = None
    # Medical
    tipo_sangre: Optional[str] = None
    condicion_medica: Optional[str] = "No"
    condicion_medica_detalle: Optional[str] = None
    alergias: Optional[str] = "No"
    alergias_detalle: Optional[str] = None
    # Emergency
    contacto_emergencia_nombre: Optional[str] = None
    contacto_emergencia_relacion: Optional[str] = None
    contacto_emergencia_telefono: Optional[str] = None
    # Preferences
    talla_camiseta: Optional[str] = None
    personalizacion_camiseta: Optional[str] = None
    como_se_entero: Optional[str] = None

class AthleteLoginRequest(BaseModel):
    email: EmailStr
    password: str

class VerifyEmailRequest(BaseModel):
    email: EmailStr
    code: str

class ForgotPasswordRequest(BaseModel):
    email: EmailStr

class ResetPasswordRequest(BaseModel):
    email: EmailStr
    code: str
    new_password: str

class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str

class ItraResult(BaseModel):
    date: Optional[str] = None
    race: Optional[str] = None
    country: Optional[str] = None
    distance_km: Optional[float] = None
    elevation_m: Optional[float] = None
    time: Optional[str] = None
    position: Optional[str] = None
    category: Optional[str] = None


class ItraSnapshot(BaseModel):
    performance_index: Optional[int] = None
    level: Optional[str] = None            # ej. "Intermediate 3"
    age_category: Optional[str] = None     # ej. "M 45-49"
    finished_races: Optional[int] = None
    total_distance_km: Optional[float] = None
    total_elevation_m: Optional[float] = None
    total_race_time: Optional[str] = None  # ej. "187:39:05"
    results: list[ItraResult] = []


def _url_instagram(valor: str) -> str:
    """Enlace de Instagram a partir de la URL o del usuario suelto (@nombre)."""
    v = valor.strip().rstrip("/")
    if re.match(r"^https?://", v, re.I):
        return v
    return f"https://www.instagram.com/{v.lstrip('@')}"


def _url_strava(valor: str) -> str:
    """Enlace de Strava a partir de la URL o del numero de atleta."""
    v = valor.strip().rstrip("/")
    if re.match(r"^https?://", v, re.I):
        return v
    if v.isdigit():
        return f"https://www.strava.com/athletes/{v}"
    return f"https://www.strava.com/athletes/{v.lstrip('@')}"


class UpdateProfileRequest(BaseModel):
    nombre: Optional[str] = None
    apellidos: Optional[str] = None
    telefono: Optional[str] = None
    fecha_nacimiento: Optional[str] = None
    sexo: Optional[str] = None
    nacionalidad: Optional[str] = None
    ciudad_residencia: Optional[str] = None
    tipo_sangre: Optional[str] = None
    condicion_medica: Optional[str] = None
    condicion_medica_detalle: Optional[str] = None
    alergias: Optional[str] = None
    alergias_detalle: Optional[str] = None
    contacto_emergencia_nombre: Optional[str] = None
    contacto_emergencia_relacion: Optional[str] = None
    contacto_emergencia_telefono: Optional[str] = None
    talla_camiseta: Optional[str] = None
    personalizacion_camiseta: Optional[str] = None
    como_se_entero: Optional[str] = None
    itra_url: Optional[str] = None
    itra_snapshot: Optional[ItraSnapshot] = None
    instagram_url: Optional[str] = None
    strava_url: Optional[str] = None
    perfil_publico: Optional[bool] = None

class RaceRegistrationRequest(BaseModel):
    race_code: str
    motivacion: Optional[str] = None
    anos_experiencia: Optional[int] = None
    maxima_distancia_km: Optional[float] = None
    vueltas_aspiradas: Optional[str] = None
    tiene_carpa: Optional[str] = None
    hospedaje: Optional[str] = None
    acompanantes: Optional[int] = None

class ClaimResultRequest(BaseModel):
    search_term: str  # nombre, apellidos or BIB

class ConfirmClaimRequest(BaseModel):
    result_id: str


# Helper functions
def hash_password(password: str) -> str:
    """Hash de contrasena, delegado en `services.cuentas`.

    Antes esto era PBKDF2 y `verify_password` de abajo solo entendia ese
    formato. Desde la cuenta unica hay un sitio donde `athletes.password_hash`
    puede recibir un hash **bcrypt**: cuando alguien recupera su contrasena por
    `/api/cuentas/nueva-password`, que sincroniza el cambio hacia aqui. Con dos
    algoritmos y un solo verificador la cuenta quedaba en un estado raro —se
    podia entrar con la contrasena nueva, pero cambiarla desde el perfil decia
    que la actual era incorrecta—. Un solo hasheador y un solo verificador.
    """
    from services import cuentas as servicio_cuentas

    return servicio_cuentas.hash_password(password)


def verify_password(password: str, stored_hash: str) -> bool:
    """Comprueba la contrasena contra bcrypt o contra el PBKDF2 heredado."""
    from services import cuentas as servicio_cuentas

    return servicio_cuentas.verificar_password(password, stored_hash)

def generate_athlete_token(athlete_id: str, email: str) -> str:
    """Generate JWT token for athlete"""
    payload = {
        "athlete_id": athlete_id,
        "email": email,
        "exp": datetime.now(timezone.utc) + timedelta(hours=ATHLETE_JWT_EXPIRATION_HOURS),
        "type": "athlete"
    }
    return jwt.encode(payload, ATHLETE_JWT_SECRET, algorithm=ATHLETE_JWT_ALGORITHM)

def verify_athlete_token(token: str) -> dict:
    """Verify and decode athlete JWT token"""
    try:
        payload = jwt.decode(token, ATHLETE_JWT_SECRET, algorithms=[ATHLETE_JWT_ALGORITHM])
        if payload.get("type") != "athlete":
            raise HTTPException(status_code=401, detail="Token inválido")
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expirado")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Token inválido")

def generate_verification_code() -> str:
    """Generate 6-digit verification code.

    `secrets` y no `random`: el generador de `random` es un Mersenne Twister,
    predecible a partir de sus salidas anteriores, y estos codigos sirven para
    restablecer contrasenas.
    """
    return "".join(str(secrets.randbelow(10)) for _ in range(6))


# Un codigo de 6 digitos son un millon de combinaciones: sin limite de intentos
# se agota en minutos. Al quinto fallo el codigo se anula y hay que pedir otro.
MAX_CODE_ATTEMPTS = 5


async def _registrar_intento_fallido(database, athlete: dict, campo_codigo: str, campo_intentos: str):
    """Suma un intento fallido y anula el codigo si se pasa del limite."""
    intentos = (athlete.get(campo_intentos) or 0) + 1

    if intentos >= MAX_CODE_ATTEMPTS:
        await database.athletes.update_one(
            {"_id": athlete["_id"]},
            {"$set": {campo_codigo: None, campo_intentos: 0}},
        )
        raise HTTPException(
            status_code=429,
            detail="Demasiados intentos fallidos. Solicita un codigo nuevo.",
        )

    await database.athletes.update_one(
        {"_id": athlete["_id"]},
        {"$set": {campo_intentos: intentos}},
    )
    raise HTTPException(status_code=400, detail="Código incorrecto")



@router.post("/check-email")
async def check_email_availability(data: dict):
    """Check if email is already registered"""
    from server import db as database
    email = data.get("email", "").lower().strip()
    if not email:
        raise HTTPException(status_code=400, detail="Email requerido")
    existing = await database.athletes.find_one({"email": email})
    if existing:
        raise HTTPException(status_code=409, detail="Este correo ya esta registrado. Usa 'Iniciar Sesion' para acceder a tu cuenta.")
    return {"available": True}


# Dependency to get current athlete
async def get_current_athlete(authorization: str = Header(None)):
    """El corredor de la cabecera Authorization.

    Acepta las dos formas de token: la de la cuenta unica y la que emitia este
    mismo router antes, que sigue viva en las sesiones abiertas al desplegar. En
    ambos casos el payload trae `athlete_id`, que es lo que leen los dieciseis
    endpoints de este fichero, asi que ninguno de ellos cambia.
    """
    from services.auth import require_athlete

    payload = require_athlete(authorization)
    if not payload.get("athlete_id"):
        raise HTTPException(
            status_code=403,
            detail="Esta cuenta no tiene perfil de corredor",
        )
    return payload


# ==================== AUTHENTICATION ENDPOINTS ====================

@router.post("/register")
async def register_athlete(data: AthleteRegisterRequest, request: Request = None):
    """Register a new athlete profile"""
    from server import db as database

    rate_limit.limitar_envio_codigo(request)
    
    # Check if email already exists
    existing = await database.athletes.find_one({"email": data.email.lower()})
    if existing:
        raise HTTPException(status_code=400, detail="Este correo ya está registrado")
    
    # Generate verification code
    verification_code = generate_verification_code()
    code_expires = datetime.now(timezone.utc) + timedelta(minutes=CODE_EXPIRATION_MINUTES)
    
    # Create athlete document
    athlete_doc = {
        "email": data.email.lower(),
        "password_hash": hash_password(data.password),
        "nombre": data.nombre,
        "apellidos": data.apellidos,
        "telefono": data.telefono,
        "fecha_nacimiento": data.fecha_nacimiento,
        "sexo": data.sexo,
        "nacionalidad": data.nacionalidad,
        "ciudad_residencia": data.ciudad_residencia,
        "tipo_sangre": data.tipo_sangre,
        "condicion_medica": data.condicion_medica,
        "condicion_medica_detalle": data.condicion_medica_detalle,
        "alergias": data.alergias,
        "alergias_detalle": data.alergias_detalle,
        "contacto_emergencia_nombre": data.contacto_emergencia_nombre,
        "contacto_emergencia_relacion": data.contacto_emergencia_relacion,
        "contacto_emergencia_telefono": data.contacto_emergencia_telefono,
        "talla_camiseta": data.talla_camiseta,
        "personalizacion_camiseta": data.personalizacion_camiseta,
        "como_se_entero": data.como_se_entero,
        "photo_url": None,
        "email_verified": False,
        "verification_code": verification_code,
        "verification_code_expires": code_expires,
        "verification_attempts": 0,
        "claimed_results": [],
        "created_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc)
    }
    
    resultado = await database.athletes.insert_one(athlete_doc)

    # Y su cuenta unificada, en el mismo gesto.
    #
    # La migracion de la fase 3 fue un script de una vez, asi que sin esto cada
    # persona que se registra a partir de entonces se queda solo en `athletes`:
    # puede entrar por `/api/athletes/login`, que cae a la coleccion vieja, pero
    # no por la puerta unica de la app, no aparece en `accounts` y la
    # comprobacion de "ese correo ya existe" dice que no existe. Nada falla a la
    # vista, que es lo peor de este tipo de hueco. Ya paso con una persona real.
    from services import cuentas as servicio_cuentas

    try:
        # Quien ya tenia cuenta —de espectador o del equipo— no recibe otra: el
        # perfil se le ata al verificar el correo, que es cuando demuestra que
        # es suyo. Ver `cuentas.enlazar_corredor`.
        if not await servicio_cuentas.por_email(database, data.email):
            cuenta = await servicio_cuentas.crear(
                database,
                email=data.email,
                password=data.password,
                nombre=data.nombre,
                apellidos=data.apellidos,
                roles=[servicio_cuentas.ATLETA],
                email_verified=False,
                athlete_profile_id=resultado.inserted_id,
            )
            await database.athletes.update_one(
                {"_id": resultado.inserted_id}, {"$set": {"account_id": cuenta["_id"]}}
            )
    except Exception as e:
        # Que falle esto no puede tumbar un alta que por lo demas fue bien: la
        # persona queda como quedaban todas antes de la cuenta unica y el script
        # de migracion la recoge despues.
        logging.error("No se pudo crear la cuenta unificada de %s: %s", data.email, e)
    
    # Auto-claim 2026 result if email matches a BIB from that race
    auto_claimed_bib = None
    try:
        from migrations.bib_email_2026 import EMAIL_BIB_MAP
        matched_bib = EMAIL_BIB_MAP.get(data.email.lower())
        if matched_bib:
            # Find the participant in archived_participants or participants
            bib_variants = [matched_bib, matched_bib.lstrip("0") or "0"]
            for coll_name in ["archived_participants", "participants"]:
                participant = await database[coll_name].find_one({
                    "bib": {"$in": bib_variants},
                    "claimed_by": {"$exists": False}
                })
                if participant:
                    pid = str(participant["_id"])
                    aid = str(athlete_doc["_id"])
                    await database[coll_name].update_one(
                        {"_id": participant["_id"]},
                        {"$set": {"claimed_by": aid}}
                    )
                    await database.athletes.update_one(
                        {"_id": athlete_doc["_id"]},
                        {"$addToSet": {"claimed_results": pid}}
                    )
                    auto_claimed_bib = matched_bib
                    logging.info(f"Auto-claimed BIB {matched_bib} for {data.email.lower()}")
                    break
    except Exception as e:
        logging.warning(f"Auto-claim error for {data.email.lower()}: {e}")
    
    # Send verification email using template
    try:
        from services.template_email_service import send_email_with_template, build_race_data
        
        # Get active race for race_name
        active_race = await database.race_configurations.find_one({"is_active": True})
        race_data = build_race_data(active_race) if active_race else {"race_name": "Backyard Ultra Santo Domingo"}
        
        email_data = {
            **race_data,
            "nombre": data.nombre,
            "verification_code": verification_code,
            "expires_minutes": str(CODE_EXPIRATION_MINUTES)
        }
        
        await send_email_with_template(
            database,
            "email_verification",
            data.email,
            email_data
        )
    except Exception as e:
        print(f"Error sending verification email: {e}")
    
    return {
        "success": True,
        "message": "Perfil creado. Revisa tu correo para verificar tu cuenta.",
        "requires_verification": True
    }


@router.post("/verify-email")
async def verify_email(data: VerifyEmailRequest, request: Request = None):
    """Verify email with code"""
    from server import db as database

    rate_limit.limitar_verificacion(request)
    
    athlete = await database.athletes.find_one({"email": data.email.lower()})
    if not athlete:
        raise HTTPException(status_code=404, detail="Cuenta no encontrada")
    
    if athlete.get("email_verified"):
        return {"success": True, "message": "Email ya verificado"}
    
    # Check code
    stored_code = athlete.get("verification_code")
    code_expires = athlete.get("verification_code_expires")
    
    if not stored_code or not secrets.compare_digest(str(stored_code), data.code):
        await _registrar_intento_fallido(
            database, athlete, "verification_code", "verification_attempts"
        )

    if code_expires:
        # Handle both naive and aware datetimes from MongoDB
        if code_expires.tzinfo is None:
            code_expires = code_expires.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) > code_expires:
            raise HTTPException(status_code=400, detail="Código expirado. Solicita uno nuevo.")

    # Mark as verified
    await database.athletes.update_one(
        {"_id": athlete["_id"]},
        {
            "$set": {
                "email_verified": True,
                "verification_code": None,
                "verification_code_expires": None,
                "verification_attempts": 0,
                "updated_at": datetime.now(timezone.utc)
            }
        }
    )

    # El mismo cambio, en la cuenta. Si no, el login —que ya lee de `accounts`—
    # seguiria diciendo que el correo esta sin verificar despues de haberlo
    # verificado, y la persona quedaria dando vueltas sin ningun error visible.
    #
    # Y si la cuenta existia de antes —quien era voluntario y ahora se hace el
    # perfil de corredor—, aqui se le ata el perfil y gana el rol. Con cuenta,
    # la sesion sale ya con todos sus roles: en la app ve sus dos zonas sin
    # tener que salir y volver a entrar.
    from services import cuentas as servicio_cuentas
    cuenta = await servicio_cuentas.enlazar_corredor(database, athlete)
    cuenta = await servicio_cuentas.poner_al_dia(database, cuenta)

    if cuenta:
        token = servicio_cuentas.emitir_token(cuenta)
    else:
        token = generate_athlete_token(str(athlete["_id"]), athlete["email"])
    
    return {
        "success": True,
        "message": "Email verificado correctamente",
        "token": token,
        "athlete": {
            "id": str(athlete["_id"]),
            "email": athlete["email"],
            "nombre": athlete["nombre"],
            "apellidos": athlete["apellidos"]
        }
    }


@router.post("/resend-code")
async def resend_verification_code(data: ForgotPasswordRequest, request: Request = None):
    """Resend verification code"""
    from server import db as database

    rate_limit.limitar_envio_codigo(request)
    
    athlete = await database.athletes.find_one({"email": data.email.lower()})
    if not athlete:
        raise HTTPException(status_code=404, detail="Cuenta no encontrada")
    
    if athlete.get("email_verified"):
        return {"success": True, "message": "Email ya verificado"}
    
    # Generate new code
    verification_code = generate_verification_code()
    code_expires = datetime.now(timezone.utc) + timedelta(minutes=CODE_EXPIRATION_MINUTES)
    
    await database.athletes.update_one(
        {"_id": athlete["_id"]},
        {
            "$set": {
                "verification_code": verification_code,
                "verification_code_expires": code_expires,
                "verification_attempts": 0
            }
        }
    )
    
    # Send email using template
    try:
        from services.template_email_service import send_email_with_template, build_race_data
        
        active_race = await database.race_configurations.find_one({"is_active": True})
        race_data = build_race_data(active_race) if active_race else {"race_name": "Backyard Ultra Santo Domingo"}
        
        email_data = {
            **race_data,
            "nombre": athlete["nombre"],
            "verification_code": verification_code,
            "expires_minutes": str(CODE_EXPIRATION_MINUTES)
        }
        
        await send_email_with_template(
            database,
            "email_verification",
            data.email,
            email_data
        )
    except Exception as e:
        print(f"Error sending verification email: {e}")
    
    return {"success": True, "message": "Código enviado"}


@router.post("/login")
async def login_athlete(data: AthleteLoginRequest, request: Request = None):
    """Acceso del corredor.

    Mira primero en `accounts` y, si ahi no esta, cae a la coleccion `athletes`
    de siempre. Esa caida es lo que permite **desplegar este codigo antes de
    correr la migracion**: mientras `accounts` este vacia todo funciona como
    hasta ahora, y en cuanto el script pase, cada quien empieza a entrar por su
    cuenta sin que haya que coordinar despliegue y migracion en el mismo minuto.
    """
    from server import db as database
    from services import cuentas as servicio_cuentas

    ip = rate_limit.limitar_login(request, data.email)

    cuenta = await servicio_cuentas.autenticar(database, data.email, data.password)
    if cuenta:
        # Quien abrio su cuenta como voluntario y luego se hizo el perfil de
        # corredor: el rol se le suma aqui, en vez de decirle que no lo tiene.
        cuenta = await servicio_cuentas.poner_al_dia(database, cuenta)
        if servicio_cuentas.ATLETA not in (cuenta.get("roles") or []):
            raise HTTPException(
                status_code=403,
                detail="Esta cuenta no tiene perfil de corredor",
            )

        # El corredor sin correo verificado no entra, igual que antes de la
        # cuenta unica. Hay 13 asi en produccion: dejarlos pasar seria relajar
        # una regla de acceso de tapadillo, aprovechando una migracion.
        if not cuenta.get("email_verified"):
            codigo = generate_verification_code()
            await database[servicio_cuentas.COLECCION].update_one(
                {"_id": cuenta["_id"]},
                {"$set": {
                    "verification_code": codigo,
                    "verification_code_expires":
                        datetime.now(timezone.utc) + timedelta(minutes=CODE_EXPIRATION_MINUTES),
                    "verification_code_attempts": 0,
                }},
            )
            try:
                from services.template_email_service import build_race_data, send_email_with_template

                carrera = await database.race_configurations.find_one({"is_active": True})
                await send_email_with_template(
                    database, "email_verification", cuenta["email"],
                    {
                        **(build_race_data(carrera) if carrera
                           else {"race_name": "Backyard Ultra Santo Domingo"}),
                        "nombre": cuenta.get("nombre") or "",
                        "verification_code": codigo,
                        "expires_minutes": str(CODE_EXPIRATION_MINUTES),
                    },
                )
            except Exception as e:
                print(f"Error sending verification email: {e}")

            raise HTTPException(
                status_code=403,
                detail="Email no verificado. Te enviamos un nuevo código.",
            )

        perfil = await database.athletes.find_one({"_id": cuenta.get("athlete_profile_id")}) or {}
        rate_limit.olvidar("login", ip)
        return {
            "success": True,
            "token": servicio_cuentas.emitir_token(cuenta),
            "athlete": {
                "id": str(cuenta.get("athlete_profile_id") or ""),
                "email": cuenta["email"],
                "nombre": cuenta.get("nombre") or perfil.get("nombre"),
                "apellidos": cuenta.get("apellidos") or perfil.get("apellidos"),
            },
        }

    athlete = await database.athletes.find_one({"email": data.email.lower()})
    if not athlete:
        raise HTTPException(status_code=401, detail="Credenciales incorrectas")

    if not verify_password(data.password, athlete.get("password_hash", "")):
        raise HTTPException(status_code=401, detail="Credenciales incorrectas")

    if not athlete.get("email_verified"):
        # Resend verification code
        verification_code = generate_verification_code()
        code_expires = datetime.now(timezone.utc) + timedelta(minutes=CODE_EXPIRATION_MINUTES)
        
        await database.athletes.update_one(
            {"_id": athlete["_id"]},
            {
                "$set": {
                    "verification_code": verification_code,
                    "verification_code_expires": code_expires,
                    "verification_attempts": 0
                }
            }
        )
        
        try:
            from services.template_email_service import send_email_with_template, build_race_data
            
            active_race = await database.race_configurations.find_one({"is_active": True})
            race_data = build_race_data(active_race) if active_race else {"race_name": "Backyard Ultra Santo Domingo"}
            
            email_data = {
                **race_data,
                "nombre": athlete["nombre"],
                "verification_code": verification_code,
                "expires_minutes": str(CODE_EXPIRATION_MINUTES)
            }
            
            await send_email_with_template(
                database,
                "email_verification",
                data.email,
                email_data
            )
        except:
            pass
        
        raise HTTPException(
            status_code=403, 
            detail="Email no verificado. Te enviamos un nuevo código."
        )
    
    # Generate token
    token = generate_athlete_token(str(athlete["_id"]), athlete["email"])
    rate_limit.olvidar("login", ip)

    return {
        "success": True,
        "token": token,
        "athlete": {
            "id": str(athlete["_id"]),
            "email": athlete["email"],
            "nombre": athlete["nombre"],
            "apellidos": athlete["apellidos"]
        }
    }


@router.post("/forgot-password")
async def forgot_password(data: ForgotPasswordRequest, request: Request = None):
    """Request password reset"""
    from server import db as database

    rate_limit.limitar_envio_codigo(request)
    
    athlete = await database.athletes.find_one({"email": data.email.lower()})
    if not athlete:
        # Se dice que la cuenta no existe en vez del mensaje generico de
        # "si el correo existe...". Mandar a esperar un codigo que nunca va a
        # llegar es peor: el atleta lo que necesita es crear la cuenta. Esto
        # deja saber desde fuera si un correo tiene cuenta, pero eso ya se sabia
        # por el registro, que responde "Este correo ya esta registrado".
        raise HTTPException(
            status_code=404,
            detail="No hay una cuenta con ese correo",
        )
    
    # Generate reset code
    reset_code = generate_verification_code()
    code_expires = datetime.now(timezone.utc) + timedelta(minutes=CODE_EXPIRATION_MINUTES)
    
    await database.athletes.update_one(
        {"_id": athlete["_id"]},
        {
            "$set": {
                "reset_code": reset_code,
                "reset_code_expires": code_expires,
                "reset_attempts": 0
            }
        }
    )
    
    # Send email using template
    try:
        from services.template_email_service import (
            send_email_with_template,
            send_templated_email,
            build_race_data,
            build_athlete_data,
            build_general_data,
        )

        active_race = await database.race_configurations.find_one({"is_active": True})
        race_data = build_race_data(active_race) if active_race else {"race_name": "Backyard Ultra Santo Domingo"}

        email_data = {
            **race_data,
            **build_athlete_data(athlete),
            **build_general_data(verification_code=reset_code),
            "nombre": athlete["nombre"],
            "reset_code": reset_code,
            "expires_minutes": str(CODE_EXPIRATION_MINUTES)
        }

        sent = await send_email_with_template(
            database,
            "password_reset",
            data.email,
            email_data
        )

        # If the template is missing or failed, send a minimal fallback so the
        # user always receives the code
        if not sent:
            race_name = race_data.get("race_name", "Backyard Ultra Santo Domingo")
            fallback_html = f"""
<div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto;">
    <h2 style="color: #ea580c;">Restablecer contraseña</h2>
    <p>Hola {athlete.get('nombre', '')},</p>
    <p>Tu código para restablecer la contraseña es:</p>
    <p style="font-size: 32px; font-weight: bold; letter-spacing: 8px; color: #ea580c;">{reset_code}</p>
    <p>Este código expira en {CODE_EXPIRATION_MINUTES} minutos.</p>
    <p style="color: #6b7280; font-size: 13px;">Si no solicitaste este cambio, ignora este correo.</p>
    <p style="color: #9ca3af; font-size: 12px;">{race_name}</p>
</div>
"""
            await send_templated_email(
                data.email,
                f"Código para restablecer tu contraseña - {race_name}",
                fallback_html
            )
    except Exception as e:
        print(f"Error sending reset email: {e}")
    
    return {"success": True, "message": "Te enviamos un código a tu correo"}


@router.post("/reset-password")
async def reset_password(data: ResetPasswordRequest, request: Request = None):
    """Reset password with code"""
    from server import db as database

    rate_limit.limitar_verificacion(request)
    
    if len(data.new_password) < 6:
        raise HTTPException(status_code=400, detail="La contraseña debe tener al menos 6 caracteres")

    athlete = await database.athletes.find_one({"email": data.email.lower()})
    if not athlete:
        # Mismo mensaje que un codigo equivocado: si aqui dijeramos "cuenta no
        # encontrada" se podria averiguar que correos estan registrados, que es
        # justo lo que evita el mensaje generico de /forgot-password.
        raise HTTPException(status_code=400, detail="Código incorrecto")

    # Check code
    stored_code = athlete.get("reset_code")
    code_expires = athlete.get("reset_code_expires")

    if not stored_code or not secrets.compare_digest(str(stored_code), data.code):
        await _registrar_intento_fallido(
            database, athlete, "reset_code", "reset_attempts"
        )

    if code_expires:
        if code_expires.tzinfo is None:
            code_expires = code_expires.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) > code_expires:
            raise HTTPException(status_code=400, detail="Código expirado")

    # Update password
    await database.athletes.update_one(
        {"_id": athlete["_id"]},
        {
            "$set": {
                "password_hash": hash_password(data.new_password),
                "reset_code": None,
                "reset_code_expires": None,
                "reset_attempts": 0,
                "email_verified": True,  # Also verify email
                "updated_at": datetime.now(timezone.utc)
            }
        }
    )

    from services import cuentas as servicio_cuentas
    await servicio_cuentas.sincronizar_credenciales(
        database, athlete["email"],
        password_hash=hash_password(data.new_password), email_verified=True,
        cerrar_sesiones=True,
    )

    return {"success": True, "message": "Contraseña actualizada"}


@router.post("/change-password")
async def change_password(data: ChangePasswordRequest, authorization: str = Header(None)):
    """Change password while authenticated (requires current password)"""
    from server import db as database
    from bson import ObjectId

    payload = await get_current_athlete(authorization)
    athlete_id = payload["athlete_id"]

    athlete = await database.athletes.find_one({"_id": ObjectId(athlete_id)})
    if not athlete:
        raise HTTPException(status_code=404, detail="Cuenta no encontrada")

    # Verify current password
    if not verify_password(data.current_password, athlete.get("password_hash", "")):
        raise HTTPException(status_code=400, detail="La contraseña actual es incorrecta")

    # Validate new password
    if len(data.new_password) < 6:
        raise HTTPException(status_code=400, detail="La nueva contraseña debe tener al menos 6 caracteres")

    if verify_password(data.new_password, athlete.get("password_hash", "")):
        raise HTTPException(status_code=400, detail="La nueva contraseña debe ser diferente a la actual")

    nuevo_hash = hash_password(data.new_password)
    await database.athletes.update_one(
        {"_id": athlete["_id"]},
        {"$set": {
            "password_hash": nuevo_hash,
            "updated_at": datetime.now(timezone.utc)
        }}
    )

    from services import cuentas as servicio_cuentas
    await servicio_cuentas.sincronizar_credenciales(
        database, athlete["email"], password_hash=nuevo_hash
    )

    return {"success": True, "message": "Contraseña actualizada correctamente"}


# ==================== PROFILE ENDPOINTS ====================

@router.get("/profile")
async def get_profile(authorization: str = Header(None)):
    """Get current athlete profile"""
    from server import db as database
    from bson import ObjectId
    
    payload = await get_current_athlete(authorization)
    athlete_id = payload["athlete_id"]
    
    athlete = await database.athletes.find_one({"_id": ObjectId(athlete_id)})
    if not athlete:
        raise HTTPException(status_code=404, detail="Perfil no encontrado")
    
    return {
        "id": str(athlete["_id"]),
        "email": athlete["email"],
        "nombre": athlete["nombre"],
        "apellidos": athlete["apellidos"],
        "telefono": athlete.get("telefono"),
        "fecha_nacimiento": athlete.get("fecha_nacimiento"),
        "sexo": athlete.get("sexo") or athlete.get("genero"),
        "nacionalidad": athlete.get("nacionalidad") or athlete.get("pais"),
        "ciudad_residencia": athlete.get("ciudad_residencia") or athlete.get("ciudad"),
        "tipo_sangre": athlete.get("tipo_sangre"),
        "condicion_medica": athlete.get("condicion_medica"),
        "condicion_medica_detalle": athlete.get("condicion_medica_detalle"),
        "alergias": athlete.get("alergias"),
        "alergias_detalle": athlete.get("alergias_detalle"),
        "contacto_emergencia_nombre": athlete.get("contacto_emergencia_nombre"),
        "contacto_emergencia_relacion": athlete.get("contacto_emergencia_relacion"),
        "contacto_emergencia_telefono": athlete.get("contacto_emergencia_telefono"),
        "talla_camiseta": athlete.get("talla_camiseta"),
        "personalizacion_camiseta": athlete.get("personalizacion_camiseta"),
        "como_se_entero": athlete.get("como_se_entero"),
        "photo_url": athlete.get("photo_url"),
        "itra_url": athlete.get("itra_url"),
        "itra_snapshot": athlete.get("itra_snapshot"),
        "instagram_url": athlete.get("instagram_url"),
        "strava_url": athlete.get("strava_url"),
        "perfil_publico": athlete.get("perfil_publico", True),
        "email_verified": athlete.get("email_verified", False),
        "claimed_results": athlete.get("claimed_results", []),
        "profile_complete": bool(athlete.get("tipo_sangre") and athlete.get("talla_camiseta") and athlete.get("contacto_emergencia_nombre")),
        "created_at": athlete.get("created_at")
    }


@router.put("/profile")
async def update_profile(data: UpdateProfileRequest, authorization: str = Header(None)):
    """Update athlete profile"""
    from server import db as database
    from bson import ObjectId
    
    payload = await get_current_athlete(authorization)
    athlete_id = payload["athlete_id"]
    
    # Build update dict
    update_data = {"updated_at": datetime.now(timezone.utc)}
    
    profile_fields = [
        "nombre", "apellidos", "telefono", "fecha_nacimiento", 
        "sexo", "nacionalidad", "ciudad_residencia",
        "tipo_sangre", "condicion_medica", "condicion_medica_detalle",
        "alergias", "alergias_detalle",
        "contacto_emergencia_nombre", "contacto_emergencia_relacion",
        "contacto_emergencia_telefono",
        "talla_camiseta", "personalizacion_camiseta", "como_se_entero"
    ]
    
    for field in profile_fields:
        value = getattr(data, field, None)
        if value is not None:
            update_data[field] = value

    # Experiencia ITRA: solo aceptamos enlaces del propio itra.run; cadena
    # vacia borra el enlace. El snapshot llega ya validado por Pydantic.
    if data.itra_url is not None:
        url = data.itra_url.strip()
        if url and not url.startswith("https://itra.run/"):
            raise HTTPException(status_code=400, detail="El enlace debe ser de itra.run (https://itra.run/...)")
        update_data["itra_url"] = url or None
    if data.itra_snapshot is not None:
        snapshot = data.itra_snapshot.model_dump()
        snapshot["results"] = snapshot.get("results", [])[:30]
        update_data["itra_snapshot"] = snapshot
    # Redes del corredor. Se admite el enlace completo o solo el usuario, y se
    # guarda siempre normalizado a URL: es lo que el boton del perfil publico
    # necesita abrir. Cadena vacia borra el enlace.
    for campo, normaliza in (("instagram_url", _url_instagram), ("strava_url", _url_strava)):
        valor = getattr(data, campo, None)
        if valor is None:
            continue
        valor = valor.strip()
        update_data[campo] = normaliza(valor) if valor else None

    if data.perfil_publico is not None:
        update_data["perfil_publico"] = data.perfil_publico

    await database.athletes.update_one(
        {"_id": ObjectId(athlete_id)},
        {"$set": update_data}
    )

    # La visibilidad se copia a las inscripciones para que la lista de
    # atletas pueda filtrar sin hacer un join por cada corredor.
    if data.perfil_publico is not None:
        await database.registrations.update_many(
            {"$or": [{"athlete_id": athlete_id}, {"email": payload.get("email")}]},
            {"$set": {"perfil_publico": data.perfil_publico}}
        )

    return {"success": True, "message": "Perfil actualizado"}


MAX_ATHLETE_PHOTO_SIZE = 10 * 1024 * 1024  # 10MB


@router.post("/upload-photo")
async def upload_athlete_photo(
    photo: UploadFile = File(...),
    authorization: str = Header(None)
):
    """Upload athlete profile photo"""
    from server import db as database
    from bson import ObjectId
    from services import file_storage
    import uuid

    payload = await get_current_athlete(authorization)
    athlete_id = payload["athlete_id"]

    if not photo.content_type or not photo.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="El archivo debe ser una imagen")

    content = await photo.read()
    if len(content) > MAX_ATHLETE_PHOTO_SIZE:
        raise HTTPException(
            status_code=400,
            detail=f"El archivo es demasiado grande (maximo 10MB). Tu archivo tiene {len(content) / 1024 / 1024:.2f}MB."
        )

    ext_original = photo.filename.split(".")[-1] if photo.filename and "." in photo.filename else "jpg"
    content, ext, content_type = file_storage.compress_image(content, ext_original, photo.content_type)
    filename = f"{athlete_id}_{uuid.uuid4().hex[:8]}.{ext}"
    await file_storage.save(filename, content, content_type, file_storage.FOLDER_ATHLETE_PHOTOS)

    photo_url = f"/api/static/athlete_photos/{filename}"

    anterior = await database.athletes.find_one_and_update(
        {"_id": ObjectId(athlete_id)},
        {"$set": {"photo_url": photo_url, "updated_at": datetime.now(timezone.utc)}},
        projection={"photo_url": 1}
    )

    # Borrar la foto que se reemplaza para no acumular huerfanos en GridFS.
    url_anterior = (anterior or {}).get("photo_url")
    if url_anterior and url_anterior != photo_url:
        await file_storage.delete(url_anterior.rsplit("/", 1)[-1])

    return {"success": True, "photo_url": photo_url}


# ==================== RACE REGISTRATION ENDPOINTS ====================

@router.get("/public-profile/{bib}")
async def get_public_athlete_profile(bib: str, race_code: Optional[str] = None):
    """Ficha pública del atleta para BYSD Live: datos de carrera + experiencia ITRA.

    Solo expone lo que puede ver un espectador; nada de contacto ni datos
    médicos.
    """
    from server import db as database
    from bson import ObjectId
    from routes.race import get_active_race_code

    code = race_code or await get_active_race_code(database)
    if not code:
        raise HTTPException(status_code=404, detail="No hay carrera activa")

    # El campeonato no lleva camino aparte. Lo llevaba: la ficha salia de la
    # nomina de seleccionados buscando por dorsal, y el dorsal de la nomina es
    # el del evento clasificatorio, no el del campeonato. Con eso, pedir el
    # dorsal 022 del Mundial devolvia al atleta que llevo el 022 en 2027: la
    # ficha de otra persona. Los seleccionados se inscriben en el campeonato
    # como cualquier corredor (ver `inscribir_en_el_mundial`), con su dorsal y
    # su categoria, asi que el camino normal de abajo ya los sirve bien.

    # Carreras historicas: los resultados viven en la coleccion legada
    # `participants`, no en `registrations`.
    from routes.race import LEGACY_RACE_CODES
    if code in LEGACY_RACE_CODES:
        bib_str = str(bib).zfill(3)
        part = await database.participants.find_one(
            {"bib": {"$in": [bib_str, bib_str.lstrip("0"), bib]}}, {"_id": 0}
        )
        if not part:
            raise HTTPException(status_code=404, detail="Atleta no encontrado")
        legacy_profile = {
            "bib": part.get("bib"),
            "nombre": part.get("nombre"),
            "apellidos": part.get("apellidos"),
            "sexo": part.get("sexo"),
            "nacionalidad": part.get("nacionalidad"),
            "ciudad_residencia": None,
            "photo_url": None,
            "status": part.get("status"),
            "laps_completed": part.get("laps_completed", 0),
            "total_km": part.get("total_km", 0.0),
            "retired_at_lap": part.get("retired_at_lap"),
            "anos_experiencia": None,
            "maxima_distancia_km": None,
            "itra_url": None,
            "itra_snapshot": None,
        }
        # Si el atleta reclamo este resultado desde su cuenta, su foto y su
        # experiencia ITRA enriquecen la ficha.
        if part.get("claimed_by"):
            try:
                athlete = await database.athletes.find_one({"_id": ObjectId(part["claimed_by"])})
            except Exception:
                athlete = None
            if athlete:
                legacy_profile["photo_url"] = athlete.get("photo_url")
                legacy_profile["itra_url"] = athlete.get("itra_url")
                legacy_profile["itra_snapshot"] = athlete.get("itra_snapshot")
        return legacy_profile

    # "waitlist" entra aqui aunque no corra: la lista de Seguimiento los muestra
    # en la categoria Espera, y sin este estado la ficha respondia 404 y la app
    # se quedaba con los datos sueltos del listado (atleta visible, sin datos).
    registration = await database.registrations.find_one({
        "race_code": code,
        "bib": str(bib).zfill(3),
        "status": {"$in": ["registered", "active", "retired", "dns", "winner", "honor", "waitlist"]},
    })
    if not registration:
        raise HTTPException(status_code=404, detail="Atleta no encontrado")
    if registration.get("perfil_publico") is False:
        raise HTTPException(status_code=404, detail="Atleta no encontrado")

    profile = {
        "bib": registration.get("bib"),
        "nombre": registration.get("nombre"),
        "apellidos": registration.get("apellidos"),
        "sexo": registration.get("sexo"),
        "nacionalidad": registration.get("nacionalidad"),
        "ciudad_residencia": registration.get("ciudad_residencia"),
        "photo_url": registration.get("photo_url"),
        "status": registration.get("status"),
        "laps_completed": registration.get("laps_completed", 0),
        "total_km": registration.get("total_km", 0.0),
        "retired_at_lap": registration.get("retired_at_lap"),
        "anos_experiencia": registration.get("anos_experiencia"),
        "maxima_distancia_km": registration.get("maxima_distancia_km"),
        # Titular o reserva: solo lo llevan las inscripciones del campeonato.
        "categoria": registration.get("categoria"),
        "itra_url": None,
        "itra_snapshot": None,
        "instagram_url": None,
        "strava_url": None,
    }

    # La experiencia ITRA vive en la cuenta del atleta, no en la inscripcion.
    athlete = None
    athlete_id = registration.get("athlete_id")
    if athlete_id:
        try:
            athlete = await database.athletes.find_one({"_id": ObjectId(athlete_id)})
        except Exception:
            athlete = None
    # Inscripciones sin athlete_id: se busca la cuenta por el correo
    if not athlete and registration.get("email"):
        athlete = await database.athletes.find_one({"email": registration["email"]})
    if athlete:
        profile["itra_url"] = athlete.get("itra_url")
        profile["itra_snapshot"] = athlete.get("itra_snapshot")
        profile["instagram_url"] = athlete.get("instagram_url")
        profile["strava_url"] = athlete.get("strava_url")
        # La foto vigente del perfil manda sobre la copia de la inscripcion:
        # el atleta puede haberla subido o cambiado despues de inscribirse.
        profile["photo_url"] = athlete.get("photo_url") or profile["photo_url"]

    return profile


@router.get("/my-races")
async def get_my_races(authorization: str = Header(None)):
    """Get races the athlete is registered for"""
    from server import db as database
    from bson import ObjectId
    
    payload = await get_current_athlete(authorization)
    athlete_id = payload["athlete_id"]

    # Si alguien le transfirio un cupo en una carrera donde ya tiene
    # inscripcion hecha por otro camino, se le aplica aqui
    # (`services/transferencias.py`).
    perfil = await database.athletes.find_one({"_id": ObjectId(athlete_id)}, {"email": 1})
    if perfil and perfil.get("email"):
        await transferencias.aplicar_pendientes(database, perfil["email"])

    # Get registrations linked to this athlete
    registrations = await database.registrations.find({
        "athlete_id": athlete_id
    }).to_list(100)
    
    # Also check by email for legacy registrations
    athlete = await database.athletes.find_one({"_id": ObjectId(athlete_id)})
    if athlete:
        email_registrations = await database.registrations.find({
            "email": athlete["email"],
            "athlete_id": {"$exists": False}
        }).to_list(100)
        registrations.extend(email_registrations)
    
    # Get race details for each registration
    result = []
    transferidas = []
    cupos_por_carrera = {}
    for reg in registrations:
        race_code = reg.get("race_code")
        race_config = await database.race_configurations.find_one({"code": race_code})
        # Las inscripciones cuyo cupo se transfirio van aparte: la web y la
        # app nuevas las pintan como «Cupo transferido», y las apps ya
        # instaladas, que no las conocen, no las ven (si no, enseñarian una
        # inscripcion cancelada con el boton de subir comprobante).
        if reg.get("transferencia"):
            transferidas.append(transferencias.para_el_perfil(reg, race_config))
            continue
        if race_code not in cupos_por_carrera:
            cupos_por_carrera[race_code] = await cupos.resumen(database, race_code, race_config)
        
        # Generate edit_token if missing
        edit_token = reg.get("edit_token")
        if not edit_token:
            edit_token = secrets.token_urlsafe(32)
            await database.registrations.update_one(
                {"_id": reg["_id"]},
                {"$set": {"edit_token": edit_token}}
            )
        
        # El cupo solo tiene algo que decir en una carrera que aun no se ha
        # corrido; en una ya cerrada no hay nada que asegurar.
        en_juego = bool(race_config) and not race_config.get("finished_at")
        cupo = cupos.para_el_corredor(reg, cupos_por_carrera[race_code]) if en_juego else None

        # Las apps ya instaladas no conocen `cupo`: deciden si se puede pagar
        # mirando si el estado es "waitlist". Se les da el estado que les hace
        # acertar: en espera si ya no queda cupo que pagar, inscrito si queda
        # —tambien para quien venia de la lista de espera de antes—.
        estado = reg.get("status", "registered")
        if cupo and estado in ("registered", "waitlist") and cupo["situacion"] != cupos.ASEGURADO:
            estado = "waitlist" if cupo["situacion"] == cupos.EN_ESPERA else "registered"

        result.append({
            "registration_id": str(reg["_id"]),
            "race_code": race_code,
            "race_name": race_config.get("name") if race_config else race_code,
            "race_date": race_config.get("race_date") if race_config else None,
            "bib": reg.get("bib"),
            "categoria": reg.get("categoria"),
            "status": estado,
            "payment_status": reg.get("payment_status", "pending"),
            "payment_receipt_status": reg.get("payment_receipt", {}).get("status") if reg.get("payment_receipt") else None,
            # Solo lo que el perfil necesita pintar: el estado y la fecha
            # acordada. El comprobante del abono se queda en el panel.
            "plazo_pago": (
                {
                    "estado": reg["plazo_pago"].get("estado"),
                    "fecha_propuesta": reg["plazo_pago"].get("fecha_propuesta"),
                    "monto_abonado": reg["plazo_pago"].get("monto_abonado"),
                }
                if reg.get("plazo_pago") else None
            ),
            # Si su cupo esta asegurado o por confirmar, con el aviso que toca.
            "cupo": cupo,
            # Dada de baja por falta de pago (`services/bajas.py`): el perfil
            # lo dice y lleva a la pagina de volver. Solo lo que hace falta
            # pintar; quien la dio y el motivo se quedan en el panel.
            "baja": (
                {
                    "mensaje": bajas.MENSAJE_BAJA,
                    "solicitud_estado": ((reg.get("baja") or {}).get("solicitud") or {}).get("estado"),
                    "solicitud_fecha": ((reg.get("baja") or {}).get("solicitud") or {}).get("fecha_pago"),
                }
                if bajas.de_baja(reg) else None
            ),
            "edit_token": edit_token,
            "laps_completed": reg.get("laps_completed", 0),
            "is_active": race_config.get("is_active", False) if race_config else False,
            # Transferencia de cupo (`services/transferencias.py`): si puede
            # pasarle su cupo a otra persona y, si este cupo le llego asi, de quien.
            "puede_transferir": transferencias.impedimento_para_transferir(reg, race_config) is None,
            "transferido_de": (
                {"nombre": reg["transferido_de"].get("nombre") or reg["transferido_de"].get("email")}
                if reg.get("transferido_de") else None
            ),
        })
    
    # Sort by race date, active races first
    result.sort(key=lambda x: (not x["is_active"], x.get("race_date") or ""))

    # Si este atleta puede inscribirse hoy en la carrera que publica el sitio:
    # con el boton encendido, o por una excepcion de la organizacion con el
    # boton apagado (`services/inscripcion_excepciones.py`). La web y la app
    # deciden con esto si ensenan «Inscribirme» o «Próximamente».
    publica = await carreras.carrera_publica(database)
    correo_atleta = (athlete or {}).get("email")
    inscripcion = await inscripcion_excepciones.estado_para(database, publica, correo_atleta)
    # Y las demas carreras en las que la organizacion le habilito la
    # inscripcion (Atletas -> Inscripcion Extemporanea): una tarjeta por
    # carrera en la web. La app instalada no las conoce todavia.
    otras = await inscripcion_excepciones.otras_habilitadas(
        database, correo_atleta, excluir=(publica or {}).get("code")
    )

    return {
        "races": result,
        "inscripcion": inscripcion,
        "inscripciones_habilitadas": otras,
        "transferencias": transferidas,
        "aviso_transferencia": transferencias.AVISO,
    }


@router.post("/register-race")
async def register_for_race(data: RaceRegistrationRequest, authorization: str = Header(None)):
    """Register athlete for a race"""
    from server import db as database
    from bson import ObjectId
    
    payload = await get_current_athlete(authorization)
    athlete_id = payload["athlete_id"]
    
    # Get athlete info
    athlete = await database.athletes.find_one({"_id": ObjectId(athlete_id)})
    if not athlete:
        raise HTTPException(status_code=404, detail="Perfil no encontrado")
    
    # Check race exists
    race = await database.race_configurations.find_one({"code": data.race_code})
    if not race:
        raise HTTPException(status_code=404, detail="Carrera no encontrada")

    # Con el boton de inscripcion apagado solo entra quien tenga la excepcion
    # (`services/inscripcion_excepciones.py`). La regla la impone aqui el
    # backend; la web y la app solo pintan lo que `my-races` les dice.
    await inscripcion_excepciones.exigir_habilitada(database, race, athlete["email"])

    # Check if already registered
    existing = await database.registrations.find_one({
        "race_code": data.race_code,
        "$or": [
            {"athlete_id": athlete_id},
            {"email": athlete["email"]}
        ]
    })
    if existing and bajas.de_baja(existing):
        raise HTTPException(
            status_code=400,
            detail="Tu inscripción a esta carrera quedó dada de baja. Si vas a participar, "
                   "solicita volver desde el enlace que recibiste por correo.",
        )
    if existing:
        raise HTTPException(status_code=400, detail="Ya estás inscrito en esta carrera")

    # Si otro atleta le transfirio su cupo, entra con el: con su pago y su
    # dorsal, sin lista de espera y sin pedirle pago por lo ya pagado
    # (`services/transferencias.py`).
    transferido = await transferencias.reclamar(database, data.race_code, athlete["email"])

    # Get next BIB number
    last_reg = await database.registrations.find_one(
        {"race_code": data.race_code},
        sort=[("bib", -1)]
    )
    next_bib = 1
    if last_reg and last_reg.get("bib"):
        try:
            next_bib = int(last_reg["bib"]) + 1
        except:
            next_bib = 1
    
    # Los cupos se aseguran pagando, no inscribiendose (`services/cupos.py`):
    # mientras quede alguno que nadie haya asegurado ni tenga en revision, la
    # inscripcion nueva entra directa y puede pagar. Solo va a lista de espera
    # cuando ya no queda ninguno.
    estado_cupos = await cupos.resumen(database, data.race_code, race)
    is_waitlist = estado_cupos["para_pagar"] <= 0 and not transferido
    reg_status = "waitlist" if is_waitlist else "registered"

    # Create registration with profile data + event-specific fields
    registration_doc = {
        "athlete_id": athlete_id,
        "race_code": data.race_code,
        "email": athlete["email"],
        "nombre": athlete["nombre"],
        "apellidos": athlete["apellidos"],
        "fecha_nacimiento": athlete.get("fecha_nacimiento"),
        "sexo": athlete.get("sexo") or athlete.get("genero"),
        "nacionalidad": athlete.get("nacionalidad") or athlete.get("pais"),
        "telefono": athlete.get("telefono"),
        "ciudad_residencia": athlete.get("ciudad_residencia") or athlete.get("ciudad"),
        "tipo_sangre": athlete.get("tipo_sangre"),
        "condicion_medica": athlete.get("condicion_medica"),
        "condicion_medica_detalle": athlete.get("condicion_medica_detalle"),
        "alergias": athlete.get("alergias"),
        "alergias_detalle": athlete.get("alergias_detalle"),
        "contacto_emergencia_nombre": athlete.get("contacto_emergencia_nombre"),
        "contacto_emergencia_relacion": athlete.get("contacto_emergencia_relacion"),
        "contacto_emergencia_telefono": athlete.get("contacto_emergencia_telefono"),
        "talla_camiseta": athlete.get("talla_camiseta"),
        "personalizacion_camiseta": athlete.get("personalizacion_camiseta"),
        "como_se_entero": athlete.get("como_se_entero"),
        "photo_url": athlete.get("photo_url"),
        # Event-specific fields
        "motivacion": data.motivacion,
        "anos_experiencia": data.anos_experiencia,
        "maxima_distancia_km": data.maxima_distancia_km,
        "vueltas_aspiradas": data.vueltas_aspiradas,
        "tiene_carpa": data.tiene_carpa,
        "hospedaje": data.hospedaje,
        "acompanantes": data.acompanantes,
        # Registration metadata
        "edit_token": secrets.token_urlsafe(32),
        "bib": str(next_bib).zfill(3),
        "status": reg_status,
        "payment_status": "pending",
        "laps_completed": 0,
        "created_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc)
    }
    if transferido:
        registration_doc.update(transferido["campos"])

    nueva = await database.registrations.insert_one(registration_doc)

    if transferido:
        await transferencias.anotar_destino(database, transferido["origen"], nueva.inserted_id)
        import asyncio as _asyncio
        _asyncio.create_task(_avisar_inscripcion_por_transferencia(
            database, race, registration_doc, transferido["origen"]
        ))
        return {
            "success": True,
            "message": "Inscripción confirmada con el cupo que te transfirieron",
            "waitlisted": False,
            "transferido": True,
            "bib": registration_doc.get("bib"),
        }

    # Send confirmation email using existing template (or waitlist template if capacity reached)
    try:
        from services.template_email_service import send_email_with_template, build_race_data, build_athlete_data
        race_config = await database.race_configurations.find_one({"code": data.race_code})
        merge_data = {
            **build_race_data(race_config),
            **build_athlete_data(registration_doc, edit_token=registration_doc["edit_token"]),
        }

        if is_waitlist:
            # Waitlist: no payment timeline, just notify the athlete is on the waitlist
            await send_email_with_template(
                db=database,
                template_id="athlete_waitlist_confirmation",
                to_email=athlete["email"],
                data=merge_data
            )
        else:
            # Inscribirse ya no confirma nada: el cupo se asegura al verificar
            # la transferencia. El correo lleva la cuenta y el enlace para
            # subir el comprobante, que quien paga primero se queda el cupo.
            from services import correo_inscripcion

            merge_data["proximos_pasos"] = correo_inscripcion.bloque_de_pago(
                race_config, registration_doc["edit_token"]
            )
            await send_email_with_template(
                db=database,
                template_id="athlete_registration_pending_payment",
                to_email=athlete["email"],
                data=merge_data
            )
    except Exception as e:
        print(f"Error sending confirmation email: {e}")

    # Aviso al telefono, aparte del correo. Con create_task porque un fallo de
    # red hacia Firebase no puede tumbar una inscripcion ya guardada.
    import asyncio as _asyncio
    from routes.push import avisar_atleta
    _asyncio.create_task(avisar_atleta(
        database,
        athlete["email"],
        "Ya estás en lista de espera" if is_waitlist else "Inscripción recibida",
        (f"Te apuntamos a {(race or {}).get('name') or data.race_code}. Te avisamos en cuanto se libere un cupo."
         if is_waitlist else
         f"Estás inscrito en {(race or {}).get('name') or data.race_code}. Queda confirmada cuando verifiquemos tu pago: los cupos se aseguran por orden de pago."),
        {"tipo": "inscripcion"},
    ))

    return {
        "success": True,
        "message": "Inscripción en lista de espera" if is_waitlist else "Inscripción realizada",
        "waitlisted": is_waitlist,
        "bib": registration_doc["bib"]
    }



# ==================== TRANSFERENCIA DE CUPO ====================
#
# Quien tiene el cupo asegurado se lo pasa a otra persona por su correo
# (`services/transferencias.py`). Su inscripcion queda cancelada y la otra
# entra con el cupo, el dorsal y lo pagado.


class TransferenciaCupoRequest(BaseModel):
    email: str
    # El perfil enseña antes el aviso (`transferencias.AVISO`); sin esto en
    # true no se hace nada, para que nadie la dispare sin haberlo leido.
    confirmo: bool = False


async def _mi_inscripcion(database, registration_id: str, payload: dict) -> dict:
    """La inscripcion, si es de quien llama. 404 si no existe, 403 si no es suya."""
    from bson import ObjectId

    try:
        reg = await database.registrations.find_one({"_id": ObjectId(registration_id)})
    except Exception:
        reg = None
    if not reg:
        raise HTTPException(status_code=404, detail="Inscripción no encontrada")
    perfil = await database.athletes.find_one({"_id": ObjectId(payload["athlete_id"])}, {"email": 1})
    correo = inscripcion_excepciones.normalizar((perfil or {}).get("email"))
    if reg.get("athlete_id") != payload["athlete_id"] and \
            inscripcion_excepciones.normalizar(reg.get("email")) != correo:
        raise HTTPException(status_code=403, detail="No autorizado")
    return reg


async def _enviar(database, plantilla: str, correo: str, registro: dict, carrera, extra: dict) -> None:
    from services.template_email_service import (
        send_email_with_template, build_race_data, build_athlete_data
    )
    await send_email_with_template(
        db=database,
        template_id=plantilla,
        to_email=correo,
        data={**build_race_data(carrera), **build_athlete_data(registro), **extra},
    )


async def _avisar_transferencia(database, origen: dict, carrera: dict, resultado: dict) -> None:
    """Correo y push a las dos personas. Nunca deshace la transferencia."""
    from routes.push import avisar_atleta
    from services import correo_transferencia

    correo_destino = resultado["email"]
    nombre_origen = transferencias.nombre_de(origen) or origen.get("email")
    destino = await database.registrations.find_one(
        {"race_code": origen["race_code"], "email": correo_destino}, sort=[("created_at", -1)]
    )
    nombre_destino = (transferencias.nombre_de(destino) if destino else "") or correo_destino
    costo = float((carrera or {}).get("registration_cost") or 0)
    nombre_carrera = (carrera or {}).get("name") or origen["race_code"]

    try:
        await _enviar(database, "cupo_transferido_origen", origen.get("email"), origen, carrera, {
            "transferencia_destino": nombre_destino,
            "transferencia_detalle": correo_transferencia.detalle_para_el_origen(resultado["estado"]),
        })
    except Exception as e:
        print(f"Error enviando cupo_transferido_origen a {origen.get('email')}: {e}")
    try:
        await _enviar(database, "cupo_transferido_destino", correo_destino, destino or {"email": correo_destino}, carrera, {
            "transferencia_origen": nombre_origen,
            "transferencia_detalle": correo_transferencia.detalle_para_el_destino(
                resultado["estado"], resultado["tiene_perfil"], correo_destino,
                transferencias.cupo_de(origen), costo, origen.get("bib"),
            ),
        })
    except Exception as e:
        print(f"Error enviando cupo_transferido_destino a {correo_destino}: {e}")

    await avisar_atleta(
        database, origen.get("email"), "Transferiste tu cupo",
        f"Tu cupo en {nombre_carrera} pasa a {nombre_destino}.", {"tipo": "transferencia"},
    )
    await avisar_atleta(
        database, correo_destino, "Te transfirieron un cupo",
        (f"{nombre_origen} te transfirió su cupo en {nombre_carrera}."
         + ("" if resultado["estado"] == transferencias.APLICADA else " Inscríbete desde tu perfil.")),
        {"tipo": "transferencia"},
    )


async def _avisar_inscripcion_por_transferencia(database, carrera, registro: dict, origen: dict) -> None:
    from routes.push import avisar_atleta
    from services import correo_transferencia

    nombre_origen = transferencias.nombre_de(origen) or origen.get("email")
    costo = float((carrera or {}).get("registration_cost") or 0)
    nombre_carrera = (carrera or {}).get("name") or registro.get("race_code")
    try:
        await _enviar(database, "inscripcion_por_transferencia", registro.get("email"), registro, carrera, {
            "transferencia_origen": nombre_origen,
            "transferencia_detalle": correo_transferencia.lo_que_viene_con_el_cupo(registro, costo),
        })
    except Exception as e:
        print(f"Error enviando inscripcion_por_transferencia a {registro.get('email')}: {e}")
    await avisar_atleta(
        database, origen.get("email"), "Se inscribió con tu cupo",
        f"{transferencias.nombre_de(registro) or registro.get('email')} ya está inscrito en {nombre_carrera} con tu cupo.",
        {"tipo": "transferencia"},
    )


@router.post("/transferir-cupo/{registration_id}")
async def transferir_cupo(
    registration_id: str, datos: TransferenciaCupoRequest, authorization: str = Header(None)
):
    """Transfiere el cupo de esta inscripcion al correo indicado."""
    from server import db as database
    import asyncio as _asyncio

    payload = await get_current_athlete(authorization)
    reg = await _mi_inscripcion(database, registration_id, payload)
    if not datos.confirmo:
        raise HTTPException(status_code=400, detail=transferencias.AVISO)
    carrera = await database.race_configurations.find_one({"code": reg.get("race_code")})
    resultado = await transferencias.transferir(database, reg, carrera, datos.email)
    _asyncio.create_task(_avisar_transferencia(database, reg, carrera, resultado))

    if resultado["estado"] == transferencias.APLICADA:
        mensaje = f"Cupo transferido: {resultado['email']} ya tiene tu cupo."
    elif resultado["tiene_perfil"]:
        mensaje = (f"Cupo transferido. Le avisamos a {resultado['email']}: en cuanto se inscriba "
                   "desde su perfil, el cupo es suyo.")
    else:
        mensaje = (f"Cupo transferido. Le avisamos a {resultado['email']}: tiene que crear su perfil "
                   "con ese correo e inscribirse para quedarse con el cupo.")
    return {"success": True, "message": mensaje, **resultado}


@router.delete("/transferir-cupo/{registration_id}")
async def anular_transferencia_de_cupo(registration_id: str, authorization: str = Header(None)):
    """Anula una transferencia que la otra persona aun no ha reclamado."""
    from server import db as database

    payload = await get_current_athlete(authorization)
    reg = await _mi_inscripcion(database, registration_id, payload)
    await transferencias.anular(database, reg)
    return {"success": True, "message": "Transferencia anulada: tu inscripción vuelve a estar como estaba."}


@router.delete("/cancel-race/{registration_id}")
async def cancel_race_registration(registration_id: str, authorization: str = Header(None)):
    """Cancel a race registration (only if no payment receipt uploaded)"""
    from server import db as database
    from bson import ObjectId
    
    payload = await get_current_athlete(authorization)
    athlete_id = payload["athlete_id"]
    
    try:
        reg = await database.registrations.find_one({"_id": ObjectId(registration_id)})
    except:
        raise HTTPException(status_code=404, detail="Inscripcion no encontrada")
    
    if not reg:
        raise HTTPException(status_code=404, detail="Inscripcion no encontrada")
    
    # Verify ownership
    if reg.get("athlete_id") != athlete_id and reg.get("email") != payload.get("email"):
        raise HTTPException(status_code=403, detail="No autorizado")
    
    # Un cupo transferido se anula desde «Cupo transferido», no se borra.
    if reg.get("transferencia"):
        raise HTTPException(status_code=400, detail="Esta inscripción transfirió su cupo")

    # Cannot cancel if payment receipt already uploaded
    if reg.get("payment_receipt"):
        raise HTTPException(status_code=400, detail="No puedes cancelar una inscripcion con comprobante de pago cargado")
    
    # Cannot cancel if already in race (active, retired, winner)
    if reg.get("status") in ["active", "retired", "winner"]:
        raise HTTPException(status_code=400, detail="No puedes cancelar una inscripcion en curso o finalizada")
    
    await database.registrations.delete_one({"_id": ObjectId(registration_id)})
    
    return {"success": True, "message": "Inscripcion cancelada exitosamente"}



# ==================== CHEER MESSAGES ====================


@router.get("/my-messages")
async def get_my_cheer_messages(authorization: str = Header(None), race_code: str = None):
    """Get all cheer messages for an athlete across all races"""
    from server import db as database
    from bson import ObjectId
    
    payload = await get_current_athlete(authorization)
    athlete_id = payload["athlete_id"]
    
    athlete = await database.athletes.find_one({"_id": ObjectId(athlete_id)})
    if not athlete:
        raise HTTPException(status_code=404, detail="Perfil no encontrado")
    
    # Collect all BIBs per race_code
    bib_map = {}  # {race_code: [bibs]}
    
    # From current registrations
    registrations = await database.registrations.find({
        "$or": [{"athlete_id": athlete_id}, {"email": athlete["email"]}]
    }).to_list(100)
    for reg in registrations:
        rc = reg.get("race_code", "")
        bib = reg.get("bib")
        if bib:
            bib_map.setdefault(rc, set()).add(bib)
    
    # From claimed results (participants + archived_participants)
    claimed_ids = athlete.get("claimed_results", [])
    if claimed_ids:
        try:
            object_ids = [ObjectId(cid) for cid in claimed_ids]
            for coll_name in ["participants", "archived_participants"]:
                docs = await database[coll_name].find({"_id": {"$in": object_ids}}).to_list(100)
                for doc in docs:
                    rc = doc.get("race_code", "BYSD-2026")
                    bib = doc.get("bib")
                    if bib:
                        bib_map.setdefault(rc, set()).add(bib)
        except:
            pass
    
    if not bib_map:
        return {"messages": [], "races": []}
    
    # Determine which races are archived vs current
    all_messages = []
    race_labels = {}
    
    for rc, bibs in bib_map.items():
        bib_list = list(bibs)
        # Normalize BIBs: include both padded, unpadded, and integer versions
        expanded_bibs = set()
        for b in bib_list:
            b_str = str(b)
            expanded_bibs.add(b_str)
            stripped = b_str.lstrip("0") or "0"
            expanded_bibs.add(stripped)
            expanded_bibs.add(stripped.zfill(3))
        bib_list = list(expanded_bibs)
        # Also include integer versions for MongoDB type-mismatch
        int_bibs = []
        for b in bib_list:
            try:
                int_bibs.append(int(b))
            except:
                pass
        combined_bibs = bib_list + int_bibs
        bib_query = {"athlete_bib": {"$in": combined_bibs}}
        if race_code and race_code != rc:
            continue
        
        is_archived = "2026" in rc
        messages = []
        
        if is_archived:
            # For 2026 race: query BOTH collections to handle prod/preview differences
            # 1) archived_cheer_messages (preview may store them here)
            arch_msgs = await database.archived_cheer_messages.find(
                {**bib_query, "deleted_by_athlete": {"$ne": True}}
            ).sort("created_at", -1).to_list(500)
            messages.extend(arch_msgs)
            logging.info(f"Cheer archived query for {rc}: found={len(arch_msgs)}")
            
            # 2) cheer_messages: legacy messages without race_code (production)
            legacy_query = {
                "athlete_bib": {"$in": combined_bibs},
                "$or": [
                    {"race_code": {"$exists": False}},
                    {"race_code": None},
                    {"race_code": ""},
                    {"race_code": rc}
                ]
            }
            legacy_msgs = await database.cheer_messages.find(
                {**legacy_query, "deleted_by_athlete": {"$ne": True}}
            ).sort("created_at", -1).to_list(500)
            messages.extend(legacy_msgs)
            logging.info(f"Cheer legacy query for {rc}: found={len(legacy_msgs)}")
        else:
            # For current races: only cheer_messages with matching race_code
            query = {**bib_query, "race_code": rc, "deleted_by_athlete": {"$ne": True}}
            messages = await database.cheer_messages.find(query).sort("created_at", -1).to_list(500)
        
        # Deduplicate by message content + fan_name + created_at
        seen = set()
        unique_messages = []
        for msg in messages:
            key = (msg.get("fan_name", ""), msg.get("message", ""), str(msg.get("created_at", "")))
            if key not in seen:
                seen.add(key)
                unique_messages.append(msg)
        messages = unique_messages
        
        logging.info(f"Cheer messages for {rc}: bib_map={list(bibs)}, total_unique={len(messages)}")
        
        # Get race name - try multiple collections and field names
        race_config = None
        for coll_name in ["race_configurations", "race_config"]:
            for field in ["code", "race_code"]:
                race_config = await database[coll_name].find_one({field: rc})
                if race_config:
                    break
            if race_config:
                break
        race_name = rc
        if race_config:
            race_name = race_config.get("name") or race_config.get("race_name") or rc
        race_labels[rc] = race_name
        
        for msg in messages:
            all_messages.append({
                # El identificador es lo que permite responder desde el perfil
                "id": str(msg["_id"]),
                "athlete_bib": msg.get("athlete_bib"),
                "fan_name": msg.get("fan_name", "Anonimo"),
                "message": msg.get("message", ""),
                "race_code": rc,
                "race_name": race_name,
                "created_at": msg.get("created_at").isoformat() if msg.get("created_at") else None,
                "reply": msg.get("athlete_reply"),
                "replied_at": msg.get("athlete_reply_at").isoformat() if msg.get("athlete_reply_at") else None,
            })
    
    # Sort all by date descending
    all_messages.sort(key=lambda x: x.get("created_at") or "", reverse=True)
    
    races = [{"code": k, "name": v} for k, v in race_labels.items()]
    
    return {"messages": all_messages, "races": races}



class RespuestaMensaje(BaseModel):
    reply: str


MAX_RESPUESTA = 280


async def _dorsales_del_atleta(database, athlete_id: str, athlete: dict) -> set:
    """Todas las formas del dorsal con las que puede aparecer este corredor.

    Sirve para comprobar que un mensaje va dirigido a el antes de dejarle
    responderlo: sin esto, con el identificador de otro mensaje se podria
    contestar en nombre de cualquiera.
    """
    from bson import ObjectId

    dorsales = set()

    registros = await database.registrations.find(
        {"$or": [{"athlete_id": athlete_id}, {"email": athlete.get("email")}]},
        {"bib": 1},
    ).to_list(100)
    for reg in registros:
        if reg.get("bib"):
            dorsales.add(reg["bib"])

    # Resultados de anos anteriores que el corredor reclamo como suyos
    reclamados = athlete.get("claimed_results") or []
    if reclamados:
        try:
            ids = [ObjectId(c) for c in reclamados]
            for coleccion in ("participants", "archived_participants"):
                async for doc in database[coleccion].find({"_id": {"$in": ids}}, {"bib": 1}):
                    if doc.get("bib"):
                        dorsales.add(doc["bib"])
        except Exception:
            pass

    # El dorsal se guarda como "042", "42" o 42 segun de donde venga
    formas = set()
    for b in dorsales:
        texto = str(b)
        formas.add(texto)
        sin_ceros = texto.lstrip("0") or "0"
        formas.add(sin_ceros)
        formas.add(sin_ceros.zfill(3))
        if sin_ceros.isdigit():
            formas.add(int(sin_ceros))
    return formas


@router.post("/my-messages/{cheer_id}/reply")
async def responder_mensaje_de_animo(
    cheer_id: str,
    datos: RespuestaMensaje,
    authorization: str = Header(None),
):
    """El corredor contesta un mensaje de apoyo que le escribieron.

    La respuesta se guarda junto al mensaje y sale tambien en el muro publico:
    quien se molesto en escribir merece ver que le contestaron, y ahi es donde
    lo va a buscar.
    """
    from server import db as database
    from bson import ObjectId
    from bson.errors import InvalidId

    payload = await get_current_athlete(authorization)
    athlete_id = payload["athlete_id"]

    athlete = await database.athletes.find_one({"_id": ObjectId(athlete_id)})
    if not athlete:
        raise HTTPException(status_code=404, detail="Perfil no encontrado")

    respuesta = (datos.reply or "").strip()
    if len(respuesta) > MAX_RESPUESTA:
        raise HTTPException(
            status_code=400,
            detail=f"La respuesta no puede exceder {MAX_RESPUESTA} caracteres",
        )

    try:
        oid = ObjectId(cheer_id)
    except (InvalidId, TypeError):
        raise HTTPException(status_code=404, detail="Mensaje no encontrado")

    dorsales = await _dorsales_del_atleta(database, athlete_id, athlete)

    for coleccion in (database.cheer_messages, database.archived_cheer_messages):
        mensaje = await coleccion.find_one({"_id": oid}, {"athlete_bib": 1})
        if not mensaje:
            continue
        if mensaje.get("athlete_bib") not in dorsales:
            raise HTTPException(status_code=403, detail="Ese mensaje no es tuyo")

        if respuesta:
            cambio = {"$set": {
                "athlete_reply": respuesta,
                "athlete_reply_at": datetime.now(timezone.utc),
            }}
        else:
            # Respuesta vacia: se borra, que es como se desdice uno
            cambio = {"$unset": {"athlete_reply": "", "athlete_reply_at": ""}}
        await coleccion.update_one({"_id": oid}, cambio)
        return {"success": True, "reply": respuesta or None}

    raise HTTPException(status_code=404, detail="Mensaje no encontrado")


@router.delete("/my-messages/{cheer_id}")
async def borrar_mensaje_de_animo(cheer_id: str, authorization: str = Header(None)):
    """El corredor quita de su muro un mensaje que le escribieron.

    Se marca como borrado en vez de eliminarlo: lo normal es que se borre por
    ofensivo, y entonces la organizacion necesita poder verlo. Deja de salir en
    su perfil, en el muro publico, en el conteo y en la tabla de mas animados.
    """
    from server import db as database
    from bson import ObjectId
    from bson.errors import InvalidId

    payload = await get_current_athlete(authorization)
    athlete_id = payload["athlete_id"]

    athlete = await database.athletes.find_one({"_id": ObjectId(athlete_id)})
    if not athlete:
        raise HTTPException(status_code=404, detail="Perfil no encontrado")

    try:
        oid = ObjectId(cheer_id)
    except (InvalidId, TypeError):
        raise HTTPException(status_code=404, detail="Mensaje no encontrado")

    dorsales = await _dorsales_del_atleta(database, athlete_id, athlete)

    for coleccion in (database.cheer_messages, database.archived_cheer_messages):
        mensaje = await coleccion.find_one({"_id": oid}, {"athlete_bib": 1})
        if not mensaje:
            continue
        if mensaje.get("athlete_bib") not in dorsales:
            raise HTTPException(status_code=403, detail="Ese mensaje no es tuyo")
        await coleccion.update_one(
            {"_id": oid},
            {"$set": {
                "deleted_by_athlete": True,
                "deleted_by_athlete_at": datetime.now(timezone.utc),
            }},
        )
        return {"success": True}

    raise HTTPException(status_code=404, detail="Mensaje no encontrado")


# ==================== HISTORICAL RESULTS / CLAIM ====================

@router.get("/search-2026-results")
async def search_2026_results(q: str, authorization: str = Header(None)):
    """Search 2026 race results by name or BIB"""
    from server import db as database
    
    # Verify athlete is logged in
    await get_current_athlete(authorization)
    
    if not q or len(q) < 2:
        return {"results": []}
    
    search_query = {
        "$or": [
            {"nombre": {"$regex": q, "$options": "i"}},
            {"apellidos": {"$regex": q, "$options": "i"}},
            {"bib": {"$regex": q, "$options": "i"}}
        ]
    }
    
    formatted = []
    
    # Search in archived_participants (BYSD-2026 data)
    archived = await database.archived_participants.find(
        {**search_query, "race_code": {"$regex": "2026", "$options": "i"}},
        {"_id": 1, "bib": 1, "nombre": 1, "apellidos": 1, "laps_completed": 1, 
         "status": 1, "race_code": 1, "claimed_by": 1}
    ).to_list(20)
    
    for r in archived:
        formatted.append({
            "id": str(r["_id"]),
            "source": "archived",
            "bib": r.get("bib"),
            "nombre": r.get("nombre"),
            "apellidos": r.get("apellidos"),
            "laps_completed": r.get("laps_completed", 0),
            "status": r.get("status"),
            "race_code": r.get("race_code", "BYSD-2026"),
            "already_claimed": r.get("claimed_by") is not None
        })
    
    # Also search in participants collection (legacy 2026)
    if len(formatted) < 20:
        legacy = await database.participants.find(
            search_query,
            {"_id": 1, "bib": 1, "nombre": 1, "apellidos": 1, "laps_completed": 1, 
             "status": 1, "claimed_by": 1}
        ).to_list(20 - len(formatted))
        
        # Avoid duplicates by BIB
        existing_bibs = {r["bib"] for r in formatted}
        for r in legacy:
            if r.get("bib") not in existing_bibs:
                formatted.append({
                    "id": str(r["_id"]),
                    "source": "participants",
                    "bib": r.get("bib"),
                    "nombre": r.get("nombre"),
                    "apellidos": r.get("apellidos"),
                    "laps_completed": r.get("laps_completed", 0),
                    "status": r.get("status"),
                    "race_code": "BYSD-2026",
                    "already_claimed": r.get("claimed_by") is not None
                })
    
    # Also search in registrations with 2026 race_code
    if len(formatted) < 20:
        reg_query = {
            "race_code": {"$regex": "2026", "$options": "i"},
            **search_query
        }
        reg_results = await database.registrations.find(
            reg_query,
            {"_id": 1, "bib": 1, "nombre": 1, "apellidos": 1, "laps_completed": 1, 
             "status": 1, "race_code": 1, "claimed_by": 1}
        ).to_list(20 - len(formatted))
        
        existing_bibs = {r["bib"] for r in formatted}
        for r in reg_results:
            if r.get("bib") not in existing_bibs:
                formatted.append({
                    "id": str(r["_id"]),
                    "source": "registrations",
                    "bib": r.get("bib"),
                    "nombre": r.get("nombre"),
                    "apellidos": r.get("apellidos"),
                    "laps_completed": r.get("laps_completed", 0),
                    "status": r.get("status"),
                    "race_code": r.get("race_code"),
                    "already_claimed": r.get("claimed_by") is not None
                })
    
    return {"results": formatted}


@router.post("/claim-result")
async def claim_result(data: ConfirmClaimRequest, authorization: str = Header(None)):
    """Claim a historical result"""
    from server import db as database
    from bson import ObjectId
    
    payload = await get_current_athlete(authorization)
    athlete_id = payload["athlete_id"]
    
    # Try to find the result in multiple collections
    result = None
    collection_name = None
    
    try:
        obj_id = ObjectId(data.result_id)
    except:
        raise HTTPException(status_code=404, detail="Resultado no encontrado")
    
    # Check archived_participants first
    result = await database.archived_participants.find_one({"_id": obj_id})
    if result:
        collection_name = "archived_participants"
    
    # Then check participants
    if not result:
        result = await database.participants.find_one({"_id": obj_id})
        if result:
            collection_name = "participants"
    
    # Then check registrations
    if not result:
        result = await database.registrations.find_one({"_id": obj_id})
        if result:
            collection_name = "registrations"
    
    if not result:
        raise HTTPException(status_code=404, detail="Resultado no encontrado")
    
    # Check if already claimed
    if result.get("claimed_by"):
        raise HTTPException(status_code=400, detail="Este resultado ya fue reclamado")
    
    # Prevent claiming more than one result from the same race (BYSD-2026)
    result_race = result.get("race_code", "BYSD-2026")
    athlete = await database.athletes.find_one({"_id": ObjectId(athlete_id)})
    existing_claims = athlete.get("claimed_results", []) if athlete else []
    if existing_claims:
        existing_oids = []
        for cid in existing_claims:
            try:
                existing_oids.append(ObjectId(cid))
            except:
                pass
        if existing_oids:
            for coll in ["archived_participants", "participants"]:
                already = await database[coll].find_one({
                    "_id": {"$in": existing_oids},
                    "race_code": result_race
                })
                if not already and "2026" in result_race:
                    # Legacy records may not have race_code field
                    already = await database[coll].find_one({
                        "_id": {"$in": existing_oids},
                        "race_code": {"$exists": False}
                    })
                if already:
                    raise HTTPException(
                        status_code=400,
                        detail="Ya tienes un resultado reclamado de esta carrera"
                    )
    
    # Mark as claimed in the source collection
    await database[collection_name].update_one(
        {"_id": obj_id},
        {"$set": {"claimed_by": athlete_id}}
    )
    
    # Add to athlete's claimed results
    await database.athletes.update_one(
        {"_id": ObjectId(athlete_id)},
        {"$addToSet": {"claimed_results": data.result_id}}
    )
    
    return {
        "success": True,
        "message": "Resultado reclamado exitosamente",
        "result": {
            "bib": result.get("bib"),
            "laps_completed": result.get("laps_completed"),
            "race_code": result.get("race_code", "BYSD-2026")
        }
    }


@router.post("/unclaim-result")
async def unclaim_result(data: ConfirmClaimRequest, authorization: str = Header(None)):
    """Unclaim a previously claimed historical result"""
    from server import db as database
    from bson import ObjectId

    payload = await get_current_athlete(authorization)
    athlete_id = payload["athlete_id"]

    try:
        obj_id = ObjectId(data.result_id)
    except Exception:
        raise HTTPException(status_code=404, detail="Resultado no encontrado")

    # Find the result in any collection
    for col_name in ["archived_participants", "participants", "registrations"]:
        doc = await database[col_name].find_one({"_id": obj_id})
        if doc:
            if doc.get("claimed_by") != athlete_id:
                raise HTTPException(status_code=403, detail="No puedes desvincular este resultado")
            await database[col_name].update_one({"_id": obj_id}, {"$unset": {"claimed_by": ""}})
            break
    else:
        raise HTTPException(status_code=404, detail="Resultado no encontrado")

    # Remove from athlete's claimed_results
    await database.athletes.update_one(
        {"_id": ObjectId(athlete_id)},
        {"$pull": {"claimed_results": data.result_id}}
    )

    return {"success": True, "message": "Resultado desvinculado"}



@router.get("/race-history")
async def get_race_history(authorization: str = Header(None)):
    """Get athlete's race history including claimed results with rankings"""
    from server import db as database
    from bson import ObjectId
    from pathlib import Path
    
    CERTIFICATES_DIR = Path(__file__).parent.parent / "static" / "certificates" / "individual"
    
    payload = await get_current_athlete(authorization)
    athlete_id = payload["athlete_id"]
    
    # Get athlete
    athlete = await database.athletes.find_one({"_id": ObjectId(athlete_id)})
    if not athlete:
        raise HTTPException(status_code=404, detail="Perfil no encontrado")
    
    athlete_sexo = (athlete.get("sexo") or "").strip().lower()
    
    # Get own registrations with completed status
    own_registrations = await database.registrations.find({
        "$or": [
            {"athlete_id": athlete_id},
            {"email": athlete["email"]}
        ],
        "status": {"$in": ["retired", "winner", "finished", "dns", "active"]}
    }).to_list(100)
    
    # Get claimed historical results from all collections
    claimed_ids = athlete.get("claimed_results", [])
    claimed_results = []
    if claimed_ids:
        try:
            object_ids = [ObjectId(cid) for cid in claimed_ids]
            archived = await database.archived_participants.find({"_id": {"$in": object_ids}}).to_list(100)
            claimed_results.extend(archived)
            legacy = await database.participants.find({"_id": {"$in": object_ids}}).to_list(100)
            claimed_results.extend(legacy)
            reg_claimed = await database.registrations.find({"_id": {"$in": object_ids}}).to_list(100)
            claimed_results.extend(reg_claimed)
        except:
            pass
    
    # Combine and deduplicate
    all_results = own_registrations + claimed_results
    seen_ids = set()
    unique_results = []
    for r in all_results:
        rid = str(r["_id"])
        if rid not in seen_ids:
            seen_ids.add(rid)
            unique_results.append(r)
    
    # Helper: find race config by code (try multiple field names and collections)
    config_cache = {}
    async def find_race_config(race_code):
        if race_code in config_cache:
            return config_cache[race_code]
        config = None
        for coll_name in ["race_configurations", "race_config"]:
            for field in ["code", "race_code"]:
                config = await database[coll_name].find_one({field: race_code})
                if config:
                    break
            if config:
                break
        config_cache[race_code] = config
        return config
    
    # Pre-compute rankings per race_code
    ranking_cache = {}
    
    async def get_rankings(race_code):
        if race_code in ranking_cache:
            return ranking_cache[race_code]
        
        empty = ({}, 0, {}, {}, {})
        try:
            # Determine collections
            collections_to_check = ["archived_participants", "participants"] if "2026" in race_code else ["registrations"]
            
            all_participants = []
            for coll_name in collections_to_check:
                docs = await database[coll_name].find(
                    {"race_code": race_code, "status": {"$nin": ["dns", "honor"]}},
                    {"_id": 1, "bib": 1, "laps_completed": 1, "sexo": 1, "claimed_by": 1}
                ).to_list(1000)
                if not docs:
                    # Fallback: query without race_code filter
                    docs = await database[coll_name].find(
                        {"status": {"$nin": ["dns", "honor"]}},
                        {"_id": 1, "bib": 1, "laps_completed": 1, "sexo": 1, "claimed_by": 1}
                    ).to_list(1000)
                all_participants.extend(docs)
            
            # Deduplicate by BIB (same athlete may exist in multiple collections)
            seen_bibs = {}
            unique_participants = []
            for p in all_participants:
                bib = p.get("bib")
                if bib and bib not in seen_bibs:
                    seen_bibs[bib] = True
                    unique_participants.append(p)
            all_participants = unique_participants
            
            if not all_participants:
                logging.warning(f"Rankings: No participants found for {race_code}")
                ranking_cache[race_code] = empty
                return empty
            
            logging.info(f"Rankings for {race_code}: {len(all_participants)} participants found")
            
            # Dense ranking by laps_completed descending — keyed by BIB (all formats)
            all_participants.sort(key=lambda x: x.get("laps_completed", 0), reverse=True)
            
            overall_map = {}  # bib -> rank (all normalized variants)
            current_rank = 0
            prev_laps = None
            for i, p in enumerate(all_participants):
                laps = p.get("laps_completed", 0)
                bib = str(p.get("bib", ""))
                if laps != prev_laps:
                    current_rank = i + 1
                    prev_laps = laps
                # Store rank for all BIB variants
                stripped = bib.lstrip("0") or "0"
                for variant in [bib, stripped, stripped.zfill(3), stripped.zfill(2)]:
                    overall_map[variant] = current_rank
            
            total_overall = len(all_participants)
            
            # Gender rankings
            gender_groups = {}
            for p in all_participants:
                sexo = (p.get("sexo") or "").strip().lower()
                if not sexo and p.get("claimed_by"):
                    try:
                        claimed_athlete = await database.athletes.find_one(
                            {"_id": ObjectId(p["claimed_by"])}, {"sexo": 1}
                        )
                        if claimed_athlete:
                            sexo = (claimed_athlete.get("sexo") or "").strip().lower()
                    except:
                        pass
                if sexo:
                    gender_groups.setdefault(sexo, []).append(p)
            
            gender_rank_map = {}  # bib -> rank (all normalized variants)
            gender_totals = {}
            for sexo, participants in gender_groups.items():
                participants.sort(key=lambda x: x.get("laps_completed", 0), reverse=True)
                rank = 0
                prev_laps = None
                gender_totals[sexo] = len(participants)
                for i, p in enumerate(participants):
                    laps = p.get("laps_completed", 0)
                    bib = str(p.get("bib", ""))
                    if laps != prev_laps:
                        rank = i + 1
                        prev_laps = laps
                    stripped = bib.lstrip("0") or "0"
                    for variant in [bib, stripped, stripped.zfill(3), stripped.zfill(2)]:
                        gender_rank_map[variant] = rank
            
            ranking_cache[race_code] = (overall_map, total_overall, gender_rank_map, gender_totals, {})
            return ranking_cache[race_code]
        except Exception as e:
            logging.warning(f"Rankings calculation error for {race_code}: {e}")
            ranking_cache[race_code] = empty
            return empty
    
    # Format
    history = []
    for reg in unique_results:
        race_code = reg.get("race_code", "BYSD-2026")
        race_config = await find_race_config(race_code)
        reg_id = str(reg["_id"])
        
        overall_map, total_overall, gender_rank_map, gender_totals, id_to_bib = await get_rankings(race_code)
        
        # Certificate check
        bib = reg.get("bib")
        cert_available = False
        status = reg.get("status", "")
        if bib and status != "dns":
            cert_path = CERTIFICATES_DIR / f"{bib}.pdf"
            if cert_path.exists():
                cert_available = True
        
        # Lookup by BIB (handles cross-collection ID mismatch and BIB format differences)
        lookup_bib = bib
        if bib:
            # Try exact, then stripped, then padded
            if not overall_map.get(bib):
                stripped = bib.lstrip("0") or "0"
                for candidate in [stripped, stripped.zfill(3), stripped.zfill(2)]:
                    if overall_map.get(candidate):
                        lookup_bib = candidate
                        break
        
        overall_pos = overall_map.get(lookup_bib) if lookup_bib else None
        gender_pos = gender_rank_map.get(lookup_bib) if lookup_bib else None
        gender_total = gender_totals.get(athlete_sexo, 0)
        
        if not overall_pos and bib:
            logging.warning(f"Rankings: BIB={bib} NOT found in overall_map (map has {len(overall_map)} entries, sample keys: {list(overall_map.keys())[:5]})")
        
        # Resolve race name from config
        race_name = race_code
        if race_config:
            race_name = race_config.get("name") or race_config.get("race_name") or race_code
        race_date = None
        if race_config:
            race_date = race_config.get("race_date") or race_config.get("date")
        
        history.append({
            "registration_id": reg_id,
            "race_code": race_code,
            "race_name": race_name,
            "race_date": race_date,
            "bib": bib,
            "laps_completed": reg.get("laps_completed", 0),
            "total_km": reg.get("total_km", 0),
            "status": status,
            "is_claimed": reg.get("claimed_by") == athlete_id,
            "overall_position": overall_pos,
            "overall_total": total_overall,
            "gender_position": gender_pos,
            "gender_total": gender_total,
            "certificate_available": cert_available,
        })
    
    # Sort by date descending
    history.sort(key=lambda x: x.get("race_date") or "", reverse=True)
    
    return {"history": history}



# ==================== ADMIN: 2026 RESULTS MANAGEMENT ====================

@router.get("/admin/2026-results")
async def admin_get_2026_results(
    race_code: str = "BYSD-2026",
    authorization: str = Header(None),
):
    """Admin: resultados de una carrera, con quien los ha reclamado.

    Nacio para la primera edicion, cuando solo habia una: por eso el nombre y
    por eso leia las colecciones legadas sin filtrar. Ahora dice de que carrera
    los quiere. Las ediciones modernas tienen sus resultados en `registrations`,
    donde el atleta ya viene identificado por su correo y no hay nada que
    reclamar.
    """
    from server import db as database
    from bson import ObjectId

    # Verify admin token
    payload = _verify_admin_token(authorization)

    race_code = (race_code or "BYSD-2026").upper()
    results = []

    if race_code not in ("BYSD-2026",):
        registros = await database.registrations.find(
            {"race_code": race_code, "bib": {"$exists": True, "$ne": None}},
            {"nombre": 1, "apellidos": 1, "bib": 1, "laps_completed": 1, "total_km": 1,
             "status": 1, "sexo": 1, "nacionalidad": 1, "email": 1, "athlete_id": 1},
        ).sort("bib", 1).to_list(500)

        modernos = [{
            "id": str(d["_id"]),
            "collection": "registrations",
            "bib": str(d.get("bib")).zfill(3) if d.get("bib") else None,
            "nombre": d.get("nombre", ""),
            "apellidos": d.get("apellidos", ""),
            "laps_completed": d.get("laps_completed", 0),
            "status": d.get("status", ""),
            "sexo": d.get("sexo", ""),
            "nacionalidad": d.get("nacionalidad", ""),
            # En una carrera moderna el corredor se inscribio el mismo: su
            # resultado ya es suyo, no hay que vincularlo a nadie.
            "claimed_by_id": d.get("athlete_id"),
            "athlete": {"email": d.get("email"), "nombre": d.get("nombre", ""),
                        "apellidos": d.get("apellidos", "")} if d.get("email") else None,
            "claim_type": "inscripcion",
        } for d in registros]

        con_perfil = sum(1 for r in modernos if r["claimed_by_id"])
        return {
            "race_code": race_code,
            "reclamable": False,
            "results": modernos,
            "stats": {
                "total": len(modernos),
                "claimed": con_perfil,
                "unclaimed": len(modernos) - con_perfil,
            },
        }

    # Ediciones historicas: los resultados viven en las colecciones antiguas y
    # cada uno se vincula a mano con el perfil de su atleta.
    de_esta_carrera = {
        "$or": [{"race_code": race_code}, {"race_code": {"$exists": False}}]
    }

    for coll_name in ["archived_participants", "participants"]:
        docs = await database[coll_name].find(
            de_esta_carrera,
            {"nombre": 1, "apellidos": 1, "bib": 1, "laps_completed": 1,
             "status": 1, "claimed_by": 1, "sexo": 1, "nacionalidad": 1}
        ).sort("bib", 1).to_list(200)

        for doc in docs:
            claimed_by_id = doc.get("claimed_by")
            athlete_info = None
            claim_type = None

            if claimed_by_id:
                athlete = await database.athletes.find_one(
                    {"_id": ObjectId(claimed_by_id)},
                    {"_id": 0, "email": 1, "nombre": 1, "apellidos": 1}
                )
                if athlete:
                    athlete_info = athlete
                    # Determine claim type: auto or manual
                    from migrations.bib_email_2026 import EMAIL_BIB_MAP
                    bib = doc.get("bib", "")
                    mapped_email = EMAIL_BIB_MAP.get(bib, "").lower()
                    if mapped_email and athlete.get("email", "").lower() == mapped_email:
                        claim_type = "auto"
                    else:
                        claim_type = "manual"
                else:
                    athlete_info = {"email": "(perfil eliminado)", "nombre": "—", "apellidos": ""}
                    claim_type = "huerfano"

            results.append({
                "id": str(doc["_id"]),
                "collection": coll_name,
                "bib": doc.get("bib"),
                "nombre": doc.get("nombre", ""),
                "apellidos": doc.get("apellidos", ""),
                "laps_completed": doc.get("laps_completed", 0),
                "status": doc.get("status", ""),
                "sexo": doc.get("sexo", ""),
                "nacionalidad": doc.get("nacionalidad", ""),
                "claimed_by_id": claimed_by_id,
                "athlete": athlete_info,
                "claim_type": claim_type,
            })

    # Deduplicate by BIB (prefer archived_participants)
    seen_bibs = {}
    unique = []
    for r in results:
        bib = r["bib"]
        if bib not in seen_bibs or r["collection"] == "archived_participants":
            seen_bibs[bib] = len(unique)
            if bib in seen_bibs and seen_bibs[bib] < len(unique):
                unique[seen_bibs[bib]] = r
            else:
                unique.append(r)

    claimed_count = sum(1 for r in unique if r["claimed_by_id"])
    return {
        "race_code": race_code,
        "reclamable": True,
        "results": unique,
        "stats": {
            "total": len(unique),
            "claimed": claimed_count,
            "unclaimed": len(unique) - claimed_count,
        }
    }


@router.post("/admin/unclaim-2026")
async def admin_unclaim_2026(data: ConfirmClaimRequest, authorization: str = Header(None)):
    """Admin: Force-unclaim a 2026 result"""
    from server import db as database
    from bson import ObjectId

    # Verify admin token
    payload = _verify_admin_token(authorization)

    obj_id = ObjectId(data.result_id)

    # Find the participant and its current claim
    for coll_name in ["archived_participants", "participants"]:
        doc = await database[coll_name].find_one({"_id": obj_id})
        if doc:
            claimed_by = doc.get("claimed_by")
            # Remove claim from participant
            await database[coll_name].update_one(
                {"_id": obj_id}, {"$unset": {"claimed_by": ""}}
            )
            # Remove from athlete's claimed_results
            if claimed_by:
                await database.athletes.update_one(
                    {"_id": ObjectId(claimed_by)},
                    {"$pull": {"claimed_results": data.result_id}}
                )
            logging.info(f"Admin unclaimed BIB {doc.get('bib')} (was claimed by {claimed_by})")
            return {"success": True, "message": f"Resultado BIB {doc.get('bib')} desvinculado"}

    raise HTTPException(status_code=404, detail="Resultado no encontrado")



# ==================== ADMIN: ATHLETE PROFILES ====================

@router.get("/admin/athlete-profiles")
async def admin_get_athlete_profiles(authorization: str = Header(None)):
    """Admin: Get all registered athlete profiles with their race inscription status"""
    from server import db as database
    from bson import ObjectId

    _verify_admin_token(authorization)

    athletes = await database.athletes.find(
        {}, {"password_hash": 0, "verification_code": 0, "reset_code": 0,
             "verification_code_expires": 0, "reset_code_expires": 0}
    ).sort("created_at", -1).to_list(500)

    # Get all registrations to determine inscription status
    registrations = await database.registrations.find(
        {}, {"athlete_id": 1, "race_code": 1, "status": 1}
    ).to_list(1000)
    reg_by_athlete = {}
    for r in registrations:
        aid = r.get("athlete_id")
        if aid:
            reg_by_athlete.setdefault(aid, []).append({
                "race_code": r.get("race_code"),
                "status": r.get("status"),
            })

    result = []
    for a in athletes:
        aid = str(a["_id"])
        regs = reg_by_athlete.get(aid, [])
        result.append({
            "id": aid,
            "email": a.get("email", ""),
            "nombre": a.get("nombre", ""),
            "apellidos": a.get("apellidos", ""),
            "telefono": a.get("telefono", ""),
            "sexo": a.get("sexo", ""),
            "nacionalidad": a.get("nacionalidad", ""),
            "ciudad_residencia": a.get("ciudad_residencia", ""),
            "email_verified": a.get("email_verified", False),
            "created_at": a.get("created_at").isoformat() if a.get("created_at") else None,
            "claimed_results": a.get("claimed_results", []),
            "registrations": regs,
            "inscribed": len(regs) > 0,
            "talla_camiseta": a.get("talla_camiseta", ""),
            "tipo_sangre": a.get("tipo_sangre", ""),
        })

    inscribed = sum(1 for r in result if r["inscribed"])
    return {
        "athletes": result,
        "stats": {
            "total": len(result),
            "inscribed": inscribed,
            "not_inscribed": len(result) - inscribed,
            "verified": sum(1 for r in result if r["email_verified"]),
        }
    }


# ==================== ADMIN: INSCRIPCION HABILITADA A ATLETAS EN ESPECIFICO ====================
#
# Con el boton de inscripcion apagado, la organizacion deja entrar a correos
# concretos (`services/inscripcion_excepciones.py`) desde dos sitios: Atletas
# -> Perfiles, que trabaja sobre la carrera que publica el sitio y por eso no
# manda `race_code`, y Atletas -> Inscripcion Extemporanea, que elige el
# correo y la carrera y la manda. Sin `race_code` se cae en la publicada, que
# es lo que las pantallas ya desplegadas esperan.


class ExcepcionInscripcion(BaseModel):
    email: str


async def _carrera_publicada(database) -> dict:
    carrera = await carreras.carrera_publica(database)
    if not carrera:
        raise HTTPException(status_code=404, detail="No hay ninguna carrera publicada en el sitio")
    return carrera


async def _carrera_de_la_excepcion(database, race_code: Optional[str]) -> dict:
    """La carrera pedida; sin `race_code`, la publicada."""
    if race_code and race_code.strip():
        return await carreras.obtener_carrera(database, race_code.strip())
    return await _carrera_publicada(database)


@router.get("/admin/inscripcion-excepciones")
async def admin_listar_inscripcion_excepciones(
    race_code: Optional[str] = None, authorization: str = Header(None)
):
    """Los correos que pueden inscribirse en esa carrera con el boton apagado."""
    from server import db as database

    _verify_admin_token(authorization)
    carrera = await _carrera_de_la_excepcion(database, race_code)
    return {
        "race_code": carrera["code"],
        "race_name": carrera.get("name", ""),
        "abierta_a_todos": inscripcion_excepciones.abierta_a_todos(carrera),
        "excepciones": await inscripcion_excepciones.listar(database, carrera["code"]),
    }


@router.post("/admin/inscripcion-excepciones")
async def admin_habilitar_inscripcion(
    datos: ExcepcionInscripcion, race_code: Optional[str] = None, authorization: str = Header(None)
):
    """Habilita la inscripcion a un correo aunque el boton este apagado."""
    from server import db as database

    usuario = _verify_admin_token(authorization)
    carrera = await _carrera_de_la_excepcion(database, race_code)
    por = usuario.get("email") or usuario.get("username") or "panel"
    excepcion = await inscripcion_excepciones.habilitar(database, carrera["code"], datos.email, por)
    return {
        "message": f"Inscripción habilitada para {excepcion['email']}",
        "race_code": carrera["code"],
        "excepcion": excepcion,
    }


@router.delete("/admin/inscripcion-excepciones")
async def admin_retirar_inscripcion_excepcion(
    email: str, race_code: Optional[str] = None, authorization: str = Header(None)
):
    """Quita la excepcion. Si ya se inscribio, su inscripcion se queda."""
    from server import db as database

    _verify_admin_token(authorization)
    carrera = await _carrera_de_la_excepcion(database, race_code)
    # Si la excepcion la abrio una transferencia de cupo que aun no se
    # reclama, retirarla es anular la transferencia: el cupo vuelve a quien
    # lo transfirio, en vez de quedar sin duenio.
    if await transferencias.anular_hacia(database, carrera["code"], email):
        await inscripcion_excepciones.retirar(database, carrera["code"], email)
        return {"message": "Transferencia anulada: el cupo vuelve a quien lo transfirió",
                "race_code": carrera["code"]}
    if not await inscripcion_excepciones.retirar(database, carrera["code"], email):
        raise HTTPException(status_code=404, detail="Ese correo no tenía la inscripción habilitada")
    return {"message": "Excepción retirada", "race_code": carrera["code"]}


def _require_admin_permission(authorization: str, permission: str):
    payload = verify_admin_token(authorization)
    if not has_permission(payload, permission):
        raise HTTPException(status_code=403, detail="No tienes permiso para esta operacion")
    return payload


def _verify_admin_token(authorization: str):
    """Exige un token del panel con permiso sobre atletas."""
    return _require_admin_permission(authorization, "athletes")


def _verify_email_admin(authorization: str):
    """El compositor de correos masivos usa su propio permiso ("emails")."""
    return _require_admin_permission(authorization, "emails")


class AdminSetPasswordRequest(BaseModel):
    new_password: str


class AdminUpdateAthleteRequest(BaseModel):
    nombre: Optional[str] = None
    apellidos: Optional[str] = None
    telefono: Optional[str] = None
    sexo: Optional[str] = None
    nacionalidad: Optional[str] = None


@router.post("/admin/verify-account/{athlete_id}")
async def admin_verify_account(athlete_id: str, authorization: str = Header(None)):
    """Admin: Activate (verify) an athlete account."""
    from server import db as database
    from bson import ObjectId

    _verify_admin_token(authorization)

    try:
        oid = ObjectId(athlete_id)
    except Exception:
        raise HTTPException(status_code=400, detail="ID inválido")

    athlete = await database.athletes.find_one({"_id": oid})
    if not athlete:
        raise HTTPException(status_code=404, detail="Perfil no encontrado")

    await database.athletes.update_one(
        {"_id": oid},
        {"$set": {
            "email_verified": True,
            "verification_code": None,
            "verification_code_expires": None,
            "updated_at": datetime.now(timezone.utc)
        }}
    )
    from services import cuentas as servicio_cuentas
    await servicio_cuentas.sincronizar_credenciales(
        database, athlete.get("email"), email_verified=True
    )
    return {"success": True, "message": "Cuenta activada", "email_verified": True}


@router.post("/admin/set-password/{athlete_id}")
async def admin_set_password(athlete_id: str, data: AdminSetPasswordRequest, authorization: str = Header(None)):
    """Admin: Set a new password for an athlete account (also activates it)."""
    from server import db as database
    from bson import ObjectId

    _verify_admin_token(authorization)

    if len(data.new_password) < 6:
        raise HTTPException(status_code=400, detail="La contraseña debe tener al menos 6 caracteres")

    try:
        oid = ObjectId(athlete_id)
    except Exception:
        raise HTTPException(status_code=400, detail="ID inválido")

    athlete = await database.athletes.find_one({"_id": oid})
    if not athlete:
        raise HTTPException(status_code=404, detail="Perfil no encontrado")

    nuevo_hash = hash_password(data.new_password)
    await database.athletes.update_one(
        {"_id": oid},
        {"$set": {
            "password_hash": nuevo_hash,
            "email_verified": True,
            "reset_code": None,
            "reset_code_expires": None,
            "updated_at": datetime.now(timezone.utc)
        }}
    )

    from services import cuentas as servicio_cuentas
    await servicio_cuentas.sincronizar_credenciales(
        database, athlete.get("email"), password_hash=nuevo_hash, email_verified=True,
        cerrar_sesiones=True,
    )
    return {"success": True, "message": "Contraseña actualizada"}


@router.put("/admin/athlete-profile/{athlete_id}")
async def admin_update_athlete_profile(
    athlete_id: str,
    data: AdminUpdateAthleteRequest,
    authorization: str = Header(None),
):
    """Admin: Edit basic data (name, phone, sex, country) of an athlete profile."""
    from server import db as database
    from bson import ObjectId

    _verify_admin_token(authorization)

    try:
        oid = ObjectId(athlete_id)
    except Exception:
        raise HTTPException(status_code=400, detail="ID inválido")

    athlete = await database.athletes.find_one({"_id": oid})
    if not athlete:
        raise HTTPException(status_code=404, detail="Perfil no encontrado")

    update_data = {}
    for field in ("nombre", "apellidos", "telefono", "sexo", "nacionalidad"):
        value = getattr(data, field, None)
        if value is not None:
            update_data[field] = value.strip()

    if not update_data:
        raise HTTPException(status_code=400, detail="No hay datos para actualizar")

    if "nombre" in update_data and not update_data["nombre"]:
        raise HTTPException(status_code=400, detail="El nombre no puede quedar vacío")
    if "apellidos" in update_data and not update_data["apellidos"]:
        raise HTTPException(status_code=400, detail="Los apellidos no pueden quedar vacíos")
    if update_data.get("sexo") and update_data["sexo"] not in ("Masculino", "Femenino"):
        raise HTTPException(status_code=400, detail="Sexo inválido")

    update_data["updated_at"] = datetime.now(timezone.utc)
    await database.athletes.update_one({"_id": oid}, {"$set": update_data})

    return {"success": True, "message": "Perfil actualizado"}


# ==================== ADMIN: EMAIL COMPOSER ====================

class EmailRecipientFilter(BaseModel):
    filter_type: str  # 'all_athletes', 'inscribed', 'not_inscribed', 'volunteers', 'press', 'sponsors', 'activity', 'manual'
    race_code: Optional[str] = None
    manual_emails: Optional[list] = None
    reg_status: Optional[str] = None  # estado de la inscripción (solo filtro 'inscribed')
    payment: Optional[str] = None  # 'paid', 'pending', 'in_review', 'por_confirmar', 'compromiso' (solo filtro 'inscribed')
    activity_id: Optional[str] = None  # actividad concreta (solo filtro 'activity'; vacío = todas)
    media_type: Optional[str] = None  # tipo de medio (solo filtro 'press')
    sponsor_status: Optional[str] = None  # etapa del pipeline (solo filtro 'sponsors')
    sponsor_category: Optional[str] = None  # categoría de la propuesta (solo filtro 'sponsors')
    volunteer_race_code: Optional[str] = None  # carrera del voluntariado (solo filtro 'volunteers'; vacío = todas)
    volunteer_evento: Optional[str] = None  # 'carrera' o 'campeonato' (solo filtro 'volunteers'; vacío = ambos)
    volunteer_solo_asignados: Optional[bool] = False  # solo quien ya tiene algún turno asignado (filtro 'volunteers')


REG_STATUSES = {"pre_registered", "registered", "confirmed", "active", "retired", "dns", "winner"}


def _inscribed_registration_query(race_code, reg_status, payment):
    """Consulta de inscripciones activas con filtros opcionales de estado y pago."""
    query = {"race_code": race_code} if race_code else {}
    if reg_status:
        if reg_status not in REG_STATUSES:
            raise HTTPException(status_code=400, detail="Estado de inscripción inválido")
        query["status"] = reg_status
    else:
        query["status"] = {"$nin": [*bajas.INACTIVAS, "waitlist"]}
    if payment == "paid":
        query["payment_status"] = "paid"
    elif payment == "pending":
        query["payment_status"] = {"$ne": "paid"}
        query["payment_receipt.status"] = {"$ne": "pending_review"}
    elif payment == "in_review":
        query["payment_status"] = {"$ne": "paid"}
        query["payment_receipt.status"] = "pending_review"
    elif payment == "por_confirmar":
        # Con el cupo por confirmar: ni pagado, ni cortesia, ni con un abono
        # aprobado o enviado, ni con un comprobante en revision, ni con el
        # compromiso tomado. Es a quien va el aviso de «tu cupo no esta
        # garantizado» y, llegado el momento, la baja (`services/bajas.py`,
        # que es de donde sale el criterio para que los dos digan lo mismo).
        # Tambien entran los de la lista de espera de antes.
        estado = query.get("status")
        query.update(bajas.filtro_sin_pago_ni_acuerdo())
        if reg_status:
            query["status"] = estado
    elif payment == "compromiso":
        # Con el cupo asegurado por su compromiso de pago y nada pagado aun:
        # es a quien se le recuerda que tiene que pagar.
        if not reg_status:
            query["status"] = bajas.ACTIVA["status"]
        query["payment_status"] = {"$ne": "paid"}
        query["inscripcion_cortesia"] = {"$ne": True}
        query["plazo_pago.estado"] = {"$ne": "aprobado"}
        query["compromiso_pago"] = {"$exists": True}
    elif payment:
        raise HTTPException(status_code=400, detail="Filtro de pago inválido")
    return query

class AdminEmailRequest(BaseModel):
    subject: str
    content: str
    recipients: EmailRecipientFilter
    plain_text: bool = False
    template_mode: bool = False  # el contenido viene de una plantilla: trae su propio diseño

class AdminEmailPreviewRequest(BaseModel):
    subject: str
    content: str
    plain_text: bool = False
    template_mode: bool = False


async def _template_global_data(database) -> dict:
    """Datos de combinación globales (carrera activa, pago, generales) para
    enviar plantillas desde el compositor."""
    from services.template_email_service import build_race_data, build_payment_data, build_general_data

    race_config = await database.race_configurations.find_one({"is_active": True}, {"_id": 0})
    return {
        **build_race_data(race_config),
        **build_payment_data(race_config=race_config),
        **build_general_data(),
    }


def _enlaces_del_destinatario(edit_token) -> dict:
    """Los enlaces que dependen de la inscripcion, con la misma forma que en
    `build_athlete_data`: una sola definicion de cada direccion."""
    from services.template_email_service import BASE_URL

    if not edit_token:
        return {"athlete_plazo_link": "", "athlete_cancel_link": "", "athlete_edit_link": "",
                "athlete_reactivar_link": ""}
    return {
        "athlete_plazo_link": f"{BASE_URL}/plazo-de-pago?token={edit_token}",
        "athlete_cancel_link": f"{BASE_URL}/cancelar-registro?token={edit_token}",
        "athlete_edit_link": f"{BASE_URL}/inscripcion/editar/{edit_token}",
        "athlete_reactivar_link": f"{BASE_URL}/reactivar-inscripcion?token={edit_token}",
    }


def _template_recipient_data(global_data: dict, recipient: dict) -> dict:
    """Combina los datos globales con los del destinatario, exponiendo tanto las
    variables del compositor ({{nombre}}) como las de plantilla ({{athlete_*}})."""
    nombre = recipient.get("nombre", "") or ""
    apellidos = recipient.get("apellidos", "") or ""
    return {
        **global_data,
        "nombre": nombre,
        "apellidos": apellidos,
        "nombre_completo": recipient.get("nombre_completo", "") or "",
        "email": recipient.get("email", "") or "",
        "athlete_nombre": nombre,
        "athlete_apellidos": apellidos,
        "athlete_nombre_completo": recipient.get("nombre_completo", "") or "",
        "athlete_email": recipient.get("email", "") or "",
        "athlete_bib": recipient.get("bib", "") or "",
        # Las mismas, con el nombre que usan las plantillas de voluntarios.
        "volunteer_nombre": nombre,
        "volunteer_apellidos": apellidos,
        "volunteer_nombre_completo": recipient.get("nombre_completo", "") or "",
        "volunteer_email": recipient.get("email", "") or "",
        # Quien no tiene turnos —o no es voluntario— lo lee dicho, no en blanco.
        "volunteer_turnos_asignados": correo_turnos.SIN_TURNOS,
        "volunteer_turnos_total": "0",
        # Los enlaces personales de cada uno. Sin inscripcion no hay token y
        # se quedan vacios: la plantilla que los use es para inscritos.
        **_enlaces_del_destinatario(recipient.get("edit_token")),
        # Lo que se haya buscado aparte para este destinatario (sus turnos).
        **(recipient.get("merge_extra") or {}),
    }


async def _con_turnos_de_voluntario(database, recipients: list, contenido: str, evento=None) -> list:
    """Anade a cada destinatario sus turnos asignados, si el correo los usa.

    Solo se buscan cuando el contenido lleva `{{volunteer_turnos_asignados}}`
    o `{{volunteer_turnos_total}}`: el resto de los correos del redactor no
    tienen por que pagar esa consulta. A quien llega sin nombre —los correos
    escritos a mano— se le pone el de su registro de voluntario, para que una
    prueba enviada a uno mismo no salude a nadie.
    """
    if "{{volunteer_turnos_asignados}}" not in contenido and "{{volunteer_turnos_total}}" not in contenido:
        return recipients

    correos = [r["email"] for r in recipients]
    por_correo = await correo_turnos.datos_por_destinatario(database, correos, evento)

    sin_nombre = [r["email"] for r in recipients if not r.get("nombre")]
    registros = {}
    if sin_nombre:
        async for reg in database.volunteer_registrations.find(
            {"email": {"$in": sin_nombre}}, {"_id": 0, "email": 1, "nombre": 1, "apellidos": 1}
        ).sort("created_at", -1):
            registros.setdefault(reg["email"], reg)

    completos = []
    for r in recipients:
        reg = registros.get(r["email"]) or {}
        nombre = r.get("nombre") or reg.get("nombre") or ""
        apellidos = r.get("apellidos") or reg.get("apellidos") or ""
        completos.append({
            **r,
            "nombre": nombre,
            "apellidos": apellidos,
            "nombre_completo": r.get("nombre_completo") or f"{nombre} {apellidos}".strip(),
            "merge_extra": {**(r.get("merge_extra") or {}), **por_correo.get(r["email"], {})},
        })
    return completos


def _contact_recipient(email, nombre_contacto, fallback_nombre, source):
    """Destinatario de un directorio de contactos (prensa, patrocinadores).

    El nombre viene en un solo campo: la primera palabra alimenta {{nombre}} y
    el resto {{apellidos}}. Si no hay contacto, se usa el nombre del medio o de
    la empresa para que el saludo no quede vacío. Devuelve None si no hay correo.
    """
    email = (email or "").strip().lower()
    if not email:
        return None
    partes = (nombre_contacto or "").strip().split()
    if partes:
        nombre = partes[0]
        apellidos = " ".join(partes[1:])
        completo = " ".join(partes)
    else:
        # Sin persona de contacto: el nombre del medio o de la empresa va entero
        nombre = completo = (fallback_nombre or "").strip()
        apellidos = ""
    return {
        "email": email,
        "nombre": nombre,
        "apellidos": apellidos,
        "nombre_completo": completo,
        "source": source,
    }


def _dedupe_recipients(recipients):
    """Quita los None y los correos repetidos (un mismo contacto puede aparecer
    en varios programas o patrocinios), conservando el orden."""
    vistos = set()
    unicos = []
    for r in recipients:
        if not r or r["email"] in vistos:
            continue
        vistos.add(r["email"])
        unicos.append(r)
    return {"recipients": unicos, "total": len(unicos)}


VOLUNTARIOS_HEREDADOS = "__heredados__"
VOLUNTEER_EVENTO_LABELS = {"carrera": "Carrera", "campeonato": "Campeonato Mundial"}


def _volunteer_evento_query(evento):
    """Filtro por evento del voluntariado (carrera o campeonato).

    Las postulaciones antiguas no traen el campo `evento`: cuentan como
    'carrera', igual que en el resto del módulo de voluntarios."""
    if not evento:
        return {}
    from routes.volunteer_registration import VALID_EVENTOS

    if evento not in VALID_EVENTOS:
        raise HTTPException(status_code=400, detail="Evento de voluntarios inválido")
    if evento == "carrera":
        return {"$or": [
            {"evento": "carrera"},
            {"evento": {"$in": [None, ""]}},
            {"evento": {"$exists": False}},
        ]}
    return {"evento": evento}


async def _volunteer_recipients(database, race_code, evento, solo_asignados=False):
    """Voluntarios postulados, sacados de `volunteer_registrations`.

    `solo_asignados` deja solo a quien ya tiene algun turno asignado (en el
    evento elegido, si se eligio uno): es a quien tiene sentido mandarle el
    correo de sus turnos.

    Es la colección donde vive el voluntariado desde que existe el formulario
    público: una ficha por persona y evento, con su `race_code`. La colección
    `volunteers` es el listado suelto de la edición de 2026, anterior a todo
    esto, y solo se consulta si se pide a propósito (VOLUNTARIOS_HEREDADOS).
    Un mismo correo puede haberse postulado a los dos eventos: se deduplica.
    """
    if race_code == VOLUNTARIOS_HEREDADOS:
        docs = await database.volunteers.find(
            {}, {"_id": 0, "email": 1, "nombre": 1, "apellidos": 1}
        ).to_list(1000)
    else:
        query = {}
        if race_code:
            query["race_code"] = race_code
        query.update(_volunteer_evento_query(evento))
        docs = await database.volunteer_registrations.find(
            query, {"_id": 0, "email": 1, "nombre": 1, "apellidos": 1}
        ).sort("created_at", -1).to_list(2000)

    recipients = []
    for d in docs:
        email = (d.get("email") or "").strip().lower()
        if not email:
            continue
        nombre = d.get("nombre", "") or ""
        apellidos = d.get("apellidos", "") or ""
        recipients.append({
            "email": email,
            "nombre": nombre,
            "apellidos": apellidos,
            "nombre_completo": f"{nombre} {apellidos}".strip(),
            "source": "voluntario",
        })

    if solo_asignados:
        con_turno = await correo_turnos.turnos_asignados(
            database, [r["email"] for r in recipients], evento
        )
        recipients = [r for r in recipients if r["email"] in con_turno]
    return _dedupe_recipients(recipients)


async def _volunteer_filter_options(database):
    """Carreras y eventos con voluntarios, para el selector del redactor.

    Solo se ofrecen las carreras que de verdad tienen postulaciones: una lista
    con todas las carreras configuradas dejaría elegir opciones vacías.
    """
    from routes.volunteer_registration import VALID_EVENTOS

    conteos = await database.volunteer_registrations.aggregate([
        {"$group": {"_id": "$race_code", "total": {"$sum": 1}}}
    ]).to_list(100)
    codigos = [c["_id"] for c in conteos if c.get("_id")]
    nombres = {
        r["code"]: r.get("name") or r["code"]
        for r in await database.race_configurations.find(
            {"code": {"$in": codigos}}, {"_id": 0, "code": 1, "name": 1}
        ).to_list(100)
    }
    carreras = sorted(
        (
            {"code": c["_id"], "name": nombres.get(c["_id"], c["_id"]), "total": c["total"]}
            for c in conteos if c.get("_id")
        ),
        key=lambda c: c["name"].lower(),
    )
    return {
        "volunteer_races": carreras,
        "volunteer_eventos": [
            {"value": e, "label": VOLUNTEER_EVENTO_LABELS.get(e, e)} for e in VALID_EVENTOS
        ],
        # El listado suelto de la edición de 2026, previo al formulario público
        "volunteer_legacy_total": await database.volunteers.count_documents({}),
        "volunteer_legacy_code": VOLUNTARIOS_HEREDADOS,
    }


@router.get("/admin/email-recipient-options")
async def admin_email_recipient_options(authorization: str = Header(None)):
    """Admin: categorías disponibles para filtrar prensa, patrocinadores y voluntarios."""
    from server import db as database
    from routes.prensa import TIPOS_MEDIO
    from routes.sponsors import SPONSOR_STATUSES, STATUS_LABELS

    _verify_email_admin(authorization)
    from routes.capacitaciones import TIPOS_ACTIVIDAD, _tipo_valido

    categorias = await database.sponsors.distinct("propuesta_categoria")
    actividades = await database.capacitaciones.find(
        {}, {"name": 1, "datetime": 1, "tipo": 1}
    ).sort("datetime", -1).to_list(500)
    return {
        **await _volunteer_filter_options(database),
        "media_types": list(TIPOS_MEDIO),
        "sponsor_statuses": [{"value": s, "label": STATUS_LABELS.get(s, s)} for s in SPONSOR_STATUSES],
        "sponsor_categories": sorted(
            {c.strip() for c in categorias if isinstance(c, str) and c.strip()},
            key=str.lower,
        ),
        "activities": [
            {
                "id": str(a["_id"]),
                "name": a.get("name", ""),
                "tipo_label": TIPOS_ACTIVIDAD[_tipo_valido(a.get("tipo"))],
                "datetime": a.get("datetime", ""),
            }
            for a in actividades
        ],
    }


async def _con_enlaces_de_inscripcion(database, recipients: list, race_code=None) -> list:
    """Adjunta a cada destinatario el token de su inscripcion.

    De ahi salen los enlaces personales del correo -- pedir plazo, cancelar --,
    que hasta ahora no existian en el compositor: la plantilla los pedia y el
    envio no los traia, asi que los botones salian apuntando a ninguna parte.

    El token se crea si falta. Muchas inscripciones nunca lo tuvieron porque se
    generaba al entrar al perfil, y son justo las de quien no ha pasado por ahi
    -- que es la gente a la que va este correo.
    """
    correos = {(r.get("email") or "").lower() for r in recipients if r.get("email")}
    if not correos:
        return recipients

    filtro = {"email": {"$in": list(correos)}}
    if not race_code:
        activa = await database.race_configurations.find_one({"is_active": True}, {"code": 1})
        race_code = (activa or {}).get("code")
    if race_code:
        filtro["race_code"] = race_code

    inscripciones = await database.registrations.find(
        filtro, {"email": 1, "edit_token": 1, "bib": 1}
    ).to_list(5000)

    por_correo = {}
    for inscripcion in inscripciones:
        token = inscripcion.get("edit_token")
        if not token:
            token = secrets.token_urlsafe(32)
            await database.registrations.update_one(
                {"_id": inscripcion["_id"]}, {"$set": {"edit_token": token}}
            )
        por_correo[(inscripcion.get("email") or "").lower()] = {
            "edit_token": token,
            "bib": str(inscripcion.get("bib") or ""),
        }

    for r in recipients:
        datos = por_correo.get((r.get("email") or "").lower())
        if datos:
            r.update(datos)
    return recipients


@router.post("/admin/email-recipients")
async def admin_get_email_recipients(data: EmailRecipientFilter, authorization: str = Header(None)):
    """Admin: Get list of email recipients based on filter"""
    from server import db as database

    _verify_email_admin(authorization)

    recipients = []

    if data.filter_type == "manual":
        for email in (data.manual_emails or []):
            email = email.strip().lower()
            if email:
                recipients.append({
                    "email": email, "nombre": "", "apellidos": "",
                    "nombre_completo": "", "source": "manual"
                })
        recipients = await _con_enlaces_de_inscripcion(database, recipients, data.race_code)
        return {"recipients": recipients, "total": len(recipients)}

    if data.filter_type == "volunteers":
        return await _volunteer_recipients(
            database, data.volunteer_race_code, data.volunteer_evento,
            solo_asignados=bool(data.volunteer_solo_asignados),
        )

    if data.filter_type == "press":
        from routes.prensa import TIPOS_MEDIO

        query = {}
        if data.media_type:
            if data.media_type not in TIPOS_MEDIO:
                raise HTTPException(status_code=400, detail="Tipo de medio inválido")
            query["tipo_medio"] = data.media_type
        contactos = await database.prensa_contactos.find(
            query,
            {"_id": 0, "email": 1, "nombre_contacto": 1, "nombre_medio": 1, "nombre_programa": 1},
        ).sort("nombre_medio", 1).to_list(500)
        for c in contactos:
            fallback = c.get("nombre_medio") or c.get("nombre_programa") or ""
            recipients.append(_contact_recipient(c.get("email"), c.get("nombre_contacto"), fallback, "prensa"))
        return _dedupe_recipients(recipients)

    if data.filter_type == "sponsors":
        from routes.sponsors import SPONSOR_STATUSES

        query = {}
        if data.sponsor_status:
            if data.sponsor_status not in SPONSOR_STATUSES:
                raise HTTPException(status_code=400, detail="Etapa de patrocinio inválida")
            # Los patrocinadores creados antes del pipeline no tienen "status": cuentan como prospecto
            if data.sponsor_status == "prospecto":
                query["$or"] = [{"status": "prospecto"}, {"status": {"$in": [None, ""]}}, {"status": {"$exists": False}}]
            else:
                query["status"] = data.sponsor_status
        if data.sponsor_category:
            query["propuesta_categoria"] = data.sponsor_category
        sponsors = await database.sponsors.find(
            query,
            {"_id": 0, "correo": 1, "nombre_contacto": 1, "name": 1, "razon_social": 1},
        ).sort("name", 1).to_list(500)
        for s in sponsors:
            fallback = s.get("name") or s.get("razon_social") or ""
            recipients.append(_contact_recipient(s.get("correo"), s.get("nombre_contacto"), fallback, "patrocinador"))
        return _dedupe_recipients(recipients)

    if data.filter_type == "activity":
        from bson import ObjectId

        query = {}
        if data.activity_id:
            try:
                act_oid = ObjectId(data.activity_id)
            except Exception:
                raise HTTPException(status_code=400, detail="ID de actividad inválido")
            if not await database.capacitaciones.find_one({"_id": act_oid}, {"_id": 1}):
                raise HTTPException(status_code=404, detail="Actividad no encontrada")
            query["capacitacion_id"] = data.activity_id
        regs = await database.capacitacion_registrations.find(
            query, {"_id": 0, "athlete_id": 1, "email": 1, "nombre_completo": 1}
        ).sort("created_at", 1).to_list(2000)

        # La inscripción guarda el nombre en un solo campo; el perfil del
        # atleta trae nombre y apellidos por separado para {{nombre}}.
        oids = []
        for r in regs:
            try:
                oids.append(ObjectId(r.get("athlete_id")))
            except Exception:
                pass
        perfiles = await database.athletes.find(
            {"_id": {"$in": oids}}, {"_id": 1, "email": 1, "nombre": 1, "apellidos": 1}
        ).to_list(2000)
        por_id = {str(a["_id"]): a for a in perfiles}
        for r in regs:
            a = por_id.get(r.get("athlete_id"))
            if a and a.get("email"):
                nombre = a.get("nombre", "") or ""
                apellidos = a.get("apellidos", "") or ""
                recipients.append({
                    "email": a["email"],
                    "nombre": nombre,
                    "apellidos": apellidos,
                    "nombre_completo": f"{nombre} {apellidos}".strip(),
                    "source": "actividad",
                })
            else:
                recipients.append(_contact_recipient(r.get("email"), r.get("nombre_completo"), "", "actividad"))
        return _dedupe_recipients(recipients)

    # Athletes-based filters
    athletes = await database.athletes.find(
        {}, {"_id": 1, "email": 1, "nombre": 1, "apellidos": 1}
    ).sort("_id", 1).to_list(500)

    def build_athlete(a, source):
        nombre = a.get("nombre", "") or ""
        apellidos = a.get("apellidos", "") or ""
        return {
            "email": a["email"],
            "nombre": nombre,
            "apellidos": apellidos,
            "nombre_completo": f"{nombre} {apellidos}".strip(),
            "source": source
        }

    if data.filter_type == "all_athletes":
        for a in athletes:
            recipients.append(build_athlete(a, "atleta"))
    elif data.filter_type == "inscribed":
        query = _inscribed_registration_query(data.race_code, data.reg_status, data.payment)
        regs = await database.registrations.find(query, {"athlete_id": 1}).to_list(1000)
        inscribed_ids = {r["athlete_id"] for r in regs if r.get("athlete_id")}
        for a in athletes:
            if str(a["_id"]) in inscribed_ids:
                recipients.append(build_athlete(a, "inscrito"))
    elif data.filter_type == "not_inscribed":
        query = {"race_code": data.race_code} if data.race_code else {}
        regs = await database.registrations.find(query, {"athlete_id": 1}).to_list(1000)
        inscribed_ids = {r["athlete_id"] for r in regs if r.get("athlete_id")}
        for a in athletes:
            if str(a["_id"]) not in inscribed_ids:
                recipients.append(build_athlete(a, "no inscrito"))

    recipients = await _con_enlaces_de_inscripcion(database, recipients, data.race_code)
    return {"recipients": recipients, "total": len(recipients)}


def _personalize_email(text: str, recipient: dict, escape: bool = True) -> str:
    """Substitute merge variables with recipient data. Longer tags first to avoid partial matches.

    El nombre lo escribe el propio atleta al inscribirse, asi que se escapa
    antes de meterlo en el HTML del correo. El asunto va como cabecera de texto
    plano: ahi se pasa escape=False.
    """
    if not text:
        return text
    replacements = [
        ("{{nombre_completo}}", recipient.get("nombre_completo", "") or ""),
        ("{{apellidos}}", recipient.get("apellidos", "") or ""),
        ("{{nombre}}", recipient.get("nombre", "") or ""),
        ("{{email}}", recipient.get("email", "") or ""),
    ]
    for tag, value in replacements:
        text = text.replace(tag, html.escape(str(value), quote=True) if escape else str(value))
    return text


def _wrap_email_html(subject: str, content: str) -> str:
    """Envuelve lo que escribio quien redacta en el correo completo.

    El contenido viene del editor del panel y trae sus propias etiquetas
    (parrafos, listas, negritas, enlaces). Los estilos en linea no se heredan
    dentro de ese HTML ajeno, asi que la tipografia se le impone con una hoja
    de estilo con `!important`: Gmail, Apple Mail y Outlook.com la respetan, y
    en el que no, se ve la fuente por defecto del cliente, que tampoco chirria.
    """
    from services import correo_estilo as estilo

    cuerpo = f"""
                        {estilo.h1(subject)}
                        <div class="bysd-cuerpo">{content}</div>"""
    documento = estilo.documento(cuerpo, preheader=subject)

    hoja = f"""
    <style>
        .bysd-cuerpo, .bysd-cuerpo p, .bysd-cuerpo li, .bysd-cuerpo div, .bysd-cuerpo span {{
            font-family: {estilo.FUENTE} !important;
            font-size: 17px !important;
            line-height: 1.6 !important;
            color: {estilo.TEXTO} !important;
        }}
        .bysd-cuerpo p {{ margin: 0 0 16px 0 !important; }}
        .bysd-cuerpo h1, .bysd-cuerpo h2, .bysd-cuerpo h3 {{
            font-family: {estilo.FUENTE} !important;
            font-weight: 400 !important;
            color: {estilo.TINTA} !important;
            margin: 32px 0 12px 0 !important;
            line-height: 1.3 !important;
        }}
        .bysd-cuerpo h1 {{ font-size: 22px !important; }}
        .bysd-cuerpo h2 {{ font-size: 19px !important; }}
        .bysd-cuerpo h3 {{ font-size: 17px !important; }}
        .bysd-cuerpo ul, .bysd-cuerpo ol {{ margin: 0 0 16px 0 !important; padding-left: 22px !important; }}
        .bysd-cuerpo li {{ margin: 0 0 8px 0 !important; }}
        .bysd-cuerpo a {{ color: {estilo.ENLACE} !important; text-decoration: none !important; }}
        .bysd-cuerpo img {{ max-width: 100% !important; height: auto !important; }}
        .bysd-cuerpo blockquote {{
            margin: 0 0 16px 0 !important;
            padding-left: 16px !important;
            border-left: 3px solid {estilo.LINEA} !important;
            color: {estilo.APAGADO} !important;
        }}
    </style>
</head>"""
    return documento.replace("</head>", hoja, 1)


def _html_to_plain(html: str) -> str:
    """Convert simple HTML (from the WYSIWYG editor) to readable plain text."""
    if not html:
        return ""
    text = html
    # Block/break elements -> newlines
    text = re.sub(r'(?i)<\s*br\s*/?\s*>', '\n', text)
    text = re.sub(r'(?i)</\s*(p|div|h[1-6])\s*>', '\n', text)
    text = re.sub(r'(?i)<\s*li[^>]*>', '\n- ', text)
    text = re.sub(r'(?i)</\s*(ul|ol)\s*>', '\n', text)
    # Strip all remaining tags
    text = re.sub(r'<[^>]+>', '', text)
    # Decode common HTML entities
    replacements = {'&nbsp;': ' ', '&amp;': '&', '&lt;': '<', '&gt;': '>', '&quot;': '"', '&#39;': "'"}
    for ent, char in replacements.items():
        text = text.replace(ent, char)
    # Collapse excessive blank lines
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


@router.post("/admin/email-preview")
async def admin_preview_email(data: AdminEmailPreviewRequest, authorization: str = Header(None)):
    """Admin: Preview email as it would appear (with sample variable values)"""
    from server import db as database

    _verify_email_admin(authorization)

    # Destinatario de mentira, para que se vea como quedan las variables. Lleva
    # un token de ejemplo a proposito: sin el, los enlaces personales salian
    # vacios en la previa y parecian rotos cuando en el envio real funcionan.
    sample = {
        "nombre": "Juan",
        "apellidos": "Pérez",
        "nombre_completo": "Juan Pérez",
        "email": "juan.perez@ejemplo.com",
        "bib": "001",
        "edit_token": "TOKEN-DE-EJEMPLO",
        "merge_extra": {
            "volunteer_turnos_asignados": correo_turnos.bloque_de_turnos(correo_turnos.TURNOS_DE_EJEMPLO),
            "volunteer_turnos_total": str(len(correo_turnos.TURNOS_DE_EJEMPLO)),
        },
    }

    if data.template_mode:
        from services.template_email_service import render_template

        merge_data = _template_recipient_data(await _template_global_data(database), sample)
        preview_subject = render_template(data.subject, merge_data, escape=False)
        preview_content = render_template(data.content, merge_data)
    else:
        preview_subject = _personalize_email(data.subject, sample, escape=False)
        preview_content = _personalize_email(data.content, sample)

    if data.plain_text:
        plain = _html_to_plain(preview_content)
        # Wrap in <pre> just for on-screen display (the real email is plain text)
        html = f'<div style="padding:24px;font-family:monospace;white-space:pre-wrap;color:#1f2937;font-size:14px;">{plain}</div>'
        return {"html": html, "subject": preview_subject, "plain_text": True}

    # Las plantillas ya traen su propio diseño; el correo redactado a mano se envuelve
    html = preview_content if data.template_mode else _wrap_email_html(preview_subject, preview_content)
    return {"html": html, "subject": preview_subject}


@router.post("/admin/send-email")
async def admin_send_email(data: AdminEmailRequest, authorization: str = Header(None)):
    """Admin: Send personalized email to filtered recipients"""
    import asyncio
    from server import db as database
    from services.template_email_service import send_bulk_emails_sync

    _verify_email_admin(authorization)

    # Get recipients
    recipients_resp = await admin_get_email_recipients(data.recipients, authorization)
    recipients = recipients_resp["recipients"]

    if not recipients:
        raise HTTPException(status_code=400, detail="No hay destinatarios")

    # Build per-recipient personalized messages
    template_global = None
    if data.template_mode:
        from services.template_email_service import render_template
        template_global = await _template_global_data(database)
        solo_voluntarios = data.recipients.filter_type == "volunteers"
        recipients = await _con_turnos_de_voluntario(
            database, recipients, f"{data.subject} {data.content}",
            evento=data.recipients.volunteer_evento if solo_voluntarios else None,
        )

    messages = []
    recipient_by_email = {}
    for r in recipients:
        if data.template_mode:
            merge_data = _template_recipient_data(template_global, r)
            personalized_subject = render_template(data.subject, merge_data, escape=False)
            personalized_content = render_template(data.content, merge_data)
        else:
            personalized_subject = _personalize_email(data.subject, r, escape=False)
            personalized_content = _personalize_email(data.content, r)
        if data.plain_text:
            body = _html_to_plain(personalized_content)
        elif data.template_mode:
            body = personalized_content  # la plantilla ya trae su propio diseño
        else:
            body = _wrap_email_html(personalized_subject, personalized_content)
        messages.append({"to_email": r["email"], "subject": personalized_subject, "body": body})
        recipient_by_email[r["email"]] = r

    # Send using a single SMTP connection (avoids Gmail login throttling) in a worker thread
    send_results = await asyncio.to_thread(send_bulk_emails_sync, messages, data.plain_text)

    sent = sum(1 for x in send_results if x["success"])
    failed = len(send_results) - sent

    # Enrich results with recipient name for the CSV
    results = []
    for x in send_results:
        r = recipient_by_email.get(x["email"], {})
        results.append({
            "email": x["email"],
            "nombre_completo": r.get("nombre_completo", ""),
            "success": x["success"],
            "error": x["error"],
        })

    # Log the send
    await database.email_log.insert_one({
        "subject": data.subject,
        "filter_type": data.recipients.filter_type,
        "race_code": data.recipients.race_code,
        "plain_text": data.plain_text,
        "total_recipients": len(recipients),
        "sent": sent,
        "failed": failed,
        "sent_at": datetime.now(timezone.utc),
    })

    return {"success": True, "sent": sent, "failed": failed, "total": len(recipients), "results": results}


@router.get("/admin/email-history")
async def admin_email_history(authorization: str = Header(None)):
    """Admin: Get history of mass email sends (most recent first)."""
    from server import db as database

    _verify_email_admin(authorization)

    FILTER_LABELS = {
        "all_athletes": "Todos los atletas",
        "inscribed": "Inscritos a carrera",
        "not_inscribed": "No inscritos",
        "volunteers": "Voluntarios",
        "press": "Prensa",
        "sponsors": "Patrocinadores",
        "activity": "Inscritos a actividades",
        "manual": "Correos específicos",
    }

    logs = await database.email_log.find({}).sort("sent_at", -1).to_list(100)
    history = []
    for log in logs:
        sent_at = log.get("sent_at")
        history.append({
            "subject": log.get("subject", ""),
            "filter_type": log.get("filter_type", ""),
            "filter_label": FILTER_LABELS.get(log.get("filter_type", ""), log.get("filter_type", "")),
            "plain_text": log.get("plain_text", False),
            "total_recipients": log.get("total_recipients", 0),
            "sent": log.get("sent", 0),
            "failed": log.get("failed", 0),
            "sent_at": sent_at.isoformat() if hasattr(sent_at, "isoformat") else sent_at,
        })
    return {"history": history}


# ==================== ADMIN: WHATSAPP COMPOSER ====================

class WhatsAppRecipientFilter(BaseModel):
    filter_type: str  # 'all_athletes', 'inscribed', 'waitlist', 'not_inscribed', 'volunteers', 'manual'
    race_code: Optional[str] = None
    manual_entries: Optional[list] = None  # líneas "teléfono, nombre, apellidos, correo"
    reg_status: Optional[str] = None  # estado de la inscripción (solo filtro 'inscribed')
    payment: Optional[str] = None  # 'paid', 'pending', 'in_review' (solo filtro 'inscribed')


def _whatsapp_phone_digits(telefono: Optional[str]) -> str:
    """Normaliza un teléfono al formato de solo dígitos que exige api.whatsapp.com/send?phone=.

    Devuelve cadena vacía si el número no parece utilizable.
    """
    digits = re.sub(r"\D", "", telefono or "")
    # Prefijo internacional escrito como 00
    if digits.startswith("00"):
        digits = digits[2:]
    # Números dominicanos de 10 dígitos: anteponer el código de país (1)
    if len(digits) == 10 and digits[:3] in ("809", "829", "849"):
        digits = "1" + digits
    if 8 <= len(digits) <= 15:
        return digits
    return ""


@router.post("/admin/whatsapp-recipients")
async def admin_get_whatsapp_recipients(data: WhatsAppRecipientFilter, authorization: str = Header(None)):
    """Admin: destinatarios (con teléfono) para envíos manuales por WhatsApp."""
    from server import db as database

    _verify_email_admin(authorization)

    def build_recipient(doc, source):
        nombre = doc.get("nombre", "") or ""
        apellidos = doc.get("apellidos", "") or ""
        telefono = doc.get("telefono", "") or ""
        return {
            "email": doc.get("email", "") or "",
            "nombre": nombre,
            "apellidos": apellidos,
            "nombre_completo": f"{nombre} {apellidos}".strip(),
            "telefono": telefono,
            "whatsapp_phone": _whatsapp_phone_digits(telefono),
            "source": source,
        }

    recipients = []

    if data.filter_type == "manual":
        # Cada línea empieza con el teléfono; los campos siguientes (separados por
        # coma, punto y coma o tabulador, p. ej. pegados desde Excel) son nombre,
        # apellidos y correo. El correo se detecta por la @ en cualquier posición.
        for line in (data.manual_entries or [])[:500]:
            if not isinstance(line, str):
                continue
            tokens = [t.strip() for t in re.split(r"[\t;,]", line) if t.strip()]
            if not tokens:
                continue
            telefono = tokens[0]
            email = ""
            names = []
            for tok in tokens[1:]:
                if "@" in tok and not email:
                    email = tok.lower()
                else:
                    names.append(tok)
            nombre = names[0] if names else ""
            apellidos = " ".join(names[1:])
            recipients.append({
                "email": email,
                "nombre": nombre,
                "apellidos": apellidos,
                "nombre_completo": f"{nombre} {apellidos}".strip(),
                "telefono": telefono,
                "whatsapp_phone": _whatsapp_phone_digits(telefono),
                "source": "manual",
            })
    elif data.filter_type == "volunteers":
        vols = await database.volunteers.find(
            {}, {"_id": 0, "email": 1, "nombre": 1, "apellidos": 1, "telefono": 1}
        ).to_list(500)
        recipients = [build_recipient(v, "voluntario") for v in vols]
    else:
        athletes = await database.athletes.find(
            {}, {"_id": 1, "email": 1, "nombre": 1, "apellidos": 1, "telefono": 1}
        ).sort("_id", 1).to_list(500)

        if data.filter_type == "all_athletes":
            recipients = [build_recipient(a, "atleta") for a in athletes]
        elif data.filter_type in ("inscribed", "waitlist", "not_inscribed"):
            if data.filter_type == "inscribed":
                query = _inscribed_registration_query(data.race_code, data.reg_status, data.payment)
            else:
                query = {"race_code": data.race_code} if data.race_code else {}
                if data.filter_type == "waitlist":
                    query["status"] = "waitlist"
                else:  # not_inscribed: se excluyen las canceladas y las dadas de baja
                    query["status"] = bajas.ACTIVA["status"]
            regs = await database.registrations.find(query, {"athlete_id": 1}).to_list(1000)
            matched_ids = {r["athlete_id"] for r in regs if r.get("athlete_id")}

            source_labels = {
                "inscribed": "inscrito",
                "waitlist": "lista de espera",
                "not_inscribed": "no inscrito",
            }
            for a in athletes:
                is_match = str(a["_id"]) in matched_ids
                if data.filter_type == "not_inscribed":
                    is_match = not is_match
                if is_match:
                    recipients.append(build_recipient(a, source_labels[data.filter_type]))
        else:
            raise HTTPException(status_code=400, detail="Filtro inválido")

    with_phone = sum(1 for r in recipients if r["whatsapp_phone"])
    return {
        "recipients": recipients,
        "total": len(recipients),
        "with_phone": with_phone,
        "without_phone": len(recipients) - with_phone,
    }


# ==================== FICHA DE EMERGENCIA (STAFF) ====================


@router.get("/staff/emergency-info", dependencies=[Depends(require_permission("scanner"))])
async def staff_emergency_info(race_code: Optional[str] = None):
    """Datos de salud y contacto de emergencia de los inscritos a una carrera.

    Es para el equipo de la carrera: si alguien se descompone en el corral hay
    que saber en segundos su tipo de sangre, sus alergias y a quien llamar.

    Va con el permiso "scanner" del panel, no con la clave de escaneo de la
    carrera: esa clave se dicta por radio y por WhatsApp el dia del evento, y
    con ella cualquiera que la oiga tendria la historia medica de todos. Aqui
    hace falta haber entrado al panel con usuario y contrasena.
    """
    from server import db as database

    if not race_code:
        carrera = await database.race_configurations.find_one({"is_active": True})
        if not carrera:
            raise HTTPException(status_code=400, detail="No hay carrera activa")
        race_code = carrera.get("code")

    docs = await database.registrations.find(
        {
            "race_code": race_code,
            "status": {"$in": ["registered", "active", "retired", "dns", "winner", "honor"]},
        },
        {
            "_id": 0, "bib": 1, "nombre": 1, "apellidos": 1, "sexo": 1, "telefono": 1,
            "fecha_nacimiento": 1, "status": 1, "tipo_sangre": 1,
            "condicion_medica": 1, "condicion_medica_detalle": 1,
            "alergias": 1, "alergias_detalle": 1,
            "contacto_emergencia_nombre": 1, "contacto_emergencia_relacion": 1,
            "contacto_emergencia_telefono": 1,
        },
    ).to_list(1000)

    atletas = [
        {
            **d,
            "bib": str(d["bib"]).zfill(3) if d.get("bib") else None,
            "nombre_completo": f"{d.get('nombre', '')} {d.get('apellidos', '')}".strip(),
        }
        for d in docs
    ]
    # Por dorsal, que es como los busca el personal
    atletas.sort(key=lambda a: a.get("bib") or "999")

    return {"race_code": race_code, "total": len(atletas), "atletas": atletas}


# ==================== CARGA AUTOMATICA DESDE ITRA ====================


class ItraSyncRequest(BaseModel):
    itra_url: Optional[str] = None


@router.post("/itra/sync")
async def sync_itra(data: ItraSyncRequest, authorization: str = Header(None)):
    """Lee la ficha publica de ITRA del atleta y guarda sus datos.

    Evita que el corredor tenga que copiar a mano indice, nivel, kilometros y
    resultados desde itra.run. Si ITRA no se deja leer, se devuelve un 400 con
    el motivo y el formulario manual sigue estando para escribirlos.
    """
    from server import db as database
    from bson import ObjectId
    from services import itra_service

    payload = await get_current_athlete(authorization)
    athlete_id = payload["athlete_id"]

    athlete = await database.athletes.find_one({"_id": ObjectId(athlete_id)})
    if not athlete:
        raise HTTPException(status_code=404, detail="Perfil no encontrado")

    url = (data.itra_url or athlete.get("itra_url") or "").strip()
    if not url:
        raise HTTPException(status_code=400, detail="Falta el enlace de tu perfil de ITRA")

    try:
        snapshot = await itra_service.leer_perfil(url)
    except itra_service.ItraError as e:
        raise HTTPException(status_code=400, detail=str(e))

    await database.athletes.update_one(
        {"_id": ObjectId(athlete_id)},
        {"$set": {
            "itra_url": url,
            "itra_snapshot": snapshot,
            "updated_at": datetime.now(timezone.utc),
        }},
    )

    return {"success": True, "itra_url": url, "itra_snapshot": snapshot}
