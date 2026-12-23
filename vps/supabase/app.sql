-- Aplicativo do advogado (fase 1, 22/12/2026). Rodar no SQL Editor do projeto escritorio. Pode rodar de novo sem estrago.
--
-- Quem grava: o VPS, com a chave de serviço. Quem lê: o aplicativo, com o login de cada advogado (Supabase Auth).
-- A regra de acesso fica AQUI, no banco: cada pessoa só recebe as próprias linhas; o gestor (Dr. Lucas) recebe todas.
-- Quem se cadastrar sem estar em app_usuarios não recebe nada. A chave pública sem login (anon) não lê nada.

create table if not exists app_usuarios (
  id        uuid primary key references auth.users (id) on delete cascade,
  advogado  text not null unique check (advogado in ('danielle', 'fernanda', 'diva', 'lucas')),
  nome      text not null,
  gestor    boolean not null default false,     -- libera o "modo gestor"
  ativo     boolean not null default true,      -- false corta o acesso na hora
  criado_em timestamptz not null default now()
);

create table if not exists app_avisos (          -- tudo o que o escritório manda ao advogado
  id           bigint generated always as identity primary key,
  chave        text not null unique,             -- id da mensagem na Za.Ia + seção: regravar não duplica
  advogado     text not null check (advogado in ('danielle', 'fernanda', 'diva', 'lucas')),
  assunto      text not null,
  titulo       text not null,
  texto        text not null,                    -- CPF mascarado
  urgente      boolean not null default false,
  criado_em    timestamptz not null,
  lido_em      timestamptz,
  resolvido_em timestamptz,
  whatsapp_em  timestamptz                       -- quando saiu no WhatsApp
);
create index if not exists app_avisos_adv on app_avisos (advogado, criado_em desc);

create table if not exists app_itens (           -- prazos, audiências, publicações, clientes (retrato atual)
  advogado      text not null check (advogado in ('danielle', 'fernanda', 'diva', 'lucas')),
  tipo          text not null,
  chave         text not null,
  dados         jsonb not null,
  quando        timestamptz,
  atualizado_em timestamptz not null default now(),
  primary key (advogado, tipo, chave)
);

create table if not exists app_aparelhos (       -- celulares que recebem notificação
  id        bigint generated always as identity primary key,
  usuario   uuid not null default auth.uid() references app_usuarios (id) on delete cascade,
  endereco  text not null unique,
  chaves    jsonb not null,
  aparelho  text,
  criado_em timestamptz not null default now()
);

alter table app_usuarios  enable row level security;
alter table app_avisos    enable row level security;
alter table app_itens     enable row level security;
alter table app_aparelhos enable row level security;

-- quem é a pessoa logada (security definer: lê app_usuarios sem passar pela regra da própria tabela)
create or replace function app_eu() returns text language sql stable security definer set search_path = '' as
  $$ select advogado from public.app_usuarios where id = (select auth.uid()) and ativo $$;
create or replace function app_gestor() returns boolean language sql stable security definer set search_path = '' as
  $$ select coalesce((select gestor from public.app_usuarios where id = (select auth.uid()) and ativo), false) $$;
revoke all on function app_eu(), app_gestor() from public, anon;
grant execute on function app_eu(), app_gestor() to authenticated;

revoke all on app_usuarios, app_avisos, app_itens, app_aparelhos from anon, authenticated;
grant select on app_usuarios, app_avisos, app_itens to authenticated;
grant update (lido_em, resolvido_em) on app_avisos to authenticated;      -- só marca; não muda texto nem dono
grant select, delete on app_aparelhos to authenticated;
grant insert (endereco, chaves, aparelho) on app_aparelhos to authenticated;

drop policy if exists app_usuarios_ler on app_usuarios;
create policy app_usuarios_ler on app_usuarios for select to authenticated
  using (id = (select auth.uid()) or (select app_gestor()));
drop policy if exists app_avisos_ler on app_avisos;
create policy app_avisos_ler on app_avisos for select to authenticated
  using (advogado = (select app_eu()) or (select app_gestor()));
drop policy if exists app_avisos_marcar on app_avisos;                     -- só o dono marca, nem o gestor marca pelos outros
create policy app_avisos_marcar on app_avisos for update to authenticated
  using (advogado = (select app_eu())) with check (advogado = (select app_eu()));
drop policy if exists app_itens_ler on app_itens;
create policy app_itens_ler on app_itens for select to authenticated
  using (advogado = (select app_eu()) or (select app_gestor()));
drop policy if exists app_aparelhos_meus on app_aparelhos;
create policy app_aparelhos_meus on app_aparelhos for all to authenticated
  using (usuario = (select auth.uid()) and (select app_eu()) is not null)
  with check (usuario = (select auth.uid()) and (select app_eu()) is not null);
