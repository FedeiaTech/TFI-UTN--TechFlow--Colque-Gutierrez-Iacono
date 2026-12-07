"""Regenerates 07-escenario-falla-nueva-deploy.txt against the deployed API.

Usage (from the repository root, Python 3.10+, standard library only):

    python docs/entrega-final/evidencias/scripts/escenario_falla_nueva.py

Each step checks the expected HTTP status; if any step answers differently the
script stops without writing the file, so the evidence always matches the
deployed code. The demo technician (usuario id 6) comes from
database/postgresql/seed.sql.
"""
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime

API = os.environ.get("TECHFLOW_API", "https://techflow-api.onrender.com") + "/api/v1"
TECNICO = 6
SALIDA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "07-escenario-falla-nueva-deploy.txt")

lineas: list[str] = []


def seccion(titulo: str) -> None:
    lineas.append("")
    lineas.append(f"## {titulo}")


def llamar(metodo: str, ruta: str, esperado: int, cuerpo: dict | None = None):
    datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
    req = urllib.request.Request(API + ruta, data=datos, method=metodo, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            codigo, texto = r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        codigo, texto = e.code, e.read().decode()
    ruta_visible = ruta.split("?")[0]
    lineas.append(f"{metodo:<5} {ruta_visible}")
    lineas.append(f"      -> {codigo} {texto}")
    if codigo != esperado:
        print(f"ABORTADO: {metodo} {ruta} respondió {codigo} (se esperaba {esperado}): {texto}")
        sys.exit(1)
    return json.loads(texto) if texto else None


def main() -> None:
    u = f"?usuario_id={TECNICO}"
    cli = llamar("POST", "/clientes", 201, {"nombre": "Clienta escenario falla nueva", "telefono": "11-5555-5555"})
    eq = llamar("POST", f"/clientes/{cli['id']}/equipos", 201, {"tipo": "celular", "marca": "Samsung", "modelo": "A32"})
    orden = llamar("POST", "/ordenes", 201, {
        "equipo_id": eq["id"], "tecnico_id": TECNICO, "falla_reportada": "No carga",
        "estado_fisico_ingreso": "Sin daños visibles"})
    o = orden["id"]
    lineas[:] = [f"# Escenario 2: falla nueva durante la reparación ({API}) - "
                 f"{datetime.now():%Y-%m-%d %H:%M}", "",
                 f"Orden {o} creada para el escenario (cliente {cli['id']}, equipo {eq['id']})."]

    seccion("Trabajo 1: conector, diagnosticado, cotizado y aprobado")
    t1 = llamar("POST", f"/ordenes/{o}/trabajos{u}", 201, {"descripcion": "Cambio de conector"})["id"]
    llamar("PATCH", f"/ordenes/trabajos/{t1}/diagnosticar{u}", 200, {"diagnostico": "Conector de carga dañado"})
    c1 = llamar("POST", f"/trabajos/{t1}/cotizaciones{u}", 201, {"items": [
        {"tipo": "mano_obra", "descripcion": "Cambio de conector", "cantidad": 1, "precio_unitario": 8000}]})["id"]
    llamar("PATCH", f"/cotizaciones/{c1}/decidir{u}", 200, {"aprobar": True})
    llamar("GET", f"/ordenes/{o}/saldo", 200)

    seccion("Durante la reparación aparece una falla nueva: Trabajo 2 (la orden está en_proceso)")
    t2 = llamar("POST", f"/ordenes/{o}/trabajos{u}", 201, {"descripcion": "Pantalla con líneas (hallazgo)"})["id"]
    llamar("PATCH", f"/ordenes/trabajos/{t2}/diagnosticar{u}", 200, {"diagnostico": "Display dañado"})
    c2 = llamar("POST", f"/trabajos/{t2}/cotizaciones{u}", 201, {"items": [
        {"tipo": "mano_obra", "descripcion": "Cambio de pantalla", "cantidad": 1, "precio_unitario": 45000}]})["id"]

    seccion("Con la cotización del trabajo 2 pendiente, el total aprobado NO cambia")
    llamar("GET", f"/ordenes/{o}/saldo", 200)

    seccion("El trabajo 1 sigue su curso: se termina sin esperar al trabajo 2")
    llamar("POST", f"/trabajos/{t1}/confirmar-uso{u}", 204)

    seccion("El cliente rechaza el trabajo 2: el total aprobado sigue siendo solo el del trabajo 1")
    llamar("PATCH", f"/cotizaciones/{c2}/decidir{u}", 200,
           {"aprobar": False, "motivo_rechazo": "El cliente no quiere cambiar la pantalla"})
    llamar("GET", f"/ordenes/{o}/saldo", 200)

    seccion("Con todos los trabajos terminados la orden está lista, pero con saldo pendiente no se entrega")
    llamar("PATCH", f"/ordenes/{o}/entregar{u}", 400)

    seccion("Un pago mayor al saldo se rechaza; el pago exacto deja el saldo en cero")
    llamar("POST", f"/ordenes/{o}/pagos", 400, {"monto": 9000, "registrado_por": TECNICO})
    llamar("POST", f"/ordenes/{o}/pagos", 201, {"monto": 8000, "registrado_por": TECNICO})
    llamar("GET", f"/ordenes/{o}/saldo", 200)

    seccion("Con saldo cero se entrega, con resultado 'parcial' (un trabajo terminado, uno cancelado)")
    llamar("PATCH", f"/ordenes/{o}/entregar{u}", 200)

    seccion("Una falla encontrada después de la entrega no se agrega a esta orden: es un nuevo ingreso")
    llamar("POST", f"/ordenes/{o}/trabajos{u}", 400, {"descripcion": "Falla posterior a la entrega"})

    with open(SALIDA, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lineas) + "\n")
    print("ok:", os.path.abspath(SALIDA))


if __name__ == "__main__":
    main()
