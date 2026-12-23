-- Painel de Gestão dentro do aplicativo (23/12/2026). Pode rodar de novo sem estrago.
-- Quem grava: o VPS (painel_dados.py), com a chave de serviço. Quem lê: só o gestor, com o login dele. Ninguém mais.
create table if not exists app_painel (
  parte text primary key,                       -- um pedaço do painel por linha (arquivos, prazos, timesheet, djen...)
  dados jsonb not null,
  em    timestamptz not null default now()
);
alter table app_painel enable row level security;
revoke all on app_painel from anon, authenticated;
grant select on app_painel to authenticated;
drop policy if exists app_painel_ler on app_painel;
create policy app_painel_ler on app_painel for select to authenticated using ((select app_gestor()));
select count(*) as regras from pg_policies where tablename = 'app_painel';
