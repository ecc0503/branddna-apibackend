"""Punto de entrada de la API de BrandDNA.

Arranca con:  uvicorn main:app --reload
Documentación interactiva: http://127.0.0.1:8000/docs
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import config
from app.db import DatabaseError
from app.routers import generate, pieces, profiles
from app.services.groq_service import GroqError

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("branddna")


@asynccontextmanager
async def lifespan(_: FastAPI):
    warning = config.supabase_key_warning()
    if warning:
        logger.warning("=" * 70)
        logger.warning(warning)
        logger.warning("=" * 70)
    if config.USE_MOCK_AI:
        logger.warning("USE_MOCK_AI=true -> no se llamará a Groq, se devuelven textos fijos.")
    logger.info("Modelo de generación: %s", config.GROQ_MODEL)
    yield


app = FastAPI(
    title="BrandDNA API",
    version="0.1.0",
    description=(
        "Generador de contenido para redes con voz de marca consistente. "
        "El perfil de marca se define una vez y actúa como contexto fijo en "
        "cada generación."
    ),
    lifespan=lifespan,
)

# Sin CORS el frontend en otro puerto no puede llamar a esta API.
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --------------------------------------------------------------------------
# Errores de dominio -> códigos HTTP.
# Centralizado aquí para que db.py y groq_service.py no dependan de FastAPI.
# --------------------------------------------------------------------------
@app.exception_handler(DatabaseError)
async def handle_database_error(_: Request, exc: DatabaseError) -> JSONResponse:
    logger.error("Error de base de datos: %s", exc)
    return JSONResponse(
        status_code=502,
        content={"detail": f"Error al consultar la base de datos: {exc}"},
    )


@app.exception_handler(GroqError)
async def handle_groq_error(_: Request, exc: GroqError) -> JSONResponse:
    logger.error("Error de generación: %s", exc)
    return JSONResponse(status_code=502, content={"detail": str(exc)})


app.include_router(profiles.router)
app.include_router(generate.router)
app.include_router(pieces.router)


@app.get("/", tags=["Estado"])
def health() -> dict:
    """Comprobación rápida de que el servidor está en pie."""
    return {
        "service": "BrandDNA API",
        "status": "ok",
        "model": config.GROQ_MODEL,
        "mock_ai": config.USE_MOCK_AI,
        "docs": "/docs",
    }
