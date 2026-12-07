# Evidencias de funcionamiento

Ejecuciones reales sobre la API desplegada (https://techflow-api.onrender.com) y la base de datos en Supabase, del 11/11/2026 salvo `05` y `07`, regeneradas el 07/12/2026 para la v1.0.1. Los datos de cada recorrido son de demostración.

`07` se puede reproducir con [`scripts/escenario_falla_nueva.py`](scripts/escenario_falla_nueva.py): cada paso verifica el código HTTP esperado y, si alguno no coincide, el script se detiene sin escribir el archivo.

| Archivo | Qué muestra |
| --- | --- |
| `01-swagger-docs.png` | Endpoints expuestos por la API desplegada |
| `02-health.png`, `03-health-db.png` | Disponibilidad de la API y de la conexión a la base |
| `04-saldo-orden-entregada.png` | Saldo de una orden entregada, derivado de cotizaciones aprobadas y pagos |
| `05-pytest-local.txt` | Suite de pruebas contra la base real (16 pruebas) |
| `06-recorrido-deploy.txt` | Recorrido completo con pagos parciales: la entrega con saldo responde 400 y el pago de monto 0 responde 422 |
| `07-escenario-falla-nueva-deploy.txt` | Falla nueva durante la reparación: el trabajo adicional no altera lo aprobado, la orden cierra como `parcial`, un pago mayor al saldo responde 400 y la entrega se hace recién con el saldo en cero |
| `08-rechazo-libera-reserva-deploy.txt` | Con stock 1, una segunda reserva responde 400; rechazar la cotización libera el repuesto |
| `09-irreparable-libera-deploy.txt` | Un trabajo declarado irreparable libera su reserva y deja de sumar al saldo |
