"""El plazo para terminar de pagar la inscripcion.

No toca la base de datos: entran los datos del formulario y sale lo que se
guarda, o el error que ve el atleta. Se prueba aqui porque es donde duele
equivocarse -- un abono corto o una fecha pasada del tope dejan un cupo
bloqueado por alguien que no va a pagar, que es lo que este plazo existe
para evitar.
"""
import os
import sys
from datetime import date, timedelta

import pytest
from fastapi import HTTPException

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services import plazos  # noqa: E402

COSTO = 4000.0
HOY = date(2026, 9, 28)


# Centinela: `fecha or "..."` se tragaria los casos de "" y None, que son
# justo dos de los que hay que comprobar.
SIN_DECIR = object()


def solicitar(monto=2000, fecha=SIN_DECIR, costo=COSTO, desde=HOY):
    if fecha is SIN_DECIR:
        fecha = "2026-11-10"
    return plazos.revisar_solicitud(monto, fecha, costo, desde=desde)


# ---------------- El abono ----------------


def test_una_solicitud_normal_se_guarda_pendiente():
    """Pendiente y no aprobada: el cupo se asegura al revisarla, no al enviarla."""
    guardado = solicitar(monto=2000, fecha="2026-10-30")
    assert guardado["estado"] == plazos.PENDIENTE
    assert guardado["monto_abonado"] == 2000.0
    assert guardado["fecha_propuesta"] == "2026-10-30"


def test_el_abono_minimo_son_mil_pesos():
    assert plazos.ABONO_MINIMO == 1000.0
    assert solicitar(monto=1000)["monto_abonado"] == 1000.0

    with pytest.raises(HTTPException) as caida:
        solicitar(monto=999)
    assert caida.value.status_code == 400
    assert "1,000" in caida.value.detail


def test_el_abono_no_puede_pasarse_del_costo():
    """Un abono mayor que el total es un error de tecleo, no un regalo."""
    assert solicitar(monto=COSTO)["monto_abonado"] == COSTO
    with pytest.raises(HTTPException):
        solicitar(monto=COSTO + 1)


@pytest.mark.parametrize("basura", ["", None, "dos mil", "1.000,50"])
def test_un_monto_que_no_es_numero_se_rechaza(basura):
    with pytest.raises(HTTPException) as caida:
        solicitar(monto=basura)
    assert caida.value.status_code == 400


def test_sin_costo_configurado_no_se_pone_tope_al_abono():
    """Una carrera sin precio no puede rechazar un abono por pasarse de el."""
    assert solicitar(monto=99999, costo=0)["monto_abonado"] == 99999.0


# ---------------- La fecha ----------------


def test_hoy_mismo_vale_como_fecha():
    assert solicitar(fecha=HOY.isoformat())["fecha_propuesta"] == HOY.isoformat()


def test_una_fecha_de_ayer_se_rechaza():
    with pytest.raises(HTTPException) as caida:
        solicitar(fecha=(HOY - timedelta(days=1)).isoformat())
    assert "anterior a hoy" in caida.value.detail


def test_el_tope_es_el_15_de_noviembre():
    assert plazos.FECHA_TOPE == date(2026, 11, 15)
    assert solicitar(fecha="2026-11-15")["fecha_propuesta"] == "2026-11-15"

    with pytest.raises(HTTPException) as caida:
        solicitar(fecha="2026-11-16")
    assert "15/11/2026" in caida.value.detail


@pytest.mark.parametrize("basura", ["", None, "mañana", "15-11-2026", "2026-13-01"])
def test_una_fecha_que_no_es_fecha_se_rechaza(basura):
    with pytest.raises(HTTPException) as caida:
        solicitar(fecha=basura)
    assert caida.value.status_code == 400


# ---------------- Quien puede pedirlo ----------------


def registro(**extra):
    return {"status": "registered", "payment_status": "pending", **extra}


def test_un_inscrito_pendiente_puede_pedirlo():
    assert plazos.puede_solicitar(registro()) is None


