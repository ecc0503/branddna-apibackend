"""Dobles de prueba para Supabase.

Por qué un doble y no la base real: un test que escribe en Supabase es lento,
necesita red, y deja basura que hace fallar la siguiente ejecución. Con este
doble en memoria los tests son deterministas y corren en milisegundos.

Lo que NO cubre, y hay que tener presente: esto imita el *cliente*, no
Postgres. No valida los `check` del esquema, ni las claves foráneas, ni el
orden real de `nulls last`. Eso solo se comprueba contra Supabase de verdad.
Por eso los tests de ordenación verifican que el router *pide* el orden
correcto, en vez de fingir que lo ejecutan.
"""

import uuid
from datetime import datetime, timezone

import pytest

#: Llave fija para los tests. Se usa una constante y no una llave aleatoria
#: para que los fallos sean reproducibles: si un test falla, falla siempre
#: igual y no una vez de cada diez.
BRAND_TOKEN = "llave-de-prueba-conocida"

#: Cualquier valor distinto sirve para comprobar que se rechaza.
WRONG_TOKEN = "llave-que-no-corresponde"


@pytest.fixture
def brand_token() -> str:
    """La llave que `api_client` envía y que `saved_profile` acepta.

    Se expone como fixture y no se importa como constante porque `tests/` no
    es un paquete de Python: un `from .conftest import ...` falla, y un
    `from conftest import ...` sería ambiguo al haber dos conftest en el
    proyecto. Las fixtures no dependen de rutas de importación.
    """
    return BRAND_TOKEN


@pytest.fixture
def wrong_token() -> str:
    return WRONG_TOKEN


class FakeResult:
    """Imita la respuesta de postgrest: lo único que se usa es `.data`."""

    def __init__(self, data: list[dict]):
        self.data = data


class FakeQuery:
    """Constructor de consultas encadenable, como el de supabase-py."""

    def __init__(self, store: dict, table: str, operation: str, payload=None):
        self.store = store
        self.table_name = table
        self.operation = operation
        self.payload = payload
        self.filters: dict = {}
        self.order_calls: list[tuple] = []

    # --- métodos encadenables (devuelven self, como el cliente real) ---
    def select(self, *_args, **_kwargs):
        return self

    def eq(self, column: str, value):
        self.filters[column] = value
        return self

    def limit(self, _size: int, **_kwargs):
        return self

    def order(self, column: str, **kwargs):
        self.order_calls.append((column, kwargs))
        return self

    # --- ejecución ---
    def _matches(self, row: dict) -> bool:
        return all(str(row.get(k)) == str(v) for k, v in self.filters.items())

    def execute(self) -> FakeResult:
        rows = self.store.setdefault(self.table_name, [])

        if self.operation == "select":
            return FakeResult([r for r in rows if self._matches(r)])

        if self.operation == "insert":
            items = self.payload if isinstance(self.payload, list) else [self.payload]
            now = datetime.now(timezone.utc).isoformat()
            created = []
            for item in items:
                row = {
                    "id": str(uuid.uuid4()),
                    "created_at": now,
                    "updated_at": now,
                    **item,
                }
                rows.append(row)
                created.append(row)
            return FakeResult(created)

        if self.operation == "update":
            updated = []
            for row in rows:
                if self._matches(row):
                    row.update(self.payload)
                    row["updated_at"] = datetime.now(timezone.utc).isoformat()
                    updated.append(row)
            return FakeResult(updated)

        if self.operation == "delete":
            to_delete = [r for r in rows if self._matches(r)]
            for row in to_delete:
                rows.remove(row)
            return FakeResult(to_delete)

        raise AssertionError(f"Operación no soportada en el doble: {self.operation}")


class FakeTable:
    def __init__(self, store: dict, name: str, spy: list):
        self.store = store
        self.name = name
        self.spy = spy

    def _new(self, operation: str, payload=None) -> FakeQuery:
        query = FakeQuery(self.store, self.name, operation, payload)
        self.spy.append(query)
        return query

    def select(self, *_args, **_kwargs):
        return self._new("select")

    def insert(self, payload):
        return self._new("insert", payload)

    def update(self, payload):
        return self._new("update", payload)

    def delete(self):
        return self._new("delete")


class FakeClient:
    def __init__(self):
        self.store: dict[str, list[dict]] = {}
        self.queries: list[FakeQuery] = []

    def table(self, name: str) -> FakeTable:
        return FakeTable(self.store, name, self.queries)


@pytest.fixture
def fake_db(monkeypatch) -> FakeClient:
    """Sustituye el cliente de Supabase en todos los módulos que lo usan.

    `get_client` se importa por nombre en los routers (`from ..db import
    get_client`), así que parchear solo `app.db.get_client` no bastaría:
    hay que parchear también la referencia que cada router ya capturó.
    """
    from app import db
    from app.routers import pieces, profiles

    client = FakeClient()
    for module in (db, profiles, pieces):
        monkeypatch.setattr(module, "get_client", lambda: client, raising=True)
    return client


@pytest.fixture
def api_client(fake_db):
    """Cliente HTTP de FastAPI con la base falsa y la llave de marca puestas.

    La cabecera va por defecto en todas las peticiones para que los tests de
    funcionalidad no tengan que repetirla. Los tests de autorización la
    sobrescriben por llamada con `headers={...}`.
    """
    from fastapi.testclient import TestClient

    import main
    from app.auth import BRAND_TOKEN_HEADER

    with TestClient(main.app, headers={BRAND_TOKEN_HEADER: BRAND_TOKEN}) as client:
        yield client


@pytest.fixture
def saved_profile(fake_db) -> dict:
    """Inserta un perfil de marca directamente en el almacén falso.

    Guarda el hash de `BRAND_TOKEN`, que es la llave que `api_client` envía.
    """
    from app.config import TABLE_PROFILES
    from app.services import tokens

    profile = {
        "id": str(uuid.uuid4()),
        "business_name": "Panadería Luz",
        "what_they_sell": "pan artesanal y postres caseros",
        "tone": "cercano y cálido",
        "target_audience": "familias del barrio, 25 a 55 años",
        "keywords": "casero, fresco, de barrio",
        "forbidden": "no usar la palabra gourmet, ni premium",
        "good_example": "Hoy salió el pan de siempre, calientito desde las 7am",
        "bad_example": "Descubre nuestra exquisita selección premium",
        "access_token_hash": tokens.hash_token(BRAND_TOKEN),
        "created_at": "2026-08-06T10:00:00+00:00",
        "updated_at": "2026-08-06T10:00:00+00:00",
    }
    fake_db.store.setdefault(TABLE_PROFILES, []).append(profile)
    return profile
