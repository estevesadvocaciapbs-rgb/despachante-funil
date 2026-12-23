-- Aplicativo do advogado, aba "Casos para decidir" (23/12/2026). Rodar no SQL Editor depois de app_fase3.sql.
-- Pode rodar de novo sem estrago. O aplicativo só GRAVA A DECISÃO; quem executa é o fechador (app_casos.py).

create table if not exists app_decisoes (
  id            uuid primary key,                -- gerado no aparelho: repetir não duplica
  advogado      text not null default app_eu() check (advogado in ('danielle', 'fernanda', 'diva', 'lucas')),
  chave         text not null check (chave ~ '^[0-9]{10,13}$'),
  base          text not null check (length(base) <= 80),   -- etapa e hora do caso que a pessoa viu
  acao          text not null check (acao in ('seguir', 'nao', 'reuniao', 'arquivar')),
  motivo        text not null default '' check (length(motivo) <= 500),
  situacao      text not null default 'pendente' check (situacao in ('pendente', 'fazendo', 'feito', 'passou', 'recusado')),
  resultado     text,
  criado_em     timestamptz not null default now(),
  atualizado_em timestamptz not null default now(),
  constraint app_decisoes_motivo check (acao <> 'nao' or length(trim(motivo)) > 0)
);
create index if not exists app_decisoes_adv on app_decisoes (advogado, criado_em desc);
create unique index if not exists app_decisoes_uma_por_vez on app_decisoes (chave) where situacao in ('pendente', 'fazendo');

alter table app_decisoes enable row level security;
revoke all on app_decisoes from anon, authenticated;
grant select on app_decisoes to authenticated;
grant insert (id, chave, base, acao, motivo) on app_decisoes to authenticated;   -- situação e dono não vêm do aparelho

drop policy if exists app_decisoes_ler on app_decisoes;
create policy app_decisoes_ler on app_decisoes for select to authenticated
  using (advogado = (select app_eu()) or (select app_gestor()));
-- decide quem é da área do caso, ou o gestor; e só sobre o caso como ele está agora
drop policy if exists app_decisoes_decidir on app_decisoes;
create policy app_decisoes_decidir on app_decisoes for insert to authenticated
  with check (advogado = (select app_eu()) and exists (select 1 from app_itens i
    where i.tipo = 'caso' and i.chave = app_decisoes.chave and i.dados ->> 'base' = app_decisoes.base
      and (i.advogado = (select app_eu()) or (select app_gestor()))));

-- pedir documento: envio assinado comum, só para cliente com caso na lista da pessoa
alter table app_envios drop constraint if exists app_envios_acao_check;
alter table app_envios add constraint app_envios_acao_check check (acao in ('enviar', 'dispensar', 'documento'));
drop policy if exists app_envios_pedir on app_envios;
create policy app_envios_pedir on app_envios for insert to authenticated
  with check (advogado = (select app_eu()) and (
    (acao <> 'documento' and exists (select 1 from app_itens i
      where i.advogado = (select app_eu()) and i.tipo = 'resposta' and i.chave = contato))
    or (acao = 'documento' and exists (select 1 from app_itens i
      where i.tipo = 'caso' and i.chave = contato and (i.advogado = (select app_eu()) or (select app_gestor()))))));