def test_la_lista_de_espera_de_antes_ya_no_impide_abonar():
    """Si quedan cupos o no lo decide `services/cupos.py`, no el estado guardado."""
    assert plazos.puede_solicitar(registro(status="waitlist")) is None


def test_quien_ya_pago_no_lo_necesita():
    motivo = plazos.puede_solicitar(registro(payment_status="paid"))
    assert motivo and "pagada completa" in motivo


def test_no_se_pide_dos_veces():
    """Una segunda solicitud sobre una sin revisar solo duplica el trabajo."""
    motivo = plazos.puede_solicitar(registro(plazo_pago={"estado": plazos.PENDIENTE}))
    assert motivo and "en revisión" in motivo

    motivo = plazos.puede_solicitar(registro(plazo_pago={"estado": plazos.APROBADO}))
    assert motivo and "plazo aprobado" in motivo


def test_con_un_comprobante_en_revision_se_espera():
    motivo = plazos.puede_solicitar(
        registro(payment_receipt={"status": "pending_review"})
    )
    assert motivo and "comprobante en revisión" in motivo


def test_una_solicitud_rechazada_se_puede_volver_a_intentar():
    """Se rechaza por una fecha mala, se corrige y se vuelve a enviar."""
    assert plazos.puede_solicitar(registro(plazo_pago={"estado": plazos.RECHAZADO})) is None


# ---------------- El cupo ----------------


def test_el_cupo_no_se_asegura_con_solo_enviar_la_solicitud():
    """Si bastara con enviarla, cualquiera reserva un cupo escribiendo una fecha."""
    assert not plazos.cupo_asegurado(registro(plazo_pago={"estado": plazos.PENDIENTE}))
    assert plazos.cupo_asegurado(registro(plazo_pago={"estado": plazos.APROBADO}))
    assert plazos.cupo_asegurado(registro(payment_status="paid"))
    assert not plazos.cupo_asegurado(registro())


def test_lo_que_queda_por_pagar():
    assert plazos.restante({"monto_abonado": 1500}, COSTO) == 2500.0
    assert plazos.restante(None, COSTO) == COSTO
    # Nunca negativo, aunque el abono sea mayor por un ajuste a mano
    assert plazos.restante({"monto_abonado": 9999}, COSTO) == 0


# ---------------- Abonos subidos como pago completo ----------------
#
# Hay quien paga una parte y la sube por el boton del pago completo. Si el
# panel la aprueba tal cual, lo que falta desaparece de los papeles. Dos
# frenos: el atleta declara cuanto pago, y el panel puede tomar el comprobante
# como abono en vez de aprobarlo o rechazarlo.


def test_lo_esperado_es_el_costo_o_lo_que_faltaba():
    assert plazos.monto_esperado(registro(), COSTO) == COSTO
    aprobado = registro(plazo_pago={"estado": plazos.APROBADO, "monto_abonado": 1500})
    assert plazos.monto_esperado(aprobado, COSTO) == 2500.0
    # Un plazo sin aprobar no descuenta: ese abono todavia no cuenta
    pendiente = registro(plazo_pago={"estado": plazos.PENDIENTE, "monto_abonado": 1500})
    assert plazos.monto_esperado(pendiente, COSTO) == COSTO


def test_el_pago_completo_pasa_y_el_abono_se_frena():
    assert plazos.comprobar_pago_completo(COSTO, registro(), COSTO) == COSTO
    assert plazos.comprobar_pago_completo("4000", registro(), COSTO) == COSTO
    # Pagar de mas no es un abono; se guarda lo declarado
    assert plazos.comprobar_pago_completo(COSTO + 500, registro(), COSTO) == COSTO + 500

    with pytest.raises(HTTPException) as caida:
        plazos.comprobar_pago_completo(2000, registro(), COSTO)
    assert caida.value.status_code == 400
    assert "abono" in caida.value.detail
    assert "4,000" in caida.value.detail


