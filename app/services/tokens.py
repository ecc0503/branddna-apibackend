"""Llaves de acceso por perfil de marca.

Resuelve un problema concreto: hasta ahora `profile_id` hacía de identificador
**y** de credencial a la vez, así que quien lo conociera podía leer y modificar
las piezas de esa marca. El token separa las dos cosas.

── Por qué SHA-256 y no bcrypt o argon2 ──────────────────────────────────

La intuición habitual es "para guardar credenciales se usa bcrypt". Aquí sería
un error, y conviene entender por qué.

bcrypt y argon2 son **lentos a propósito**, para que probar millones de
contraseñas de diccionario resulte caro. Eso tiene sentido cuando la credencial
la elige una persona, porque "panaderia2024" está en cualquier diccionario.

Este token no lo elige nadie: son 32 bytes aleatorios de `secrets`, unos 256
bits de entropía. No hay diccionario que aplicar ni fuerza bruta viable — con
todo el cómputo del planeta seguiría sin agotarse. Así que el coste
computacional de bcrypt no compra ninguna seguridad, y sí añade una dependencia
y latencia en cada petición.

Lo que **sí** es imprescindible es comparar en tiempo constante: ver
`verify_token()`.
"""

import hashlib
import hmac
import secrets

#: 32 bytes ≈ 43 caracteres en base64 seguro para URL, ~256 bits de entropía.
TOKEN_BYTES = 32


def generate_token() -> str:
    """Crea una llave nueva.

    `secrets` y no `random`: el segundo usa un generador pensado para
    simulaciones, predecible si se observan suficientes salidas. Para cualquier
    cosa que proteja algo, siempre `secrets`.
    """
    return secrets.token_urlsafe(TOKEN_BYTES)


def hash_token(token: str) -> str:
    """Hash que se guarda en la base. El token en claro no se almacena nunca."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def build_access_code(profile_id: str, token: str) -> str:
    """Une identificador y llave en la cadena que se pega en la app.

    **La API no usa esto en ningún sitio, y no debe empezar a usarlo.** El
    backend recibe el id en la ruta y la llave en la cabecera; el código es una
    comodidad de interfaz que el cliente parte antes de llamar. Existe aquí solo
    para que los scripts de terminal (`seed.py`, `backfill_tokens.py`) impriman
    lo mismo que la app espera recibir.

    El formato está definido en `frontend/src/lib/access-code.ts`, que es la
    fuente de verdad. Si allí cambia el separador, esta función tiene que
    cambiar con él.
    """
    return f"{profile_id}.{token}"


def verify_token(token: str | None, stored_hash: str | None) -> bool:
    """Comprueba una llave contra el hash guardado.

    Usa `hmac.compare_digest` en vez de `==`. Una comparación normal de cadenas
    se detiene en el primer carácter distinto, así que tarda un poco más cuanto
    más largo sea el prefijo acertado. Midiendo esas diferencias con suficientes
    intentos se puede reconstruir el valor carácter a carácter. `compare_digest`
    tarda lo mismo siempre y cierra ese canal.

    Sin token o sin hash devuelve False: se falla cerrado, nunca abierto.
    """
    if not token or not stored_hash:
        return False
    return hmac.compare_digest(hash_token(token), stored_hash)
