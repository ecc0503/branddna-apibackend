"""Tests de los endpoints HTTP, con Supabase sustituido por un doble.

Cubren el contrato que consumirá el frontend: códigos de estado, validación
y los flujos del PRD. No cubren el comportamiento real de Postgres (checks,
claves foráneas, orden con nulos): eso solo se verifica contra Supabase.
"""

import uuid

import pytest

from app.config import TABLE_PIECES, TABLE_PROFILES

NEW_PROFILE = {
    "business_name": "Panadería Luz",
    "what_they_sell": "pan artesanal y postres caseros",
    "tone": "cercano y cálido",
    "target_audience": "familias del barrio, 25 a 55 años",
    "keywords": "casero, fresco, de barrio",
    "forbidden": "no usar la palabra gourmet",
    "good_example": "Hoy salió el pan de siempre",
    "bad_example": "Exquisita selección premium",
}

MISSING_ID = "11111111-1111-1111-1111-111111111111"


# --------------------------------------------------------------------------
# Estado
# --------------------------------------------------------------------------
def test_health(api_client):
    response = api_client.get("/")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


# --------------------------------------------------------------------------
# Perfil de marca (Flujos 1 y 4 del PRD)
# --------------------------------------------------------------------------
def test_create_profile(api_client):
    response = api_client.post("/profiles", json=NEW_PROFILE)
    assert response.status_code == 201
    body = response.json()
    assert body["business_name"] == "Panadería Luz"
    assert uuid.UUID(body["id"])  # el id viene con formato válido


def test_create_profile_without_required_fields(api_client):
    response = api_client.post("/profiles", json={"business_name": "Solo el nombre"})
    assert response.status_code == 422


def test_list_profiles(api_client, saved_profile):
    """GET /profiles existe para que el frontend sepa qué perfiles hay."""
    response = api_client.get("/profiles")
    assert response.status_code == 200
    assert [p["id"] for p in response.json()] == [saved_profile["id"]]


def test_get_profile(api_client, saved_profile):
    response = api_client.get(f"/profiles/{saved_profile['id']}")
    assert response.status_code == 200
    assert response.json()["tone"] == "cercano y cálido"


def test_get_missing_profile_returns_404(api_client):
    response = api_client.get(f"/profiles/{MISSING_ID}")
    assert response.status_code == 404


def test_non_uuid_id_returns_422(api_client):
    """Un id mal formado se rechaza antes de tocar la base."""
    assert api_client.get("/profiles/no-soy-un-uuid").status_code == 422


