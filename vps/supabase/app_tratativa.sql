-- Aplicativo do advogado (23/12/2026): tratativa de aviso com o Secretário. Rodar depois de app_fase3.sql.
-- Pode rodar de novo sem estrago. A fala pode ser ligada a um aviso DA PRÓPRIA pessoa; as saídas prontas só o servidor grava.
alter table app_conversa add column if not exists aviso  bigint references app_avisos (id) on delete set null;
alter table app_conversa add column if not exists opcoes jsonb;
create index if not exists app_conversa_aviso on app_conversa (aviso) where aviso is not null;
grant insert (aviso) on app_conversa to authenticated;
drop policy if exists app_conversa_falar on app_conversa;
create policy app_conversa_falar on app_conversa for insert to authenticated
  with check (advogado = (select app_eu()) and de = 'advogado' and situacao = 'nova'
    and (aviso is null or exists (select 1 from app_avisos a where a.id = app_conversa.aviso and a.advogado = (select app_eu()))));
select count(*) as regras from pg_policies where tablename = 'app_conversa';
