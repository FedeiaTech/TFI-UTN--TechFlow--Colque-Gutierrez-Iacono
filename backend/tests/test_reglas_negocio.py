"""Suite de pruebas obligatorias para reglas de negocio P0 (Brian).
Cubre:
1. Monto de pago mayor a cero (HTTP 422).
2. Bloqueo de entrega con saldo pendiente (HTTP 400).
3. Reserva de repuesto sin disponibilidad suficiente (HTTP 400).
4. Concurrencia: dos reservas simultáneas sobre stock = 1 (solo una pasa).
5. Un pago no puede superar el saldo pendiente (HTTP 400), tampoco con dos pagos simultáneos.
6. No se crean trabajos en una orden que no está en 'recibido' o 'en_proceso' (HTTP 400).
7. Concurrencia: dos confirmar-uso simultáneos sobre el mismo trabajo (solo uno pasa, el stock baja una vez).
"""

import os
import threading
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from app.database.session import get_engine
from app.main import app
from app.models.enums import EstadoReserva, EstadoTecnicoTrabajo
from app.models import CategoriaRepuesto, HistorialEstadoTrabajo, Repuesto, RepuestoReserva, Usuario

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

client = TestClient(app)


@pytest.fixture
def usuario_id() -> int:
    with Session(get_engine()) as session:
        result = session.execute(
            insert(Usuario)
            .values(
                nombre="Técnico de prueba reglas",
                email=f"tecnico-reglas-{os.urandom(4).hex()}@test.local",
                password_hash="x",
            )
            .returning(Usuario.id)
        )
        new_id = result.scalar_one()
        session.commit()
        return new_id


@pytest.fixture
def repuesto_stock_uno_id() -> int:
    with Session(get_engine()) as session:
        categoria_id = session.execute(
            insert(CategoriaRepuesto)
            .values(nombre=f"Cat reglas {os.urandom(4).hex()}")
            .returning(CategoriaRepuesto.id)
        ).scalar_one()
        new_id = session.execute(
            insert(Repuesto)
            .values(
                nombre="Pin de carga stock 1",
                categoria_id=categoria_id,
                stock_total=1,
                precio_referencia=5000,
            )
            .returning(Repuesto.id)
        ).scalar_one()
        session.commit()
        return new_id


def _crear_orden_y_trabajo(usuario_id: int):
    """Crea cliente, equipo, orden y trabajo diagnosticado listo para cotizar."""
    cli = client.post("/api/v1/clientes", json={"nombre": "Cliente Reglas", "telefono": "11-4444-4444"})
    assert cli.status_code == 201
    cliente_id = cli.json()["id"]

    eq = client.post(
        f"/api/v1/clientes/{cliente_id}/equipos",
        json={"tipo": "celular", "marca": "Motorola", "modelo": "G52", "numero_serie": f"SN-{os.urandom(3).hex()}"},
    )
    assert eq.status_code == 201
    equipo_id = eq.json()["id"]

    ord_resp = client.post(
        "/api/v1/ordenes",
        json={
            "equipo_id": equipo_id,
            "tecnico_id": usuario_id,
            "falla_reportada": "Falla de prueba reglas",
            "estado_fisico_ingreso": "Bueno",
        },
    )
    assert ord_resp.status_code == 201
    orden_id = ord_resp.json()["id"]

    trab = client.post(
        f"/api/v1/ordenes/{orden_id}/trabajos",
        params={"usuario_id": usuario_id},
        json={"descripcion": "Reparación técnica"},
    )
    assert trab.status_code == 201
    trabajo_id = trab.json()["id"]

    diag = client.patch(
        f"/api/v1/ordenes/trabajos/{trabajo_id}/diagnosticar",
        params={"usuario_id": usuario_id},
        json={"diagnostico": "Revisado ok"},
    )
    assert diag.status_code == 200

    return orden_id, trabajo_id


def test_regla_pago_monto_debe_ser_mayor_a_cero():
    """Valida que la API rechace pagos con monto <= 0 devolviendo 422."""
    response = client.post("/api/v1/ordenes/1/pagos", json={"monto": 0})
    assert response.status_code == 422


