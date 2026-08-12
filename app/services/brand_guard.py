"""Control determinista de las prohibiciones de la marca.

Por qué existe: el prompt le *pide* al modelo que no use ciertas palabras,
pero un LLM no garantiza nada. Si "gourmet" se cuela una de cada veinte
veces, la promesa del producto ("voz de marca consistente") se rompe justo
en lo único que el usuario configuró de forma explícita.

Este módulo no depende del modelo ni de la red: es una comprobación de
texto, reproducible y testeable. Cuesta poco y es la diferencia entre esto
y un envoltorio de ChatGPT.

Limitación conocida y aceptada: el campo `forbidden` es texto libre
("no usar la palabra gourmet"), así que extraer los términos es heurístico.
Por eso la API devuelve `forbidden_terms_checked`: el usuario ve exactamente
qué se vigiló y puede reformular su perfil si algo no se detectó.
"""

import re
import unicodedata

# Frases de relleno con las que la gente escribe una prohibición.
# Se quitan del principio de cada fragmento para quedarse con el término.
_NOISE_PREFIXES = (
    "no usar las palabras",
    "no usar la palabra",
    "no utilizar las palabras",
    "no utilizar la palabra",
    "no mencionar",
    "no decir",
    "no usar",
    "no utilizar",
    "evitar las palabras",
    "evitar la palabra",
    "evitar",
    "prohibidas las palabras",
    "prohibidas",
    "prohibido",
    "nunca usar",
    "nunca digas",
    "nunca",
    "jamas",
    "las palabras",
    "la palabra",
    "los terminos",
    "el termino",
    "nada de",
)

# Palabras que por sí solas no son una prohibición útil.
_STOPWORDS = {
    "no", "ni", "nunca", "jamas", "nada",
    "de", "la", "el", "los", "las", "un", "una", "unos", "unas", "y", "o",
    "ni", "en", "a", "al", "del", "se", "es", "por", "para", "con", "que",
    "muy", "mas", "sin", "como", "ser", "tipo", "cosa", "cosas", "palabra",
    "palabras", "termino", "terminos", "usar", "utilizar", "decir",
}

_SEPARATORS = re.compile(r"[,;.\n•|]|\s+ni\s+|\s+y\s+|\s+o\s+")
_QUOTES = "\"'“”‘’«»`"


_ENIE_SENTINEL = "\x00"


def normalize(text: str) -> str:
    """Minúsculas y sin tildes, para que 'Gourmet' y 'gourmét' coincidan.

    La ñ se conserva: en español es una letra propia, no una n con tilde.
    Si se descompusiera, 'año' pasaría a 'ano' y una marca que prohíbe 'ano'
    empezaría a marcar textos perfectamente válidos.
    """
    lowered = (text or "").lower().replace("ñ", _ENIE_SENTINEL)
    decomposed = unicodedata.normalize("NFD", lowered)
    sin_tildes = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return sin_tildes.replace(_ENIE_SENTINEL, "ñ")


def _strip_noise(fragment: str) -> str:
    """Quita prefijos de relleno de forma repetida ('no usar la palabra X')."""
    # Los signos de puntuación intermedios se vuelven espacios para que
    # "evitar: barato" se reconozca igual que "evitar barato". Las comillas
    # se eliminan enteras: en 'no usar "gourmet"' la de apertura queda en
    # medio y strip() por los extremos no la alcanza.
    current = re.sub(r"[:\-–—]+", " ", fragment)
    current = "".join(ch for ch in current if ch not in _QUOTES)
    current = re.sub(r"\s+", " ", current).strip()

    changed = True
    while changed:
        changed = False
        for prefix in _NOISE_PREFIXES:
            # Coincidencia exacta: el fragmento era solo relleno ("no usar").
            if current == prefix:
                return ""
            if current.startswith(prefix + " "):
                current = current[len(prefix) + 1:].strip()
                changed = True
                break
    return current


def extract_forbidden_terms(forbidden: str | None) -> list[str]:
    """Convierte el texto libre del perfil en una lista de términos vigilables.

    'no usar la palabra gourmet, ni premium' -> ['gourmet', 'premium']
    """
    if not forbidden or not forbidden.strip():
        return []

    terms: list[str] = []
    for raw_fragment in _SEPARATORS.split(normalize(forbidden)):
        fragment = _strip_noise(raw_fragment.strip().strip(_QUOTES).strip())
        if not fragment:
            continue
        # Un fragmento de solo stopwords no aporta nada que vigilar.
        if all(word in _STOPWORDS for word in fragment.split()):
            continue
        # Términos de 1-2 letras darían demasiados falsos positivos.
        if len(fragment) < 3:
            continue
        if fragment not in terms:
            terms.append(fragment)
    return terms


def find_violations(text: str, terms: list[str]) -> list[str]:
    """Devuelve los términos prohibidos que aparecen en el texto.

    Se usa límite de palabra para no marcar 'premium' dentro de otra palabra,
    y se acepta el plural más común (gourmet/gourmets, especial/especiales).
    """
    if not terms:
        return []

    haystack = normalize(text)
    found: list[str] = []
    for term in terms:
        pattern = r"\b" + re.escape(term) + r"(?:es|s)?\b"
        if re.search(pattern, haystack):
            found.append(term)
    return found
