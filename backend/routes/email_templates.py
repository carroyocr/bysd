"""
Email Templates Management Routes
Allows admin users to manage email templates with merge fields
"""

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import List, Optional, Dict, Any
from datetime import datetime, timezone
import re

from services.auth import require_permission

# Las plantillas definen el contenido de todos los correos que envia el sitio,
# y /test manda correo desde la cuenta oficial: solo el permiso "emails".
router = APIRouter(
    prefix="/email-templates",
    tags=["Email Templates"],
    dependencies=[Depends(require_permission("emails"))],
)

# Merge field definitions by source
MERGE_FIELDS = {
    "race": {
        "label": "Carrera",
        "fields": [
            {"key": "{{race_name}}", "label": "Nombre de la carrera", "example": "Backyard Ultra Santo Domingo 2027"},
            {"key": "{{race_code}}", "label": "Código de carrera", "example": "BYSD-2027"},
            {"key": "{{race_date}}", "label": "Fecha de la carrera", "example": "23 de Enero, 2027"},
            {"key": "{{race_location}}", "label": "Ubicación", "example": "Santo Domingo, RD"},
            {"key": "{{race_logo_url}}", "label": "URL del logo", "example": "https://..."},
            {"key": "{{frontend_url}}", "label": "URL del sitio web", "example": "https://backyardultrasantodomingo.com"},
        ]
    },
    "athlete": {
        "label": "Atleta",
        "fields": [
            {"key": "{{athlete_nombre}}", "label": "Nombre", "example": "Juan"},
            {"key": "{{athlete_apellidos}}", "label": "Apellidos", "example": "Pérez García"},
            {"key": "{{athlete_nombre_completo}}", "label": "Nombre completo", "example": "Juan Pérez García"},
            {"key": "{{athlete_email}}", "label": "Correo electrónico", "example": "juan@email.com"},
            {"key": "{{athlete_bib}}", "label": "Número de BIB", "example": "042"},
            {"key": "{{athlete_nacionalidad}}", "label": "Nacionalidad", "example": "DOM"},
            {"key": "{{athlete_sexo}}", "label": "Sexo", "example": "Masculino"},
            {"key": "{{athlete_telefono}}", "label": "Teléfono", "example": "+1 809-555-1234"},
            {"key": "{{athlete_laps_completed}}", "label": "Vueltas completadas", "example": "12"},
            {"key": "{{athlete_total_km}}", "label": "Kilómetros totales", "example": "80.4"},
            {"key": "{{athlete_status}}", "label": "Estado", "example": "active"},
            {"key": "{{athlete_edit_link}}", "label": "Link de edición", "example": "https://.../editar/abc123"},
            {"key": "{{athlete_plazo_link}}", "label": "Link para pedir plazo (abonar una parte)", "example": "https://.../plazo-de-pago?token=abc123"},
            {"key": "{{athlete_cancel_link}}", "label": "Link para cancelar la inscripción", "example": "https://.../cancelar-registro?token=abc123"},
            {"key": "{{athlete_reactivar_link}}", "label": "Link para solicitar volver tras la baja", "example": "https://.../reactivar-inscripcion?token=abc123"},
            {"key": "{{reactivacion_fecha}}", "label": "Fecha de pago que propuso al pedir volver (solo en las plantillas de la baja)", "example": "2026-12-20"},
            {"key": "{{reactivacion_motivo}}", "label": "Motivo de no aprobar la solicitud de volver (solo en esa plantilla)", "example": "Ya no quedan cupos"},
        ]
    },
    "volunteer": {
        "label": "Voluntario",
        "fields": [
            {"key": "{{event_name}}", "label": "Evento del voluntario (carrera o campeonato)", "example": "Campeonato Mundial por Equipos"},
            {"key": "{{volunteer_nombre}}", "label": "Nombre", "example": "María"},
            {"key": "{{volunteer_apellidos}}", "label": "Apellidos", "example": "López Díaz"},
            {"key": "{{volunteer_nombre_completo}}", "label": "Nombre completo", "example": "María López Díaz"},
            {"key": "{{volunteer_email}}", "label": "Correo electrónico", "example": "maria@email.com"},
            {"key": "{{volunteer_telefono}}", "label": "Teléfono", "example": "+1 809-555-5678"},
            {"key": "{{volunteer_puesto}}", "label": "Puesto asignado", "example": "Hidratación"},
            {"key": "{{volunteer_turno}}", "label": "Turno", "example": "A"},
            {"key": "{{volunteer_dia}}", "label": "Día del turno", "example": "23 de Enero, 2027"},
            {"key": "{{volunteer_hora_inicio}}", "label": "Hora de inicio", "example": "8:00 AM"},
            {"key": "{{volunteer_hora_fin}}", "label": "Hora de fin", "example": "12:00 PM"},
            {"key": "{{volunteer_edit_link}}", "label": "Link de edición", "example": "https://.../voluntarios/editar/abc123"},
            {"key": "{{volunteer_turnos}}", "label": "Lista de turnos (solo en 'Asignación de Varios Turnos')", "example": "Puesto, turno, fecha y horario de cada turno"},
            {"key": "{{volunteer_turnos_total}}", "label": "Cantidad de turnos asignados", "example": "3"},
            {"key": "{{volunteer_turnos_asignados}}", "label": "Turnos asignados con fecha, hora de inicio y de término (al enviar desde Enviar Correos)", "example": "Sábado 17 de octubre de 2026 · Hidratación · 7:00 AM a 11:00 AM"},
            {"key": "{{rechazo_motivo}}", "label": "Motivo del rechazo (solo en las plantillas de rechazo)", "example": "Ese puesto ya quedó cubierto"},
        ]
    },
    "payment": {
        "label": "Pago",
        "fields": [
            {"key": "{{payment_amount}}", "label": "Monto", "example": "RD$ 3,500.00"},
            {"key": "{{payment_method}}", "label": "Método de pago", "example": "Transferencia bancaria"},
            {"key": "{{payment_reference}}", "label": "Referencia", "example": "REF-123456"},
            {"key": "{{payment_date}}", "label": "Fecha de pago", "example": "15 de Enero, 2027"},
            {"key": "{{payment_status}}", "label": "Estado del pago", "example": "Confirmado"},
            {"key": "{{payment_bank_name}}", "label": "Nombre del banco", "example": "Banco Popular"},
            {"key": "{{payment_account_name}}", "label": "Titular de cuenta", "example": "Backyard Ultra SD"},
            {"key": "{{payment_account_number}}", "label": "Número de cuenta", "example": "123-456789-0"},
            {"key": "{{payment_account_type}}", "label": "Tipo de cuenta", "example": "Corriente"},
            {"key": "{{payment_account_id}}", "label": "Identificación (Cédula/RNC)", "example": "001-1234567-8"},
            {"key": "{{payment_upload_url}}", "label": "Link subir comprobante", "example": "https://.../subir-comprobante"},
            {"key": "{{payment_cancel_url}}", "label": "Link cancelar registro", "example": "https://.../cancelar"},
        ]
    },
    "general": {
        "label": "General",
        "fields": [
            {"key": "{{current_date}}", "label": "Fecha actual", "example": "2 de Febrero, 2027"},
            {"key": "{{current_year}}", "label": "Año actual", "example": "2027"},
            {"key": "{{verification_code}}", "label": "Código de verificación", "example": "123456"},
            {"key": "{{username}}", "label": "Usuario", "example": "admin.user"},
            {"key": "{{password}}", "label": "Contraseña", "example": "********"},
        ]
    }
}

# Default email templates
#
# El contenido no se escribe a mano: se arma con las piezas de
# `services.correo_estilo`, que es donde vive el diseno de los correos. Asi un
# cambio de estilo (tipografia, color del boton, pie) se hace una vez y sale en
# los treinta y uno, en vez de repetirse pegado en cada plantilla.
#
# Quien edite una plantilla desde el panel escribe HTML suelto y eso sigue
# valiendo: esto es solo el punto de partida.
from services import correo_estilo as e
from services import correo_turnos