def test_regla_bloqueo_entrega_con_saldo_pendiente(usuario_id: int, repuesto_stock_uno_id: int):
    """Valida que no se pueda entregar una orden con saldo pendiente (HTTP 400)."""
    orden_id, trabajo_id = _crear_orden_y_trabajo(usuario_id)

    # Cotizar
    cot = client.post(
        f"/api/v1/trabajos/{trabajo_id}/cotizaciones",
        params={"usuario_id": usuario_id},
        json={
            "items": [
                {
                    "tipo": "repuesto",
                    "descripcion": "Repuesto prueba",
                    "repuesto_id": repuesto_stock_uno_id,
                    "cantidad": 1,
                    "precio_unitario": "10000.00",
                }
            ]
        },
    )
    assert cot.status_code == 201
    cotizacion_id = cot.json()["id"]

    # Aprobar cotización
    dec = client.patch(
        f"/api/v1/cotizaciones/{cotizacion_id}/decidir",
        params={"usuario_id": usuario_id},
        json={"aprobar": True},
    )
    assert dec.status_code == 200

    # Confirmar uso -> pasa la orden a 'listo'
    conf = client.post(f"/api/v1/trabajos/{trabajo_id}/confirmar-uso", params={"usuario_id": usuario_id})
    assert conf.status_code == 204

    # Intentar entregar con saldo pendiente -> HTTP 400
    entrega = client.patch(f"/api/v1/ordenes/{orden_id}/entregar", params={"usuario_id": usuario_id})
    assert entrega.status_code == 400
    assert "saldo pendiente" in entrega.json()["detail"].lower()


def test_regla_reserva_repuesto_sin_disponibilidad(usuario_id: int, repuesto_stock_uno_id: int):
    """Valida el rechazo (HTTP 400) cuando la cantidad pedida supera la disponibilidad del repuesto."""
    _, trabajo_id = _crear_orden_y_trabajo(usuario_id)

    # El repuesto tiene stock 1, solicitamos 5 unidades
    response = client.post(
        f"/api/v1/trabajos/{trabajo_id}/cotizaciones",
        params={"usuario_id": usuario_id},
        json={
            "items": [
                {
                    "tipo": "repuesto",
                    "descripcion": "Repuesto excede stock",
                    "repuesto_id": repuesto_stock_uno_id,
                    "cantidad": 5,
                    "precio_unitario": "5000.00",
                }
            ]
        },
    )
    assert response.status_code == 400
    assert "disponibilidad" in response.json()["detail"].lower()


def test_regla_concurrencia_dos_reservas_simultaneas_stock_uno(usuario_id: int, repuesto_stock_uno_id: int):
    """Regla exigida por Oscar:
    Stock = 1 -> dos hilos concurrentes intentan reservar -> solo uno tiene éxito.
    """
    _, trabajo_id_1 = _crear_orden_y_trabajo(usuario_id)
    _, trabajo_id_2 = _crear_orden_y_trabajo(usuario_id)

    resultados = []

    def intentar_reserva(t_id: int):
        resp = client.post(
            f"/api/v1/trabajos/{t_id}/cotizaciones",
            params={"usuario_id": usuario_id},
            json={
                "items": [
                    {
                        "tipo": "repuesto",
                        "descripcion": "Reserva concurrente",
                        "repuesto_id": repuesto_stock_uno_id,
                        "cantidad": 1,
                        "precio_unitario": "5000.00",
                    }
                ]
            },
        )
        resultados.append(resp.status_code)

    h1 = threading.Thread(target=intentar_reserva, args=(trabajo_id_1,))
    h2 = threading.Thread(target=intentar_reserva, args=(trabajo_id_2,))

    h1.start()
    h2.start()
    h1.join()
    h2.join()

    # Como stock_total = 1, solo una puede dar 201 Created
    exitos = [c for c in resultados if c == 201]
    assert len(exitos) == 1, f"Fallo de concurrencia: pasaron {len(exitos)} de 2 (códigos: {resultados})"


def _trabajo_en_reparacion(usuario_id: int, repuesto_id: int, precio: str = "10000.00") -> tuple[int, int]:
    """Lleva un trabajo hasta 'en_reparacion': cotización con un repuesto reservado y aprobada."""
    orden_id, trabajo_id = _crear_orden_y_trabajo(usuario_id)
    cot = client.post(
        f"/api/v1/trabajos/{trabajo_id}/cotizaciones",
        params={"usuario_id": usuario_id},
        json={
            "items": [
                {
                    "tipo": "repuesto",
                    "descripcion": "Repuesto prueba",
                    "repuesto_id": repuesto_id,
                    "cantidad": 1,
                    "precio_unitario": precio,
                }
            ]
        },
    )
    assert cot.status_code == 201
    dec = client.patch(
        f"/api/v1/cotizaciones/{cot.json()['id']}/decidir",
        params={"usuario_id": usuario_id},
        json={"aprobar": True},
    )
    assert dec.status_code == 200
    return orden_id, trabajo_id


def _orden_lista_con_saldo(usuario_id: int, repuesto_id: int, precio: str = "10000.00") -> int:
    """Lleva una orden hasta 'listo' con una cotización aprobada por `precio` y sin pagos."""
    orden_id, trabajo_id = _trabajo_en_reparacion(usuario_id, repuesto_id, precio)
    conf = client.post(f"/api/v1/trabajos/{trabajo_id}/confirmar-uso", params={"usuario_id": usuario_id})
    assert conf.status_code == 204
    return orden_id


