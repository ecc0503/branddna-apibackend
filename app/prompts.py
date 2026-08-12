"""Construcción del prompt que se envía al modelo.

Vive en su propio módulo porque el prompt *es* el producto: es donde se
codifica la promesa de "voz de marca consistente". Tenerlo separado del
código de red permite leerlo, versionarlo y ajustarlo sin tocar la
integración con Groq.
"""

from .schemas import Channel, PieceType

# Cómo cambia el copy según dónde se publica. Sale del PRD y es lo que
# convierte "genera un post" en "genera un post que encaja en este canal".
CHANNEL_GUIDELINES: dict[str, str] = {
    Channel.INSTAGRAM.value: (
        "Corto y directo, máximo 90 palabras. Primera línea con gancho. "
        "Emojis con moderación. Termina con 3 a 5 hashtags relevantes."
    ),
    Channel.WHATSAPP.value: (
        "Cercano y personal, como un mensaje a un cliente que ya te conoce. "
        "Entre 2 y 4 líneas. Sin hashtags y sin lenguaje publicitario."
    ),
    Channel.FACEBOOK.value: (
        "Informativo y algo más extenso, entre 80 y 150 palabras. "
        "Tono claro y explicativo. Como mucho 2 hashtags."
    ),
    Channel.BLOG.value: (
        "Extenso y estructurado, entre 250 y 400 palabras. Empieza con un "
        "título en la primera línea y sigue con párrafos. Sin hashtags ni emojis."
    ),
}

PIECE_TYPE_GUIDELINES: dict[str, str] = {
    PieceType.POST.value: "publicación normal de feed",
    PieceType.HISTORIA.value: "historia efímera: muy breve, con gancho inmediato",
    PieceType.PROMOCION.value: "promoción: oferta clara y llamado a la acción explícito",
    PieceType.AVISO.value: "aviso informativo breve (horarios, cambios, novedades)",
}

# Los tres enfoques que pide el PRD.
APPROACHES = ("informativo", "emocional", "llamado a la acción directo")

SYSTEM_PROMPT = (
    "Eres un redactor profesional de contenido para redes sociales de pequeños "
    "negocios. Escribes en español neutro de Latinoamérica.\n\n"
    "Reglas que nunca rompes:\n"
    "1. Respetas el tono de la marca en cada frase.\n"
    "2. No inventas datos del negocio (precios, horarios, productos, premios) "
    "que no aparezcan en el perfil.\n"
    "3. Nunca usas las palabras o expresiones prohibidas, ni variantes de ellas.\n"
    "4. Respondes ÚNICAMENTE con un objeto JSON válido, sin texto antes ni "
    "después y sin bloques de código."
)

_JSON_SHAPE = """{
  "options": [
    {"approach": "informativo", "text": "..."},
    {"approach": "emocional", "text": "..."},
    {"approach": "llamado a la acción directo", "text": "..."}
  ]
}"""


def _or_placeholder(value: str | None, placeholder: str) -> str:
    """Evita meter cadenas vacías en el prompt.

    Un "Está prohibido: " sin nada detrás confunde al modelo más que ayudarle.
    """
    cleaned = (value or "").strip()
    return cleaned if cleaned else placeholder


def build_user_prompt(
    profile: dict,
    channel: str,
    piece_type: str,
    topic: str,
    forbidden_terms: list[str] | None = None,
) -> str:
    """Combina el perfil de marca (contexto fijo) con la pieza pedida."""
    forbidden_line = _or_placeholder(profile.get("forbidden"), "nada en particular")

    # Los términos ya extraídos se listan aparte: al modelo le resulta más
    # fácil obedecer una lista explícita que una frase en prosa.
    terms_block = ""
    if forbidden_terms:
        listado = ", ".join(f'"{t}"' for t in forbidden_terms)
        terms_block = (
            f"\nPalabras concretas que NO pueden aparecer bajo ninguna forma: {listado}.\n"
        )

    return f"""Eres el redactor de la marca "{profile.get('business_name', '')}".

DATOS DE LA MARCA (contexto fijo, no lo contradigas):
- Qué vende: {profile.get('what_they_sell', '')}
- Tono de voz: {profile.get('tone', '')}
- Público objetivo: {profile.get('target_audience', '')}
- Palabras clave que definen la marca: {_or_placeholder(profile.get('keywords'), 'no especificadas')}
- Está prohibido: {forbidden_line}
{terms_block}
Ejemplo de texto que SÍ suena a esta marca:
"{_or_placeholder(profile.get('good_example'), '(no hay ejemplo)')}"

Ejemplo de texto que NO suena a esta marca:
"{_or_placeholder(profile.get('bad_example'), '(no hay ejemplo)')}"

PIEZA SOLICITADA:
- Canal: {channel}
- Tipo: {piece_type} ({PIECE_TYPE_GUIDELINES.get(piece_type, '')})
- Tema: {topic}

FORMATO PARA ESTE CANAL:
{CHANNEL_GUIDELINES.get(channel, 'Adapta la extensión al canal indicado.')}

TAREA:
Genera exactamente 3 versiones distintas del texto, una por cada enfoque:
{', '.join(APPROACHES)}.
Las tres hablan del mismo tema, pero atacan desde ángulos diferentes.

Responde solo con este JSON:
{_JSON_SHAPE}"""


def build_correction_prompt(violations: list[str]) -> str:
    """Mensaje de reintento cuando el modelo usó palabras prohibidas.

    Se manda como turno adicional de la conversación (no como prompt nuevo)
    para que el modelo vea su propia respuesta y entienda qué corregir.
    """
    listado = ", ".join(f'"{v}"' for v in violations)
    return (
        f"Tu respuesta usó palabras prohibidas por la marca: {listado}. "
        "Reescribe las 3 versiones eliminando por completo esas palabras y "
        "cualquier variante suya, sin usar sinónimos que signifiquen lo mismo "
        "y manteniendo el mismo tono, tema y formato. "
        "Responde de nuevo solo con el JSON en el mismo formato."
    )