def _correo(*bloques: str) -> str:
    """Junta los bloques y los envuelve. Fragmento y no documento completo:
    `send_templated_email` pega detras la banda del patrocinador."""
    return e.fragmento("".join(bloques))


_PIE_CARRERA = "{{race_name}} · {{race_date}}"

DEFAULT_TEMPLATES = [
    {
        "id": "athlete_waitlist_confirmation",
        "name": "Registro en Lista de Espera - Atleta",
        "description": "Se envía cuando un atleta se registra pero el cupo máximo ya está completo",
        "subject": "Estás en lista de espera - {{race_name}}",
        "category": "atletas",
        "merge_sources": ["race", "athlete"],
        "content": _correo(
            e.h1("Estás en lista de espera"),
            e.p("Hola <strong>{{athlete_nombre_completo}}</strong>,"),
            e.p("Gracias por tu interés en <strong>{{race_name}}</strong>. Ahora mismo el cupo "
                "está completo, así que tu registro queda en la <strong>lista de espera</strong>."),
            e.p("Si se libera un lugar te escribimos a este mismo correo, siguiendo el orden de "
                "la lista. No tienes que hacer nada por ahora."),
            e.boton("Editar mi registro", "{{athlete_edit_link}}"),
            e.nota(_PIE_CARRERA),
        ),
    },
    {
        "id": "athlete_registration_confirmation",
        "name": "Confirmación de Registro - Atleta",
        "description": "Se envía cuando un atleta completa su pre-registro",
        "subject": "Registro confirmado - {{race_name}}",
        "category": "atletas",
        "merge_sources": ["race", "athlete"],
        "content": _correo(
            e.h1("Registro confirmado"),
            e.p("Hola <strong>{{athlete_nombre_completo}}</strong>,"),
            "{{proximos_pasos}}",
            e.boton("Editar mi registro", "{{athlete_edit_link}}"),
            e.nota(_PIE_CARRERA),
        ),
    },
    {
        "id": "athlete_registration_pending_payment",
        "name": "Inscripción recibida, falta el pago - Atleta",
        "description": (
            "Se envía al inscribirse en una carrera: la inscripción queda recibida y solo se "
            "confirma al verificar la transferencia. Lleva los datos de la cuenta"
        ),
        "subject": "Recibimos tu inscripción a {{race_name}}: falta confirmar el pago",
        "category": "atletas",
        "merge_sources": ["race", "athlete"],
        "content": _correo(
            e.h1("Recibimos tu inscripción"),
            e.p("Hola <strong>{{athlete_nombre_completo}}</strong>,"),
            e.p("Tu inscripción a <strong>{{race_name}}</strong> quedó registrada, pero "
                "<strong>solo queda confirmada cuando verifiquemos tu transferencia</strong>."),
            e.p("Los cupos se aseguran por orden de pago: mientras no pagues, tu cupo no está "
                "garantizado y otra persona que pague antes puede quedárselo."),
            "{{proximos_pasos}}",
            e.separador(),
            e.boton("Editar mi registro", "{{athlete_edit_link}}"),
            e.nota(_PIE_CARRERA),
        ),
    },
    {
        "id": "volunteer_registration_confirmation",
        "name": "Confirmación de Registro - Voluntario",
        "description": "Se envía cuando un voluntario completa su registro",
        "subject": "Registro de voluntario confirmado - {{race_name}}",
        "category": "voluntarios",
        "merge_sources": ["race", "volunteer"],
        "content": _correo(
            e.h1("Gracias por ser voluntario"),
            e.p("Hola <strong>{{volunteer_nombre_completo}}</strong>,"),
            e.p("Recibimos tu registro como voluntario para <strong>{{race_name}}</strong>. "
                "Te escribimos próximamente para confirmarte el turno."),
            e.boton("Modificar mi registro", "{{volunteer_edit_link}}"),
            e.nota(_PIE_CARRERA),
        ),
    },
    {
        "id": "volunteer_shift_assignment",
        "name": "Asignación de Turno - Voluntario",
        "description": "Se envía cuando se asigna un turno a un voluntario",
        "subject": "Tu turno ha sido asignado - {{race_name}}",
        "category": "voluntarios",
        "merge_sources": ["race", "volunteer"],
        "content": _correo(
            e.h1("Turno asignado"),
            e.p("Hola <strong>{{volunteer_nombre_completo}}</strong>,"),
            e.p("Este es el turno que te toca:"),
            e.h2("{{volunteer_puesto}}"),
            e.linea("Turno", "{{volunteer_turno}}"),
            e.linea("Fecha", "{{volunteer_dia}}"),
            e.linea("Horario", "{{volunteer_hora_inicio}} a {{volunteer_hora_fin}}"),
            e.separador(),
            e.p("Llega 15 minutos antes y ponte la camiseta oficial de staff."),
            e.nota("{{race_name}}"),
        ),
    },
    {
        "id": "volunteer_shifts_assignment",
        "name": "Asignación de Varios Turnos - Voluntario",
        "description": "Se envía cuando se le confirman varios turnos de una vez a un voluntario (un solo correo con todos)",
        "subject": "Tus turnos han sido asignados - {{race_name}}",
        "category": "voluntarios",
        "merge_sources": ["race", "volunteer"],
        "content": _correo(
            e.h1("Turnos asignados"),
            e.p("Hola <strong>{{volunteer_nombre_completo}}</strong>,"),
            e.p("Te tocan <strong>{{volunteer_turnos_total}}</strong> turnos:"),
            "{{volunteer_turnos}}",
            e.p("Llega 15 minutos antes de cada uno."),
            e.nota("{{race_name}}"),
        ),
    },
    {
        "id": "volunteer_turnos_y_app",
        "name": "Tus turnos y la app - Voluntario",
        "description": (
            "Para enviarla desde Enviar Correos a los voluntarios con turnos asignados: "
            "sus turnos con fecha y horario, la descarga de la app y cómo gestionar o "
            "cancelar su participación"
        ),
        "subject": "Tus turnos como voluntario - Backyard Ultra Santo Domingo",
        "category": "voluntarios",
        "merge_sources": ["race", "volunteer"],
        "content": _correo(
            e.h1("Tus turnos como voluntario"),
            e.p("Hola <strong>{{volunteer_nombre}}</strong>,"),
            e.p("Gracias por ser parte del equipo. Estos son los turnos que tienes asignados:"),
            "{{volunteer_turnos_asignados}}",
            e.p("Llega 15 minutos antes del inicio de cada turno."),
            e.h2("Descarga la app"),
            e.p("Con <strong>BYSD Live</strong> llevas tus turnos en el teléfono: entra en "
                "«Staff» con tu correo para verlos, confirmarlos y recibir un aviso antes "
                "de cada uno."),
            correo_turnos.botones_de_tiendas(),
            e.h2("Gestiona tu participación"),
            e.p("Desde la app o desde el portal web de voluntarios puedes consultar tus datos "
                "y tus turnos, confirmar que asistirás y pedir otros turnos disponibles."),
            e.boton("Ir al portal de voluntarios", correo_turnos.PORTAL_VOLUNTARIOS),
            e.h2("Si no puedes participar"),
            e.p("Si por algún motivo no vas a poder acompañarnos, te agradecemos que entres a "
                "la app o al portal web y canceles tu participación. Así otra persona puede "
                "cubrir tu turno a tiempo."),
            e.nota("Recibes este correo porque estás registrado como voluntario."),
        ),
    },
    {
        "id": "volunteer_shift_reminder",
        "name": "Recordatorio de Turno - Voluntario",
        "description": "Se envía 1 hora antes del inicio del turno",
        "subject": "Tu turno comienza en 1 hora - {{race_name}}",
        "category": "voluntarios",
        "merge_sources": ["race", "volunteer"],
        "content": _correo(
            e.h1("Tu turno empieza en una hora"),
            e.p("Hola <strong>{{volunteer_nombre_completo}}</strong>,"),
            e.h2("{{volunteer_puesto}}"),
            e.linea("Horario", "{{volunteer_hora_inicio}} a {{volunteer_hora_fin}}"),
            e.separador(),
            e.p("Acuérdate de la camiseta oficial de staff."),
            e.nota("{{race_name}}"),
        ),
    },
    {
        "id": "payment_reminder",
        "name": "Recordatorio de Pago",
        "description": "Se envía para recordar un pago pendiente con datos bancarios",
        "subject": "Recordatorio: Pago pendiente - {{race_name}}",
        "category": "pagos",
        "merge_sources": ["race", "athlete", "payment"],
        "content": _correo(
            e.h1("Tienes un pago pendiente"),
            e.p("Hola <strong>{{athlete_nombre_completo}}</strong>,"),
            e.p("Tu pago de inscripción para <strong>{{race_name}}</strong> sigue pendiente."),
            e.cifra("Monto a pagar", "{{payment_amount}}"),
            e.h2("Datos para el pago"),
            e.linea("Banco", "{{payment_bank_name}}"),
            e.linea("Titular", "{{payment_account_name}}"),
            e.linea("Tipo de cuenta", "{{payment_account_type}}"),
            e.linea("Número de cuenta", "{{payment_account_number}}"),
            e.linea("Número de pasaporte", "{{payment_account_id}}"),
            e.separador(),
            e.p("Cuando pagues, sube el comprobante para que confirmemos tu inscripción."),
            e.boton("Subir comprobante", "{{payment_upload_url}}"),
            e.nota("Si al final no puedes participar, puedes "
                   + e.enlace("cancelar tu registro", "{{payment_cancel_url}}") + "."),
            e.nota("{{race_name}}"),
        ),
    },
    {
        "id": "payment_deadline_reminder",
        "name": "Recordatorio de Pago con Fecha Límite",
        "description": (
            "Último aviso a quien no ha pagado, con la fecha en que se libera el cupo. "
            "La fecha va escrita en el asunto y en el cuerpo: cámbiala cada temporada."
        ),
        "subject": "Tu inscripción vence el 30 de septiembre - {{race_name}}",
        "category": "pagos",
        "merge_sources": ["race", "athlete", "payment"],
        "content": _correo(
            e.h1("Tu cupo vence el 30 de septiembre"),
            e.p("Hola <strong>{{athlete_nombre_completo}}</strong>,"),
            e.p("Tu cupo en <strong>{{race_name}}</strong> está apartado, pero todavía no "
                "nos ha llegado el pago de tu inscripción."),
            e.p("Tienes hasta el <strong>30 de septiembre</strong> para completarlo. Pasada "
                "esa fecha el espacio se libera y pasa a la siguiente persona en la lista."),
            e.cifra("Monto a pagar", "{{payment_amount}}"),
            e.h2("Datos para el pago"),
            e.linea("Banco", "{{payment_bank_name}}"),
            e.linea("Titular", "{{payment_account_name}}"),
            e.linea("Tipo de cuenta", "{{payment_account_type}}"),
            e.linea("Número de cuenta", "{{payment_account_number}}"),
            e.linea("Identificación", "{{payment_account_id}}"),
            e.separador(),
            e.p("Cuando pagues, sube el comprobante y confirmamos tu inscripción."),
            e.boton("Subir comprobante", "{{payment_upload_url}}"),
            e.nota("Si ya pagaste en estos días no hace falta que hagas nada: tu comprobante "
                   "puede estar en revisión y te llegará el correo de confirmación."),
            e.nota("Si al final no vas a participar, avísanos "
                   + e.enlace("cancelando tu registro", "{{payment_cancel_url}}")
                   + " para que otro corredor pueda tomar el lugar."),
            e.nota(_PIE_CARRERA),
        ),
    },
    {
        "id": "payment_received",
        "name": "Pago Recibido",
        "description": "Se envía cuando se recibe un comprobante de pago",
        "subject": "Pago recibido - {{race_name}}",
        "category": "pagos",
        "merge_sources": ["race", "athlete", "payment"],
        "content": _correo(
            e.h1("Recibimos tu pago"),
            e.p("Hola <strong>{{athlete_nombre_completo}}</strong>,"),
            e.p("Nos llegó tu comprobante para <strong>{{race_name}}</strong>."),
            e.linea("Monto", "{{payment_amount}}"),
            e.linea("Referencia", "{{payment_reference}}"),
            e.linea("Estado", "En revisión"),
            e.separador(),
            e.p("Lo estamos revisando. Te avisamos en cuanto quede confirmado."),
            e.nota("{{race_name}}"),
        ),
    },
    {
        "id": "payment_receipt_received",
        "name": "Comprobante de Pago Recibido",
        "description": "Se envía cuando un atleta sube su comprobante de pago",
        "subject": "Comprobante Recibido - {{race_name}}",
        "category": "pagos",
        "merge_sources": ["race", "athlete"],
        "content": _correo(
            e.h1("Comprobante recibido"),
            e.p("Hola <strong>{{athlete_nombre_completo}}</strong>,"),
            e.p("Esto es lo que nos llegó:"),
            e.linea("Fecha de pago", "{{payment_date}}"),
            e.linea("Banco origen", "{{bank_origin}}"),
            e.linea("No. de transferencia", "{{transfer_number}}"),
            e.linea("Estado", "En revisión"),
            e.separador(),
            e.p("Te avisamos por correo en cuanto el pago quede confirmado."),
            e.nota("{{race_name}}"),
        ),
    },
    {
        "id": "payment_confirmed",
        "name": "Pago Confirmado",
        "description": "Se envía cuando se confirma un pago",
        "subject": "Pago confirmado - {{race_name}}",
        "category": "pagos",
        "merge_sources": ["race", "athlete", "payment"],
        "content": _correo(
            e.h1("Pago confirmado"),
            e.p("Hola <strong>{{athlete_nombre_completo}}</strong>,"),
            e.p("Confirmamos tu pago para <strong>{{race_name}}</strong>. Tu lugar en la carrera "
                "está asegurado."),
            e.linea("Monto", "{{payment_amount}}"),
            e.linea("Fecha", "{{payment_date}}"),
            e.linea("Estado", "Confirmado"),
            e.separador(),
            e.p("En tu perfil tienes tus datos, tu inscripción y las actividades a las que "
                "puedes apuntarte."),
            e.boton("Ir a mi perfil", "{{frontend_url}}/mi-perfil"),
            e.nota("Guarda este correo: es tu comprobante de inscripción."),
            e.nota(_PIE_CARRERA),
        ),
    },
    {
        "id": "registration_courtesy",
        "name": "Inscripción Confirmada (sin costo)",
        "description": (
            "Se envía al marcar a un atleta como inscripción libre de costo "
            "(invitados y cupones de patrocinio). Confirma el cupo sin hablar de dinero: "
            "el motivo de la bonificación queda en el panel, no en el correo."
        ),
        "subject": "Inscripción confirmada - {{race_name}}",
        "category": "atletas",
        "merge_sources": ["race", "athlete"],
        "content": _correo(
            e.h1("Inscripción confirmada"),
            e.p("Hola <strong>{{athlete_nombre_completo}}</strong>,"),
            e.p("Ya tienes tu lugar en la línea de salida. No te queda ningún trámite pendiente."),
            e.linea("Carrera", "{{race_name}}"),
            e.linea("Fecha", "{{race_date}}"),
            e.linea("Estado", "Confirmada"),
            e.separador(),
            e.p("Aprovecha para revisar que tus datos estén correctos."),
            e.boton("Ir a mi perfil", "{{frontend_url}}/mi-perfil"),
            e.nota(_PIE_CARRERA),
        ),
    },
    {
        "id": "payment_period_opening",
        "name": "Apertura del Período de Pagos",
        "description": "Anuncia el inicio del período de pagos de la inscripción, con fecha límite del 15 de septiembre",
        "subject": "Inicia el período de pagos - {{race_name}}",
        "category": "pagos",
        "merge_sources": ["race", "athlete", "payment"],
        "content": _correo(
            e.h1("Abre el período de pagos"),
            e.p("Hola <strong>{{athlete_nombre_completo}}</strong>,"),
            e.p("Ya puedes pagar tu inscripción para <strong>{{race_name}}</strong>."),
            e.cifra("Tienes hasta el", "15 de septiembre"),
            e.h2("Datos para el pago"),
            e.linea("Monto", "{{payment_amount}}"),
            e.linea("Banco", "{{payment_bank_name}}"),
            e.linea("Titular", "{{payment_account_name}}"),
            e.linea("Tipo de cuenta", "{{payment_account_type}}"),
            e.linea("Número de cuenta", "{{payment_account_number}}"),
            e.linea("Número de pasaporte", "{{payment_account_id}}"),
            e.h2("Cómo notificar tu pago"),
            e.lista([
                "Haz el pago con los datos de arriba.",
                "Entra a tu perfil en el sitio.",
                "Ve a <strong>Carreras inscritas</strong>.",
                "Pulsa <strong>Notificar pago</strong> y adjunta el comprobante.",
            ]),
            e.boton("Ir a mi perfil", "{{frontend_url}}/mi-perfil"),
            e.separador(),
            e.p("<strong>Importante:</strong> a partir del <strong>15 de septiembre</strong>, si no "
                "hemos recibido tu pago, tu inscripción se cancela y el lugar pasa a la lista "
                "de espera."),
            e.nota(_PIE_CARRERA),
        ),
    },
    {
        "id": "email_verification",
        "name": "Verificación de Email",
        "description": "Se envía con el código de verificación",
        "subject": "Código de verificación - {{race_name}}",
        "category": "sistema",
        "merge_sources": ["race", "general"],
        "content": _correo(
            e.h1("Tu código de verificación"),
            e.codigo("{{verification_code}}"),
            e.p("Escríbelo en la página donde lo pediste. Caduca en 30 minutos."),
            e.nota("{{race_name}}"),
        ),
    },
    {
        "id": "staff_verification",
        "name": "Verificación de Email - Equipo",
        "description": "Se envía a una cuenta de staff creada en la app, para que confirme su correo",
        "subject": "Confirma tu correo - {{race_name}}",
        "category": "sistema",
        "merge_sources": ["race", "general"],
        "content": _correo(
            e.h1("Confirma tu correo"),
            e.p("Hay una cuenta del equipo de <strong>{{race_name}}</strong> con este correo. "
                "Para ver tu ficha de voluntario, tus turnos y tu carnet, confirma que es tuyo "
                "con este código:"),
            e.codigo("{{verification_code}}"),
            e.boton("Escribir el código", "{{frontend_url}}/verificar-cuenta"),
            e.p("Te pedirá también la contraseña con la que creaste la cuenta. El código caduca "
                "en 30 minutos; si se te pasa, en esa misma página puedes pedir otro."),
            e.nota("Si no creaste esta cuenta, no le des el código a nadie: sin él, esa cuenta no "
                   "puede ver ningún dato tuyo. Y si eres voluntario y quieres entrar, en la app "
                   "elige «Soy voluntario y no tengo contraseña»."),
        ),
    },
    {
        "id": "admin_credentials",
        "name": "Credenciales de Administrador",
        "description": "Se envía cuando se crea un nuevo usuario admin",
        "subject": "Tus credenciales de acceso - {{race_name}}",
        "category": "sistema",
        "merge_sources": ["race", "general"],
        "content": _correo(
            e.h1("Tus credenciales de acceso"),
            e.p("Te creamos una cuenta en el panel de <strong>{{race_name}}</strong>."),
            e.linea("Usuario", "{{username}}"),
            e.linea("Contraseña", "{{password}}"),
            e.separador(),
            e.p("Cambia la contraseña la primera vez que entres."),
            e.boton("Ir al panel", "{{frontend_url}}/admin"),
            e.nota("{{race_name}}"),
        ),
    },
    {
        "id": "bib_assignment",
        "name": "Asignación de BIB",
        "description": "Se envía cuando se asigna un número de BIB al atleta",
        "subject": "Tu número de BIB: #{{athlete_bib}} - {{race_name}}",
        "category": "atletas",
        "merge_sources": ["race", "athlete"],
        "content": _correo(
            e.h1("Ya tienes número"),
            e.p("Hola <strong>{{athlete_nombre_completo}}</strong>,"),
            e.p("Este es tu número de corredor para <strong>{{race_name}}</strong>."),
            e.cifra("Tu BIB", "#{{athlete_bib}}"),
            e.p("Nos vemos en la línea de salida."),
            e.nota(_PIE_CARRERA),
        ),
    },
    {
        "id": "runner_summary",
        "name": "Resumen Post-Carrera - Corredor",
        "description": "Se envía después de la carrera con el resumen del corredor",
        "subject": "Tu resumen del {{race_name}}",
        "category": "atletas",
        "merge_sources": ["race", "athlete"],
        "content": _correo(
            e.h1("Lo que hiciste"),
            e.p("Hola <strong>{{athlete_nombre_completo}}</strong>,"),
            e.p("Gracias por correr <strong>{{race_name}}</strong>. Así quedó tu carrera:"),
            e.cifra("Vueltas", "{{athlete_laps_completed}}"),
            e.cifra("Kilómetros", "{{athlete_total_km}}"),
            e.p("Nos vemos en la próxima edición."),
            e.nota("{{race_name}}"),
        ),
    },
    {
        "id": "recordatorio_pago",
        "name": "Recordatorio de pago - con plazo o cancelar",
        "description": (
            "El recordatorio de la fecha límite, con los dos enlaces: pedir plazo "
            "abonando una parte, o cancelar y liberar el cupo"
        ),
        "subject": "Tu cupo en {{race_name}}: hasta el 30 de septiembre",
        "category": "atletas",
        "merge_sources": ["race", "athlete"],
        "content": _correo(
            e.h1("Falta tu pago"),
            e.p("Hola <strong>{{athlete_nombre_completo}}</strong>,"),
            e.p("Tu inscripción a <strong>{{race_name}}</strong> sigue pendiente de pago. "
                "El plazo para completarla vence el <strong>30 de septiembre</strong>."),
            e.separador(),
            e.h2("¿Necesitas más tiempo?"),
            e.p("No hace falta que pierdas el cupo. Puedes abonar una parte ahora "
                "—desde RD$ 1,000— y proponer tú mismo la fecha en la que saldas el "
                "resto, hasta el <strong>15 de noviembre</strong>. Con el abono "
                "aprobado, tu cupo queda reservado."),
            e.boton("Pedir más tiempo para pagar", "{{athlete_plazo_link}}"),
            e.separador(),
            e.h2("¿Ya no vas a participar?"),
            e.p("Dínoslo y liberas el cupo para alguien de la lista de espera. "
                "Se agradece más de lo que parece."),
            e.boton("Cancelar mi inscripción", "{{athlete_cancel_link}}"),
            e.separador(),
            e.p("Si ya pagaste y no nos has enviado el comprobante, hazlo desde tu "
                "perfil y no hace falta que hagas nada más.", apagado=True),
            e.nota("{{race_name}}"),
        ),
    },
    {
        "id": "cupo_no_garantizado",
        "name": "Cupo no garantizado - inscritos sin pago",
        "description": (
            "Para enviarla desde Enviar Correos a los inscritos con el cupo por confirmar: "
            "la inscripción sigue activa pero el cupo se asegura por orden de pago, con "
            "los enlaces para pagar, abonar una parte o cancelar"
        ),
        "subject": "Tu cupo en {{race_name}} aún no está garantizado",
        "category": "pagos",
        "merge_sources": ["race", "athlete"],
        "content": _correo(
            e.h1("Tu inscripción sigue activa, pero tu cupo no está garantizado"),
            e.p("Hola <strong>{{athlete_nombre_completo}}</strong>,"),
            e.p("El plazo para pagar la inscripción a <strong>{{race_name}}</strong> venció el "
                "30 de septiembre. Tu inscripción sigue activa, pero desde ahora los cupos se "
                "aseguran <strong>por orden de pago</strong>."),
            e.p("Eso quiere decir que si alguien más completa su registro y paga antes, "
                "podrías perder tu derecho a participar."),
            e.h2("Asegura tu cupo"),
            e.p("Haz la transferencia y sube el comprobante desde tu perfil. En cuanto lo "
                "revisemos, tu cupo queda asegurado."),
            e.boton("Pagar y asegurar mi cupo", "{{frontend_url}}/mi-perfil"),
            e.h2("¿Necesitas más tiempo?"),
            e.p("Sigue en pie la opción de pagar por partes: abona ahora desde RD$ 1,000 y "
                "salda el resto hasta el <strong>15 de noviembre</strong>. Con el abono "
                "aprobado, tu cupo queda asegurado igual."),
            e.boton("Abonar una parte", "{{athlete_plazo_link}}"),
            e.separador(),
            e.h2("¿Ya no vas a participar?"),
            e.p("Dínoslo y liberas el cupo para otra persona. Se agradece más de lo que parece."),
            e.boton("Cancelar mi inscripción", "{{athlete_cancel_link}}"),
            e.separador(),
            e.p("Si ya pagaste y no nos has enviado el comprobante, súbelo desde tu perfil "
                "y no hace falta que hagas nada más.", apagado=True),
            e.nota("{{race_name}}"),
        ),
    },
    {
        "id": "plazo_solicitado",
        "name": "Plazo de pago - solicitud recibida",
        "description": "Se envía cuando el atleta pide plazo y envía su abono",
        "subject": "Recibimos tu solicitud - {{race_name}}",
        "category": "atletas",
        "merge_sources": ["race", "athlete"],
        "content": _correo(
            e.h1("Solicitud recibida"),
            e.p("Hola <strong>{{athlete_nombre_completo}}</strong>,"),
            e.p("Recibimos tu abono y tu propuesta de fecha. La revisamos y te "
                "confirmamos por este mismo medio."),
            e.linea("Abonaste", "RD$ {{plazo_monto}}"),
            e.linea("Queda por pagar", "RD$ {{plazo_restante}}"),
            e.linea("Fecha que propones", "{{plazo_fecha}}"),
            e.separador(),
            e.p("Tu cupo queda reservado en cuanto aprobemos la solicitud.", apagado=True),
            e.nota("{{race_name}}"),
        ),
    },
    {
        "id": "plazo_aprobado",
        "name": "Plazo de pago - aprobado",
        "description": "Se envía cuando la organización aprueba el plazo",
        "subject": "Tu cupo está reservado - {{race_name}}",
        "category": "atletas",
        "merge_sources": ["race", "athlete"],
        "content": _correo(
            e.h1("Cupo reservado"),
            e.p("Hola <strong>{{athlete_nombre_completo}}</strong>,"),
            e.p("Aprobamos tu abono: tu cupo en <strong>{{race_name}}</strong> queda "
                "reservado."),
            e.linea("Abonado", "RD$ {{plazo_monto}}"),
            e.linea("Queda por pagar", "RD$ {{plazo_restante}}"),
            e.linea("Fecha acordada", "{{plazo_fecha}}"),
            e.separador(),
            e.p("Cuando completes el pago, sube el comprobante desde tu perfil."),
            e.nota("{{race_name}}"),
        ),
    },
    {
        "id": "plazo_rechazado",
        "name": "Plazo de pago - no aprobado",
        "description": "Se envía cuando la organización no aprueba el plazo",
        "subject": "Sobre tu solicitud de plazo - {{race_name}}",
        "category": "atletas",
        "merge_sources": ["race", "athlete"],
        "content": _correo(
            e.h1("No pudimos aprobar tu solicitud"),
            e.p("Hola <strong>{{athlete_nombre_completo}}</strong>,"),
            e.p("Revisamos tu solicitud de plazo para <strong>{{race_name}}</strong> y "
                "no pudimos aprobarla."),
            e.linea("Motivo", "{{plazo_motivo}}"),
            e.separador(),
            e.p("Puedes volver a enviarla corrigiendo lo que haga falta:"),
            e.boton("Enviar otra solicitud", "{{athlete_plazo_link}}"),
            e.nota("{{race_name}}"),
        ),
    },
    {
        "id": "baja_inscripcion",
        "name": "Baja por falta de pago - con enlace para volver",
        "description": (
            "Se envía al dar de baja, desde la lista de Atletas, a quien no pagó, ni abonó, "
            "ni tiene compromiso de pago. Lamenta la baja, explica por qué no se pudo esperar "
            "y deja el enlace para solicitar volver proponiendo la fecha de pago"
        ),
        "subject": "Tu inscripción a {{race_name}} quedó dada de baja",
        "category": "pagos",
        "merge_sources": ["race", "athlete"],
        "content": _correo(
            e.h1("Lamentamos no contar contigo"),
            e.p("Hola <strong>{{athlete_nombre_completo}}</strong>,"),
            e.p("Te escribimos con pena. Tu inscripción a <strong>{{race_name}}</strong> seguía "
                "sin pago, sin abono y sin un compromiso de pago acordado, y hoy la hemos dado "
                "de baja. Nos habría encantado verte en la salida."),
            e.p("Queremos explicarte por qué no pudimos esperar más. Estamos a menos de dos meses "
                "del evento y en medio queda diciembre, un mes en el que, como sabes, la actividad "
                "comercial baja mucho. Como organización tenemos que adelantar la contratación de "
                "los servicios, sobre todo los que llevan más tiempo de preparación, como las "
                "camisetas y las medallas, y solo podemos encargarlos para quienes sabemos que van "
                "a estar. Mantener cupos sin confirmar nos obligaría a pagar por corredores que "
                "quizá no lleguen, o a dejar sin camiseta o sin medalla a quien sí viene."),
            e.separador(),
            e.h2("¿Tienes una situación especial y sí vas a participar?"),
            e.p("La baja no es definitiva. Si lo que te falta es tiempo, dinos para qué fecha "
                "puedes pagar y confírmanos que vas a participar. Revisamos tu solicitud y, si la "
                "aprobamos, tu inscripción vuelve a estar activa con el cupo guardado."),
            e.boton("Quiero seguir: me comprometo a participar", "{{athlete_reactivar_link}}"),
            e.p("Mientras queden cupos, puedes hacerlo cuando quieras.", apagado=True),
            e.separador(),
            e.h2("¿Ya no vas a participar?"),
            e.p("No hace falta que hagas nada. Gracias por haberte inscrito, y si algún día "
                "quieres volver, aquí vamos a estar."),
            e.separador(),
            e.p("Si ya pagaste y no nos has enviado el comprobante, respóndenos a este correo "
                "con el comprobante y lo revisamos.", apagado=True),
            e.nota(_PIE_CARRERA),
        ),
    },
    {
        "id": "reactivacion_solicitada",
        "name": "Volver tras la baja - solicitud recibida",
        "description": "Se envía cuando el atleta dado de baja pide volver y propone su fecha de pago",
        "subject": "Recibimos tu solicitud - {{race_name}}",
        "category": "pagos",
        "merge_sources": ["race", "athlete"],
        "content": _correo(
            e.h1("Solicitud recibida"),
            e.p("Hola <strong>{{athlete_nombre_completo}}</strong>,"),
            e.p("Recibimos tu solicitud para volver a <strong>{{race_name}}</strong> y tu "
                "compromiso de participar. La revisamos y te confirmamos por este mismo medio."),
            e.linea("Fecha en la que propones pagar", "{{reactivacion_fecha}}"),
            e.separador(),
            e.p("Tu inscripción vuelve a estar activa en cuanto la aprobemos.", apagado=True),
            e.nota(_PIE_CARRERA),
        ),
    },
    {
        "id": "reactivacion_aprobada",
        "name": "Volver tras la baja - aprobada",
        "description": "Se envía cuando la organización aprueba la solicitud de volver: la inscripción vuelve con el compromiso de pago",
        "subject": "Tu inscripción vuelve a estar activa - {{race_name}}",
        "category": "pagos",
        "merge_sources": ["race", "athlete"],
        "content": _correo(
            e.h1("Cuenta con tu cupo"),
            e.p("Hola <strong>{{athlete_nombre_completo}}</strong>,"),
            e.p("Aprobamos tu solicitud: tu inscripción a <strong>{{race_name}}</strong> vuelve a "
                "estar activa y tu cupo queda asegurado por tu compromiso de pago."),
            e.linea("Te comprometiste a pagar el", "{{reactivacion_fecha}}"),
            e.separador(),
            e.p("Cuando hagas la transferencia, sube el comprobante desde tu perfil y con eso "
                "cerramos. Gracias por decírnoslo: nos vemos en la salida."),
            e.boton("Ir a mi perfil", "{{frontend_url}}/mi-perfil"),
            e.nota(_PIE_CARRERA),
        ),
    },
    {
        "id": "reactivacion_rechazada",
        "name": "Volver tras la baja - no aprobada",
        "description": "Se envía cuando la organización no aprueba la solicitud de volver",
        "subject": "Sobre tu solicitud - {{race_name}}",
        "category": "pagos",
        "merge_sources": ["race", "athlete"],
        "content": _correo(
            e.h1("No pudimos aprobar tu solicitud"),
            e.p("Hola <strong>{{athlete_nombre_completo}}</strong>,"),
            e.p("Revisamos tu solicitud para volver a <strong>{{race_name}}</strong> y no "
                "pudimos aprobarla."),
            e.linea("Motivo", "{{reactivacion_motivo}}"),
            e.separador(),
            e.p("Si crees que hay algo que no tuvimos en cuenta, respóndenos a este correo.",
                apagado=True),
            e.nota(_PIE_CARRERA),
        ),
    },
    {
        "id": "cupo_transferido_origen",
        "name": "Transferencia de cupo - a quien lo transfiere",
        "description": (
            "Se envía al atleta que transfiere su cupo desde su perfil: a quién se lo pasó, "
            "que su inscripción quedó cancelada y, si la otra persona aún no se inscribe, "
            "que puede anularla"
        ),
        "subject": "Transferiste tu cupo - {{race_name}}",
        "category": "atletas",
        "merge_sources": ["race", "athlete"],
        "content": _correo(
            e.h1("Transferiste tu cupo"),
            e.p("Hola <strong>{{athlete_nombre_completo}}</strong>,"),
            e.p("Tu cupo en <strong>{{race_name}}</strong> pasa a "
                "<strong>{{transferencia_destino}}</strong> y tu inscripción queda cancelada."),
            "{{transferencia_detalle}}",
            e.boton("Ir a mi perfil", "{{frontend_url}}/mi-perfil"),
            e.p("Si no fuiste tú quien hizo la transferencia, respóndenos a este correo cuanto antes.",
                apagado=True),
            e.nota(_PIE_CARRERA),
        ),
    },
    {
        "id": "cupo_transferido_destino",
        "name": "Transferencia de cupo - a quien lo recibe",
        "description": (
            "Se envía a quien recibe un cupo transferido por otro atleta: si ya estaba inscrito "
            "queda aplicado; si no, le explica que entre o cree su perfil con ese mismo correo "
            "y se inscriba"
        ),
        "subject": "{{transferencia_origen}} te transfirió su cupo - {{race_name}}",
        "category": "atletas",
        "merge_sources": ["race", "athlete"],
        "content": _correo(
            e.h1("Tienes un cupo"),
            e.p("Hola,"),
            e.p("<strong>{{transferencia_origen}}</strong> te transfirió su cupo en "
                "<strong>{{race_name}}</strong>."),
            "{{transferencia_detalle}}",
            e.boton("Ir a mi perfil", "{{frontend_url}}/mi-perfil"),
            e.nota(_PIE_CARRERA),
        ),
    },
    {
        "id": "inscripcion_por_transferencia",
        "name": "Transferencia de cupo - inscripción confirmada",
        "description": "Se envía a quien se inscribe con un cupo que otro atleta le transfirió",
        "subject": "Tu inscripción está confirmada - {{race_name}}",
        "category": "atletas",
        "merge_sources": ["race", "athlete"],
        "content": _correo(
            e.h1("Inscripción confirmada"),
            e.p("Hola <strong>{{athlete_nombre_completo}}</strong>,"),
            e.p("Te inscribiste en <strong>{{race_name}}</strong> con el cupo que te transfirió "
                "<strong>{{transferencia_origen}}</strong>."),
            e.linea("Tu dorsal", "{{athlete_bib}}"),
            "{{transferencia_detalle}}",
            e.boton("Ir a mi perfil", "{{frontend_url}}/mi-perfil"),
            e.nota(_PIE_CARRERA),
        ),
    },
    {
        "id": "athlete_cancellation",
        "name": "Confirmación de Cancelación - Atleta",
        "description": "Se envía cuando un atleta cancela su registro",
        "subject": "Confirmación de Cancelación - {{race_name}}",
        "category": "atletas",
        "merge_sources": ["race", "athlete"],
        "content": _correo(
            e.h1("Registro cancelado"),
            e.p("Hola <strong>{{athlete_nombre_completo}}</strong>,"),
            e.p("Tu registro para <strong>{{race_name}}</strong> queda cancelado y borrado de "
                "nuestro sistema."),
            e.linea("Razón", "{{cancellation_reason}}"),
            e.separador(),
            e.p("Si cambias de opinión, puedes volver a registrarte cuando quieras."),
            e.nota("{{race_name}}"),
        ),
    },
    {
        "id": "volunteer_cancellation",
        "name": "Confirmación de Cancelación - Voluntario",
        "description": "Se envía cuando un voluntario cancela su registro",
        "subject": "Confirmación de Cancelación - Voluntario {{race_name}}",
        "category": "voluntarios",
        "merge_sources": ["race", "volunteer"],
        "content": _correo(
            e.h1("Postulación cancelada"),
            e.p("Hola <strong>{{volunteer_nombre_completo}}</strong>,"),
            e.p("Tu postulación como voluntario para <strong>{{race_name}}</strong> queda cancelada "
                "y borrada de nuestro sistema."),
            e.linea("Razón", "{{cancellation_reason}}"),
            e.separador(),
            e.p("Si cambias de opinión, puedes postularte de nuevo cuando quieras."),
            e.nota("{{race_name}}"),
        ),
    },
    {
        "id": "volunteer_shift_rejected",
        "name": "Turno Rechazado - Voluntario",
        "description": "Se envía cuando se rechaza uno de los turnos que pidió un voluntario (sigue postulado)",
        "subject": "Sobre uno de tus turnos - {{race_name}}",
        "category": "voluntarios",
        "merge_sources": ["race", "volunteer"],
        "content": _correo(
            e.h1("Sobre uno de tus turnos"),
            e.p("Hola <strong>{{volunteer_nombre_completo}}</strong>,"),
            e.p("Gracias por ofrecerte en <strong>{{race_name}}</strong>. En este turno no vamos a "
                "poder contar contigo:"),
            e.h2("{{volunteer_puesto}}"),
            e.linea("Turno", "{{volunteer_turno}}"),
            e.linea("Día", "{{volunteer_dia}}"),
            e.linea("Horario", "{{volunteer_hora_inicio}} a {{volunteer_hora_fin}}"),
            e.linea("Motivo", "{{rechazo_motivo}}"),
            e.separador(),
            e.p("Tu postulación sigue activa: los demás turnos que pediste no se ven afectados."),
            e.nota("{{race_name}}"),
        ),
    },
    {
        "id": "volunteer_application_rejected",
        "name": "Solicitud Rechazada - Voluntario",
        "description": "Se envía cuando se rechaza la postulación completa de un voluntario",
        "subject": "Sobre tu postulación como voluntario - {{race_name}}",
        "category": "voluntarios",
        "merge_sources": ["race", "volunteer"],
        "content": _correo(
            e.h1("Sobre tu postulación"),
            e.p("Hola <strong>{{volunteer_nombre_completo}}</strong>,"),
            e.p("Gracias por ofrecerte como voluntario en <strong>{{race_name}}</strong>. En esta "
                "ocasión no vamos a poder contar contigo."),
            e.linea("Motivo", "{{rechazo_motivo}}"),
            e.separador(),
            e.p("Agradecemos de verdad tu disposición y esperamos verte en una próxima edición."),
            e.nota("{{race_name}}"),
        ),
    },
    {
        "id": "volunteer_verification_code",
        "name": "Código de Verificación - Voluntario",
        "description": "Se envía con el código de verificación para voluntarios",
        "subject": "Código de Verificación - Voluntarios {{race_name}}",
        "category": "voluntarios",
        "merge_sources": ["race", "general"],
        "content": _correo(
            e.h1("Tu código de verificación"),
            e.p("Para completar tu registro como voluntario:"),
            e.codigo("{{verification_code}}"),
            e.p("Caduca en 30 minutos."),
            e.nota("{{race_name}}"),
        ),
    },
    {
        "id": "volunteer_edit_link",
        "name": "Link de Edición - Voluntario",
        "description": "Se envía con el link para editar la postulación",
        "subject": "Link para Editar tu Postulación - {{race_name}}",
        "category": "voluntarios",
        "merge_sources": ["race", "volunteer"],
        "content": _correo(
            e.h1("Editar tu postulación"),
            e.p("Hola <strong>{{volunteer_nombre_completo}}</strong>,"),
            e.p("Desde aquí puedes cambiar tus datos y tus turnos:"),
            e.boton("Editar mi postulación", "{{volunteer_edit_link}}"),
            e.nota("Si no pediste este enlace, ignora este correo."),
            e.nota("{{race_name}}"),
        ),
    },
    {
        "id": "payment_rejected",
        "name": "Pago Rechazado",
        "description": "Se envía cuando se rechaza un comprobante de pago",
        "subject": "Comprobante de Pago Rechazado - {{race_name}}",
        "category": "pagos",
        "merge_sources": ["race", "athlete", "payment"],
        "content": _correo(
            e.h1("No pudimos verificar tu comprobante"),
            e.p("Hola <strong>{{athlete_nombre_completo}}</strong>,"),
            e.p("El comprobante que enviaste no se pudo verificar. Suele ser por una de estas "
                "razones:"),
            e.lista([
                "La imagen está borrosa o no se lee.",
                "El monto no coincide.",
                "La cuenta de destino no es la del evento.",
                "El comprobante ya se había usado.",
            ]),
            e.p("Envía uno nuevo para completar tu inscripción."),
            e.boton("Subir otro comprobante", "{{frontend_url}}/mi-perfil"),
            e.nota("{{race_name}}"),
        ),
    },
    {
        "id": "athlete_edit_code",
        "name": "Código de Acceso - Atleta",
        "description": "Se envía con el código para editar el registro del atleta",
        "subject": "Código de Acceso - {{race_name}}",
        "category": "atletas",
        "merge_sources": ["race", "athlete", "general"],
        "content": _correo(
            e.h1("Tu código de acceso"),
            e.p("Hola <strong>{{athlete_nombre_completo}}</strong>,"),
            e.p("Con este código entras a tu registro para cambiar lo que necesites:"),
            e.codigo("{{verification_code}}"),
            e.p("Caduca en 30 minutos."),
            e.nota("{{race_name}}"),
        ),
    },
    {
        "id": "password_reset",
        "name": "Recuperación de Contraseña",
        "description": "Se envía con el código para restablecer la contraseña del perfil",
        "subject": "Código para restablecer tu contraseña - {{race_name}}",
        "category": "sistema",
        "merge_sources": ["race", "athlete", "general"],
        "content": _correo(
            e.h1("Restablecer tu contraseña"),
            e.p("Hola <strong>{{athlete_nombre}}</strong>,"),
            e.p("Pediste restablecer la contraseña de tu perfil. Usa este código:"),
            e.codigo("{{verification_code}}"),
            e.p("Caduca en 30 minutos."),
            e.nota("Si no fuiste tú, ignora este correo: tu contraseña actual sigue funcionando."),
            e.nota("{{race_name}}"),
        ),
    },
]
class EmailTemplateUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    subject: Optional[str] = None
    content: Optional[str] = None


