# Guía de pruebas manuales del backend

Cómo probar la API a mano, paso a paso, desde el navegador. No hace falta
Postman ni ninguna herramienta extra.

> Esta guía **sustituye** a `como-probar-flujo-backend.md`, cuyos ejemplos
> usan claves en español que ya no corresponden al código.
>
> Última verificación contra el código: 2026-08-09 (hito 11).

---

## Antes de empezar

Necesitas dos cosas ya resueltas (ver `docs/bitacora/03-esquema-y-flujo-end-to-end.md`):

- Las tablas creadas en Supabase (`backend/sql/schema.sql` ejecutado).
- `backend/.env` con la clave **secreta** de Supabase (`sb_secret_...`).

Opcional pero recomendado, para tener datos de ejemplo:

```bash
cd backend
./venv/Scripts/python.exe seed.py
```

Imprime un `profile_id` de la "Panadería Luz" con 3 piezas asociadas. Es
idempotente: puedes ejecutarlo las veces que quieras sin duplicar nada.

---

## Levantar el servidor

En tu propia terminal (tiene que quedarse corriendo mientras pruebas):

```bash
cd backend
./venv/Scripts/python.exe -m uvicorn main:app --reload    # Windows
uvicorn main:app --reload                                 # con el venv activado
```

O con barra inversa:
```bash
cd backend
.\venv\Scripts\python.exe -m uvicorn main:app --reload
```

Cuando aparezca `Application startup complete`, abre:

**http://127.0.0.1:8000/docs**

Eso es **Swagger UI**. FastAPI lo genera automáticamente a partir de los tipos
de `app/schemas.py`: no hay ni una línea escrita a mano para esa página. Cada
endpoint muestra sus campos, cuáles son obligatorios y qué devuelve.

> **http://127.0.0.1:8000/redoc** presenta la misma información en formato de
> lectura continua, sin botones. Útil para revisar el contrato completo.

**Cómo se usa:** despliega un endpoint → **"Try it out"** → edita el JSON →
**"Execute"**. Debajo aparece la respuesta real con su código HTTP.

---

## Antes de nada: la llave de acceso

Desde el hito 11, **cada marca tiene una llave**. Todos los endpoints que tocan
una marca concreta la exigen en la cabecera **`X-Brand-Token`**; sin ella
responden **403**.

La única excepción es `POST /profiles`, que es quien lo entrega.

**Ya no existe `GET /profiles`.** El servidor no enumera marcas: pedirlo
devuelve **405**. Para probar necesitas el id y la llave de una marca
concreta, y ambos salen de la respuesta de `POST /profiles`.

En Swagger, la cabecera aparece como un campo más arriba del cuerpo, junto a los
demás parámetros de cada endpoint. Pega ahí la llave.

> Si perdiste las llaves de las marcas de ejemplo, créate una marca nueva con
> `POST /profiles` y usa la suya: la respuesta te la muestra.

---

## Ronda 1 — El perfil de marca

### 1.1 · `GET /` — comprobar que responde

```json
{"service":"BrandDNA API","status":"ok","model":"llama-3.3-70b-versatile","mock_ai":false}
```

Si `mock_ai` fuera `true`, la IA estaría desactivada y todas las generaciones
devolverían textos fijos. Se controla con `USE_MOCK_AI` en el `.env`.

### 1.2 · `GET /profiles` — ya no existe

Devuelve **405**. Se retiró en el hito 13 porque revelaba a cualquiera qué
negocios usan la app. Comprobarlo es una prueba en sí misma.

### 1.3 · `POST /profiles` — crear el tuyo

Conviene inventar un negocio **distinto** al de la panadería: así se nota de
verdad si la voz de marca funciona.

```json
{
  "business_name": "Veterinaria Patitas",
  "what_they_sell": "consultas veterinarias, vacunas y peluquería canina",
  "tone": "profesional pero cercano, sin tecnicismos",
  "target_audience": "dueños de perros y gatos, 25 a 50 años",
  "keywords": "cuidado, confianza, familia peluda",
  "forbidden": "no usar la palabra barato, ni mascota",
  "good_example": "Tu peludo merece un chequeo a tiempo. Agenda su visita esta semana.",
  "bad_example": "Ofrecemos los servicios veterinarios más baratos del mercado"
}
```

**Copia el `id` y el `access_token` que devuelve.** El id se usa en todo lo
demás; la llave va en la cabecera `X-Brand-Token` de cada llamada.

⚠️ **La llave se muestra una sola vez.** El backend guarda solo su hash: ni él
mismo puede recuperarla. Si la pierdes, la única salida es rotarla desde la app
estando dentro, o crear otra marca.