def test_con_plazo_aprobado_el_pago_final_es_lo_que_faltaba():
    aprobado = registro(plazo_pago={"estado": plazos.APROBADO, "monto_abonado": 1500})
    assert plazos.comprobar_pago_completo(2500, aprobado, COSTO) == 2500.0
    with pytest.raises(HTTPException):
        plazos.comprobar_pago_completo(2000, aprobado, COSTO)


@pytest.mark.parametrize("sin_monto", [None, ""])
def test_sin_monto_declarado_no_se_comprueba_nada(sin_monto):
    """Las apps ya instaladas no mandan el monto; no se les puede cerrar la puerta."""
    assert plazos.comprobar_pago_completo(sin_monto, registro(), COSTO) is None


@pytest.mark.parametrize("basura", ["cero", "0", "-100"])
def test_un_monto_que_no_sirve_se_rechaza(basura):
    with pytest.raises(HTTPException) as caida:
        plazos.comprobar_pago_completo(basura, registro(), COSTO)
    assert caida.value.status_code == 400


def test_sin_costo_configurado_cualquier_monto_pasa():
    assert plazos.comprobar_pago_completo(100, registro(), 0) == 100.0


RECIBO = {
    "image_path": "/api/uploads/receipts/receipt_x.jpg",
    "payment_date": "2026-09-28",
    "bank_origin": "Banreservas",
    "transfer_number": "123",
    "submitted_at": "2026-09-28T10:00:00",
    "status": "pending_review",
}


def test_solo_se_mueve_un_comprobante_en_revision():
    assert plazos.puede_pasar_a_plazo(registro(payment_receipt=RECIBO)) is None
    assert plazos.puede_pasar_a_plazo(registro()) is not None
    aprobado = {**RECIBO, "status": "approved"}
    motivo = plazos.puede_pasar_a_plazo(registro(payment_receipt=aprobado, payment_status="paid"))
    assert motivo and "en revisión" in motivo
    rechazado = {**RECIBO, "status": "rejected"}
    assert plazos.puede_pasar_a_plazo(registro(payment_receipt=rechazado)) is not None


def test_con_plazo_aprobado_el_comprobante_es_el_pago_final_y_no_se_mueve():
    con_plazo = registro(payment_receipt=RECIBO,
                         plazo_pago={"estado": plazos.APROBADO, "monto_abonado": 1500})
    motivo = plazos.puede_pasar_a_plazo(con_plazo)
    assert motivo and "pago final" in motivo


def test_el_comprobante_pasa_al_plazo_con_sus_datos():
    solicitud = plazos.desde_comprobante(RECIBO, 1500, "2026-11-01", COSTO, desde=HOY)
    assert solicitud["estado"] == plazos.PENDIENTE
    assert solicitud["monto_abonado"] == 1500.0
    assert solicitud["fecha_propuesta"] == "2026-11-01"
    assert solicitud["origen"] == "comprobante"
    # El comprobante viaja con la solicitud, pero sin el estado de revision
    assert solicitud["comprobante"] == {
        "image_path": RECIBO["image_path"],
        "payment_date": "2026-09-28",
        "bank_origin": "Banreservas",
        "transfer_number": "123",
    }


@pytest.mark.parametrize("sin_fecha", [None, ""])
def test_sin_fecha_propuesta_queda_por_acordar(sin_fecha):
    """El atleta no propuso fecha y la organizacion no la dio: queda sin fecha."""
    solicitud = plazos.desde_comprobante(RECIBO, 1500, sin_fecha, COSTO, desde=HOY)
    assert solicitud["fecha_propuesta"] is None