class TestEmailRequest(BaseModel):
    template_id: str
    to_email: str


# Helper function to get database
def get_db():
    from server import db
    return db


@router.get("/merge-fields")
async def get_merge_fields():
    """Get all available merge fields organized by source"""
    return MERGE_FIELDS


def _con_el_diseno_de_hoy(plantilla: dict) -> dict:
    """La plantilla tal como la ve el panel: con el diseno de hoy.

    Las guardadas llevan el HTML del dia en que se sembraron. Al enviarse se
    ponen al dia solas (`render_template`); aqui se hace lo mismo al servirlas,
    para que el editor ensene lo que de verdad va a salir y, si se edita y se
    guarda, quede ya escrita con el diseno nuevo.
    """
    if plantilla and plantilla.get("content"):
        plantilla = {**plantilla, "content": e.al_dia(plantilla["content"])}
    return plantilla


@router.get("/")
async def get_templates(db=Depends(get_db)):
    """Get all email templates"""
    templates = await db.email_templates.find({}, {"_id": 0}).to_list(100)
    
    # If no templates exist, initialize with defaults
    if not templates:
        for template in DEFAULT_TEMPLATES:
            template_copy = template.copy()
            template_copy["created_at"] = datetime.now(timezone.utc)
            template_copy["updated_at"] = datetime.now(timezone.utc)
            await db.email_templates.insert_one(template_copy)
        templates = await db.email_templates.find({}, {"_id": 0}).to_list(100)
    else:
        # Check for missing templates and add them
        existing_ids = {t["id"] for t in templates}
        for template in DEFAULT_TEMPLATES:
            if template["id"] not in existing_ids:
                template_copy = template.copy()
                template_copy["created_at"] = datetime.now(timezone.utc)
                template_copy["updated_at"] = datetime.now(timezone.utc)
                await db.email_templates.insert_one(template_copy)
        
        # Refresh list if we added any
        if len(existing_ids) < len(DEFAULT_TEMPLATES):
            templates = await db.email_templates.find({}, {"_id": 0}).to_list(100)

    return [_con_el_diseno_de_hoy(t) for t in templates]


