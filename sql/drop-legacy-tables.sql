-- ============================================================
-- LIMPIEZA DE TABLAS ANTIGUAS - EJECUTAR UNA SOLA VEZ
--
-- ⚠️  ESTE SCRIPT BORRA DATOS. Leelo antes de ejecutarlo.
--
-- Contexto: en Supabase habia dos tablas de una sesion anterior del
-- proyecto, con nombres distintos a los del esquema actual:
--
--   brand_profile   (singular)  ->  ahora brand_profiles
--     what_it_sells             ->  what_they_sell
--     prohibited                ->  forbidden
--   content_pieces
--     brand_profile_id          ->  profile_id
--     content_type              ->  piece_type
--
-- Ademas les faltaba updated_at, los triggers, el indice de calendario,
-- los checks de canal/tipo/estado, el borrado en cascada y RLS.
--
-- Se verifico que ambas estaban VACIAS (0 filas) antes de decidir esto.
-- Si al ejecutarlo tuvieran datos, se perderian.
--
-- Esta en un archivo aparte y NO dentro de schema.sql a proposito:
-- schema.sql se puede volver a ejecutar sin miedo, este no.
--
-- ORDEN DE EJECUCION:
--   1. este archivo
--   2. schema.sql
-- ============================================================

-- Primero la tabla hija: tiene la clave foranea hacia la otra.
drop table if exists public.content_pieces;
drop table if exists public.brand_profile;

-- Por si en la sesion anterior se hubiera creado ya en plural.
drop table if exists public.brand_profiles;
