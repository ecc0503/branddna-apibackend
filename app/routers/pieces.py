"""Endpoints de las piezas de contenido y su calendario.

Sobre la autorización: `POST` y `GET` reciben `profile_id`, así que la llave se
comprueba directamente contra esa marca. `PUT` y `DELETE` **no lo reciben** —
solo el id de la pieza—, así que hay que leer la pieza primero para saber a
quién pertenece y validar después. Es el único caso del proyecto que necesita
dos consultas para autorizar, y por eso tiene su propia función.
"""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response, status

from ..auth import BrandToken, require_access
from ..config import TABLE_PIECES
from ..db import first_row, get_client, rows, run
from ..schemas import ContentPieceCreate, ContentPieceOut, ContentPieceUpdate
from .profiles import fetch_profile_authorized, fetch_profile_or_404

router = APIRouter(prefix="/pieces", tags=["Piezas de contenido"])


def _fetch_piece_or_404(piece_id: UUID) -> dict:
    piece = first_row(
        get_client().table(TABLE_PIECES).select("*").eq("id", str(piece_id)).limit(1)
    )
    if piece is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No existe una pieza con id {piece_id}.",
        )
    return piece


def _fetch_piece_authorized(piece_id: UUID, token: str | None) -> dict:
    """Busca la pieza y exige la llave de la marca a la que pertenece.

    Dos consultas, inevitablemente: la pieza no guarda el hash de la llave, así
    que hay que ir a buscar su perfil. Es el precio de que el id de la pieza no
    revele de quién es.
    """
    piece = _fetch_piece_or_404(piece_id)
    owner = fetch_profile_or_404(UUID(piece["profile_id"]))
    require_access(owner, token)
    return piece


@router.post("", response_model=ContentPieceOut, status_code=status.HTTP_201_CREATED)
def create_piece(payload: ContentPieceCreate, token: BrandToken) -> dict:
    """Guarda la opción que el usuario eligió."""
    # Validar el perfil antes de insertar da un 404 claro en vez de un error de
    # clave foránea traducido a 502, y de paso comprueba la llave.
    fetch_profile_authorized(payload.profile_id, token)

    created = first_row(
        get_client().table(TABLE_PIECES).insert(payload.model_dump(mode="json"))
    )
    if created is None:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Supabase no devolvió la pieza creada.",
        )
    return created


@router.get("", response_model=list[ContentPieceOut])
def list_pieces(
    token: BrandToken,
    profile_id: UUID = Query(..., description="Perfil de marca"),
) -> list[dict]:
    """Lista las piezas de un perfil, en orden de calendario.

    `nullsfirst=False` deja al final las piezas sin fecha asignada: son las
    que el usuario todavía no ha programado, y el PRD quiere ver primero lo
    que ya está planificado.
    """
    fetch_profile_authorized(profile_id, token)

    return rows(
        get_client()
        .table(TABLE_PIECES)
        .select("*")
        .eq("profile_id", str(profile_id))
        .order("scheduled_date", desc=False, nullsfirst=False)
        .order("created_at", desc=False)
    )


@router.get("/{piece_id}", response_model=ContentPieceOut)
def get_piece(piece_id: UUID, token: BrandToken) -> dict:
    """Devuelve una pieza concreta.

    Existe para que la pantalla de detalle no tenga que pedir el calendario
    entero y buscar dentro. Antes lo hacía: funcionaba y soportaba enlaces
    directos, pero traía de más y no escalaba.
    """
    return _fetch_piece_authorized(piece_id, token)


@router.put("/{piece_id}", response_model=ContentPieceOut)
def update_piece(
    piece_id: UUID, payload: ContentPieceUpdate, token: BrandToken
) -> dict:
    """Edita el texto, programa una fecha o cambia el estado (Flujo 3)."""
    changes = payload.model_dump(mode="json", exclude_unset=True)
    if not changes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No se envió ningún campo para actualizar.",
        )

    _fetch_piece_authorized(piece_id, token)

    updated = first_row(
        get_client().table(TABLE_PIECES).update(changes).eq("id", str(piece_id))
    )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Supabase no devolvió la pieza actualizada.",
        )
    return updated


@router.delete("/{piece_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_piece(piece_id: UUID, token: BrandToken) -> Response:
    _fetch_piece_authorized(piece_id, token)
    run(get_client().table(TABLE_PIECES).delete().eq("id", str(piece_id)))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
