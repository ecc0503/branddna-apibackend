"""Autorización por llave de marca.

Vive junto a los routers y no dentro de `services/` porque es **capa HTTP**:
lee una cabecera y lanza `HTTPException`. La regla del proyecto dice que
`db.py` y `services/` no importan FastAPI, y este módulo sí lo hace — por eso
está aquí y no allí. La criptografía, que sí es lógica pura, está en
`services/tokens.py`.

── El modelo ─────────────────────────────────────────────────────────────

La llave **no identifica** a nadie: autoriza el acceso a un perfil que ya se
identificó por su id. Es decir, el backend nunca pregunta "¿de quién es este
token?", sino "¿este token corresponde al perfil que me estás pidiendo?".

Esa diferencia es lo que permite guardar solo el hash: no hace falta buscar por
token, así que no hace falta que sea reversible ni indexable.
"""

from typing import Annotated

from fastapi import Depends, Header, HTTPException, status

from .services import tokens

#: Cabecera donde viaja la llave. En cabecera y no en la URL a propósito: los
#: parámetros de consulta acaban en los registros del servidor, en el historial
#: del navegador y en la cabecera `Referer` al salir del sitio.
BRAND_TOKEN_HEADER = "X-Brand-Token"


def brand_token_header(
    x_brand_token: Annotated[str | None, Header(alias=BRAND_TOKEN_HEADER)] = None,
) -> str | None:
    """Extrae la llave de la petición. No valida nada todavía."""
    return x_brand_token


#: Alias para que los routers queden legibles: `token: BrandToken`.
BrandToken = Annotated[str | None, Depends(brand_token_header)]


def require_access(profile: dict, token: str | None) -> None:
    """Comprueba que la llave corresponde al perfil. Lanza 403 si no.

    Se responde 403 y no 404 a propósito: el perfil existe, y fingir que no
    existiría sería engañoso para el dueño legítimo que se equivocó de llave.
    La lista de perfiles es pública de todas formas (solo id y nombre), así que
    ocultar la existencia no aportaría nada.
    """
    stored_hash = profile.get("access_token_hash")

    if not stored_hash:
        # Perfil anterior a la migración. Se rechaza en vez de dejarlo pasar:
        # un hueco abierto "temporalmente" es un hueco abierto.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Esta marca no tiene llave de acceso asignada. "
                "Ejecuta backfill_tokens.py en el backend para generarla."
            ),
        )

    if not tokens.verify_token(token, stored_hash):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Llave de acceso incorrecta o ausente. "
                f"Envía la llave de esta marca en la cabecera {BRAND_TOKEN_HEADER}."
            ),
        )
