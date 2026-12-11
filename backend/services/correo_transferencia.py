"""Los correos de la transferencia de cupo (`services/transferencias.py`).

Tres plantillas (`routes/email_templates.py`):

- `cupo_transferido_origen`: a quien transfiere, con a quien y si ya se aplico.
- `cupo_transferido_destino`: a quien recibe el cupo, con lo que tiene que
  hacer: si ya tenia inscripcion, nada; si no, entrar o crear su perfil con
  ese mismo correo y pulsar «Inscribirme».
- `inscripcion_por_transferencia`: a quien recibe, cuando se inscribe.

Lo que cambia de un caso a otro va en `{{transferencia_detalle}}`, armado aqui
con las piezas de `correo_estilo`, porque las plantillas no tienen
condicionales. Un fallo del correo nunca deshace la transferencia.
"""
import html
from typing import Optional

from services import correo_estilo as e
from services import plazos


def _pesos(monto: float) -> str:
    return f"RD$ {monto:,.0f}"


def lo_que_viene_con_el_cupo(cupo: dict, costo: float) -> str:
    """Lo que trae el cupo en cuanto a pago, en el correo de quien lo recibe."""
    como = plazos.estado_pago(cupo)
    if como in (plazos.PAGO_PAGADO, plazos.PAGO_SIN_COSTO):
        return e.p("El cupo viene pagado: <strong>no tienes que pagar nada</strong>.")
    saldo = plazos.saldo_pendiente(cupo, costo)
    if como == plazos.PAGO_ABONO:
        plazo = cupo.get("plazo_pago") or {}
        bloques = [
            e.p("El cupo viene con un abono aprobado. Te toca saldar lo que falta:"),
            e.linea("Abonado", _pesos(float(plazo.get("monto_abonado") or 0))),
            e.linea("Queda por pagar", _pesos(saldo)),
        ]
        if plazo.get("fecha_propuesta"):
            bloques.append(e.linea("Fecha acordada para saldar", html.escape(str(plazo["fecha_propuesta"]))))
        bloques.append(e.p("Cuando pagues, sube el comprobante desde tu perfil."))
        return "".join(bloques)
    if como == plazos.PAGO_COMPROMISO:
        compromiso = cupo.get("compromiso_pago") or {}
        bloques = [
            e.p("El cupo viene asegurado por un compromiso de pago acordado con la "
                "organización. Te toca pagarlo:"),
            e.linea("Queda por pagar", _pesos(saldo)),
        ]
        if compromiso.get("fecha"):
            bloques.append(e.linea("Fecha acordada", html.escape(str(compromiso["fecha"]))))
        bloques.append(e.p("Cuando pagues, sube el comprobante desde tu perfil."))
        return "".join(bloques)
    return ""


def detalle_para_el_origen(estado: str) -> str:
    if estado == "aplicada":
        return e.p("Esa persona ya estaba inscrita: el cupo y tu dorsal ya son suyos.")
    return "".join([
        e.p("Le escribimos para que se inscriba con ese mismo correo. En cuanto lo haga, "
            "el cupo y tu dorsal pasan a ser suyos."),
        e.p("Mientras no se inscriba puedes anular la transferencia desde tu perfil, y tu "
            "inscripción vuelve a estar como estaba.", apagado=True),
    ])


def detalle_para_el_destino(estado: str, tiene_perfil: bool, correo: str, cupo: dict,
                             costo: float, bib: Optional[str]) -> str:
    bloques = []
    if estado == "aplicada":
        bloques.append(e.p("Tu inscripción ya tiene el cupo."))
        if bib:
            bloques.append(e.linea("Tu dorsal", html.escape(str(bib))))
    else:
        correo = html.escape(correo)
        pasos = (
            [f"Entra en tu perfil del sitio con este mismo correo: <strong>{correo}</strong>."]
            if tiene_perfil else
            [f"Crea tu perfil de corredor en el sitio con este mismo correo: <strong>{correo}</strong>. "
             "Con otro correo el cupo no aparece.",
             "Completa tus datos."]
        )
        pasos.append("En «Mis Inscripciones», pulsa «Inscribirme» en la carrera y envía el formulario. "
                     "Tu inscripción queda confirmada al momento.")
        bloques += [e.h2("Qué tienes que hacer"), e.lista(pasos)]
    bloques.append(lo_que_viene_con_el_cupo(cupo, costo))
    return "".join(bloques)
