"""Configuración central del backend.

Regla de diseño: la configuración se valida al importar el módulo, no en la
primera petición. Si falta una variable, el servidor no arranca y dice cuál.
Es preferible a descubrirlo con un 500 en producción tres días después.
"""

import os

from dotenv import load_dotenv

load_dotenv()


class ConfigError(RuntimeError):
    """Falta configuración obligatoria o es inválida."""


def _required(name: str) -> str:
    value = (os.getenv(name) or "").strip()
    if not value:
        raise ConfigError(
            f"Falta la variable de entorno {name}. "
            "Copia backend/.env.example como backend/.env y rellena los valores."
        )
    return value


def _flag(name: str, default: bool = False) -> bool:
    raw = (os.getenv(name) or "").strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "si", "sí"}


# --- Supabase -------------------------------------------------------------
SUPABASE_URL = _required("SUPABASE_URL")
SUPABASE_KEY = _required("SUPABASE_KEY")

TABLE_PROFILES = "brand_profiles"
TABLE_PIECES = "content_pieces"

# --- Groq -----------------------------------------------------------------
GROQ_API_KEY = _required("GROQ_API_KEY")
GROQ_BASE_URL = "https://api.groq.com/openai/v1"
GROQ_MODEL = (os.getenv("GROQ_MODEL") or "llama-3.3-70b-versatile").strip()
GROQ_TIMEOUT_SECONDS = float(os.getenv("GROQ_TIMEOUT_SECONDS") or 45)

# Modo demo: devuelve opciones fijas sin llamar a Groq.
USE_MOCK_AI = _flag("USE_MOCK_AI", default=False)

# --- CORS -----------------------------------------------------------------
# Sin esto, el React en localhost:5173 no puede llamar a localhost:8000.
_DEFAULT_ORIGINS = "http://localhost:5173,http://localhost:3000"
CORS_ORIGINS = [
    origin.strip()
    for origin in (os.getenv("CORS_ORIGINS") or _DEFAULT_ORIGINS).split(",")
    if origin.strip()
]


def supabase_key_warning() -> str | None:
    """Detecta la clave equivocada antes de que cause un bug silencioso.

    Con RLS activado y sin políticas, la clave publishable no devuelve un
    error de permisos: devuelve cero filas. Ese fallo es difícil de
    diagnosticar, así que lo avisamos al arrancar.
    """
    if SUPABASE_KEY.startswith("sb_publishable_") or SUPABASE_KEY.startswith("eyJ"):
        return (
            "SUPABASE_KEY no parece la clave secreta del proyecto. "
            "El backend necesita la clave 'sb_secret_...' (Supabase -> Project "
            "Settings -> API Keys). Con la clave publishable, RLS bloqueará "
            "todas las consultas y verás listas vacías sin mensaje de error."
        )
    return None
