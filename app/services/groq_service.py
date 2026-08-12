"""Integración con Groq y ensamblado de las opciones de contenido.

Tres decisiones de diseño que conviene entender:

1. **Salida estructurada, no texto libre.** Se pide `response_format:
   json_object` para recibir una lista de opciones. El endpoint devuelve
   `options: [...]`, así el frontend pinta tarjetas sin parsear nada.
   Aun así hay parseo defensivo en cascada: un modelo puede desobedecer, y
   un fallo de parseo no debe tumbar la petición.

2. **Una sola llamada para las 3 versiones.** Tres llamadas paralelas serían
   más lentas de facturar en rate limit, triplicarían el gasto de tokens del
   perfil y darían versiones que no se conocen entre sí (riesgo de que salgan
   casi idénticas). En una llamada, el modelo ve las tres a la vez.

3. **Un único reintento correctivo.** Si el control de marca detecta palabras
   prohibidas, se le devuelve al modelo su propia respuesta señalando el
   fallo. Un solo reintento: acota la latencia y el consumo de cuota.
"""

import json
import logging
import re

import requests

from ..config import (
    GROQ_API_KEY,
    GROQ_BASE_URL,
    GROQ_MODEL,
    GROQ_TIMEOUT_SECONDS,
    USE_MOCK_AI,
)
from ..prompts import APPROACHES, SYSTEM_PROMPT, build_correction_prompt, build_user_prompt
from . import brand_guard

logger = logging.getLogger(__name__)


class GroqError(RuntimeError):
    """La generación falló (red, cuota, modelo o respuesta inservible)."""