@router.get("/{template_id}")
async def get_template(template_id: str, db=Depends(get_db)):
    """Get a specific email template"""
    template = await db.email_templates.find_one({"id": template_id}, {"_id": 0})
    
    if not template:
        raise HTTPException(status_code=404, detail="Plantilla no encontrada")

    return _con_el_diseno_de_hoy(template)


@router.put("/{template_id}")
async def update_template(template_id: str, update: EmailTemplateUpdate, db=Depends(get_db)):
    """Update an email template"""
    template = await db.email_templates.find_one({"id": template_id})
    
    if not template:
        raise HTTPException(status_code=404, detail="Plantilla no encontrada")
    
    update_data = {k: v for k, v in update.dict().items() if v is not None}
    update_data["updated_at"] = datetime.now(timezone.utc)
    
    await db.email_templates.update_one(
        {"id": template_id},
        {"$set": update_data}
    )
    
    updated = await db.email_templates.find_one({"id": template_id}, {"_id": 0})
    return updated


@router.post("/reset-all")
async def reset_all_templates(db=Depends(get_db)):
    """Reset every template to its default content (discards manual edits)."""
    now = datetime.now(timezone.utc)
    for default in DEFAULT_TEMPLATES:
        default_copy = default.copy()
        default_copy["updated_at"] = now
        await db.email_templates.update_one(
            {"id": default["id"]},
            {"$set": default_copy},
            upsert=True
        )
    return {"message": f"{len(DEFAULT_TEMPLATES)} plantillas restablecidas a valores por defecto"}