def test_al_mover_rigen_las_reglas_del_abono_pero_no_el_tope_de_la_fecha():
    """La fecha la concede la organizacion: pasado el tope seguia haciendo falta
    tomar comprobantes como abono."""
    with pytest.raises(HTTPException):
        plazos.desde_comprobante(RECIBO, 500, None, COSTO, desde=HOY)
    tarde = (plazos.FECHA_TOPE + timedelta(days=30)).isoformat()
    assert plazos.desde_comprobante(RECIBO, 1500, tarde, COSTO, desde=HOY)["fecha_propuesta"] == tarde
    pasado_el_tope = plazos.FECHA_TOPE + timedelta(days=1)
    assert plazos.desde_comprobante(RECIBO, 1500, tarde, COSTO, desde=pasado_el_tope)["fecha_propuesta"] == tarde
    with pytest.raises(HTTPException):
        plazos.desde_comprobante(RECIBO, 1500, (HOY - timedelta(days=1)).isoformat(), COSTO, desde=HOY)
    with pytest.raises(HTTPException):
        plazos.desde_comprobante(RECIBO, 1500, "mañana", COSTO, desde=HOY)


def test_el_tope_sigue_rigiendo_para_lo_que_pide_el_atleta():
    with pytest.raises(HTTPException):
        solicitar(fecha=(plazos.FECHA_TOPE + timedelta(days=1)).isoformat())
    with pytest.raises(HTTPException):
        solicitar(fecha="")


# ---------------- Como se ve el pago en el panel ----------------


def test_el_estado_del_pago_distingue_el_abono():
    assert plazos.estado_pago(registro()) == plazos.PAGO_PENDIENTE
    assert plazos.estado_pago(registro(payment_status="paid")) == plazos.PAGO_PAGADO
    con_abono = registro(plazo_pago={"estado": plazos.APROBADO, "monto_abonado": 1500})
    assert plazos.estado_pago(con_abono) == plazos.PAGO_ABONO
    # Un plazo sin aprobar no es un abono: ese dinero todavia no cuenta
    sin_aprobar = registro(plazo_pago={"estado": plazos.PENDIENTE, "monto_abonado": 1500})
    assert plazos.estado_pago(sin_aprobar) == plazos.PAGO_PENDIENTE


def test_el_compromiso_de_pago_se_distingue_y_debe_el_costo_entero():
    """No entro dinero: el estado lo dice y el saldo es el costo. Un abono
    aprobado o un pago mandan sobre el compromiso, que queda de historia."""
    compromiso = registro(compromiso_pago={"nota": "Va", "fecha": None, "por": "admin"})
    assert plazos.estado_pago(compromiso) == plazos.PAGO_COMPROMISO
    assert plazos.saldo_pendiente(compromiso, COSTO) == COSTO
    assert plazos.estado_pago(registro(compromiso_pago={"nota": ""}, payment_status="paid")) == plazos.PAGO_PAGADO
    con_abono = registro(compromiso_pago={"nota": ""},
                         plazo_pago={"estado": plazos.APROBADO, "monto_abonado": 1500})
    assert plazos.estado_pago(con_abono) == plazos.PAGO_ABONO


def test_la_cortesia_manda_sobre_el_estado_del_pago():
    """Por dentro cuenta como pagado, pero decir pagado esconde que entro sin costo."""
    cortesia = registro(payment_status="paid", inscripcion_cortesia=True)
    assert plazos.estado_pago(cortesia) == plazos.PAGO_SIN_COSTO
    assert plazos.saldo_pendiente(cortesia, COSTO) == 0


def test_el_saldo_pendiente():
    assert plazos.saldo_pendiente(registro(), COSTO) == COSTO
    assert plazos.saldo_pendiente(registro(payment_status="paid"), COSTO) == 0
    con_abono = registro(plazo_pago={"estado": plazos.APROBADO, "monto_abonado": 1500})
    assert plazos.saldo_pendiente(con_abono, COSTO) == 2500.0
    # Pago el resto: ya no debe nada aunque el plazo siga ahi
    saldado = registro(payment_status="paid",
                       plazo_pago={"estado": plazos.APROBADO, "monto_abonado": 1500})
    assert plazos.saldo_pendiente(saldado, COSTO) == 0


# ---------------- Corregir un pago completo que era parcial ----------------


def pagado(**extra):
    return {
        "payment_status": "paid",
        "payment_receipt": {
            "status": "approved", "image_path": "/api/uploads/receipts/r.jpg",
            "payment_date": "2026-11-01", "bank_origin": "Popular", "transfer_number": "123",
        },
        **extra,
    }


