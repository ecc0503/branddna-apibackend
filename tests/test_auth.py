"""Tests de la llave de acceso por marca.

Lo que se protege aquí es la única deuda que impedía publicar el proyecto: que
conocer un `profile_id` bastara para leer y modificar las piezas de esa marca.

Estos tests son los que impiden que ese agujero vuelva a abrirse sin que nadie
se dé cuenta — por ejemplo si alguien añade un endpoint nuevo y olvida pedir la
llave, o si alguien "simplifica" la comprobación dejándola pasar cuando el
perfil no tiene hash.
"""

import uuid

import pytest

from app.auth import BRAND_TOKEN_HEADER
from app.config import TABLE_PIECES, TABLE_PROFILES
from app.services import tokens

OTHER_BRAND_TOKEN = "llave-de-la-otra-marca"


@pytest.fixture
def client_without_key(fake_db):
    """Cliente que NO envía la cabecera, para probar el caso de omisión."""
    from fastapi.testclient import TestClient

    import main

    with TestClient(main.app) as client:
        yield client


def _add_other_brand(fake_db, saved_profile: dict) -> dict:
    """Segunda marca con su propia llave, para probar el aislamiento."""
    other = {
        **saved_profile,
        "id": str(uuid.uuid4()),
        "business_name": "Otra marca",
        "access_token_hash": tokens.hash_token(OTHER_BRAND_TOKEN),
    }
    fake_db.store[TABLE_PROFILES].append(other)
    return other


# --------------------------------------------------------------------------
# Sin llave
# --------------------------------------------------------------------------
def test_read_profile_without_key_returns_403(client_without_key, saved_profile):
    response = client_without_key.get(f"/profiles/{saved_profile['id']}")
    assert response.status_code == 403
    assert BRAND_TOKEN_HEADER in response.json()["detail"]


def test_update_profile_without_key_returns_403(client_without_key, saved_profile):
    response = client_without_key.put(
        f"/profiles/{saved_profile['id']}", json={"tone": "otro"}
    )
    assert response.status_code == 403


def test_generate_without_key_returns_403(client_without_key, saved_profile):
    """Generar consume cuota de Groq y expone el perfil dentro del prompt."""
    response = client_without_key.post(
        "/generate",
        json={
            "profile_id": saved_profile["id"],
            "channel": "Instagram",
            "piece_type": "post",
            "topic": "pan",
        },
    )
    assert response.status_code == 403


def test_list_pieces_without_key_returns_403(client_without_key, saved_profile):
    response = client_without_key.get(f"/pieces?profile_id={saved_profile['id']}")
    assert response.status_code == 403


def test_create_piece_without_key_returns_403(client_without_key, saved_profile):
    response = client_without_key.post(
        "/pieces",
        json={
            "profile_id": saved_profile["id"],
            "channel": "Instagram",
            "piece_type": "post",
            "topic": "tema",
            "generated_text": "texto",
        },
    )
    assert response.status_code == 403


# --------------------------------------------------------------------------
# Llave incorrecta
# --------------------------------------------------------------------------
def test_wrong_key_returns_403(api_client, saved_profile, wrong_token):
    response = api_client.get(
        f"/profiles/{saved_profile['id']}",
        headers={BRAND_TOKEN_HEADER: wrong_token},
    )
    assert response.status_code == 403


def test_key_from_another_brand_is_rejected(api_client, fake_db, saved_profile):
    """El caso que de verdad importa: tener UNA llave no abre las demás."""
    other = _add_other_brand(fake_db, saved_profile)

    # Con la llave de la primera marca, la segunda queda cerrada…
    assert (
        api_client.get(f"/profiles/{other['id']}").status_code == 403
    ), "la llave de una marca no debe abrir otra"

    # …y con la suya propia, se abre.
    assert (
        api_client.get(
            f"/profiles/{other['id']}", headers={BRAND_TOKEN_HEADER: OTHER_BRAND_TOKEN}
        ).status_code
        == 200
    )


