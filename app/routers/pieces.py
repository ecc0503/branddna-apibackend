"""Endpoints de las piezas de contenido y su calendario."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response, status

from ..config import TABLE_PIECES
from ..db import first_row, get_client, rows, run
from ..schemas import ContentPieceCreate, ContentPieceOut, ContentPieceUpdate
from .profiles import fetch_profile_or_404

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


@router.post("", response_model=ContentPieceOut, status_code=status.HTTP_201_CREATED)
def create_piece(payload: ContentPieceCreate) -> dict:
    """Guarda la opción que el usuario eligió (y quizá editó)."""
    # Validamos el perfil antes de insertar: si no existe, la FK daría un
    # error de Postgres traducido a 502, que no le dice nada al frontend.
    fetch_profile_or_404(payload.profile_id)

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
def list_pieces(profile_id: UUID = Query(..., description="Perfil de marca")) -> list[dict]:
    """Lista las piezas de un perfil, en orden de calendario.

    `nullsfirst=False` deja al final las piezas sin fecha asignada: son las
    que el usuario todavía no ha programado, y el PRD quiere ver primero lo
    que ya está planificado.
    """
    fetch_profile_or_404(profile_id)

    return rows(
        get_client()
        .table(TABLE_PIECES)
        .select("*")
        .eq("profile_id", str(profile_id))
        .order("scheduled_date", desc=False, nullsfirst=False)
        .order("created_at", desc=False)
    )


@router.put("/{piece_id}", response_model=ContentPieceOut)
def update_piece(piece_id: UUID, payload: ContentPieceUpdate) -> dict:
    """Edita el texto, programa una fecha o cambia el estado (Flujo 3)."""
    changes = payload.model_dump(mode="json", exclude_unset=True)
    if not changes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No se envió ningún campo para actualizar.",
        )

    _fetch_piece_or_404(piece_id)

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
def delete_piece(piece_id: UUID) -> Response:
    _fetch_piece_or_404(piece_id)
    run(get_client().table(TABLE_PIECES).delete().eq("id", str(piece_id)))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
