# TechFlow — Gestión de Órdenes de Trabajo para Servicios Técnicos

Trabajo Final Integrador — Tecnicatura Universitaria en Programación, UTN.

TechFlow gestiona el ciclo completo de una reparación en un taller técnico (celulares, notebooks, consolas): desde que el equipo entra hasta que se entrega y se cobra, dejando registro de qué se hizo, quién lo hizo y cuánto se debe.

## Integrantes

- Brian Gutiérrez Colque
- David Gutiérrez
- Federico Iacono

## Entrega final

| Recurso | Enlace |
| --- | --- |
| API desplegada | https://techflow-api.onrender.com |
| Documentación interactiva (Swagger) | https://techflow-api.onrender.com/docs |
| Informe Final (PDF) | [Informe Final - TechFlow - Grupo 175.pdf](docs/entrega-final/Informe%20Final%20-%20TechFlow%20-%20Grupo%20175.pdf) |
| Video de presentación | https://youtu.be/se5KvJhRWrE (grabado sobre la v1.0.1: en la v1.0.2 las operaciones se hacen con token, ver [Probar el sistema desplegado](#probar-el-sistema-desplegado)) |
| Versión entregada | [v1.0.2](https://github.com/FedeiaTech/TFI-UTN--TechFlow--Colque-Gutierrez-Iacono/releases/tag/v1.0.2) |

> **Primera carga lenta.** La API está en el plan gratuito de Render, que suspende el servicio tras 15 minutos sin uso. Si estaba dormida, el primer request tarda alrededor de 50 segundos; los siguientes responden normal. Un workflow de GitHub Actions ([`keepalive.yml`](.github/workflows/keepalive.yml)) la consulta cada 10 minutos para evitarlo.

## El problema

El proyecto surge de un relevamiento de campo con talleres de reparación de distinto tamaño ([evidencia](docs/entrega-2/01-contexto-problematica-y-relevamiento.md)). Los problemas que se repitieron:

- El estado de cada reparación vive en la memoria del técnico o en WhatsApp, y el cliente pregunta una y otra vez.
- Una misma orden suele tener varias fallas con tiempos distintos (una espera un repuesto, otra ya está lista), y un estado único no alcanza para representarlo.
- No queda claro cuánto debe el cliente ni qué repuestos ya están comprometidos para otra reparación.

## Estado de la entrega

### Implementado y probado

| Funcionalidad | Cómo se comprobó |
| --- | --- |
| Alta de cliente, equipo y orden de trabajo, con técnico responsable, estado físico y accesorios de ese ingreso | Test end-to-end y recorrido sobre el deploy |
| Varios trabajos por orden, cada uno con su diagnóstico y estado técnico propio | Escenario de falla nueva sobre el deploy |
| Cotizaciones independientes por trabajo, con precio guardado como *snapshot* | Test end-to-end |
| Reserva de repuesto al cotizar, con bloqueo de fila (`SELECT ... FOR UPDATE`); sin disponibilidad, la cotización se rechaza | Test automatizado de dos reservas simultáneas sobre stock 1 (solo una se crea) y deploy (responde 400) |
| Aprobación o rechazo por trabajo; el rechazo libera la reserva | Deploy, con la disponibilidad verificada en la base |
| Un trabajo declarado irreparable libera su reserva y deja de sumar al saldo | Deploy, con disponibilidad y saldo verificados en la base |
| Confirmación de uso: la reserva pasa a utilizada y se descuenta el stock en la misma transacción. Se bloquean el trabajo, la reserva y el repuesto (en ese orden) antes de validar sus estados, así dos confirmaciones simultáneas no descuentan el stock dos veces | Test automatizado de dos confirmaciones simultáneas (solo una pasa, el stock baja una vez) y recorrido sobre el deploy |
| La orden pasa sola a `listo` cuando todos sus trabajos terminaron, con resultado `reparado`, `parcial` o `sin_reparacion` | Test end-to-end y escenario de falla nueva |
| Pagos parciales; total, saldo y estado de pago calculados en vistas SQL, nunca editables a mano | Recorrido sobre el deploy |
| **Regla:** una orden con saldo pendiente no se puede entregar | Test end-to-end y deploy (responde 400) |
| **Regla:** el monto de un pago debe ser mayor a 0 | Test automatizado y deploy (responde 422); además, `CHECK` en la base |
| **Regla:** un pago no puede superar el saldo pendiente (el P0 no modela vuelto ni crédito a favor). La orden se bloquea antes de leer el saldo, así dos pagos simultáneos no pueden dejarlo negativo | Tests automatizados de sobrepago y de dos pagos simultáneos por el saldo completo (solo uno se registra), y deploy (responde 400) |
| **Regla:** una falla nueva durante la reparación genera otro trabajo sin alterar lo ya aprobado | Escenario de falla nueva sobre el deploy |
| **Regla:** solo se agregan trabajos a una orden en `recibido` o `en_proceso`; una falla encontrada después de la entrega es un nuevo ingreso (otra orden) | Test automatizado (responde 400) |
| Historial de cambios de estado de órdenes y trabajos, con usuario y fecha. El usuario es siempre el del token, separado del técnico responsable de la orden (`tecnico_id`) | Tests automatizados: el historial y los pagos registran al usuario autenticado aunque el pedido indique otro |
| Inicio de sesión con JWT: `POST /auth/login` valida contra la tabla `usuarios` (contraseña con bcrypt) y `GET /auth/me` devuelve el usuario del token | Tests automatizados y deploy (credenciales inválidas responden 401) |
| Todos los endpoints de negocio exigen el token; sin token responden 401 | Test automatizado sobre cada endpoint de negocio |

### No implementado en esta versión

Algunas de estas funcionalidades están diseñadas en la documentación de la 2.ª entrega, pero **no forman parte del sistema entregado**:

- **Interfaz web**: hay un prototipo en revisión ([PR #5](https://github.com/FedeiaTech/TFI-UTN--TechFlow--Colque-Gutierrez-Iacono/pull/5)), no conectado a la API. El sistema se usa a través de la API y su documentación Swagger.
- Consultas y listados de órdenes, clientes e historial (la API solo expone el saldo de una orden).
- Mensaje de estado para enviar por WhatsApp.
- Paso de un trabajo a `esperando_repuesto`, reemplazo de una cotización pendiente y liberación manual de una reserva.
- Alerta automática de equipos listos y no retirados a los 30 días (los campos existen en la base, el proceso no).
- Roles diferenciados, proveedores y compras, métricas e IA (fuera del alcance desde la 2.ª entrega).

## Probar el sistema desplegado

Desde [Swagger](https://techflow-api.onrender.com/docs) se puede recorrer el flujo completo. La base tiene precargados ([`seed.sql`](database/postgresql/seed.sql)) los datos que la API no expone por endpoint:

- **Técnico de demostración:** id `6`, con inicio de sesión `demo@example.com` / `demo1234`. Es una cuenta ficticia, no corresponde a ningún integrante.

Todas las operaciones de negocio exigen el token: primero `POST /auth/login` con esa cuenta, después el botón **Authorize** de Swagger con el `access_token`. El autor de cada operación sale del token; en `tecnico_id` de la orden se indica el técnico responsable (puede ser `6`).
- **Repuestos:** id `6` (pantalla), id `7` (pin de carga, con stock 1 para probar la falta de disponibilidad) e id `8` (batería).

Recorrido sugerido:

0. `POST /auth/login` con la cuenta de demostración y **Authorize** con el token
1. `POST /api/v1/clientes` y `POST /api/v1/clientes/{id}/equipos`
2. `POST /api/v1/ordenes`
3. `POST /api/v1/ordenes/{id}/trabajos` y `PATCH /api/v1/ordenes/trabajos/{id}/diagnosticar`
4. `POST /api/v1/trabajos/{id}/cotizaciones` (un ítem de tipo `repuesto` reserva stock)
5. `PATCH /api/v1/cotizaciones/{id}/decidir` con `{"aprobar": true}`
6. `POST /api/v1/trabajos/{id}/confirmar-uso`
7. `PATCH /api/v1/ordenes/{id}/entregar`: falla mientras haya saldo
8. `POST /api/v1/ordenes/{id}/pagos` y volver a entregar

## Ejecutar localmente

Requiere Python 3.10 o superior y una base PostgreSQL. Los pasos detallados están en [`backend/README.md`](backend/README.md).

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
copy .env.example .env      # completar DATABASE_URL
uvicorn app.main:app --reload
```

La base se crea con [`database/postgresql/schema.sql`](database/postgresql/schema.sql) y se cargan los datos de demostración con [`seed.sql`](database/postgresql/seed.sql).

### Variables de entorno

| Variable | Descripción |
| --- | --- |
| `DATABASE_URL` | Conexión a PostgreSQL. En Supabase se usa el **Session pooler** (puerto 5432). |
| `SECRET_KEY` | Clave para firmar los tokens JWT. En Render se genera automáticamente. |

Las credenciales nunca se versionan: el `.env` está excluido del repositorio y en Render las variables se cargan desde el panel.

## Pruebas

```powershell
cd backend
pytest -v
```

- `tests/test_vertical_ejecutable.py`: recorre el flujo completo contra una base real y verifica el bloqueo de entrega con saldo pendiente.
- `tests/test_reglas_negocio.py`: reglas críticas contra la API real: monto mayor que cero, pago mayor al saldo, dos pagos simultáneos sobre el mismo saldo, bloqueo de entrega con saldo, trabajos sobre una orden entregada, reserva sin disponibilidad, dos reservas simultáneas sobre un repuesto con stock 1 y dos confirmaciones de uso simultáneas sobre el mismo trabajo.
- `tests/test_trazabilidad.py`: cada endpoint de negocio sin token responde 401, el historial registra al usuario autenticado (no al técnico responsable) y el pedido no puede suplantar a otro usuario con `usuario_id` o `registrado_por`.
- `tests/test_auth.py`: inicio de sesión correcto, credenciales inválidas y acceso a una ruta protegida con y sin token.
- `tests/test_health.py`: disponibilidad de la API y de la base, sin exponer datos de conexión en los errores.

Las pruebas que necesitan base se omiten si no está definida `DATABASE_URL`.

Las ejecuciones sobre el sistema desplegado, con la respuesta de la API ante cada regla crítica, están en [`docs/entrega-final/evidencias/`](docs/entrega-final/evidencias/README.md).

## Arquitectura y tecnologías

Backend en capas (*routers* → *services* → *repositories* → modelos) sobre **FastAPI** y **SQLAlchemy 2** con **psycopg 3**. Base **PostgreSQL** administrada en **Supabase** (solo como base de datos, sin el resto de su plataforma). Despliegue en **Render**, configurado como código en [`render.yaml`](render.yaml).

Las reglas que no pueden depender de la disciplina del usuario están en la base: el saldo y el estado de pago se derivan en vistas, y los montos y cantidades tienen restricciones `CHECK`. Las que dependen de una transición, como la entrega con saldo o la confirmación de uso con descuento de stock, están en los *services*.

Detalle en [`docs/entrega-2/10-arquitectura-tecnica.md`](docs/entrega-2/10-arquitectura-tecnica.md).

## Documentación

- [1.ª entrega: propuesta](docs/entrega-1/TRABAJO-FINAL-INTEGRADOR-unificado.md)
- [2.ª entrega: análisis, modelo y arquitectura](docs/entrega-2/README.md) (11 documentos y diagramas)
- [Devoluciones del tutor](Devoluciones/)

## Estructura del repositorio

```text
backend/        API FastAPI (código, pruebas y dependencias)
database/       esquema PostgreSQL y datos de demostración
docs/           documentación de la 1.ª y 2.ª entrega
frontend/       reservado para la interfaz web (no incluida en esta versión)
Devoluciones/   devoluciones del tutor
render.yaml     configuración del despliegue
```
