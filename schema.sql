-- ===== LIGA FANTASY BETPLAY · ejecutar completo en Supabase > SQL Editor =====
create table if not exists jugadores (
  id bigint generated always as identity primary key,
  sofascore_id bigint unique,                 -- id externo (para sincronizar)
  nombre text not null, equipo text not null,
  posicion text not null check (posicion in ('POR','DEF','MED','DEL')),
  foto_url text, precio numeric not null default 3,
  cambio_precio numeric default 0, activo boolean default true,
  puntos_totales numeric default 0, puntos_ultima_fecha numeric default 0,
  minutos int default 0, goles int default 0, asistencias int default 0,
  paradas int default 0, pases_clave int default 0, recuperaciones int default 0,
  regates int default 0, balones_perdidos int default 0, amarillas int default 0,
  rojas int default 0, valla_invicta int default 0, rating_flashscore numeric default 0
);
create table if not exists perfiles (
  id uuid primary key references auth.users(id) on delete cascade,
  nombre_usuario text, es_admin boolean default false,
  presupuesto_disponible numeric default 100, puntos_acumulados numeric default 0,
  valor_equipo numeric default 0
);
create table if not exists alineaciones (
  id bigint generated always as identity primary key,
  user_id uuid references auth.users(id) on delete cascade,
  jugador_id bigint references jugadores(id) on delete cascade,
  es_titular boolean default true, posicion_cancha text,
  unique (user_id, jugador_id)
);
-- evita contar dos veces un partido cuando el scraper corre lunes y jueves
create table if not exists eventos_procesados (event_id bigint primary key, procesado_en timestamptz default now());

-- Perfil automático al registrarse
create or replace function public.crear_perfil() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  insert into perfiles(id, nombre_usuario) values (new.id, split_part(new.email,'@',1));
  return new;
end $$;
drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created after insert on auth.users
  for each row execute function public.crear_perfil();

-- Helper anti-recursión para RLS
create or replace function public.is_admin() returns boolean
language sql security definer stable set search_path = public as $$
  select coalesce((select es_admin from perfiles where id = auth.uid()), false) $$;

-- ===== RLS =====
alter table jugadores enable row level security;
alter table perfiles enable row level security;
alter table alineaciones enable row level security;
alter table eventos_procesados enable row level security;  -- solo service_key (scraper)

create policy "jugadores_leer"  on jugadores for select using (true);
create policy "jugadores_ins"   on jugadores for insert with check (public.is_admin());
create policy "jugadores_upd"   on jugadores for update using (public.is_admin());
create policy "jugadores_del"   on jugadores for delete using (public.is_admin());

create policy "perfiles_leer" on perfiles for select using (true);   -- necesario para ranking
-- el usuario edita su perfil pero NO puede auto-asignarse es_admin
create policy "perfiles_upd" on perfiles for update
  using (id = auth.uid()) with check (id = auth.uid() and es_admin = public.is_admin());

create policy "alin_leer" on alineaciones for select using (true);
create policy "alin_ins"  on alineaciones for insert with check (user_id = auth.uid());
create policy "alin_upd"  on alineaciones for update using (user_id = auth.uid());
create policy "alin_del"  on alineaciones for delete using (user_id = auth.uid());

-- Para darte admin (cambia el correo):
-- update perfiles set es_admin = true where id = (select id from auth.users where email='TU_CORREO');
