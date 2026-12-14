"""Esquemas Pydantic de validación y respuesta."""

from app.schemas.auth import AuthUserOut, LoginRequest, TokenResponse
from app.schemas.movement import MovementCreate, MovementOut, MovementUpdate
from app.schemas.product import CatalogOptionOut, ProductCreate, ProductOut, ProductUpdate
from app.schemas.report import (
    DashboardProductStat,
    DashboardResponse,
    DifferenceItem,
    ReportResponse,
)
from app.schemas.user import UserCreate, UserOut, UserUpdate

__all__ = [
    "LoginRequest",
    "TokenResponse",
    "AuthUserOut",
    "CatalogOptionOut",
    "ProductCreate",
    "ProductUpdate",
    "ProductOut",
    "MovementCreate",
    "MovementUpdate",
    "MovementOut",
    "UserCreate",
    "UserUpdate",
    "UserOut",
    "DifferenceItem",
    "ReportResponse",
    "DashboardProductStat",
    "DashboardResponse",
]
