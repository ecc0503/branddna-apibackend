-- ============================================================
-- Llave de acceso por perfil de marca
-- Ejecutar en Supabase: SQL Editor -> New query -> Run
--
-- Migracion de un solo uso sobre una base que ya existe. Una instalacion
-- nueva ya trae esta columna: esta en schema.sql.
--
-- No borra nada y usa "if not exists", asi que reejecutarlo es inofensivo.
--
-- CONTEXTO
-- Hasta ahora, conocer un profile_id bastaba para leer y modificar las piezas
-- de esa marca a traves de la API. La columna guarda el HASH de una llave
-- aleatoria; el token en claro no se almacena nunca.
--
-- DESPUES DE EJECUTAR ESTO
-- Los perfiles existentes quedan sin hash y el backend los rechazara con 403
-- (falla cerrado, nunca abierto). Hay que asignarles llave:
--
--     cd backend
--     ./venv/Scripts/python.exe backfill_tokens.py
--
-- Ese script imprime las llaves por pantalla. Guardalas: no se vuelven a
-- mostrar.
-- ============================================================

alter table public.brand_profiles
    add column if not exists access_token_hash text;

-- El backend busca por id y comprueba el hash de esa fila, nunca busca "de
-- quien es este token". Por eso no hace falta indice: la llave no se usa
-- jamas para localizar un perfil, solo para autorizar el acceso a uno ya
-- identificado.
