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
    "entrada, esperado",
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
def test_extraccion_de_terminos(entrada, esperado):
    assert brand_guard.extract_forbidden_terms(entrada) == esperado


# --------------------------------------------------------------------------
# Detección: encontrar los términos dentro del texto generado
# --------------------------------------------------------------------------
TERMINOS = ["gourmet", "premium"]


@pytest.mark.parametrize(
    "texto, esperado",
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
def test_deteccion_de_violaciones(texto, esperado):
    assert sorted(brand_guard.find_violations(texto, TERMINOS)) == sorted(esperado)


def test_sin_terminos_no_hay_violaciones():
    """Un perfil sin prohibiciones nunca marca nada."""
    assert brand_guard.find_violations("cualquier texto gourmet premium", []) == []


def test_normalizacion_quita_tildes_y_mayusculas():
    assert brand_guard.normalize("PANADERÍA Ñoño") == "panaderia ñoño"