def test_cannot_list_pieces_of_another_brand(api_client, fake_db, saved_profile):
    other = _add_other_brand(fake_db, saved_profile)
    assert api_client.get(f"/pieces?profile_id={other['id']}").status_code == 403


# --------------------------------------------------------------------------
# Piezas: la autorización pasa por el perfil dueño
# --------------------------------------------------------------------------
def test_cannot_edit_or_delete_piece_of_another_brand(
    api_client, fake_db, saved_profile
):
    """`PUT /pieces/{id}` no recibe profile_id: hay que leer la pieza primero."""
    other = _add_other_brand(fake_db, saved_profile)

    # No se puede ni crear una pieza para esa marca con nuestra llave.
    assert (
        api_client.post(
            "/pieces",
            json={
                "profile_id": other["id"],
                "channel": "Instagram",
                "piece_type": "post",
                "topic": "tema ajeno",
                "generated_text": "texto ajeno",
            },
        ).status_code
        == 403
    )

    # Se inserta directamente en el almacén, como si fuera suya.
    piece = {
        "id": str(uuid.uuid4()),
        "profile_id": other["id"],
        "channel": "Instagram",
        "piece_type": "post",
        "topic": "tema ajeno",
        "generated_text": "texto ajeno",
        "scheduled_date": None,
        "status": "borrador",
        "created_at": "2026-08-09T10:00:00+00:00",
        "updated_at": "2026-08-09T10:00:00+00:00",
    }
    fake_db.store.setdefault(TABLE_PIECES, []).append(piece)

    assert api_client.get(f"/pieces/{piece['id']}").status_code == 403
    assert (
        api_client.put(f"/pieces/{piece['id']}", json={"status": "aprobado"}).status_code
        == 403
    )
    assert api_client.delete(f"/pieces/{piece['id']}").status_code == 403

    # Con la llave correcta sí se puede.
    assert (
        api_client.put(
            f"/pieces/{piece['id']}",
            json={"status": "aprobado"},
            headers={BRAND_TOKEN_HEADER: OTHER_BRAND_TOKEN},
        ).status_code
        == 200
    )


# --------------------------------------------------------------------------
# Fallar cerrado
# --------------------------------------------------------------------------
def test_profile_without_hash_fails_closed(api_client, fake_db, saved_profile):
    """Una fila anterior a la migración NO se considera abierta.

    Es la regla más importante de este módulo: ante la duda, se cierra. Un
    perfil sin llave sería un agujero silencioso justo en las marcas más
    antiguas.
    """
    legacy = {
        **saved_profile,
        "id": str(uuid.uuid4()),
        "business_name": "Marca sin migrar",
        "access_token_hash": None,
    }
    fake_db.store[TABLE_PROFILES].append(legacy)

    response = api_client.get(f"/profiles/{legacy['id']}")
    assert response.status_code == 403
    assert "backfill_tokens" in response.json()["detail"]


def test_missing_profile_returns_404_before_403(client_without_key):
    """404 antes que 403: si el id no existe, el problema no es la llave."""
    response = client_without_key.get("/profiles/11111111-1111-1111-1111-111111111111")
    assert response.status_code == 404