Obligatorios: `business_name`, `what_they_sell`, `tone`, `target_audience`.
El resto son opcionales y su valor por defecto es cadena vacía.

**Qué mirar:** código `201`, un `id` en formato UUID, y `created_at` /
`updated_at` rellenados por la base, no por el backend.

---

## Ronda 2 — Generar contenido

### 2.1 · `POST /generate`

```json
{
  "profile_id": "PEGA_AQUI_TU_ID",
  "channel": "Instagram",
  "piece_type": "post",
  "topic": "campaña de vacunación de invierno"
}
```

Tarda unos segundos: está llamando a Groq de verdad.

**Qué mirar en la respuesta:**

| Campo | Qué significa |
|---|---|
| `options` | Una **lista** de 3 objetos, no un bloque de texto |
| `options[].approach` | `informativo`, `emocional`, `llamado a la acción directo` |
| `options[].text` | El copy |
| `options[].is_clean` | Si esa opción respeta las prohibiciones |
| `options[].forbidden_hits` | Qué palabra prohibida se coló, si se coló |
| `forbidden_terms_checked` | Aquí debe decir `["barato", "mascota"]` |
| `regenerated` | `true` si hubo que pedirle al modelo que corrigiera |
| `warnings` | Avisos si algo quedó sin resolver |
| `model` | Qué modelo respondió |

Sin la cabecera `X-Brand-Token`, este endpoint responde **403**: generar consume
cuota de Groq y expone el perfil completo dentro del prompt.

Fíjate en que **ninguna opción diga "mascota"**, aunque sea la palabra más
natural para una veterinaria. Ahí se ve el control de voz de marca trabajando.

### 2.2 · El mismo tema en otro canal

Repite el JSON cambiando solo `channel` a `WhatsApp` y luego a `Blog`.

Compara las longitudes: WhatsApp debería salir en 2-4 líneas y sin hashtags;
Blog, entre 250 y 400 palabras con título. Es la misma marca hablando en
sitios distintos. Las reglas por canal están en `app/prompts.py`
(`CHANNEL_GUIDELINES`).

Valores válidos:

- `channel`: `Instagram`, `WhatsApp`, `Facebook`, `Blog`
- `piece_type`: `post`, `historia`, `promocion`, `aviso`

### 2.3 · Forzar el reintento correctivo

Edita el perfil con `PUT /profiles/{id}` y prohíbe algo casi imposible de
evitar:

```json
{"forbidden": "no usar la palabra perro, ni gato"}
```

Vuelve a generar sobre vacunación. Puede pasar una de dos cosas, y **ambas son
correctas**:

- El modelo lo esquiva a la primera → `regenerated: false`
- Se le cuela → `regenerated: true`: el sistema detectó la palabra, le devolvió
  al modelo su propia respuesta señalando el fallo, y se quedó con la corregida
  solo porque mejoró.

Si ni el reintento lo arregla, verás las opciones marcadas con
`is_clean: false` y un aviso en `warnings`. Nunca se oculta el problema.

---

## Ronda 3 — Guardar y calendario

### 3.1 · `POST /pieces`

```json
{
  "profile_id": "TU_ID",
  "channel": "Instagram",
  "piece_type": "post",
  "topic": "campaña de vacunación de invierno",
  "generated_text": "PEGA AQUÍ EL TEXTO ELEGIDO",
  "status": "aprobado"
}
```

`status` es opcional (por defecto `borrador`) y admite `borrador`, `aprobado`
o `publicado`. `scheduled_date` también es opcional.

**Qué mirar:** `scheduled_date` viene `null`. La pieza existe pero todavía no
está en el calendario.

> **Comprobación interesante:** vuelve a `GET /pieces?profile_id=TU_ID`. Solo
> está la pieza que guardaste — **las 2 opciones que descartaste no se
> guardaron en ninguna parte**. Eso es `/generate` sin escribir en la base,
> por diseño: separa "proponer" de "confirmar".

### 3.2 · `PUT /pieces/{piece_id}` — programar

```json
{"scheduled_date": "2026-09-15"}
```

**Qué mirar:** cambió la fecha, pero `status` sigue en `aprobado` y el texto
está intacto. Es una actualización **parcial**: lo que no mandas, no se toca.

Campos actualizables: `generated_text`, `scheduled_date`, `status`.

### 3.3 · `GET /pieces?profile_id=...` — el calendario

Guarda dos o tres piezas más, algunas con fecha y otras sin ella.

Al listarlas, **las que no tienen fecha aparecen al final**: primero lo
planificado, después lo que falta por ubicar.

### 3.4 · `DELETE /pieces/{piece_id}`

