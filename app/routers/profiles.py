"""Endpoints del perfil de marca.

`GET /profiles` no estaba en el contrato original. Se añade porque sin
autenticación el frontend no tiene forma de saber qué perfil le corresponde
al abrir la app: necesita listarlos y elegir.
"""

from uuid import UUID

from fastapi import APIRouter, HTTPException, status

from ..config import TABLE_PROFILES
from ..db import first_row, get_client, rows
from ..schemas import BrandProfileCreate, BrandProfileOut, BrandProfileUpdate

router = APIRouter(prefix="/profiles", tags=["Perfil de marca"])


def fetch_profile_or_404(profile_id: UUID) -> dict:
    """Busca un perfil o corta con 404. Reutilizado por el generador."""
    profile = first_row(
        get_client().table(TABLE_PROFILES).select("*").eq("id", str(profile_id)).limit(1)
    )
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No existe un perfil de marca con id {profile_id}.",
        )
    return profile


@router.post("", response_model=BrandProfileOut, status_code=status.HTTP_201_CREATED)
def create_profile(payload: BrandProfileCreate) -> dict:
    """Crea el perfil de marca (Flujo 1 del PRD)."""
    created = first_row(
        get_client().table(TABLE_PROFILES).insert(payload.model_dump(mode="json"))
    )
    if created is None:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Supabase no devolvió el perfil creado.",
        )
    return created


@router.get("", response_model=list[BrandProfileOut])
def list_profiles() -> list[dict]:
    """Lista los perfiles existentes, del más reciente al más antiguo."""
    return rows(
        get_client().table(TABLE_PROFILES).select("*").order("created_at", desc=True)
    )


@router.get("/{profile_id}", response_model=BrandProfileOut)
def get_profile(profile_id: UUID) -> dict:
    return fetch_profile_or_404(profile_id)


@router.put("/{profile_id}", response_model=BrandProfileOut)
def update_profile(profile_id: UUID, payload: BrandProfileUpdate) -> dict:
    """Actualiza el perfil (Flujo 4).

    `exclude_unset=True` hace que sea una actualización parcial real: los
    campos que el frontend no envía se quedan como están.

    Las piezas ya guardadas no se tocan, por diseño: el texto generado es un
    registro de lo que se aprobó en su momento, no una vista del perfil.
    """
    changes = payload.model_dump(mode="json", exclude_unset=True)
    if not changes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No se envió ningún campo para actualizar.",
        )

    fetch_profile_or_404(profile_id)  # 404 claro en vez de un 502 opaco

    updated = first_row(
        get_client().table(TABLE_PROFILES).update(changes).eq("id", str(profile_id))
    )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Supabase no devolvió el perfil actualizado.",
        )
    return updated
