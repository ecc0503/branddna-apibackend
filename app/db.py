"""Acceso a Supabase.

Sin ORM, por decisión del PRD: consultas directas con el cliente oficial.
Este módulo no importa FastAPI a propósito — traduce los fallos a una
excepción propia y es `main.py` quien decide qué código HTTP corresponde.
Así la capa de datos no sabe nada de HTTP y se puede probar sin servidor.
"""

from functools import lru_cache

from supabase import Client, create_client

from .config import SUPABASE_KEY, SUPABASE_URL


class DatabaseError(RuntimeError):
    """Fallo al hablar con Supabase (red, permisos, SQL inválido)."""


@lru_cache(maxsize=1)
def get_client() -> Client:
    """Cliente único y reutilizado durante toda la vida del proceso.

    Crear un cliente por petición abriría una conexión HTTP nueva cada vez.
    """
    return create_client(SUPABASE_URL, SUPABASE_KEY)


def run(query):
    """Ejecuta una consulta y normaliza cualquier fallo a DatabaseError."""
    try:
        return query.execute()
    except Exception as exc:  # noqa: BLE001 - la librería lanza varios tipos
        raise DatabaseError(str(exc)) from exc


def rows(query) -> list[dict]:
    """Ejecuta y devuelve siempre una lista (nunca None)."""
    return run(query).data or []


def first_row(query) -> dict | None:
    """Ejecuta y devuelve la primera fila, o None si no hay resultados."""
    result = rows(query)
    return result[0] if result else None
