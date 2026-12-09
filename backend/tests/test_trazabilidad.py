"""Trazabilidad: el autor de cada operación sale del token, no del pedido.

Cubre:
1. Los endpoints de negocio sin token responden 401.
2. El historial registra al usuario autenticado, separado del técnico responsable.
3. El cliente no puede suplantar a otro usuario enviando usuario_id (historial)
   ni registrado_por (pagos).
"""

import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.database.session import get_engine
from app.main import app
from app.models import HistorialEstadoOrden, HistorialEstadoTrabajo, Orden, Pago, Usuario

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

client = TestClient(app)


def _crear_usuario(nombre: str) -> int:
    with Session(get_engine()) as session:
        new_id = session.execute(
            insert(Usuario)
            .values(nombre=nombre, email=f"traza-{os.urandom(4).hex()}@test.local", password_hash="x")
            .returning(Usuario.id)
        ).scalar_one()
        session.commit()
        return new_id


def _headers(usuario_id: int) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(data={'sub': str(usuario_id)})}"}


@pytest.fixture
def tecnico_id() -> int:
    return _crear_usuario("Técnico responsable")


@pytest.fixture
def operador_id() -> int:
    return _crear_usuario("Operador autenticado")


def _crear_orden(headers: dict[str, str], tecnico_id: int) -> int:
    cli = client.post("/api/v1/clientes", headers=headers, json={"nombre": "Cliente Traza", "telefono": "11-5555-5555"})
    assert cli.status_code == 201
    eq = client.post(
        f"/api/v1/clientes/{cli.json()['id']}/equipos",
        headers=headers,
        json={"tipo": "celular", "marca": "Samsung", "modelo": "A10", "numero_serie": f"SN-{os.urandom(3).hex()}"},
    )
    assert eq.status_code == 201
    orden = client.post(
        "/api/v1/ordenes",
        headers=headers,
        json={
            "equipo_id": eq.json()["id"],
            "tecnico_id": tecnico_id,
            "falla_reportada": "No enciende",
            "estado_fisico_ingreso": "Bueno",
        },
    )
    assert orden.status_code == 201
    return orden.json()["id"]


@pytest.mark.parametrize(
    "metodo,ruta",
    [
        ("POST", "/api/v1/clientes"),
        ("POST", "/api/v1/clientes/1/equipos"),
        ("POST", "/api/v1/ordenes"),
        ("GET", "/api/v1/ordenes/1/saldo"),
        ("PATCH", "/api/v1/ordenes/1/entregar"),
        ("POST", "/api/v1/ordenes/1/trabajos"),
        ("PATCH", "/api/v1/ordenes/trabajos/1/diagnosticar"),
        ("PATCH", "/api/v1/ordenes/trabajos/1/irreparable"),
        ("POST", "/api/v1/trabajos/1/cotizaciones"),
        ("PATCH", "/api/v1/cotizaciones/1/decidir"),
        ("POST", "/api/v1/trabajos/1/confirmar-uso"),
        ("POST", "/api/v1/ordenes/1/pagos"),
    ],
)
def test_endpoint_de_negocio_sin_token_responde_401(metodo: str, ruta: str):
    resp = client.request(metodo, ruta, json={})
    assert resp.status_code == 401, f"{metodo} {ruta} -> {resp.status_code}"


def test_historial_registra_al_usuario_autenticado_y_no_al_tecnico(tecnico_id: int, operador_id: int):
    orden_id = _crear_orden(_headers(operador_id), tecnico_id)

    with Session(get_engine()) as session:
        registro = session.execute(
            select(HistorialEstadoOrden).where(HistorialEstadoOrden.entidad_id == orden_id)
        ).scalar_one()
        orden = session.get(Orden, orden_id)
    assert registro.usuario_id == operador_id
    assert orden.tecnico_id == tecnico_id


def test_el_cliente_no_puede_suplantar_a_otro_usuario(tecnico_id: int, operador_id: int):
    headers = _headers(operador_id)
    orden_id = _crear_orden(headers, tecnico_id)

    trabajo = client.post(
        f"/api/v1/ordenes/{orden_id}/trabajos",
        headers=headers,
        params={"usuario_id": tecnico_id},
        json={"descripcion": "Cambio de pantalla"},
    )
    assert trabajo.status_code == 201
    diag = client.patch(
        f"/api/v1/ordenes/trabajos/{trabajo.json()['id']}/diagnosticar",
        headers=headers,
        params={"usuario_id": tecnico_id},
        json={"diagnostico": "Pantalla rota"},
    )
    assert diag.status_code == 200

    with Session(get_engine()) as session:
        actores = session.execute(
            select(HistorialEstadoTrabajo.usuario_id).where(HistorialEstadoTrabajo.entidad_id == trabajo.json()["id"])
        ).scalars().all()
    assert actores and set(actores) == {operador_id}


def test_el_pago_registra_al_usuario_autenticado_aunque_el_pedido_diga_otro(tecnico_id: int, operador_id: int):
    headers = _headers(operador_id)
    orden_id = _crear_orden(headers, tecnico_id)
    trabajo = client.post(f"/api/v1/ordenes/{orden_id}/trabajos", headers=headers, json={"descripcion": "Limpieza"})
    assert trabajo.status_code == 201
    trabajo_id = trabajo.json()["id"]
    diag = client.patch(
        f"/api/v1/ordenes/trabajos/{trabajo_id}/diagnosticar", headers=headers, json={"diagnostico": "Sucio"}
    )
    assert diag.status_code == 200
    cot = client.post(
        f"/api/v1/trabajos/{trabajo_id}/cotizaciones",
        headers=headers,
        json={"items": [{"tipo": "mano_obra", "descripcion": "Limpieza", "precio_unitario": "3000.00"}]},
    )
    assert cot.status_code == 201
    dec = client.patch(f"/api/v1/cotizaciones/{cot.json()['id']}/decidir", headers=headers, json={"aprobar": True})
    assert dec.status_code == 200

    pago = client.post(
        f"/api/v1/ordenes/{orden_id}/pagos",
        headers=headers,
        json={"monto": "3000.00", "registrado_por": tecnico_id},
    )
    assert pago.status_code == 201, pago.text
    assert pago.json()["registrado_por"] == operador_id

    with Session(get_engine()) as session:
        guardado = session.execute(select(Pago.registrado_por).where(Pago.orden_id == orden_id)).scalar_one()
    assert guardado == operador_id
