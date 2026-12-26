"""Root API router registration."""

from __future__ import annotations

from fastapi import APIRouter

from app.agent.routes import router as agent_router
from app.api.routes.health import router as health_router
from app.modules.cart.routes import router as cart_router
from app.modules.catalogue.routes import router as catalogue_router
from app.modules.checkout.routes import router as checkout_router
from app.modules.identity.routes import router as identity_router
from app.modules.orders.routes import router as orders_router
from app.modules.search.routes import router as search_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(identity_router)
api_router.include_router(catalogue_router)
api_router.include_router(search_router)
api_router.include_router(cart_router)
api_router.include_router(checkout_router)
api_router.include_router(orders_router)
api_router.include_router(agent_router)
