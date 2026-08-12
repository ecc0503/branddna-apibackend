"""Asigna llave de acceso a los perfiles que no la tengan.

Uso:  python backfill_tokens.py

Se ejecuta **una vez**, justo después de aplicar `sql/add-access-token.sql`
sobre una base que ya tenía perfiles. Sin esto, esas marcas quedan
inaccesibles: el backend rechaza con 403 cualquier perfil sin hash.

Es idempotente: los perfiles que ya tienen llave no se tocan, así que volver a
ejecutarlo no invalida ninguna llave en uso.

⚠️  Las llaves se imprimen por pantalla y NO se vuelven a mostrar. Cópialas
    antes de cerrar la terminal.
"""

from app.config import TABLE_PROFILES
from app.db import first_row, get_client, rows
from app.services import tokens


def main() -> None:
    client = get_client()

    profiles = rows(
        client.table(TABLE_PROFILES).select("id, business_name, access_token_hash")
    )
    if not profiles:
        print("No hay perfiles en la base. Nada que hacer.")
        return

    pending = [p for p in profiles if not p.get("access_token_hash")]
    if not pending:
        print(f"Los {len(profiles)} perfiles ya tienen llave. Nada que hacer.")
        return

    print(f"Perfiles sin llave: {len(pending)} de {len(profiles)}\n")
    print("=" * 68)

    for profile in pending:
        token = tokens.generate_token()
        updated = first_row(
            client.table(TABLE_PROFILES)
            .update({"access_token_hash": tokens.hash_token(token)})
            .eq("id", profile["id"])
        )
        if updated is None:
            print(f"FALLO al actualizar {profile['business_name']}")
            continue

        print(f"\n  {profile['business_name']}")
        print(f"  id    : {profile['id']}")
        print(f"  llave : {token}")

    print("\n" + "=" * 68)
    print("\nGuarda estas llaves: no se vuelven a mostrar.")
    print("En la app se piden al entrar a una marca que el navegador no recuerde.")


if __name__ == "__main__":
    main()
