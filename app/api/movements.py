from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user_api, require_roles
from app.models.inventory import Usuario
from app.schemas.movement import MovementCreate, MovementOut, MovementUpdate
from app.services.inventory_service import (
    EntityNotFoundError,
    ValidationBusinessError,
    create_movement,
    delete_movement,
    list_movements,
    update_movement,
)

router = APIRouter(prefix="/movements", tags=["Movimientos"])


@router.get("", response_model=list[MovementOut])
def get_movements(
    search: str | None = Query(default=None),
    movement_type: str | None = Query(default=None, alias="type"),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    limit: int | None = Query(default=None, ge=1, le=1000),
    _current_user: Usuario = Depends(get_current_user_api),
    db: Session = Depends(get_db),
) -> list[MovementOut]:
    """Lista movimientos de Kardex filtrados por búsqueda, tipo y rango de fechas."""
    return list_movements(
        db,
        search=search,
        movement_type=movement_type,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
    )


@router.post("", response_model=MovementOut, status_code=status.HTTP_201_CREATED)
def post_movement(
    payload: MovementCreate,
    current_user: Usuario = Depends(require_roles("Admon", "Encargado", "Empleado")),
    db: Session = Depends(get_db),
) -> MovementOut:
    """Registra un ingreso o salida en Kardex (Admon, Encargado o Empleado)."""
    try:
        return create_movement(db, payload, user_id=current_user.id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValidationBusinessError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.put("/{movement_id}", response_model=MovementOut)
def put_movement(
    movement_id: int,
    payload: MovementUpdate,
    _manager: Usuario = Depends(require_roles("Admon", "Encargado")),
    db: Session = Depends(get_db),
) -> MovementOut:
    """Actualiza un registro de Kardex existente y recalcula el stock (Admon o Encargado)."""
    try:
        return update_movement(db, movement_id, payload)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValidationBusinessError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.delete("/{movement_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_movement(
    movement_id: int,
    _manager: Usuario = Depends(require_roles("Admon", "Encargado")),
    db: Session = Depends(get_db),
) -> Response:
    """Elimina un registro de Kardex y recalcula el stock (Admon o Encargado)."""
    try:
        delete_movement(db, movement_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValidationBusinessError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
