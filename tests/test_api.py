"""Tests de los endpoints HTTP, con Supabase sustituido por un doble.

Cubren el contrato que consumirá el frontend: códigos de estado, validación
y los flujos del PRD. No cubren el comportamiento real de Postgres (checks,
claves foráneas, orden con nulos): eso solo se verifica contra Supabase.
"""

import uuid

import pytest

from app.config import TABLE_PIECES, TABLE_PROFILES

PERFIL_NUEVO = {
    "business_name": "Panadería Luz",
    "what_they_sell": "pan artesanal y postres caseros",
    "tone": "cercano y cálido",
    "target_audience": "familias del barrio, 25 a 55 años",
    "keywords": "casero, fresco, de barrio",
    "forbidden": "no usar la palabra gourmet",
    "good_example": "Hoy salió el pan de siempre",
    "bad_example": "Exquisita selección premium",
}

ID_INEXISTENTE = "11111111-1111-1111-1111-111111111111"


# --------------------------------------------------------------------------
# Estado
# --------------------------------------------------------------------------
def test_health(api_client):
    respuesta = api_client.get("/")
    assert respuesta.status_code == 200
    assert respuesta.json()["status"] == "ok"


# --------------------------------------------------------------------------
# Perfil de marca (Flujos 1 y 4 del PRD)
# --------------------------------------------------------------------------
def test_crear_perfil(api_client):
    respuesta = api_client.post("/profiles", json=PERFIL_NUEVO)
    assert respuesta.status_code == 201
    cuerpo = respuesta.json()
    assert cuerpo["business_name"] == "Panadería Luz"
    assert uuid.UUID(cuerpo["id"])  # el id viene con formato válido


def test_crear_perfil_sin_campos_obligatorios(api_client):
    respuesta = api_client.post("/profiles", json={"business_name": "Solo el nombre"})
    assert respuesta.status_code == 422


def test_listar_perfiles(api_client, perfil_guardado):
    """GET /profiles existe para que el frontend sepa qué perfiles hay."""
    respuesta = api_client.get("/profiles")
    assert respuesta.status_code == 200
    assert [p["id"] for p in respuesta.json()] == [perfil_guardado["id"]]


def test_obtener_perfil(api_client, perfil_guardado):
    respuesta = api_client.get(f"/profiles/{perfil_guardado['id']}")
    assert respuesta.status_code == 200
    assert respuesta.json()["tone"] == "cercano y cálido"


def test_obtener_perfil_inexistente_da_404(api_client):
    respuesta = api_client.get(f"/profiles/{ID_INEXISTENTE}")
    assert respuesta.status_code == 404


def test_id_no_uuid_da_422(api_client):
    """Un id mal formado se rechaza antes de tocar la base."""
    assert api_client.get("/profiles/no-soy-un-uuid").status_code == 422


def test_actualizar_perfil_es_parcial(api_client, perfil_guardado):
    """Enviar solo 'tone' no debe borrar el resto del perfil (Flujo 4)."""
    respuesta = api_client.put(
        f"/profiles/{perfil_guardado['id']}", json={"tone": "divertido y fresco"}
    )
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["tone"] == "divertido y fresco"
    assert cuerpo["business_name"] == "Panadería Luz"
    assert cuerpo["keywords"] == "casero, fresco, de barrio"


def test_actualizar_perfil_sin_cambios_da_400(api_client, perfil_guardado):
    respuesta = api_client.put(f"/profiles/{perfil_guardado['id']}", json={})
    assert respuesta.status_code == 400


def test_editar_perfil_no_toca_las_piezas_guardadas(api_client, fake_db, perfil_guardado):
    """Regla dura del PRD: editar la marca no reescribe lo ya aprobado."""
    creada = api_client.post(
        "/pieces",
        json={
            "profile_id": perfil_guardado["id"],
            "channel": "Instagram",
            "piece_type": "post",
            "topic": "pan recién horneado",
            "generated_text": "Texto original aprobado",
            "status": "aprobado",
        },
    ).json()

    api_client.put(f"/profiles/{perfil_guardado['id']}", json={"tone": "formal y serio"})

    despues = api_client.get(f"/pieces?profile_id={perfil_guardado['id']}").json()
    assert despues[0]["generated_text"] == "Texto original aprobado"
    assert despues[0]["id"] == creada["id"]