# --------------------------------------------------------------------------
# Creación y filtrado de la respuesta
#
# Ya no existe endpoint de listado: el servidor no enumera marcas. Lo único
# que puede devolver es una marca concreta a quien tenga su llave.
# --------------------------------------------------------------------------
def test_create_profile_returns_the_key_once(api_client):
    response = api_client.post(
        "/profiles",
        json={
            "business_name": "Marca Nueva",
            "what_they_sell": "cosas",
            "tone": "cercano",
            "target_audience": "vecinos",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["access_token"], "la creación debe entregar la llave"
    assert "access_token_hash" not in body, "el hash nunca sale de la base"

    # Y esa llave abre el perfil recién creado.
    assert (
        api_client.get(
            f"/profiles/{body['id']}",
            headers={BRAND_TOKEN_HEADER: body["access_token"]},
        ).status_code
        == 200
    )


def test_full_profile_does_not_return_the_hash(api_client, saved_profile):
    body = api_client.get(f"/profiles/{saved_profile['id']}").json()
    assert "access_token_hash" not in body
    assert body["tone"] == "cercano y cálido"


# --------------------------------------------------------------------------
# Rotación
# --------------------------------------------------------------------------
def test_rotating_the_key_invalidates_the_previous_one(
    api_client, saved_profile, brand_token
):
    path = f"/profiles/{saved_profile['id']}"

    response = api_client.post(f"{path}/rotate-token")
    assert response.status_code == 200
    new_key = response.json()["access_token"]
    assert new_key != brand_token

    # La anterior deja de servir…
    assert api_client.get(path).status_code == 403
    # …y la nueva funciona.
    assert api_client.get(path, headers={BRAND_TOKEN_HEADER: new_key}).status_code == 200


def test_rotating_requires_the_current_key(client_without_key, saved_profile):
    """Si bastara con el id, rotar sería una forma de robar la marca."""
    response = client_without_key.post(f"/profiles/{saved_profile['id']}/rotate-token")
    assert response.status_code == 403


# --------------------------------------------------------------------------
# El servicio de tokens
# --------------------------------------------------------------------------
def test_every_key_is_different():
    generated = {tokens.generate_token() for _ in range(100)}
    assert len(generated) == 100


def test_key_has_enough_entropy():
    # 32 bytes en base64 seguro para URL dan al menos 43 caracteres.
    assert len(tokens.generate_token()) >= 43


def test_key_verification():
    token = tokens.generate_token()
    stored = tokens.hash_token(token)

    assert tokens.verify_token(token, stored)
    assert not tokens.verify_token("otra cosa", stored)
    # Falla cerrado ante valores ausentes.
    assert not tokens.verify_token(None, stored)
    assert not tokens.verify_token(token, None)
    assert not tokens.verify_token("", "")


def test_hash_does_not_reveal_the_key():
    token = tokens.generate_token()
    assert token not in tokens.hash_token(token)


# --------------------------------------------------------------------------
# Borrado de marca
# --------------------------------------------------------------------------
def test_delete_profile_requires_the_key(client_without_key, saved_profile):
    """Borrar es irreversible: con más razón exige la llave."""
    assert (
        client_without_key.delete(f"/profiles/{saved_profile['id']}").status_code == 403
    )


def test_cannot_delete_another_brand(api_client, fake_db, saved_profile):
    other = _add_other_brand(fake_db, saved_profile)
    assert api_client.delete(f"/profiles/{other['id']}").status_code == 403


def test_delete_profile(api_client, saved_profile):
    assert api_client.delete(f"/profiles/{saved_profile['id']}").status_code == 204
    # Y deja de existir: el segundo intento no encuentra nada que borrar.
    assert api_client.delete(f"/profiles/{saved_profile['id']}").status_code == 404


def test_deleting_a_profile_also_removes_its_pieces(api_client, fake_db, saved_profile):
    """La cascada la hace Postgres, no este código.

    El doble de Supabase no implementa claves foráneas, así que aquí solo se
    comprueba que el perfil desaparece. Que las piezas caigan con él está
    verificado contra Postgres de verdad (ver bitácora 03).
    """
    api_client.post(
        "/pieces",
        json={
            "profile_id": saved_profile["id"],
            "channel": "Instagram",
            "piece_type": "post",
            "topic": "tema",
            "generated_text": "texto",
        },
    )

    assert api_client.delete(f"/profiles/{saved_profile['id']}").status_code == 204
    assert fake_db.store[TABLE_PROFILES] == []
    # Sin el perfil, sus piezas dejan de ser alcanzables por la API.
    assert (
        api_client.get(f"/pieces?profile_id={saved_profile['id']}").status_code == 404
    )