@router.post("/reset/{template_id}")
async def reset_template(template_id: str, db=Depends(get_db)):
    """Reset a template to its default content"""
    default = next((t for t in DEFAULT_TEMPLATES if t["id"] == template_id), None)
    
    if not default:
        raise HTTPException(status_code=404, detail="Plantilla por defecto no encontrada")
    
    default_copy = default.copy()
    default_copy["updated_at"] = datetime.now(timezone.utc)
    
    await db.email_templates.update_one(
        {"id": template_id},
        {"$set": default_copy},
        upsert=True
    )
    
    return {"message": "Plantilla restablecida a valores por defecto"}


@router.post("/test")
async def send_test_email(request: TestEmailRequest, db=Depends(get_db)):
    """Send a test email with sample data"""
    from services.template_email_service import render_template, send_templated_email_with_error

    template = await db.email_templates.find_one({"id": request.template_id}, {"_id": 0})
    
    if not template:
        raise HTTPException(status_code=404, detail="Plantilla no encontrada")
    
    # Get active race for sample data
    race_config = await db.race_configurations.find_one({"is_active": True}, {"_id": 0})
    
    # Build sample data based on merge sources
    sample_data = {
        # Race data
        "race_name": race_config.get("name", "Backyard Ultra Santo Domingo 2027") if race_config else "Backyard Ultra Santo Domingo 2027",
        "race_code": race_config.get("code", "BYSD-2027") if race_config else "BYSD-2027",
        "race_date": race_config.get("date", "23 de Enero, 2027") if race_config else "23 de Enero, 2027",
        "race_location": race_config.get("location", "Santo Domingo, RD") if race_config else "Santo Domingo, RD",
        "race_logo_url": race_config.get("logo_url", "") if race_config else "",
        "frontend_url": "https://backyardultrasantodomingo.com",
        
        # Athlete data (sample)
        "athlete_nombre": "Juan",
        "athlete_apellidos": "Pérez García",
        "athlete_nombre_completo": "Juan Pérez García",
        "athlete_email": request.to_email,
        "athlete_bib": "042",
        "athlete_nacionalidad": "DOM",
        "athlete_sexo": "Masculino",
        "athlete_telefono": "+1 809-555-1234",
        "athlete_laps_completed": "12",
        "athlete_total_km": "80.4",
        "athlete_status": "active",
        "athlete_edit_link": "https://backyardultrasantodomingo.com/editar/sample-token",
        
        # Volunteer data (sample)
        "volunteer_nombre": "María",
        "volunteer_apellidos": "López Díaz",
        "volunteer_nombre_completo": "María López Díaz",
        "volunteer_email": request.to_email,
        "volunteer_telefono": "+1 809-555-5678",
        "volunteer_puesto": "Hidratación - Punto 3",
        "volunteer_turno": "A",
        "volunteer_dia": "23 de Enero, 2027",
        "volunteer_hora_inicio": "8:00 AM",
        "volunteer_hora_fin": "12:00 PM",
        "volunteer_edit_link": "https://backyardultrasantodomingo.com/voluntarios/editar/sample-token",
        
        # Payment data (sample)
        "payment_amount": "RD$ 3,500.00",
        "payment_method": "Transferencia bancaria",
        "payment_reference": "REF-123456",
        "payment_date": "15 de Enero, 2027",
        "payment_status": "Confirmado",
        "payment_bank_name": "Banco Popular",
        "payment_account_name": "Backyard Ultra SD",
        "payment_account_number": "123-456789-0",
        "payment_account_type": "Corriente",
        "payment_account_id": "001-1234567-8",
        "payment_upload_url": "https://backyardultrasantodomingo.com/subir-comprobante",
        "payment_cancel_url": "https://backyardultrasantodomingo.com/cancelar-registro",

        # General data
        "current_date": datetime.now().strftime("%d de %B, %Y"),
        "current_year": str(datetime.now().year),
        "verification_code": "123456",
        "username": "test.user",
        "password": "TempPass123!",
    }
    
    # Render template
    rendered_subject = render_template(template["subject"], sample_data, escape=False)
    rendered_content = render_template(template["content"], sample_data)
    
    # Send test email
    success, error = await send_templated_email_with_error(
        to_email=request.to_email,
        subject=f"[PRUEBA] {rendered_subject}",
        html_content=rendered_content
    )

    if success:
        return {"message": f"Correo de prueba enviado a {request.to_email}"}
    else:
        raise HTTPException(status_code=500, detail=f"Error al enviar el correo de prueba. {error}")