# --------------------------------------------------------------------------
# Generación (Flujo 2)
# --------------------------------------------------------------------------
@pytest.fixture
def groq_ok(monkeypatch):
    from app.services import groq_service

    def falso(profile, channel, piece_type, topic):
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

    monkeypatch.setattr(groq_service, "generate_options", falso)


def test_generar_devuelve_lista_de_opciones(api_client, perfil_guardado, groq_ok):
    """El frontend necesita una lista, no un bloque de texto con las 3 dentro."""
    respuesta = api_client.post(
        "/generate",
        json={
            "profile_id": perfil_guardado["id"],
            "channel": "Instagram",
            "piece_type": "post",
            "topic": "pan recién horneado",
        },
    )
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert isinstance(cuerpo["options"], list)
    assert len(cuerpo["options"]) == 3
    assert cuerpo["options"][0]["approach"] == "informativo"
    assert cuerpo["forbidden_terms_checked"] == ["gourmet"]


def test_generar_no_guarda_nada(api_client, fake_db, perfil_guardado, groq_ok):
    """Regla dura del PRD: /generate no escribe en la base."""
    api_client.post(
        "/generate",
        json={
            "profile_id": perfil_guardado["id"],
            "channel": "Instagram",
            "piece_type": "post",
            "topic": "pan",
        },
    )
    assert fake_db.store.get(TABLE_PIECES, []) == []


def test_generar_con_canal_invalido_da_422(api_client, perfil_guardado):
    respuesta = api_client.post(
        "/generate",
        json={
            "profile_id": perfil_guardado["id"],
            "channel": "TikTok",
            "piece_type": "post",
            "topic": "pan",
        },
    )
    assert respuesta.status_code == 422
    assert "Instagram" in respuesta.text  # el error dice qué canales valen


def test_generar_con_perfil_inexistente_da_404(api_client, groq_ok):
    respuesta = api_client.post(
        "/generate",
        json={
            "profile_id": ID_INEXISTENTE,
            "channel": "Instagram",
            "piece_type": "post",
            "topic": "pan",
        },
    )
    assert respuesta.status_code == 404


def test_error_de_groq_se_traduce_a_502(api_client, perfil_guardado, monkeypatch):
    from app.services import groq_service

    def explota(**_kwargs):
        raise groq_service.GroqError("límite de peticiones alcanzado")

    monkeypatch.setattr(groq_service, "generate_options", explota)

    respuesta = api_client.post(
        "/generate",
        json={
            "profile_id": perfil_guardado["id"],
            "channel": "Instagram",
            "piece_type": "post",
            "topic": "pan",
        },
    )
    assert respuesta.status_code == 502
    assert "límite" in respuesta.json()["detail"]


# --------------------------------------------------------------------------
# Piezas y calendario (Flujo 3)
# --------------------------------------------------------------------------
def _crear_pieza(api_client, profile_id, **extra):
    payload = {
        "profile_id": profile_id,
        "channel": "Instagram",
        "piece_type": "post",
        "topic": "pan recién horneado",
        "generated_text": "Hoy salió el pan de siempre, calientito desde las 7am",
        **extra,
    }
    return api_client.post("/pieces", json=payload)


def test_guardar_pieza(api_client, perfil_guardado):
    respuesta = _crear_pieza(api_client, perfil_guardado["id"])
    assert respuesta.status_code == 201
    cuerpo = respuesta.json()
    assert cuerpo["status"] == "borrador"  # estado por defecto
    assert cuerpo["scheduled_date"] is None  # nace sin programar


def test_guardar_pieza_con_perfil_inexistente_da_404(api_client):
    """Mejor un 404 claro que dejar que reviente la clave foránea."""
    assert _crear_pieza(api_client, ID_INEXISTENTE).status_code == 404


