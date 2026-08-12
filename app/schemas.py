"""Contratos de entrada y salida de la API (Pydantic v2).

Convención del proyecto: nombres en inglés, valores en español.

Los canales, tipos y estados son Enum y no `str` libre. El canal decide la
longitud y el estilo del copy, así que un typo del frontend no debe degradar
la generación en silencio: debe ser un 422 inmediato y explícito.
"""

from datetime import date, datetime
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, Field


# --------------------------------------------------------------------------
# Enumeraciones (los valores viajan en español porque los ve el usuario)
# --------------------------------------------------------------------------
class Channel(str, Enum):
    INSTAGRAM = "Instagram"
    WHATSAPP = "WhatsApp"
    FACEBOOK = "Facebook"
    BLOG = "Blog"


class PieceType(str, Enum):
    POST = "post"
    HISTORIA = "historia"
    PROMOCION = "promocion"
    AVISO = "aviso"


class PieceStatus(str, Enum):
    BORRADOR = "borrador"
    APROBADO = "aprobado"
    PUBLICADO = "publicado"


# --------------------------------------------------------------------------
# Perfil de marca
# --------------------------------------------------------------------------
class BrandProfileCreate(BaseModel):
    business_name: str = Field(min_length=1, max_length=120)
    what_they_sell: str = Field(min_length=1, max_length=500)
    tone: str = Field(min_length=1, max_length=200)
    target_audience: str = Field(min_length=1, max_length=300)
    keywords: str = Field(default="", max_length=500)
    forbidden: str = Field(default="", max_length=500)
    good_example: str = Field(default="", max_length=1000)
    bad_example: str = Field(default="", max_length=1000)


class BrandProfileUpdate(BaseModel):
    """Actualización parcial: solo se escriben los campos enviados.

    Se resuelve con `model_dump(exclude_unset=True)` en el router, para
    distinguir "no me lo mandaste" de "mándalo a vacío".
    """

    business_name: str | None = Field(default=None, min_length=1, max_length=120)
    what_they_sell: str | None = Field(default=None, min_length=1, max_length=500)
    tone: str | None = Field(default=None, min_length=1, max_length=200)
    target_audience: str | None = Field(default=None, min_length=1, max_length=300)
    keywords: str | None = Field(default=None, max_length=500)
    forbidden: str | None = Field(default=None, max_length=500)
    good_example: str | None = Field(default=None, max_length=1000)
    bad_example: str | None = Field(default=None, max_length=1000)


class BrandProfileOut(BaseModel):
    id: UUID
    business_name: str
    what_they_sell: str
    tone: str
    target_audience: str
    keywords: str
    forbidden: str
    good_example: str
    bad_example: str
    created_at: datetime
    updated_at: datetime


# --------------------------------------------------------------------------
# Generación
# --------------------------------------------------------------------------
class GenerateRequest(BaseModel):
    profile_id: UUID
    channel: Channel
    piece_type: PieceType
    topic: str = Field(min_length=1, max_length=300)


class GeneratedOption(BaseModel):
    approach: str
    text: str
    forbidden_hits: list[str] = Field(default_factory=list)
    is_clean: bool = True


class GenerateResponse(BaseModel):
    """Respuesta estructurada: `options` es una lista, no un bloque de texto.

    El frontend necesita pintar N tarjetas seleccionables; devolver un string
    con las tres versiones dentro obligaría a parsear en el navegador.
    """

    profile_id: UUID
    channel: Channel
    piece_type: PieceType
    topic: str
    model: str
    options: list[GeneratedOption]
    # Trazabilidad del control de marca: qué se vigiló y si hubo reintento.
    forbidden_terms_checked: list[str] = Field(default_factory=list)
    regenerated: bool = False
    warnings: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------
# Piezas de contenido
# --------------------------------------------------------------------------
class ContentPieceCreate(BaseModel):
    profile_id: UUID
    channel: Channel
    piece_type: PieceType
    topic: str = Field(min_length=1, max_length=300)
    generated_text: str = Field(min_length=1, max_length=10000)
    # El contrato original no lo incluía, pero permitir programar al crear
    # ahorra un PUT inmediato cuando el usuario ya sabe la fecha.
    scheduled_date: date | None = None
    status: PieceStatus = PieceStatus.BORRADOR


class ContentPieceUpdate(BaseModel):
    generated_text: str | None = Field(default=None, min_length=1, max_length=10000)
    scheduled_date: date | None = None
    status: PieceStatus | None = None


class ContentPieceOut(BaseModel):
    id: UUID
    profile_id: UUID
    channel: str
    piece_type: str
    topic: str
    generated_text: str
    scheduled_date: date | None
    status: str
    created_at: datetime
    updated_at: datetime