@router.post("/preview")
async def preview_template(template_id: str, db=Depends(get_db)):
    """Get a rendered preview of a template with sample data"""
    from services.template_email_service import render_template
    
    template = await db.email_templates.find_one({"id": template_id}, {"_id": 0})
    
    if not template:
        raise HTTPException(status_code=404, detail="Plantilla no encontrada")
    
    # Get active race
    race_config = await db.race_configurations.find_one({"is_active": True}, {"_id": 0})
    
    # Sample data for preview
    sample_data = {
        "race_name": race_config.get("name", "Backyard Ultra Santo Domingo 2027") if race_config else "Backyard Ultra Santo Domingo 2027",
        "race_code": race_config.get("code", "BYSD-2027") if race_config else "BYSD-2027",
        "race_date": "23 de Enero, 2027",
        "race_location": "Santo Domingo, RD",
        "frontend_url": "https://backyardultrasantodomingo.com",
        "athlete_nombre": "Juan",
        "athlete_apellidos": "Pérez García",
        "athlete_nombre_completo": "Juan Pérez García",
        "athlete_bib": "042",
        "athlete_laps_completed": "12",
        "athlete_total_km": "80.4",
        "athlete_edit_link": "#",
        "volunteer_nombre_completo": "María López Díaz",
        "volunteer_puesto": "Hidratación",
        "volunteer_turno": "A",
        "volunteer_dia": "23 de Enero, 2027",
        "volunteer_hora_inicio": "8:00 AM",
        "volunteer_hora_fin": "12:00 PM",
        "volunteer_edit_link": "#",
        "payment_amount": "RD$ 3,500.00",
        "payment_reference": "REF-123456",
        "payment_date": "15 de Enero, 2027",
        "payment_bank_name": "Banco Popular",
        "payment_account_name": "Backyard Ultra SD",
        "payment_account_number": "123-456789-0",
        "payment_account_type": "Corriente",
        "payment_account_id": "001-1234567-8",
        "payment_upload_url": "https://backyardultrasantodomingo.com/subir-comprobante",
        "payment_cancel_url": "https://backyardultrasantodomingo.com/cancelar-registro",
        "verification_code": "123456",
        "username": "usuario.ejemplo",
        "password": "********",
        "current_date": datetime.now().strftime("%d de %B, %Y"),
        "current_year": str(datetime.now().year),
    }
    
    rendered_subject = render_template(template["subject"], sample_data, escape=False)
    rendered_content = render_template(template["content"], sample_data)
    
    return {
        "subject": rendered_subject,
        "content": rendered_content
    }
