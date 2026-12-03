"""Las reglas de la baja de quien no formalizo el pago (`services/bajas.py`).

No tocan la base de datos: entra la inscripcion y sale lo que se escribe, o el
error que ve el atleta. Lo que protegen: que no se de de baja a quien ya movio
ficha, que la baja no borre nada y se pueda deshacer, y que pedir volver exija
fecha y palabra.

    backend/.venv/bin/python -m pytest tests/test_bajas.py -v
"""
import os
import sys
from datetime import date, datetime, timezone

import pytest
from fastapi import HTTPException

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("JWT_SECRET_KEY", "clave-solo-para-tests-" + "x" * 40)

from services import bajas, cupos, plazos  # noqa: E402

HOY = date(2026, 12, 3)
AHORA = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


def inscrito(**extra):
    return {"status": "registered", "payment_status": "pending", "email": "a@b.c", **extra}


# ---------------- A quien se da de baja ----------------


def test_se_da_de_baja_a_quien_no_pago_ni_tiene_acuerdo():
    assert bajas.puede_darse_de_baja(inscrito()) is None
    # Quien venia de la lista de espera de antes, igual.
    assert bajas.puede_darse_de_baja(inscrito(status="waitlist")) is None


@pytest.mark.parametrize("registro", [
    inscrito(payment_status="paid"),
    inscrito(inscripcion_cortesia=True),
    inscrito(plazo_pago={"estado": "aprobado"}),
    inscrito(compromiso_pago={"nota": "va", "por": "admin"}),
])
def test_no_se_da_de_baja_a_quien_tiene_el_cupo_asegurado(registro):
    assert "asegurado" in bajas.puede_darse_de_baja(registro)


@pytest.mark.parametrize("registro", [
    inscrito(payment_receipt={"status": "pending_review"}),
    inscrito(plazo_pago={"estado": "pendiente"}),
])
def test_no_se_da_de_baja_a_quien_tiene_algo_en_revision(registro):
    assert "revis" in bajas.puede_darse_de_baja(registro)


def test_no_se_da_de_baja_dos_veces_ni_a_una_cancelada():
    assert "ya está dada de baja" in bajas.puede_darse_de_baja(inscrito(status="baja"))
    assert "cancelada" in bajas.puede_darse_de_baja(inscrito(status="cancelled"))


def test_el_filtro_de_candidatos_es_el_del_aviso_de_cupo_por_confirmar():
    """Lo que recibio «tu cupo no esta garantizado» es lo que se da de baja."""
    filtro = bajas.filtro_sin_pago_ni_acuerdo("BYSD-2027")
    assert filtro["race_code"] == "BYSD-2027"
    assert filtro["status"] == {"$nin": ["cancelled", "baja"]}
    assert filtro["payment_status"] == {"$ne": "paid"}
    assert filtro["inscripcion_cortesia"] == {"$ne": True}
    assert filtro["plazo_pago.estado"] == {"$nin": ["aprobado", "pendiente"]}
    assert filtro["payment_receipt.status"] == {"$ne": "pending_review"}
    assert filtro["compromiso_pago"] == {"$exists": False}


# ---------------- La marca ----------------


def test_la_baja_marca_y_recuerda_el_estado_de_antes():
    cambios = bajas.marca_de_baja(inscrito(status="waitlist"), "admin", "  Sin pago a 3-dic ", AHORA)
    assert cambios["status"] == "baja"
    assert cambios["baja"] == {
        "at": AHORA, "por": "admin", "motivo": "Sin pago a 3-dic", "estado_anterior": "waitlist",
    }


def test_una_baja_no_cuenta_para_el_cupo_ni_se_le_habla_de_el():
    de_baja = inscrito(status="baja")
    assert cupos.situacion(de_baja, {"para_pagar": 5}) == cupos.CANCELADO
    assert cupos.contar([de_baja, inscrito(payment_status="paid")], 10)["asegurados"] == 1
    assert cupos.contar([de_baja], 10)["por_confirmar"] == 0
    assert cupos.para_el_corredor(de_baja, {"para_pagar": 5})["mensaje"] == ""


def test_una_baja_no_puede_pedir_plazo_y_se_le_dice_por_que():
    assert "dada de baja" in plazos.puede_solicitar(inscrito(status="baja"))


