# BrandDNA · backend

FastAPI + Supabase + Groq. Sin ORM: consultas directas con el cliente de
Supabase. Sirve la API que consume el frontend de `../frontend`.

Documentación interactiva con el contrato en vivo:
http://127.0.0.1:8000/docs

## Poner en marcha

**1. Base de datos.** En Supabase → SQL Editor, ejecutar `sql/schema.sql`.

**2. Variables de entorno.**

```bash
cp .env.example .env      # y rellenar con las claves reales
```

`SUPABASE_KEY` debe ser la clave **secreta** (`sb_secret_...`), no la
publishable. El backend es un servidor de confianza y necesita saltarse RLS;
con la publishable, RLS devuelve cero filas **sin mensaje de error**. El
servidor avisa al arrancar si detecta esa clave.

**3. Arrancar.**

```bash
./venv/Scripts/python.exe -m uvicorn main:app --reload   # Windows
uvicorn main:app --reload                                # con el venv activado
```

Datos de ejemplo: `./venv/Scripts/python.exe seed.py` (idempotente: si la
Panadería Luz ya existe, la reutiliza).

## Comandos

| Comando | Qué hace |
|---|---|
| `python -m uvicorn main:app --reload` | Servidor de desarrollo |
| `python -m pytest` | Tests + cobertura. **No tocan la red** |
| `python seed.py` | Perfil y piezas de ejemplo |
| `python backfill_tokens.py` | Asigna llave a perfiles antiguos sin ella |

Dependencias: `pip install -r requirements.txt -r requirements-dev.txt`
(las de desarrollo son solo pytest y pytest-cov).

## Endpoints

Todos exigen la llave de la marca en la cabecera `X-Brand-Token`, **excepto
`POST /profiles`**, que es quien la entrega.

| Método y ruta | Qué hace |
|---|---|
| `GET /` | Estado del servicio, modelo en uso y si está en modo mock |
| `POST /profiles` | Crea la marca y **devuelve la llave una sola vez** |
| `GET /profiles/{id}` | Devuelve el perfil |
| `PUT /profiles/{id}` | Actualización parcial (`exclude_unset`) |
| `DELETE /profiles/{id}` | Borra la marca y sus piezas en cascada. Irreversible |
| `POST /profiles/{id}/rotate-token` | Emite llave nueva; la anterior deja de servir al instante |
| `POST /generate` | 3 opciones de copy. **No guarda nada**, por diseño |
| `POST /pieces` | Guarda la opción elegida |
| `GET /pieces?profile_id=` | Calendario del perfil, ordenado por fecha |
| `GET /pieces/{id}` | Una pieza concreta |
| `PUT /pieces/{id}` | Edita texto, fecha o estado |
| `DELETE /pieces/{id}` | Borra la pieza |

**No hay `GET /profiles` y no debe volver a haberlo:** enumerar marcas
revelaría qué negocios usan la app. Las marcas conocidas las guarda cada
navegador en su `localStorage`.

## Estructura

```
main.py            solo monta la app y traduce errores de dominio a HTTP
app/
├── config.py      variables de entorno, validadas al importar
├── db.py          cliente de Supabase y helpers de consulta
├── auth.py        llave de marca (capa HTTP: lee cabecera, lanza 403)
├── schemas.py     contratos Pydantic; canal, tipo y estado son Enum
├── prompts.py     system prompt, prompt de usuario y de corrección
├── routers/       profiles, generate, pieces
└── services/      groq_service, brand_guard, tokens
sql/               schema.sql y migraciones de un solo uso
tests/             suite completa, con doble en memoria de Supabase
```

## Reglas del proyecto

**Las capas no se cruzan.** `db.py` y `services/` **no importan FastAPI**:
lanzan excepciones propias (`DatabaseError`, `GroqError`) y `main.py` las
traduce a códigos HTTP con `exception_handler`. Por eso `auth.py` está junto a
los routers y no en `services/` — lee una cabecera y lanza `HTTPException`, así
que es capa HTTP. La criptografía, que sí es lógica pura, vive en
`services/tokens.py`.

**La autorización falla cerrado.** Un perfil sin `access_token_hash` se rechaza
con 403; nunca se deja pasar "temporalmente". Al añadir un endpoint que toque
una marca, usar `fetch_profile_authorized` o `_fetch_piece_authorized`, no
consultar la tabla a pelo.

**Solo se guarda el hash de la llave.** Se muestra una vez al crear la marca;
ni el propio backend puede recuperarla después. Se compara con
`hmac.compare_digest`, en tiempo constante. SHA-256 y no bcrypt a propósito:
la llave son 32 bytes de `secrets`, no una contraseña de diccionario, así que
el coste computacional de bcrypt no compraría seguridad — el razonamiento
completo está en `services/tokens.py`.

**Las prohibiciones se comprueban de verdad.** El prompt pide al modelo que no
use ciertas palabras, pero un modelo no garantiza nada: `brand_guard.py` revisa
cada texto generado y, si algo se cuela, se pide una corrección al modelo. El
reintento solo se acepta si de verdad mejora, y si falla se devuelve el primer
intento marcado en vez de un error. Ver `services/groq_service.py`.

**Enums, no strings.** Canal, tipo de pieza y estado son `Enum` en
`schemas.py`. Añadir un canal nuevo implica tocar tres sitios a la vez: el
`Enum`, el `check` de `sql/schema.sql` y `CHANNEL_GUIDELINES` en `prompts.py`.

**`updated_at` lo pone la base**, con un trigger. Así es imposible olvidarlo en
un endpoint nuevo, y sigue siendo cierto si alguien edita una fila desde el
dashboard de Supabase.

**Editar el perfil no reescribe piezas ya guardadas:** el texto generado es el
registro de lo que se aprobó en su momento, no una vista del perfil.

**Ninguna clave de `.env` llega al frontend.** El frontend habla con esta API,
nunca con Supabase directamente.

## Tests

```bash
./venv/Scripts/python.exe -m pytest
```

93 tests, 91% de cobertura. La cobertura va activada por defecto en
`pytest.ini` (`--cov=app`), sin umbral mínimo a propósito: un número que rompe
la build empuja a escribir tests que suben el porcentaje sin comprobar nada.

**Ningún test toca la red.** El `conftest.py` de la raíz fija credenciales
falsas *antes* de importar `app`, así que un test que intentara salir a
internet fallaría de forma ruidosa en lugar de gastar cuota o escribir en la
base real. `tests/conftest.py` sustituye el cliente de Supabase por un doble en
memoria.

Ese doble imita el *cliente*, no Postgres: no valida los `check` del esquema,
ni las claves foráneas, ni el `nulls last` real. Por eso los tests de
ordenación comprueban que el router **pide** el orden correcto, en vez de
fingir que lo ejecutan. Eso solo se verifica contra Supabase de verdad.

Para desarrollar sin gastar cuota de Groq: `USE_MOCK_AI=true` devuelve opciones
de ejemplo sin llamar a la API.

## Documentación

- Referencia completa: [`./docs/documentacion-del-proyecto.md`](./docs/documentacion-del-proyecto.md)
- Probar la API a mano: [`./docs/guia-pruebas-manuales.md`](./docs/guia-pruebas-manuales.md)
