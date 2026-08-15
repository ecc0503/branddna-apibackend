"""Endpoints del perfil de marca.

**No hay endpoint de listado.** Lo hubo: el frontend lo usaba para ofrecer un
selector al arrancar. Se retiró porque revelaba a cualquiera qué negocios usan
la app y sus identificadores, y porque la lista crecía con la base de datos
aunque al usuario solo le importaran una o dos marcas.

Ahora es el navegador quien recuerda las marcas que conoce, y para entrar en
otra hace falta su código de acceso. El servidor ya no enumera nada: solo
responde por una marca concreta a quien tenga su llave.
"""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, status

from ..auth import BrandToken, require_access
from ..config import TABLE_PROFILES
from ..db import first_row, get_client, run
from ..schemas import (
    BrandProfileCreate,
    BrandProfileCreated,
    BrandProfileOut,
    BrandProfileUpdate,
    TokenRotated,
)
from ..services import tokens

router = APIRouter(prefix="/profiles", tags=["Perfil de marca"])


def fetch_profile_or_404(profile_id: UUID) -> dict:
    """Busca un perfil o corta con 404. **No comprueba la llave.**

    Se conserva sin autorización porque hay usos internos legítimos que solo
    necesitan saber si la fila existe. Todo endpoint expuesto debe usar
    `fetch_profile_authorized`.
    """
    profile = first_row(
        get_client().table(TABLE_PROFILES).select("*").eq("id", str(profile_id)).limit(1)
    )
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No existe un perfil de marca con id {profile_id}.",
        )
    return profile


def fetch_profile_authorized(profile_id: UUID, token: str | None) -> dict:
    """Busca el perfil y exige la llave correcta. Es la que usan los endpoints.

    Primero 404 si no existe y después 403 si la llave no vale: al revés, un
    403 sobre un id inexistente confundiría al dueño legítimo que se equivocó
    de id.
    """
    profile = fetch_profile_or_404(profile_id)
    require_access(profile, token)
    return profile


@router.post("", response_model=BrandProfileCreated, status_code=status.HTTP_201_CREATED)
def create_profile(payload: BrandProfileCreate) -> dict:
    """Crea el perfil de marca (Flujo 1 del PRD).

    Es el único endpoint de marca **sin** llave: precisamente es el que la
    entrega. El token viaja en la respuesta una sola vez; a partir de ahí solo
    queda su hash y ni el propio backend puede volver a mostrarlo.
    """
    token = tokens.generate_token()

    created = first_row(
        get_client()
        .table(TABLE_PROFILES)
        .insert({**payload.model_dump(mode="json"), "access_token_hash": tokens.hash_token(token)})
    )
    if created is None:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Supabase no devolvió el perfil creado.",
        )
    return {**created, "access_token": token}


@router.get("/{profile_id}", response_model=BrandProfileOut)
def get_profile(profile_id: UUID, token: BrandToken) -> dict:
    return fetch_profile_authorized(profile_id, token)


@router.put("/{profile_id}", response_model=BrandProfileOut)
def update_profile(
    profile_id: UUID, payload: BrandProfileUpdate, token: BrandToken
) -> dict:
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

    fetch_profile_authorized(profile_id, token)

    updated = first_row(
        get_client().table(TABLE_PROFILES).update(changes).eq("id", str(profile_id))
    )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Supabase no devolvió el perfil actualizado.",
        )
    return updated


@router.delete("/{profile_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_profile(profile_id: UUID, token: BrandToken) -> Response:
    """Elimina la marca y, en cascada, todas sus piezas.

    La cascada la hace Postgres (`on delete cascade` en `content_pieces`), no
    este código: así es imposible que queden piezas huérfanas apuntando a un
    perfil que ya no existe, aunque alguien borre la fila desde el dashboard de
    Supabase.

    **Es irreversible.** El plan de Supabase de este proyecto no tiene
    recuperación a un punto en el tiempo, así que no hay de dónde restaurar.
    Por eso la interfaz exige escribir el nombre de la marca para confirmar, y
    lo dice con esas palabras en vez de un "¿estás seguro?".

    Exige la llave: solo quien administra la marca puede retirarla.
    """
    fetch_profile_authorized(profile_id, token)
    run(get_client().table(TABLE_PROFILES).delete().eq("id", str(profile_id)))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{profile_id}/rotate-token", response_model=TokenRotated)
def rotate_token(profile_id: UUID, token: BrandToken) -> dict:
    """Emite una llave nueva e invalida la anterior al instante.

    Exige la llave actual: si bastara con el id, rotar sería una forma de
    robar la marca en vez de una forma de protegerla.

    Existe porque una llave puede filtrarse —una captura, un mensaje
    reenviado— y sin esto no habría manera de cambiarla.
    """
    fetch_profile_authorized(profile_id, token)

    new_token = tokens.generate_token()
    updated = first_row(
        get_client()
        .table(TABLE_PROFILES)
        .update({"access_token_hash": tokens.hash_token(new_token)})
        .eq("id", str(profile_id))
    )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="No se pudo rotar la llave de acceso.",
        )
    return {"access_token": new_token}
