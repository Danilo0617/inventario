from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user_api, require_roles
from app.models.inventory import AppUser
from app.schemas.product import ProductCreate, ProductOut, ProductUpdate
from app.services.inventory_service import (
    EntityNotFoundError,
    ProductHasMovementsError,
    create_product,
    delete_product,
    get_product,
    list_products,
    update_product,
)

router = APIRouter(prefix="/products", tags=["Productos"])


@router.get("", response_model=list[ProductOut])
def get_products(
    _current_user: AppUser = Depends(get_current_user_api),
    db: Session = Depends(get_db),
) -> list[ProductOut]:
    """Lista los productos del catálogo con su stock calculado."""
    return list_products(db)


@router.get("/{product_id}", response_model=ProductOut)
def get_product_by_id(
    product_id: str,
    _current_user: AppUser = Depends(get_current_user_api),
    db: Session = Depends(get_db),
) -> ProductOut:
    """Obtiene el detalle de un producto por su ID."""
    try:
        return get_product(db, product_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
def post_product(
    payload: ProductCreate,
    _admin: AppUser = Depends(require_roles("Admon")),
    db: Session = Depends(get_db),
) -> ProductOut:
    """Crea un nuevo producto en el catálogo (solo Admon)."""
    return create_product(db, payload)


@router.put("/{product_id}", response_model=ProductOut)
def put_product(
    product_id: str,
    payload: ProductUpdate,
    _admin: AppUser = Depends(require_roles("Admon")),
    db: Session = Depends(get_db),
) -> ProductOut:
    """Actualiza un producto existente (solo Admon)."""
    try:
        return update_product(db, product_id, payload)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_product(
    product_id: str,
    force: bool = Query(default=False),
    _admin: AppUser = Depends(require_roles("Admon")),
    db: Session = Depends(get_db),
) -> Response:
    """Elimina un producto del catálogo (solo Admon)."""
    try:
        delete_product(db, product_id, force=force)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ProductHasMovementsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
