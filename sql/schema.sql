-- ============================================================
-- BrandDNA - Esquema de base de datos
-- Ejecutar en Supabase: Dashboard -> SQL Editor -> New query -> Run
--
-- Convencion: tablas y columnas en INGLES, los VALORES que ve el
-- usuario final en espanol.
-- ============================================================

-- ------------------------------------------------------------
-- 1. brand_profiles: la voz de marca. Es la entidad central del
--    producto: se define una vez y alimenta toda generacion futura.
-- ------------------------------------------------------------
create table if not exists public.brand_profiles (
    id              uuid primary key default gen_random_uuid(),
    business_name   text not null,
    what_they_sell  text not null,
    tone            text not null,
    target_audience text not null,
    keywords        text not null default '',
    forbidden       text not null default '',
    good_example    text not null default '',
    bad_example     text not null default '',
    -- Hash de la llave de acceso de esta marca. El token en claro NUNCA se
    -- guarda: se muestra una sola vez al crear el perfil.
    -- Es nullable para que la migracion sobre una base existente no rompa,
    -- pero el backend rechaza con 403 cualquier perfil sin hash: falla
    -- cerrado, nunca abierto. Ver app/services/tokens.py
    access_token_hash text,
    created_at      timestamptz not null default now(),
    updated_at      timestamptz not null default now()
);

-- ------------------------------------------------------------
-- 2. content_pieces: cada copy que el usuario decidio guardar.
--    scheduled_date nace NULL: la pieza existe antes de programarse
--    (Flujo 3 del PRD).
-- ------------------------------------------------------------
create table if not exists public.content_pieces (
    id             uuid primary key default gen_random_uuid(),
    profile_id     uuid not null references public.brand_profiles(id) on delete cascade,
    channel        text not null check (channel in ('Instagram', 'WhatsApp', 'Facebook', 'Blog')),
    piece_type     text not null check (piece_type in ('post', 'historia', 'promocion', 'aviso')),
    topic          text not null,
    generated_text text not null,
    scheduled_date date,
    status         text not null default 'borrador'
                       check (status in ('borrador', 'aprobado', 'publicado')),
    created_at     timestamptz not null default now(),
    updated_at     timestamptz not null default now()
);

-- El calendario siempre filtra por perfil y ordena por fecha.
create index if not exists content_pieces_profile_scheduled_idx
    on public.content_pieces (profile_id, scheduled_date);

-- ------------------------------------------------------------
-- 3. updated_at automatico
--    Se hace en la base y no en Python: asi es imposible olvidarlo
--    en un endpoint nuevo, y sigue siendo cierto si algun dia se
--    edita una fila desde el dashboard de Supabase.
-- ------------------------------------------------------------
create or replace function public.set_updated_at()
returns trigger
language plpgsql
as $$
begin
    new.updated_at = now();
    return new;
end;
$$;

drop trigger if exists brand_profiles_set_updated_at on public.brand_profiles;
create trigger brand_profiles_set_updated_at
    before update on public.brand_profiles
    for each row execute function public.set_updated_at();

drop trigger if exists content_pieces_set_updated_at on public.content_pieces;
create trigger content_pieces_set_updated_at
    before update on public.content_pieces
    for each row execute function public.set_updated_at();

-- ------------------------------------------------------------
-- 4. Seguridad (RLS)
--
-- No hay login de usuarios en esta version. El backend es el unico
-- cliente y se conecta con la clave SECRETA (sb_secret_...), que se
-- salta RLS por diseno.
--
-- Activamos RLS SIN crear politicas. Efecto: quien consiga la URL y
-- la clave publishable no puede leer ni escribir nada. Solo entra el
-- backend. Es el default seguro mientras no exista autenticacion.
--
-- Si el backend usara la clave publishable, estas dos lineas harian
-- que TODAS las consultas devolvieran cero filas sin mensaje de error.
-- Por eso el backend avisa al arrancar si detecta esa clave.
-- ------------------------------------------------------------
alter table public.brand_profiles enable row level security;
alter table public.content_pieces enable row level security;
