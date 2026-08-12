"""Tests del control de palabras prohibidas.

Es lógica pura (sin red ni base), así que es lo más barato de probar y lo que
más se agradece: sostiene la promesa central del producto.
"""

import pytest

from app.services import brand_guard


# --------------------------------------------------------------------------
# Extracción: convertir el texto libre del perfil en términos vigilables
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "text_in, expected",
    [
        ("no usar la palabra gourmet", ["gourmet"]),
        ("no usar la palabra gourmet, ni premium", ["gourmet", "premium"]),
        ("evitar: barato, de mala calidad y exclusivo",
         ["barato", "de mala calidad", "exclusivo"]),
        ("Prohibido: lujo. Nunca digas exclusivo", ["lujo", "exclusivo"]),
        ("nada de tecnicismos", ["tecnicismos"]),
        ("NO USAR LA PALABRA GOURMET", ["gourmet"]),
        ('no usar "gourmet"', ["gourmet"]),
        # El usuario puede dejar el campo vacío: no debe romper nada.
        ("", []),
        (None, []),
        ("   ", []),
        # Solo palabras de relleno: no hay nada real que vigilar.
        ("no usar", []),
        # Duplicados: se guarda una sola vez.
        ("gourmet, gourmet", ["gourmet"]),
    ],
)
def test_term_extraction(text_in, expected):
    assert brand_guard.extract_forbidden_terms(text_in) == expected


# --------------------------------------------------------------------------
# Detección: encontrar los términos dentro del texto generado
# --------------------------------------------------------------------------
TERMS = ["gourmet", "premium"]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Nuestro pan Gourmet es el mejor", ["gourmet"]),
        ("Pan artesanal recién horneado", []),
        ("productos premium y gourmets de la casa", ["gourmet", "premium"]),
        # Mayúsculas y tildes no deben servir para esquivar el control.
        ("Pan GOURMÉT con tilde", ["gourmet"]),
        # Plural: 'gourmets' cuenta como 'gourmet'.
        ("dos panes gourmets", ["gourmet"]),
        # Límite de palabra: 'gourmetizado' es otra palabra, no es una violación.
        ("un proceso gourmetizado distinto", []),
    ],
)
def test_violation_detection(text, expected):
    assert sorted(brand_guard.find_violations(text, TERMS)) == sorted(expected)


def test_no_terms_means_no_violations():
    """Un perfil sin prohibiciones nunca marca nada."""
    assert brand_guard.find_violations("cualquier texto gourmet premium", []) == []


def test_normalisation_strips_accents_and_case():
    assert brand_guard.normalize("PANADERÍA Ñoño") == "panaderia ñoño"
