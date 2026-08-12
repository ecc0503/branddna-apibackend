"""Tests del parseo defensivo de la respuesta del modelo.

Se le pide a Groq JSON estricto, pero un LLM puede desobedecer: envolver el
JSON en un bloque de código, añadir un "Claro, aquí tienes" delante, o
cambiar las claves al español. Cada caso de aquí es una forma real en la que
un modelo rompe el contrato. Si el parseo falla, el usuario ve un error en
vez de sus tres opciones.
"""

import pytest

from app.services.groq_service import GroqError, _parse_options

# En variable aparte para que las comillas invertidas no se mezclen con la
# sintaxis del test.
FENCE_JSON = "```json\n{\"options\": [{\"text\": \"uno\"}]}\n```"
FENCE_PLAIN = "```\n{\"options\": [{\"text\": \"uno\"}]}\n```"


@pytest.mark.parametrize(
    "label, raw, expected_count",
    [
        (
            "json limpio",
            '{"options":[{"approach":"informativo","text":"uno"},'
            '{"approach":"emocional","text":"dos"}]}',
            2,
        ),
        ("claves en español", '{"opciones":[{"enfoque":"informativo","texto":"uno"}]}', 1),
        ("envuelto en bloque de código", FENCE_JSON, 1),
        ("bloque de código sin etiqueta", FENCE_PLAIN, 1),
        (
            "con prosa alrededor",
            'Claro, aquí tienes:\n{"options":[{"text":"uno"}]}\n¡Espero que sirva!',
            1,
        ),
        ("lista pelada sin envoltorio", '[{"text":"uno"},{"text":"dos"}]', 2),
        ("diccionario numerado", '{"1":{"text":"uno"},"2":{"text":"dos"}}', 2),
        ("lista de strings", '{"options":["texto uno","texto dos"]}', 2),
        ("clave 'versiones'", '{"versiones":[{"text":"uno"}]}', 1),
    ],
)
def test_formats_that_must_be_accepted(label, raw, expected_count):
    options = _parse_options(raw)
    assert len(options) == expected_count, label
    assert all(o["text"].strip() for o in options), label
    assert all(o["approach"] for o in options), label


def test_discards_empty_options():
    """Una opción sin texto no sirve: se descarta en vez de mostrarla vacía."""
    options = _parse_options('{"options":[{"text":""},{"text":"válido"}]}')
    assert len(options) == 1
    assert options[0]["text"] == "válido"


def test_last_resort_numbered_text():
    """Si el modelo ignora el JSON y devuelve prosa numerada, aún se recupera."""
    raw = "1. " + "a" * 60 + "\n2. " + "b" * 60
    options = _parse_options(raw)
    assert len(options) == 2


def test_assigns_default_approaches():
    """Si el modelo no manda 'approach', se rellena con el enfoque esperado."""
    options = _parse_options('{"options":[{"text":"uno"},{"text":"dos"},{"text":"tres"}]}')
    assert [o["approach"] for o in options] == [
        "informativo",
        "emocional",
        "llamado a la acción directo",
    ]


def test_unrecoverable_garbage_raises():
    """Mejor un error explícito que devolver una lista vacía en silencio."""
    with pytest.raises(GroqError):
        _parse_options("lo siento, no puedo ayudarte con eso")
