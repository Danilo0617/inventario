from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user_api
from app.models.inventory import Usuario
from app.schemas.report import DashboardResponse
from app.services.inventory_service import get_dashboard_data

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("", response_model=DashboardResponse)
def read_dashboard(
    current_user: Usuario = Depends(get_current_user_api),
    db: Session = Depends(get_db),
) -> DashboardResponse:
    """Retorna métricas generales y estado detallado de inventario."""
    include_value = current_user.role in ("Admon", "Encargado")
    return get_dashboard_data(db, include_value=include_value)
