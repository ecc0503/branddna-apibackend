"""Configuración compartida por toda la suite de tests.

Está en `backend/` y no en `backend/tests/` a propósito: pytest añade al
`sys.path` el directorio donde encuentra el `conftest.py`, así que ponerlo
aquí es lo que permite hacer `from app...` y `import main` en los tests sin
tocar variables de entorno ni instalar el proyecto como paquete.

Regla de la suite: **ningún test toca la red**. Ni Supabase ni Groq.
Las credenciales de abajo son falsas y se fijan ANTES de importar `app`,
así que si algún test intentara salir a internet fallaría de forma ruidosa
en vez de gastar cuota o, peor, escribir en la base real.

Funciona porque `load_dotenv()` no sobrescribe variables ya presentes en el
entorno: lo que se pone aquí gana sobre el `.env` de verdad.
"""

import os

os.environ.setdefault("SUPABASE_URL", "https://tests.supabase.co")
os.environ.setdefault("SUPABASE_KEY", "sb_secret_clave_falsa_para_tests")
os.environ.setdefault("GROQ_API_KEY", "gsk_clave_falsa_para_tests")
os.environ.setdefault("USE_MOCK_AI", "false")