def test_guardar_pieza_con_estado_invalido_da_422(api_client, perfil_guardado):
    respuesta = _crear_pieza(api_client, perfil_guardado["id"], status="publicada")
    assert respuesta.status_code == 422


def test_listar_piezas_pide_el_orden_de_calendario(api_client, fake_db, perfil_guardado):
    """Las piezas sin fecha van al final: 'nullsfirst=False'.

    Se comprueba lo que el router *pide* a Postgres, porque el doble no
    ordena de verdad. Si alguien quita ese parámetro, este test lo detecta.
    """
    _crear_pieza(api_client, perfil_guardado["id"])
    fake_db.queries.clear()

    respuesta = api_client.get(f"/pieces?profile_id={perfil_guardado['id']}")
    assert respuesta.status_code == 200

    ordenes = [q.order_calls for q in fake_db.queries if q.order_calls]
    assert ordenes, "la consulta debe pedir un orden explícito"
    columnas = [c for llamada in ordenes for c, _ in llamada]
    assert "scheduled_date" in columnas

    opciones = dict(next(kw for llamada in ordenes for c, kw in llamada if c == "scheduled_date"))
    assert opciones.get("nullsfirst") is False


def test_listar_piezas_sin_profile_id_da_422(api_client):
    assert api_client.get("/pieces").status_code == 422


def test_programar_pieza(api_client, perfil_guardado):
    """Flujo 3: asignar fecha y aprobar."""
    pieza = _crear_pieza(api_client, perfil_guardado["id"]).json()

    respuesta = api_client.put(
        f"/pieces/{pieza['id']}",
        json={"scheduled_date": "2026-09-01", "status": "aprobado"},
    )
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["scheduled_date"] == "2026-09-01"
    assert cuerpo["status"] == "aprobado"
    assert cuerpo["generated_text"] == pieza["generated_text"]  # no se tocó el texto


def test_actualizar_pieza_inexistente_da_404(api_client):
    respuesta = api_client.put(f"/pieces/{ID_INEXISTENTE}", json={"status": "aprobado"})
    assert respuesta.status_code == 404


def test_actualizar_pieza_sin_cambios_da_400(api_client, perfil_guardado):
    pieza = _crear_pieza(api_client, perfil_guardado["id"]).json()
    assert api_client.put(f"/pieces/{pieza['id']}", json={}).status_code == 400


def test_borrar_pieza(api_client, perfil_guardado):
    pieza = _crear_pieza(api_client, perfil_guardado["id"]).json()

    assert api_client.delete(f"/pieces/{pieza['id']}").status_code == 204
    assert api_client.get(f"/pieces?profile_id={perfil_guardado['id']}").json() == []


def test_borrar_pieza_inexistente_da_404(api_client):
    assert api_client.delete(f"/pieces/{ID_INEXISTENTE}").status_code == 404


def test_las_piezas_no_se_mezclan_entre_perfiles(api_client, fake_db, perfil_guardado):
    """Cada perfil ve solo sus piezas."""
    otro = {**perfil_guardado, "id": str(uuid.uuid4()), "business_name": "Otra marca"}
    fake_db.store[TABLE_PROFILES].append(otro)

    _crear_pieza(api_client, perfil_guardado["id"])
    _crear_pieza(api_client, otro["id"], topic="otro tema")

    mias = api_client.get(f"/pieces?profile_id={perfil_guardado['id']}").json()
    assert len(mias) == 1
    assert mias[0]["topic"] == "pan recién horneado"


def test_error_de_base_de_datos_se_traduce_a_502(api_client, monkeypatch, perfil_guardado):
    """DatabaseError no debe salir como un 500 sin explicación."""
    from app import db
    from app.routers import profiles

    def explota(_query):
        raise db.DatabaseError("conexión rechazada")

    monkeypatch.setattr(profiles, "rows", explota)

    respuesta = api_client.get("/profiles")
    assert respuesta.status_code == 502
    assert "conexión rechazada" in respuesta.json()["detail"]
