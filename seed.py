"""Datos de prueba: un perfil de marca de ejemplo y varias piezas.

Uso:  python seed.py

Es idempotente: si la Panadería Luz ya existe, la reutiliza en vez de
duplicarla. Un seed que ensucia la base cada vez que lo corres deja de
usarse a los dos días.
"""

from datetime import date, timedelta

from app.config import TABLE_PIECES, TABLE_PROFILES
from app.db import first_row, get_client, rows
from app.services import tokens

PROFILE = {
    "business_name": "Panadería Luz",
    "what_they_sell": "pan artesanal y postres caseros",
    "tone": "cercano y cálido",
    "target_audience": "familias del barrio, 25 a 55 años",
    "keywords": "casero, fresco, de barrio",
    "forbidden": "no usar la palabra gourmet, ni premium",
    "good_example": "Hoy salió el pan de siempre, calientito y listo desde las 7am",
    "bad_example": "Descubre nuestra exquisita selección de productos horneados premium",
}

today = date.today()

PIECES = [
    {
        "channel": "Instagram",
        "piece_type": "post",
        "topic": "pan recién horneado",
        "generated_text": (
            "Hoy salió el pan de siempre, calientito y listo desde las 7am. "
            "Pasa por el local antes de que se acabe.\n\n#PanCasero #DeBarrio #Fresco"
        ),
        "scheduled_date": (today + timedelta(days=1)).isoformat(),
        "status": "aprobado",
    },
    {
        "channel": "WhatsApp",
        "piece_type": "promocion",
        "topic": "docena de pan con descuento el martes",
        "generated_text": (
            "Hola! Este martes la docena de pan casero está a precio especial. "
            "Avísanos y te la apartamos calientita."
        ),
        "scheduled_date": (today + timedelta(days=3)).isoformat(),
        "status": "borrador",
    },
    {
        "channel": "Facebook",
        "piece_type": "aviso",
        "topic": "nuevo horario de fin de semana",
        "generated_text": (
            "Buenas noticias para el fin de semana: abrimos desde las 6:30am "
            "los sábados y domingos, para que el pan llegue fresco a tu mesa "
            "en el desayuno. Te esperamos en el local de siempre."
        ),
        "scheduled_date": None,  # sin programar: aparece al final del calendario
        "status": "borrador",
    },
]


def get_or_create_profile() -> dict:
    client = get_client()
    existing = first_row(
        client.table(TABLE_PROFILES)
        .select("*")
        .eq("business_name", PROFILE["business_name"])
        .limit(1)
    )
    if existing:
        print(f"Perfil ya existente, se reutiliza: {existing['id']}")
        if not existing.get("access_token_hash"):
            print("  ⚠ Sin llave de acceso. Ejecuta: python backfill_tokens.py")
        else:
            # La llave solo se ve al crearla: aquí ya solo queda su hash.
            print("  (su código se mostró al crearla y no se puede recuperar;")
            print("   si lo perdiste, rótalo desde la app o borra la marca)")
        return existing

    token = tokens.generate_token()
    created = first_row(
        client.table(TABLE_PROFILES).insert(
            {**PROFILE, "access_token_hash": tokens.hash_token(token)}
        )
    )
    print(f"Perfil creado: {created['id']}")
    print()
    print("  " + "=" * 60)
    print(f"  CÓDIGO DE ACCESO: {tokens.build_access_code(created['id'], token)}")
    print("  " + "=" * 60)
    print("  Guárdalo: no se vuelve a mostrar.")
    return created


def seed_pieces(profile_id: str) -> int:
    client = get_client()
    already = rows(
        client.table(TABLE_PIECES).select("id").eq("profile_id", profile_id).limit(1)
    )
    if already:
        print("El perfil ya tiene piezas, no se insertan de nuevo.")
        return 0

    payload = [{**piece, "profile_id": profile_id} for piece in PIECES]
    inserted = rows(client.table(TABLE_PIECES).insert(payload))
    print(f"Piezas insertadas: {len(inserted)}")
    return len(inserted)


def main() -> None:
    print("Sembrando datos de prueba en Supabase...")
    profile = get_or_create_profile()
    seed_pieces(profile["id"])
    print("\nListo. Usa este profile_id para probar en /docs:")
    print(f"  {profile['id']}")


if __name__ == "__main__":
    main()