def test_regla_pago_no_puede_superar_el_saldo(usuario_id: int, repuesto_stock_uno_id: int):
    """Devolución 3, punto 2: un pago mayor al saldo pendiente se rechaza (HTTP 400)
    y el saldo no cambia; el pago exacto sí se acepta y deja el saldo en cero."""
    orden_id = _orden_lista_con_saldo(usuario_id, repuesto_stock_uno_id)

    sobrepago = client.post(
        f"/api/v1/ordenes/{orden_id}/pagos", json={"monto": "15000.00", "registrado_por": usuario_id}
    )
    assert sobrepago.status_code == 400
    assert "supera el saldo" in sobrepago.json()["detail"].lower()

    saldo = client.get(f"/api/v1/ordenes/{orden_id}/saldo").json()
    assert saldo["total_pagado"] == "0.00"
    assert saldo["saldo"] == "10000.00"

    exacto = client.post(
        f"/api/v1/ordenes/{orden_id}/pagos", json={"monto": "10000.00", "registrado_por": usuario_id}
    )
    assert exacto.status_code == 201
    assert client.get(f"/api/v1/ordenes/{orden_id}/saldo").json()["saldo"] == "0.00"


def test_regla_concurrencia_dos_pagos_simultaneos_sobre_el_mismo_saldo(
    usuario_id: int, repuesto_stock_uno_id: int
):
    """Devolución 3, punto 2: dos pagos simultáneos por el saldo completo -> solo uno
    se registra, y el saldo termina en cero (nunca negativo)."""
    orden_id = _orden_lista_con_saldo(usuario_id, repuesto_stock_uno_id)
    resultados = []

    def pagar():
        resp = client.post(
            f"/api/v1/ordenes/{orden_id}/pagos", json={"monto": "10000.00", "registrado_por": usuario_id}
        )
        resultados.append(resp.status_code)

    hilos = [threading.Thread(target=pagar) for _ in range(2)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()

    assert sorted(resultados) == [201, 400], f"códigos: {resultados}"
    saldo = client.get(f"/api/v1/ordenes/{orden_id}/saldo").json()
    assert saldo["total_pagado"] == "10000.00"
    assert saldo["saldo"] == "0.00"


def test_regla_no_se_crean_trabajos_en_una_orden_entregada(usuario_id: int, repuesto_stock_uno_id: int):
    """Devolución 3, punto 3: una falla encontrada después de la entrega es un nuevo
    ingreso (nueva orden), no un trabajo más sobre la orden cerrada (HTTP 400)."""
    orden_id = _orden_lista_con_saldo(usuario_id, repuesto_stock_uno_id)
    pago = client.post(
        f"/api/v1/ordenes/{orden_id}/pagos", json={"monto": "10000.00", "registrado_por": usuario_id}
    )
    assert pago.status_code == 201
    entrega = client.patch(f"/api/v1/ordenes/{orden_id}/entregar", params={"usuario_id": usuario_id})
    assert entrega.status_code == 200

    trabajo = client.post(
        f"/api/v1/ordenes/{orden_id}/trabajos",
        params={"usuario_id": usuario_id},
        json={"descripcion": "Falla encontrada después de la entrega"},
    )
    assert trabajo.status_code == 400
    assert "recibido" in trabajo.json()["detail"].lower()


def test_regla_concurrencia_dos_confirmar_uso_simultaneos(usuario_id: int, repuesto_stock_uno_id: int):
    """Dos confirmar-uso a la vez sobre el mismo trabajo: solo uno tiene éxito, el stock
    baja una única vez, la reserva queda utilizada una sola vez y el trabajo termina una vez."""
    _, trabajo_id = _trabajo_en_reparacion(usuario_id, repuesto_stock_uno_id)

    resultados = []
    largada = threading.Barrier(2)

    def confirmar():
        largada.wait()
        resp = client.post(f"/api/v1/trabajos/{trabajo_id}/confirmar-uso", params={"usuario_id": usuario_id})
        resultados.append(resp.status_code)

    hilos = [threading.Thread(target=confirmar) for _ in range(2)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()

    assert sorted(resultados) == [204, 400], f"códigos: {resultados}"
    with Session(get_engine()) as session:
        stock = session.execute(select(Repuesto.stock_total).where(Repuesto.id == repuesto_stock_uno_id)).scalar_one()
        utilizadas = session.execute(
            select(func.count()).where(
                RepuestoReserva.repuesto_id == repuesto_stock_uno_id, RepuestoReserva.estado == EstadoReserva.UTILIZADA
            )
        ).scalar_one()
        terminados = session.execute(
            select(func.count()).where(
                HistorialEstadoTrabajo.entidad_id == trabajo_id,
                HistorialEstadoTrabajo.estado_nuevo == EstadoTecnicoTrabajo.TERMINADO,
            )
        ).scalar_one()
    assert stock == 0
    assert utilizadas == 1
    assert terminados == 1