# ---------------- Pedir volver ----------------


def test_solo_pide_volver_quien_esta_de_baja_y_no_lo_pidio_ya():
    assert bajas.puede_solicitar_reactivacion(inscrito(status="baja")) is None
    assert "activa" in bajas.puede_solicitar_reactivacion(inscrito())
    assert "cancelada" in bajas.puede_solicitar_reactivacion(inscrito(status="cancelled"))
    pendiente = inscrito(status="baja", baja={"solicitud": {"estado": "pendiente"}})
    assert "en revisión" in bajas.puede_solicitar_reactivacion(pendiente)


def test_una_solicitud_rechazada_se_puede_volver_a_enviar():
    rechazada = inscrito(status="baja", baja={"solicitud": {"estado": "rechazada"}})
    assert bajas.puede_solicitar_reactivacion(rechazada) is None


def test_la_solicitud_normal_queda_pendiente_con_su_fecha():
    guardado = bajas.revisar_solicitud("2026-12-20", "  Cobro el 18  ", True, desde=HOY)
    assert guardado["estado"] == "pendiente"
    assert guardado["fecha_pago"] == "2026-12-20"
    assert guardado["mensaje"] == "Cobro el 18"
    assert guardado["solicitada_at"].tzinfo is not None


def test_pedir_volver_exige_dar_la_palabra():
    with pytest.raises(HTTPException) as e:
        bajas.revisar_solicitud("2026-12-20", "", False, desde=HOY)
    assert "Confirma" in e.value.detail


@pytest.mark.parametrize("fecha", ["", None, "ayer", "2026-12-02"])
def test_pedir_volver_exige_una_fecha_de_hoy_en_adelante(fecha):
    with pytest.raises(HTTPException):
        bajas.revisar_solicitud(fecha, "", True, desde=HOY)


def test_hoy_mismo_vale_como_fecha():
    assert bajas.revisar_solicitud("2026-12-03", None, True, desde=HOY)["fecha_pago"] == "2026-12-03"


def test_el_mensaje_tiene_tope():
    with pytest.raises(HTTPException):
        bajas.revisar_solicitud("2026-12-20", "x" * (bajas.MENSAJE_MAXIMO + 1), True, desde=HOY)


# ---------------- Volver ----------------


def test_reactivar_desde_el_panel_devuelve_el_estado_de_antes_sin_compromiso():
    registro = inscrito(status="baja", baja={"estado_anterior": "waitlist", "at": AHORA})
    cambios = bajas.reactivacion(registro, "admin", AHORA)
    assert cambios["status"] == "waitlist"
    assert cambios["baja.reactivada_por"] == "admin"
    assert "compromiso_pago" not in cambios


def test_aprobar_la_solicitud_toma_el_compromiso_con_la_fecha_propuesta():
    registro = inscrito(status="baja", baja={
        "estado_anterior": "registered",
        "solicitud": {"estado": "pendiente", "fecha_pago": "2026-12-20", "mensaje": "Cobro el 18"},
    })
    cambios = bajas.reactivacion(registro, "admin", AHORA, con_compromiso=True)
    assert cambios["status"] == "registered"
    assert cambios["compromiso_pago"] == {
        "nota": "Solicitó volver tras la baja: Cobro el 18",
        "fecha": "2026-12-20", "por": "admin", "at": AHORA,
    }


def test_el_compromiso_saca_de_la_lista_de_espera_a_quien_venia_de_ella():
    registro = inscrito(status="baja", baja={"estado_anterior": "waitlist", "solicitud": {"fecha_pago": "2026-12-20"}})
    cambios = bajas.reactivacion(registro, "admin", AHORA, con_compromiso=True)
    assert cambios["status"] == "registered"
    assert cambios["compromiso_pago"]["nota"] == "Solicitó volver tras la baja"


def test_sin_estado_anterior_vuelve_como_inscrito():
    assert bajas.reactivacion(inscrito(status="baja", baja={}), "admin", AHORA)["status"] == "registered"


def test_solo_se_reactiva_lo_que_esta_de_baja():
    assert bajas.puede_reactivar(inscrito(status="baja")) is None
    assert bajas.puede_reactivar(inscrito()) is not None
