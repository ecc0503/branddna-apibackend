"""Tests de la orquestación de la generación: control de marca y reintento.

Aquí no se llama a Groq: se sustituye `_call_groq` por un doble que devuelve
respuestas controladas. Así se puede probar el caso que más importa — que el
modelo use una palabra prohibida — sin depender de que falle por casualidad.
"""

import json

import pytest

from app.services import groq_service
from app.services.groq_service import GroqError

PERFIL = {
    "business_name": "Panadería Luz",
    "what_they_sell": "pan artesanal",
    "tone": "cercano y cálido",
    "target_audience": "familias del barrio",
    "keywords": "casero, fresco",
    "forbidden": "no usar la palabra gourmet",
    "good_example": "",
    "bad_example": "",
}


def _respuesta(textos: list[str]) -> str:
    enfoques = ["informativo", "emocional", "llamado a la acción directo"]
    return json.dumps(
        {"options": [{"approach": e, "text": t} for e, t in zip(enfoques, textos)]},
        ensure_ascii=False,
    )


SUCIA = _respuesta(["Pan gourmet recién horneado", "El sabor gourmet", "Ven por tu pan"])
LIMPIA = _respuesta(["Pan artesanal recién horneado", "El sabor de siempre", "Ven por tu pan"])


@pytest.fixture
def groq_falso(monkeypatch):
    """Devuelve respuestas en el orden indicado y cuenta las llamadas."""

    def configurar(*respuestas):
        pendientes = list(respuestas)
        registro: list[list[dict]] = []

        def doble(messages):
            registro.append(messages)
            siguiente = pendientes.pop(0)
            if isinstance(siguiente, Exception):
                raise siguiente
            return siguiente

        monkeypatch.setattr(groq_service, "_call_groq", doble)
        return registro

    return configurar


def _generar():
    return groq_service.generate_options(PERFIL, "Instagram", "post", "pan recién horneado")


def test_respuesta_limpia_no_reintenta(groq_falso):
    registro = groq_falso(LIMPIA)
    resultado = _generar()

    assert len(registro) == 1, "no debe gastar una segunda llamada si no hace falta"
    assert resultado["regenerated"] is False
    assert all(o["is_clean"] for o in resultado["options"])
    assert resultado["warnings"] == []
    assert resultado["forbidden_terms_checked"] == ["gourmet"]


def test_respuesta_sucia_dispara_reintento_correctivo(groq_falso):
    registro = groq_falso(SUCIA, LIMPIA)
    resultado = _generar()

    assert len(registro) == 2, "debe reintentar cuando detecta palabras prohibidas"
    assert resultado["regenerated"] is True
    assert all(o["is_clean"] for o in resultado["options"])
    assert resultado["warnings"] == []

    # El reintento se manda como continuación de la conversación: el modelo
    # ve su propia respuesta y el mensaje de corrección.
    segunda_llamada = registro[1]
    assert segunda_llamada[-2]["role"] == "assistant"
    assert "gourmet" in segunda_llamada[-1]["content"]


def test_si_el_reintento_no_mejora_se_queda_el_primero(groq_falso):
    groq_falso(SUCIA, SUCIA)
    resultado = _generar()

    assert resultado["regenerated"] is False
    assert sum(1 for o in resultado["options"] if o["is_clean"]) == 1
    # El usuario debe enterarse de que quedaron palabras prohibidas.
    assert any("gourmet" in w for w in resultado["warnings"])


def test_si_el_reintento_falla_degrada_sin_romper(groq_falso):
    """Un fallo de red en el reintento no debe tumbar la petición entera.

    El reintento es una mejora, no un requisito: es preferible devolver el
    primer intento marcado que un error 502.
    """
    groq_falso(SUCIA, GroqError("timeout"))
    resultado = _generar()

    assert len(resultado["options"]) == 3
    assert resultado["regenerated"] is False
    assert any("reintentar" in w for w in resultado["warnings"])


def test_primer_fallo_si_propaga(groq_falso):
    """Si falla la PRIMERA llamada no hay nada que devolver: debe propagarse."""
    groq_falso(GroqError("Groq respondió 429"))
    with pytest.raises(GroqError):
        _generar()


def test_perfil_sin_prohibiciones_no_vigila_nada(groq_falso):
    groq_falso(SUCIA)
    perfil = {**PERFIL, "forbidden": ""}
    resultado = groq_service.generate_options(perfil, "Instagram", "post", "pan")

    assert resultado["forbidden_terms_checked"] == []
    assert all(o["is_clean"] for o in resultado["options"])
    assert resultado["regenerated"] is False


def test_las_opciones_llevan_metadatos_de_control(groq_falso):
    """Cada opción debe decirle al frontend si es usable y por qué no."""
    groq_falso(SUCIA, SUCIA)
    resultado = _generar()

    sucia = resultado["options"][0]
    assert sucia["is_clean"] is False
    assert sucia["forbidden_hits"] == ["gourmet"]

    limpia = resultado["options"][2]
    assert limpia["is_clean"] is True
    assert limpia["forbidden_hits"] == []
