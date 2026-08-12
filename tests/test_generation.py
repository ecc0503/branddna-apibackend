"""Tests de la orquestación de la generación: control de marca y reintento.

Aquí no se llama a Groq: se sustituye `_call_groq` por un doble que devuelve
respuestas controladas. Así se puede probar el caso que más importa — que el
modelo use una palabra prohibida — sin depender de que falle por casualidad.
"""

import json

import pytest

from app.services import groq_service
from app.services.groq_service import GroqError

PROFILE = {
    "business_name": "Panadería Luz",
    "what_they_sell": "pan artesanal",
    "tone": "cercano y cálido",
    "target_audience": "familias del barrio",
    "keywords": "casero, fresco",
    "forbidden": "no usar la palabra gourmet",
    "good_example": "",
    "bad_example": "",
}


def _response_with(texts: list[str]) -> str:
    approaches = ["informativo", "emocional", "llamado a la acción directo"]
    return json.dumps(
        {"options": [{"approach": e, "text": t} for e, t in zip(approaches, texts)]},
        ensure_ascii=False,
    )


DIRTY = _response_with(["Pan gourmet recién horneado", "El sabor gourmet", "Ven por tu pan"])
CLEAN = _response_with(["Pan artesanal recién horneado", "El sabor de siempre", "Ven por tu pan"])


@pytest.fixture
def fake_groq(monkeypatch):
    """Devuelve respuestas en el orden indicado y cuenta las llamadas."""

    def configure(*responses):
        pending = list(responses)
        calls_log: list[list[dict]] = []

        def fake_call(messages):
            calls_log.append(messages)
            next_value = pending.pop(0)
            if isinstance(next_value, Exception):
                raise next_value
            return next_value

        monkeypatch.setattr(groq_service, "_call_groq", fake_call)
        return calls_log

    return configure


def _generate():
    return groq_service.generate_options(PROFILE, "Instagram", "post", "pan recién horneado")


def test_clean_response_does_not_retry(fake_groq):
    calls_log = fake_groq(CLEAN)
    result = _generate()

    assert len(calls_log) == 1, "no debe gastar una segunda llamada si no hace falta"
    assert result["regenerated"] is False
    assert all(o["is_clean"] for o in result["options"])
    assert result["warnings"] == []
    assert result["forbidden_terms_checked"] == ["gourmet"]


def test_dirty_response_triggers_corrective_retry(fake_groq):
    calls_log = fake_groq(DIRTY, CLEAN)
    result = _generate()

    assert len(calls_log) == 2, "debe reintentar cuando detecta palabras prohibidas"
    assert result["regenerated"] is True
    assert all(o["is_clean"] for o in result["options"])
    assert result["warnings"] == []

    # El reintento se manda como continuación de la conversación: el modelo
    # ve su propia respuesta y el mensaje de corrección.
    second_call = calls_log[1]
    assert second_call[-2]["role"] == "assistant"
    assert "gourmet" in second_call[-1]["content"]


def test_keeps_first_attempt_when_retry_does_not_improve(fake_groq):
    fake_groq(DIRTY, DIRTY)
    result = _generate()

    assert result["regenerated"] is False
    assert sum(1 for o in result["options"] if o["is_clean"]) == 1
    # El usuario debe enterarse de que quedaron palabras prohibidas.
    assert any("gourmet" in w for w in result["warnings"])


def test_degrades_gracefully_when_retry_fails(fake_groq):
    """Un fallo de red en el reintento no debe tumbar la petición entera.

    El reintento es una mejora, no un requisito: es preferible devolver el
    primer intento marcado que un error 502.
    """
    fake_groq(DIRTY, GroqError("timeout"))
    result = _generate()

    assert len(result["options"]) == 3
    assert result["regenerated"] is False
    assert any("reintentar" in w for w in result["warnings"])


def test_first_failure_propagates(fake_groq):
    """Si falla la PRIMERA llamada no hay nada que devolver: debe propagarse."""
    fake_groq(GroqError("Groq respondió 429"))
    with pytest.raises(GroqError):
        _generate()


def test_profile_without_forbidden_words_checks_nothing(fake_groq):
    fake_groq(DIRTY)
    profile = {**PROFILE, "forbidden": ""}
    result = groq_service.generate_options(profile, "Instagram", "post", "pan")

    assert result["forbidden_terms_checked"] == []
    assert all(o["is_clean"] for o in result["options"])
    assert result["regenerated"] is False


def test_options_carry_control_metadata(fake_groq):
    """Cada opción debe decirle al frontend si es usable y por qué no."""
    fake_groq(DIRTY, DIRTY)
    result = _generate()

    dirty_option = result["options"][0]
    assert dirty_option["is_clean"] is False
    assert dirty_option["forbidden_hits"] == ["gourmet"]

    clean_option = result["options"][2]
    assert clean_option["is_clean"] is True
    assert clean_option["forbidden_hits"] == []
