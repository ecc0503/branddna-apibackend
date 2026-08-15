"""Asigna llave de acceso a los perfiles que no la tengan.

Uso:  python backfill_tokens.py

Se ejecuta **una vez**, justo después de aplicar `sql/add-access-token.sql`
sobre una base que ya tenía perfiles. Sin esto, esas marcas quedan
inaccesibles: el backend rechaza con 403 cualquier perfil sin hash.

Es idempotente: los perfiles que ya tienen llave no se tocan, así que volver a
ejecutarlo no invalida ninguna llave en uso.

⚠️  Los códigos se imprimen por pantalla y NO se vuelven a mostrar: el backend
    guarda solo el hash de la llave, así que ni él puede recuperarlos. Cópialos
    antes de cerrar la terminal.

Si al ejecutarlo dice "ya tienen llave" y no imprime nada, es que no hay nada
pendiente. Para ver el código de una marca cuya llave ya existe, ábrela en la
app: «Mi marca» → «Código de acceso» → «Mostrar». Si no lo tienes en ningún
navegador, la única salida es rotarlo desde la app.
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

        # Se imprime el código completo (`id.llave`) y no la llave suelta:
        # es lo que la app pide en «Entrar con su código», y así no hay que
        # montarlo a mano.
        print(f"\n  {profile['business_name']}")
        print(f"  {tokens.build_access_code(profile['id'], token)}")

    print("\n" + "=" * 68)
    print("\nGuarda estos códigos: no se vuelven a mostrar.")
    print("Se pegan tal cual en «Entrar con su código» al abrir la app en un")
    print("navegador que no recuerde esa marca.")


if __name__ == "__main__":
    main()