# --------------------------------------------------------------------------
# Llamada HTTP
# --------------------------------------------------------------------------
def _call_groq(messages: list[dict]) -> str:
    """Una llamada al endpoint de chat. Devuelve el contenido en crudo."""
    if USE_MOCK_AI:
        return _mock_response()

    try:
        response = requests.post(
            f"{GROQ_BASE_URL}/chat/completions",
            headers={
                "Authorization": f"Bearer {GROQ_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": GROQ_MODEL,
                "messages": messages,
                # Alta para que las 3 versiones no se parezcan entre sí.
                "temperature": 0.9,
                "max_tokens": 2048,
                "response_format": {"type": "json_object"},
            },
            timeout=GROQ_TIMEOUT_SECONDS,
        )
    except requests.Timeout as exc:
        raise GroqError(
            f"Groq no respondió en {GROQ_TIMEOUT_SECONDS:.0f} segundos. Inténtalo de nuevo."
        ) from exc
    except requests.RequestException as exc:
        raise GroqError(f"No se pudo conectar con Groq: {exc}") from exc

    if response.status_code == 429:
        raise GroqError(
            "Se alcanzó el límite de peticiones de la capa gratuita de Groq. "
            "Espera unos segundos y vuelve a intentarlo."
        )
    if response.status_code == 401:
        raise GroqError("GROQ_API_KEY inválida o revocada.")
    if response.status_code >= 400:
        detail = response.text[:300]
        raise GroqError(f"Groq respondió {response.status_code}: {detail}")

    try:
        payload = response.json()
        return payload["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError) as exc:
        raise GroqError(f"Respuesta inesperada de Groq: {response.text[:300]}") from exc


# --------------------------------------------------------------------------
# Parseo defensivo
# --------------------------------------------------------------------------
_FENCE = re.compile(r"```(?:json)?\s*(.+?)\s*```", re.DOTALL)
_NUMBERED = re.compile(
    r"^\s*(?:\d+[.)]|opci[oó]n\s*\d+|versi[oó]n\s*\d+)\s*[:.\-]?\s*",
    re.IGNORECASE | re.MULTILINE,
)


def _candidate_payloads(raw: str):
    """Formas sucesivas de aislar el JSON dentro de la respuesta."""
    yield raw
    fenced = _FENCE.search(raw)
    if fenced:
        yield fenced.group(1)
    start, end = raw.find("{"), raw.rfind("}")
    if start != -1 and end > start:
        yield raw[start : end + 1]


def _normalize_option(item, index: int) -> dict | None:
    """Acepta claves en inglés o español y descarta lo que no sea usable."""
    if isinstance(item, str):
        text = item.strip()
        approach = APPROACHES[index] if index < len(APPROACHES) else f"opción {index + 1}"
        return {"approach": approach, "text": text} if text else None

    if not isinstance(item, dict):
        return None

    text = str(item.get("text") or item.get("texto") or item.get("contenido") or "").strip()
    if not text:
        return None
    approach = str(
        item.get("approach")
        or item.get("enfoque")
        or (APPROACHES[index] if index < len(APPROACHES) else f"opción {index + 1}")
    ).strip()
    return {"approach": approach, "text": text}


def _parse_options(raw: str) -> list[dict]:
    """Convierte la respuesta del modelo en una lista de opciones.

    Cascada: JSON directo -> JSON dentro de ``` -> substring {...} ->
    texto numerado. Si todo falla, se lanza GroqError con el crudo recortado
    para poder depurar sin adivinar.
    """
    for candidate in _candidate_payloads(raw):
        try:
            data = json.loads(candidate)
        except (ValueError, TypeError):
            continue

        if isinstance(data, dict):
            items = data.get("options") or data.get("opciones") or data.get("versiones")
            # Algunos modelos devuelven {"1": {...}, "2": {...}}
            if items is None and all(isinstance(v, (dict, str)) for v in data.values()):
                items = list(data.values())
        else:
            items = data

        if not isinstance(items, list):
            continue

        options = [
            option
            for index, item in enumerate(items)
            if (option := _normalize_option(item, index)) is not None
        ]
        if options:
            return options

    # Último recurso: el modelo devolvió prosa numerada en vez de JSON.
    fallback = [
        block.strip()
        for block in _NUMBERED.split(raw)
        if block and len(block.strip()) > 40
    ]
    if fallback:
        logger.warning("Groq no devolvió JSON; se usó el parseo de texto plano.")
        return [
            {"approach": APPROACHES[i] if i < len(APPROACHES) else f"opción {i + 1}", "text": t}
            for i, t in enumerate(fallback[: len(APPROACHES)])
        ]

    raise GroqError(f"No se pudieron interpretar las opciones generadas: {raw[:300]}")


# --------------------------------------------------------------------------
# Orquestación
# --------------------------------------------------------------------------
def _annotate(options: list[dict], terms: list[str]) -> list[dict]:
    """Marca cada opción con los términos prohibidos que contiene."""
    annotated = []
    for option in options:
        hits = brand_guard.find_violations(option["text"], terms)
        annotated.append({**option, "forbidden_hits": hits, "is_clean": not hits})
    return annotated


def _violation_count(options: list[dict]) -> int:
    return sum(len(option["forbidden_hits"]) for option in options)


def generate_options(profile: dict, channel: str, piece_type: str, topic: str) -> dict:
    """Genera las opciones de copy y valida que respeten la voz de marca."""
    forbidden_terms = brand_guard.extract_forbidden_terms(profile.get("forbidden"))

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": build_user_prompt(profile, channel, piece_type, topic, forbidden_terms),
        },
    ]

    raw = _call_groq(messages)
    options = _annotate(_parse_options(raw), forbidden_terms)

    warnings: list[str] = []
    regenerated = False

    if _violation_count(options) > 0:
        violated = sorted({hit for option in options for hit in option["forbidden_hits"]})
        logger.info("Reintento por palabras prohibidas: %s", violated)
        try:
            retry_messages = messages + [
                {"role": "assistant", "content": raw},
                {"role": "user", "content": build_correction_prompt(violated)},
            ]
            retry_raw = _call_groq(retry_messages)
            retry_options = _annotate(_parse_options(retry_raw), forbidden_terms)

            # Solo se acepta el reintento si de verdad mejora.
            if _violation_count(retry_options) < _violation_count(options):
                options = retry_options
                regenerated = True
        except GroqError as exc:
            # El reintento es una mejora, no un requisito: si falla, se
            # devuelve el primer intento marcado en vez de un error.
            logger.warning("El reintento correctivo falló: %s", exc)
            warnings.append("No se pudo reintentar la corrección de palabras prohibidas.")

        if _violation_count(options) > 0:
            restantes = sorted({hit for option in options for hit in option["forbidden_hits"]})
            warnings.append(
                "Algunas opciones siguen usando palabras prohibidas: "
                + ", ".join(restantes)
            )

    return {
        "options": options,
        "model": "mock" if USE_MOCK_AI else GROQ_MODEL,
        "forbidden_terms_checked": forbidden_terms,
        "regenerated": regenerated,
        "warnings": warnings,
    }


# --------------------------------------------------------------------------
# Modo demo
# --------------------------------------------------------------------------
def _mock_response() -> str:
    """Opciones fijas para desarrollar el frontend o salvar una demo."""
    return json.dumps(
        {
            "options": [
                {
                    "approach": "informativo",
                    "text": "Hoy tenemos pan recién horneado desde las 7am. Pasa por el local y llévate el tuyo calientito.",
                },
                {
                    "approach": "emocional",
                    "text": "Ese olor a pan recién salido del horno que te recuerda a la casa de la abuela. Te esperamos desde temprano.",
                },
                {
                    "approach": "llamado a la acción directo",
                    "text": "Pan calientito recién horneado. Ven antes de las 10am, que se acaba rápido. ¡Te esperamos!",
                },
            ]
        },
        ensure_ascii=False,
    )