Devuelve `204` sin cuerpo. Si repites la llamada, `404`.

### 3.5 · `DELETE /profiles/{id}` — borrar la marca entera

⚠️ **Irreversible y en cascada:** se lleva por delante todas las piezas de esa
marca. Este proyecto no tiene copias de seguridad en Supabase, así que no hay
de dónde restaurar. Pruébalo con una marca que hayas creado para eso.

Sin la llave responde **403**. Con ella, **204**, y a partir de ahí tanto el
perfil como sus piezas devuelven **404**.

---

## Ronda 4 — La regla que más se malinterpreta

Merece hacerse despacio: es una regla dura del PRD.

1. Fíjate en el texto exacto de una pieza ya guardada.
2. `PUT /profiles/{id}` con `{"tone": "divertido, con mucho humor y emojis"}`
3. `GET /pieces?profile_id=...` → **la pieza guardada sigue idéntica**.
4. `POST /generate` de nuevo → **el contenido nuevo sí sale con el tono nuevo**.

El perfil de marca es **contexto para generar**, no una plantilla que se
re-aplique. Lo que aprobaste queda como lo aprobaste.

---

## Ronda 5 — Rómpelo a propósito

Tan importante como que funcione es que falle bien.

| Prueba | Esperado |
|---|---|
| `POST /generate` con `"channel": "TikTok"` | **422**, y el error lista los canales válidos |
| `POST /pieces` con `"status": "publicada"` | **422** — el valor correcto es `publicado` |
| `GET /profiles/11111111-1111-1111-1111-111111111111` | **404** con mensaje en español |
| `GET /profiles/hola` | **422** — no tiene formato UUID |
| `PUT /profiles/{id}` con `{}` | **400** — no mandaste nada que cambiar |
| `POST /profiles` sin `business_name` | **422** — campo obligatorio |
| `POST /pieces` con un `profile_id` inexistente | **404**, no un error de base de datos |
| `GET /pieces` sin `profile_id` | **422** — el parámetro es obligatorio |
| `DELETE /pieces/{id}` dos veces | **204** y luego **404** |
| Cualquier endpoint de marca **sin** `X-Brand-Token` | **403** |
| El mismo con una llave inventada | **403** |
| **La llave de una marca sobre otra marca** | **403** |
| `PUT`/`DELETE /pieces/{id}` de una pieza ajena | **403** |
| `POST /profiles/{id}/rotate-token` sin llave | **403** |

Ese tercer caso es el que de verdad importa: **tener una llave no abre las
demás marcas**. Y el cuarto comprueba el camino que exige leer la pieza antes
de autorizar, porque su ruta no lleva `profile_id`.

Los mensajes de error dicen **qué valores sí valen**, así que un frontend
puede mostrárselos al usuario tal cual.

---

## Si algo va mal

| Síntoma | Causa probable |
|---|---|
| `/docs` no abre | El servidor no arrancó. Mira la terminal |
| Listas vacías, sin error | `SUPABASE_KEY` no es la clave secreta. RLS devuelve cero filas en silencio |
| `502` al generar | Groq: límite de la capa gratuita, sin internet, o modelo inexistente. El mensaje lo concreta |
| El servidor no arranca y dice "falta la variable X" | Falta algo en `.env`. Compara con `.env.example` |
| Cambias código y no se refleja | Hay un uvicorn zombi en el puerto 8000 sirviendo la versión vieja |

Para el uvicorn zombi, en PowerShell:

```powershell
Get-NetTCPConnection -LocalPort 8000 -State Listen |
  ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }
```

---

## Pruebas automáticas

Lo de arriba es exploración manual. Para la red de seguridad:

```bash
cd backend
./venv/Scripts/python.exe -m pytest        # 67 tests, sin red ni base de datos
```

Detalle de qué cubren en `docs/bitacora/02-suite-de-tests.md`.

---

## Resumen de endpoints

| Método | Ruta | Para qué |
|---|---|---|
| `GET` | `/` | Estado del servicio |
| `POST` | `/profiles` | Crear perfil de marca |
| `GET` | `/profiles` | Listar perfiles |
| `GET` | `/profiles/{id}` | Ver un perfil |
| `PUT` | `/profiles/{id}` | Editar (parcial) |
| `POST` | `/generate` | Generar 3 opciones. **No guarda nada** |
| `POST` | `/pieces` | Guardar la opción elegida |
| `GET` | `/pieces?profile_id=` | Calendario del perfil |
| `PUT` | `/pieces/{id}` | Editar texto, fecha o estado |
| `DELETE` | `/pieces/{id}` | Borrar pieza |