def test_solo_se_corrige_una_inscripcion_pagada_completa():
    assert plazos.puede_corregir_a_abono(pagado()) is None
    assert plazos.puede_corregir_a_abono({"payment_status": "pending"})
    assert plazos.puede_corregir_a_abono(pagado(inscripcion_cortesia=True))
    # Con un comprobante en revision lo que toca es revisarlo.
    en_revision = pagado()
    en_revision["payment_receipt"]["status"] = "pending_review"
    assert plazos.puede_corregir_a_abono(en_revision)


def test_la_correccion_nace_aprobada_con_el_comprobante_dentro():
    plazo = plazos.corregir_a_abono(pagado(), 2500, "2026-12-20", COSTO, por="cristian", desde=HOY)
    assert plazo["estado"] == plazos.APROBADO
    assert plazo["monto_abonado"] == 2500.0
    assert plazo["fecha_propuesta"] == "2026-12-20"
    assert plazo["origen"] == plazos.ORIGEN_CORRECCION
    assert plazo["corregido_por"] == "cristian"
    assert plazo["comprobante"]["image_path"] == "/api/uploads/receipts/r.jpg"
    assert plazo["comprobante"]["transfer_number"] == "123"
    assert plazos.restante(plazo, COSTO) == 1500.0
    assert plazos.cupo_asegurado({"payment_status": "pending", "plazo_pago": plazo})


def test_lo_pagado_tiene_que_dejar_algo_por_pagar():
    """Un monto igual al costo no es un pago parcial."""
    with pytest.raises(HTTPException) as caida:
        plazos.corregir_a_abono(pagado(), COSTO, None, COSTO, desde=HOY)
    assert "no es un pago parcial" in caida.value.detail
    with pytest.raises(HTTPException):
        plazos.corregir_a_abono(pagado(), 999, None, COSTO, desde=HOY)


@pytest.mark.parametrize("sin_fecha", [None, ""])
def test_la_fecha_es_opcional_y_sin_tope(sin_fecha):
    """La concede la organizacion: no rige el tope del formulario del atleta."""
    assert plazos.corregir_a_abono(pagado(), 2000, sin_fecha, COSTO, desde=HOY)["fecha_propuesta"] is None
    tarde = (plazos.FECHA_TOPE + timedelta(days=60)).isoformat()
    assert plazos.corregir_a_abono(pagado(), 2000, tarde, COSTO, desde=HOY)["fecha_propuesta"] == tarde
    with pytest.raises(HTTPException):
        plazos.corregir_a_abono(pagado(), 2000, (HOY - timedelta(days=1)).isoformat(), COSTO, desde=HOY)


def test_sin_comprobante_se_conserva_el_del_abono_anterior():
    """Marcada pagada a mano tras un abono: el comprobante que hay es el del abono,
    y lo que se escribe es lo pagado en total."""
    registro = {
        "payment_status": "paid",
        "plazo_pago": {"estado": plazos.APROBADO, "monto_abonado": 1000,
                       "comprobante": {"image_path": "/api/uploads/receipts/abono.jpg"}},
    }
    plazo = plazos.corregir_a_abono(registro, 3000, None, COSTO, desde=HOY)
    assert plazo["comprobante"]["image_path"] == "/api/uploads/receipts/abono.jpg"
    assert plazo["correccion"]["monto_abonado_antes"] == 1000
    assert plazo["monto_abonado"] == 3000.0


def test_tras_corregir_el_panel_lo_ve_como_abono():
    plazo = plazos.corregir_a_abono(pagado(), 2500, None, COSTO, desde=HOY)
    registro = {"payment_status": "pending", "plazo_pago": plazo}
    assert plazos.estado_pago(registro) == plazos.PAGO_ABONO
    assert plazos.saldo_pendiente(registro, COSTO) == 1500.0
    # El pago final que suba tiene que cubrir lo que falta, no el costo entero.
    assert plazos.monto_esperado(registro, COSTO) == 1500.0
