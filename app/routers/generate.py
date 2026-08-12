"""Endpoint de generación de contenido.

No guarda nada, por diseño (Flujo 2 del PRD): separa "proponer opciones" de
"confirmar la elegida". Evita llenar la base de textos descartados y deja
que el usuario pruebe sin ensuciar su calendario.
"""

from fastapi import APIRouter

from ..schemas import GenerateRequest, GenerateResponse
from ..services import groq_service
from .profiles import fetch_profile_or_404

router = APIRouter(tags=["Generador"])


@router.post("/generate", response_model=GenerateResponse)
def generate_content(payload: GenerateRequest) -> dict:
    """Genera 3 opciones de copy usando el perfil de marca como contexto fijo."""
    profile = fetch_profile_or_404(payload.profile_id)

    result = groq_service.generate_options(
        profile=profile,
        channel=payload.channel.value,
        piece_type=payload.piece_type.value,
        topic=payload.topic,
    )

    return {
        "profile_id": payload.profile_id,
        "channel": payload.channel,
        "piece_type": payload.piece_type,
        "topic": payload.topic,
        **result,
    }
