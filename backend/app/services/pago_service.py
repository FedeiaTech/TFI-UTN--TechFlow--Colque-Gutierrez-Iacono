from sqlalchemy.orm import Session

from app.models import Pago
from app.repositories.orden_repository import OrdenRepository
from app.repositories.pago_repository import PagoRepository
from app.schemas.pago import PagoCreate
from app.services.errors import DomainError


class PagoService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.pagos = PagoRepository(db)
        self.ordenes = OrdenRepository(db)

    def registrar(self, orden_id: int, data: PagoCreate, usuario_id: int) -> Pago:
        # Se bloquea la fila de la orden antes de leer el saldo: dos pagos
        # simultáneos sobre la misma orden quedan en serie, y el segundo ve el
        # saldo que dejó el primero (sin esto, ambos podrían pasar el control).
        if self.ordenes.obtener_para_actualizar(orden_id) is None:
            raise DomainError(f"la orden {orden_id} no existe")
        # data.monto > 0 ya lo valida Pydantic (Field(gt=0)) y lo refuerza el
        # CHECK (monto > 0) de la tabla: doble protección, a propósito.
        # El P0 no modela vuelto ni crédito a favor: un pago no puede dejar el
        # saldo negativo.
        saldo = self.pagos.saldo(orden_id).saldo
        if data.monto > saldo:
            raise DomainError(f"el pago de ${data.monto} supera el saldo pendiente (${saldo})")
        pago = self.pagos.crear(orden_id=orden_id, monto=data.monto, registrado_por=usuario_id)
        self.db.commit()
        self.db.refresh(pago)
        return pago