def test_update_profile_is_partial(api_client, saved_profile):
    """Enviar solo 'tone' no debe borrar el resto del perfil (Flujo 4)."""
    response = api_client.put(
        f"/profiles/{saved_profile['id']}", json={"tone": "divertido y fresco"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["tone"] == "divertido y fresco"
    assert body["business_name"] == "Panadería Luz"
    assert body["keywords"] == "casero, fresco, de barrio"


def test_profile_exposes_extracted_forbidden_terms(api_client, saved_profile):
    """El perfil entrega los términos ya extraídos de su texto libre.

    Así el frontend puede resaltarlos sin reimplementar la heurística de
    `brand_guard`, que es lógica del backend y tendría su propia forma de
    divergir si se copiara.
    """
    body = api_client.get(f"/profiles/{saved_profile['id']}").json()
    assert body["forbidden"] == "no usar la palabra gourmet, ni premium"
    assert body["forbidden_terms"] == ["gourmet", "premium"]


def test_forbidden_terms_follow_the_free_text(api_client, saved_profile):
    """Se calcula al serializar, así que no puede quedar desincronizado."""
    body = api_client.put(
        f"/profiles/{saved_profile['id']}", json={"forbidden": "evitar: barato"}
    ).json()
    assert body["forbidden_terms"] == ["barato"]


def test_update_profile_without_changes_returns_400(api_client, saved_profile):
    response = api_client.put(f"/profiles/{saved_profile['id']}", json={})
    assert response.status_code == 400


def test_editing_profile_does_not_touch_saved_pieces(api_client, fake_db, saved_profile):
    """Regla dura del PRD: editar la marca no reescribe lo ya aprobado."""
    created = api_client.post(
        "/pieces",
        json={
            "profile_id": saved_profile["id"],
            "channel": "Instagram",
            "piece_type": "post",
            "topic": "pan recién horneado",
            "generated_text": "Texto original aprobado",
            "status": "aprobado",
        },
    ).json()

    api_client.put(f"/profiles/{saved_profile['id']}", json={"tone": "formal y serio"})

    after = api_client.get(f"/pieces?profile_id={saved_profile['id']}").json()
    assert after[0]["generated_text"] == "Texto original aprobado"
    assert after[0]["id"] == created["id"]


# --------------------------------------------------------------------------
# Generación (Flujo 2)
# --------------------------------------------------------------------------
@pytest.fixture
def groq_ok(monkeypatch):
    from app.services import groq_service

    def fake_generate(profile, channel, piece_type, topic):
        return {
            "options": [
                {"approach": "informativo", "text": "Uno", "forbidden_hits": [], "is_clean": True},
                {"approach": "emocional", "text": "Dos", "forbidden_hits": [], "is_clean": True},
                {"approach": "llamado a la acción directo", "text": "Tres",
                 "forbidden_hits": [], "is_clean": True},
            ],
            "model": "modelo-de-prueba",
            "forbidden_terms_checked": ["gourmet"],
            "regenerated": False,
            "warnings": [],
        }

    monkeypatch.setattr(groq_service, "generate_options", fake_generate)


def test_generate_returns_a_list_of_options(api_client, saved_profile, groq_ok):
    """El frontend necesita una lista, no un bloque de texto con las 3 dentro."""
    response = api_client.post(
        "/generate",
        json={
            "profile_id": saved_profile["id"],
            "channel": "Instagram",
            "piece_type": "post",
            "topic": "pan recién horneado",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body["options"], list)
    assert len(body["options"]) == 3
    assert body["options"][0]["approach"] == "informativo"
    assert body["forbidden_terms_checked"] == ["gourmet"]


def test_generate_saves_nothing(api_client, fake_db, saved_profile, groq_ok):
    """Regla dura del PRD: /generate no escribe en la base."""
    api_client.post(
        "/generate",
        json={
            "profile_id": saved_profile["id"],
            "channel": "Instagram",
            "piece_type": "post",
            "topic": "pan",
        },
    )
    assert fake_db.store.get(TABLE_PIECES, []) == []


def test_generate_with_invalid_channel_returns_422(api_client, saved_profile):
    response = api_client.post(
        "/generate",
        json={
            "profile_id": saved_profile["id"],
            "channel": "TikTok",
            "piece_type": "post",
            "topic": "pan",
        },
    )
    assert response.status_code == 422
    assert "Instagram" in response.text  # el error dice qué canales valen


def test_generate_with_missing_profile_returns_404(api_client, groq_ok):
    response = api_client.post(
        "/generate",
        json={
            "profile_id": MISSING_ID,
            "channel": "Instagram",
            "piece_type": "post",
            "topic": "pan",
        },
    )
    assert response.status_code == 404


def test_groq_error_becomes_502(api_client, saved_profile, monkeypatch):
    from app.services import groq_service

    def raise_error(**_kwargs):
        raise groq_service.GroqError("límite de peticiones alcanzado")

    monkeypatch.setattr(groq_service, "generate_options", raise_error)

    response = api_client.post(
        "/generate",
        json={
            "profile_id": saved_profile["id"],
            "channel": "Instagram",
            "piece_type": "post",
            "topic": "pan",
        },
    )
    assert response.status_code == 502
    assert "límite" in response.json()["detail"]


# --------------------------------------------------------------------------
# Piezas y calendario (Flujo 3)
# --------------------------------------------------------------------------
def _create_piece(api_client, profile_id, **extra):
    payload = {
        "profile_id": profile_id,
        "channel": "Instagram",
        "piece_type": "post",
        "topic": "pan recién horneado",
        "generated_text": "Hoy salió el pan de siempre, calientito desde las 7am",
        **extra,
    }
    return api_client.post("/pieces", json=payload)


def test_save_piece(api_client, saved_profile):
    response = _create_piece(api_client, saved_profile["id"])
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "borrador"  # estado por defecto
    assert body["scheduled_date"] is None  # nace sin programar


def test_save_piece_with_missing_profile_returns_404(api_client):
    """Mejor un 404 claro que dejar que reviente la clave foránea."""
    assert _create_piece(api_client, MISSING_ID).status_code == 404


def test_save_piece_with_invalid_status_returns_422(api_client, saved_profile):
    response = _create_piece(api_client, saved_profile["id"], status="publicada")
    assert response.status_code == 422


def test_list_pieces_requests_calendar_order(api_client, fake_db, saved_profile):
    """Las piezas sin fecha van al final: 'nullsfirst=False'.

    Se comprueba lo que el router *pide* a Postgres, porque el doble no
    ordena de verdad. Si alguien quita ese parámetro, este test lo detecta.
    """
    _create_piece(api_client, saved_profile["id"])
    fake_db.queries.clear()

    response = api_client.get(f"/pieces?profile_id={saved_profile['id']}")
    assert response.status_code == 200

    order_calls_found = [q.order_calls for q in fake_db.queries if q.order_calls]
    assert order_calls_found, "la consulta debe pedir un orden explícito"
    columns = [c for llamada in order_calls_found for c, _ in llamada]
    assert "scheduled_date" in columns

    options = dict(next(kw for llamada in order_calls_found for c, kw in llamada if c == "scheduled_date"))
    assert options.get("nullsfirst") is False


def test_list_pieces_without_profile_id_returns_422(api_client):
    assert api_client.get("/pieces").status_code == 422


def test_schedule_piece(api_client, saved_profile):
    """Flujo 3: asignar fecha y aprobar."""
    piece = _create_piece(api_client, saved_profile["id"]).json()

    response = api_client.put(
        f"/pieces/{piece['id']}",
        json={"scheduled_date": "2026-09-01", "status": "aprobado"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["scheduled_date"] == "2026-09-01"
    assert body["status"] == "aprobado"
    assert body["generated_text"] == piece["generated_text"]  # no se tocó el texto


def test_get_piece(api_client, saved_profile):
    """Existe para que el detalle no tenga que pedir el calendario entero."""
    piece = _create_piece(api_client, saved_profile["id"]).json()

    response = api_client.get(f"/pieces/{piece['id']}")
    assert response.status_code == 200
    assert response.json()["id"] == piece["id"]
    assert response.json()["generated_text"] == piece["generated_text"]


def test_get_missing_piece_returns_404(api_client):
    assert api_client.get(f"/pieces/{MISSING_ID}").status_code == 404


def test_update_missing_piece_returns_404(api_client):
    response = api_client.put(f"/pieces/{MISSING_ID}", json={"status": "aprobado"})
    assert response.status_code == 404


def test_update_piece_without_changes_returns_400(api_client, saved_profile):
    piece = _create_piece(api_client, saved_profile["id"]).json()
    assert api_client.put(f"/pieces/{piece['id']}", json={}).status_code == 400


def test_delete_piece(api_client, saved_profile):
    piece = _create_piece(api_client, saved_profile["id"]).json()

    assert api_client.delete(f"/pieces/{piece['id']}").status_code == 204
    assert api_client.get(f"/pieces?profile_id={saved_profile['id']}").json() == []


def test_delete_missing_piece_returns_404(api_client):
    assert api_client.delete(f"/pieces/{MISSING_ID}").status_code == 404


def test_pieces_do_not_mix_across_profiles(api_client, fake_db, saved_profile):
    """Cada perfil ve solo sus piezas."""
    other = {**saved_profile, "id": str(uuid.uuid4()), "business_name": "Otra marca"}
    fake_db.store[TABLE_PROFILES].append(other)

    _create_piece(api_client, saved_profile["id"])
    _create_piece(api_client, other["id"], topic="otro tema")

    mine = api_client.get(f"/pieces?profile_id={saved_profile['id']}").json()
    assert len(mine) == 1
    assert mine[0]["topic"] == "pan recién horneado"


def test_database_error_becomes_502(api_client, monkeypatch, saved_profile):
    """DatabaseError no debe salir como un 500 sin explicación."""
    from app import db
    from app.routers import profiles

    def raise_error(_query):
        raise db.DatabaseError("conexión rechazada")

    monkeypatch.setattr(profiles, "rows", raise_error)

    response = api_client.get("/profiles")
    assert response.status_code == 502
    assert "conexión rechazada" in response.json()["detail"]
