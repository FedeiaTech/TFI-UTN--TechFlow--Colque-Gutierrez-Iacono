from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from app.routers import clientes, cotizaciones, health, ordenes, pagos
from app.services.errors import DomainError
from app.routers.auth import get_current_user, router as auth_router

app = FastAPI(title="TechFlow API")


@app.exception_handler(DomainError)
def handle_domain_error(request: Request, exc: DomainError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})


app.include_router(health.router)
# Todos los endpoints de negocio exigen un token válido (401 si falta o es inválido).
requiere_login = [Depends(get_current_user)]
app.include_router(clientes.router, dependencies=requiere_login)
app.include_router(ordenes.router, dependencies=requiere_login)
app.include_router(cotizaciones.router, dependencies=requiere_login)
app.include_router(pagos.router, dependencies=requiere_login)
app.include_router(auth_router)
