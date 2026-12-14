"""Enrutador principal de la API REST v1."""

from fastapi import APIRouter

from app.api import auth, dashboard, movements, products, reports, sales, users

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(dashboard.router)
api_router.include_router(products.router)
api_router.include_router(movements.router)
api_router.include_router(reports.router)
api_router.include_router(sales.router)
api_router.include_router(users.router)
