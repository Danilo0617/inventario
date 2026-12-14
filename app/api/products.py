from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user_api, require_roles
from app.models.inventory import Usuario
from app.schemas.product import CatalogOptionOut, ProductCreate, ProductOut, ProductUpdate
from app.services.inventory_service import (
    EntityNotFoundError,
    ProductHasMovementsError,
    ValidationBusinessError,
    create_product,
    delete_product,
    get_product,
    list_almacenes,
    list_categorias,
    list_products,
    list_unidades_medida,
    update_product,
)

router = APIRouter(prefix="/products", tags=["Productos"])


@router.get("/options", response_model=dict[str, list[CatalogOptionOut]])
def get_product_options(
    _current_user: Usuario = Depends(get_current_user_api),
    db: Session = Depends(get_db),
) -> dict[str, list[CatalogOptionOut]]:
    """Retorna opciones activas de categorías, unidades de medida y almacenes."""
    return {
        "categorias": list_categorias(db),
        "unidades_medida": list_unidades_medida(db),
        "almacenes": list_almacenes(db),
    }


@router.get("", response_model=list[ProductOut])
def get_products(
    _current_user: Usuario = Depends(get_current_user_api),
    db: Session = Depends(get_db),
) -> list[ProductOut]:
    """Lista los productos del catálogo con su stock consolidado."""
    return list_products(db)


@router.get("/{product_id}", response_model=ProductOut)
def get_product_by_id(
    product_id: int,
    _current_user: Usuario = Depends(get_current_user_api),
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
    _manager: Usuario = Depends(require_roles("Admon", "Encargado")),
    db: Session = Depends(get_db),
) -> ProductOut:
    """Crea un nuevo producto en el catálogo (Admon o Encargado)."""
    try:
        return create_product(db, payload)
    except ValidationBusinessError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.put("/{product_id}", response_model=ProductOut)
def put_product(
    product_id: int,
    payload: ProductUpdate,
    _manager: Usuario = Depends(require_roles("Admon", "Encargado")),
    db: Session = Depends(get_db),
) -> ProductOut:
    """Actualiza un producto existente (Admon o Encargado)."""
    try:
        return update_product(db, product_id, payload)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValidationBusinessError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_product(
    product_id: int,
    force: bool = Query(default=False),
    _manager: Usuario = Depends(require_roles("Admon", "Encargado")),
    db: Session = Depends(get_db),
) -> Response:
    """Elimina un producto del catálogo (Admon o Encargado)."""
    try:
        delete_product(db, product_id, force=force)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ProductHasMovementsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValidationBusinessError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
