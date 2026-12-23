-- Aplicativo do advogado (23/12/2026): publicações do Diário (DJEN) buscadas pelo escritório, sem o EasyJur. Rodar no SQL
-- Editor depois de app.sql. Pode rodar de novo sem estrago. Quem grava é o servidor (publicacoes_djen.py). Cada advogado
-- lê só o que saiu para a OAB dele; o gestor lê tudo. O aparelho só pode marcar e desmarcar como lida, e só a própria pessoa.
create table if not exists app_publicacoes (
  chave     text primary key,                 -- processo + dia + texto: a mesma decisão enviada a várias partes entra uma vez
  advogados text[] not null check (advogados <@ array['danielle', 'fernanda', 'diva', 'lucas'] and cardinality(advogados) > 0),
  ids       bigint[] not null default '{}',   -- números no DJEN
  dia       date not null,                    -- data de disponibilização
  processo  text not null default '', tribunal text not null default '', orgao text not null default '', classe text not null default '',
  tipo      text not null default '', partes text not null default '', trecho text not null default '', prazos text not null default '',
  link      text not null default '', texto text not null,
  lida_por  text, lida_em timestamptz,
  criado_em timestamptz not null default now()
);
create index if not exists app_pub_dia on app_publicacoes (dia desc);
create index if not exists app_pub_adv on app_publicacoes using gin (advogados);

create or replace function app_pub_lida() returns trigger language plpgsql set search_path = public as $f$
begin
  if new.lida_em is distinct from old.lida_em and current_user = 'authenticated' then      -- quem e quando não vêm do aparelho
    if new.lida_em is null then new.lida_por := null; else new.lida_em := now(); new.lida_por := app_eu(); end if;
  end if;
  return new;
end $f$;
drop trigger if exists app_pub_lida on app_publicacoes;
create trigger app_pub_lida before update on app_publicacoes for each row execute function app_pub_lida();

alter table app_publicacoes enable row level security;
revoke all on app_publicacoes from anon, authenticated;
grant select on app_publicacoes to authenticated;
grant update (lida_em) on app_publicacoes to authenticated;
drop policy if exists app_pub_ler on app_publicacoes;
create policy app_pub_ler on app_publicacoes for select to authenticated using ((select app_eu()) = any (advogados) or (select app_gestor()));
drop policy if exists app_pub_marcar on app_publicacoes;
create policy app_pub_marcar on app_publicacoes for update to authenticated using ((select app_eu()) = any (advogados)) with check ((select app_eu()) = any (advogados));
select count(*) as regras from pg_policies where tablename = 'app_publicacoes';
