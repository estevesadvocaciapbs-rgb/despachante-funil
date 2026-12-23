-- Aplicativo do advogado, fase 3 (23/12/2026): responder cliente e falar com o Secretário. Rodar no SQL Editor depois de
-- app.sql. Pode rodar de novo sem estrago.
--
-- O aplicativo só GRAVA PEDIDOS aqui; quem envia é o servidor (app_ordens.py), depois de conferir. A regra do banco garante:
-- cada pessoa pede só em nome próprio e só para cliente que está na lista de pendentes dela.

create table if not exists app_envios (
  id            uuid primary key,                -- gerado no aparelho: repetir o mesmo pedido não duplica
  advogado      text not null default app_eu() check (advogado in ('danielle', 'fernanda', 'diva', 'lucas')),
  acao          text not null default 'enviar' check (acao in ('enviar', 'dispensar')),
  contato       text not null check (contato ~ '^[0-9]{10,13}$'),
  texto         text not null default '' check (length(texto) <= 2000),
  base          text not null,                   -- última mensagem da conversa que o advogado viu
  situacao      text not null default 'pendente'
                check (situacao in ('pendente', 'enviando', 'conferindo', 'enviado', 'dispensado', 'mudou', 'recusado', 'nao_confirmado')),
  motivo        text,
  criado_em     timestamptz not null default now(),
  atualizado_em timestamptz not null default now()
);
create index if not exists app_envios_adv on app_envios (advogado, criado_em desc);
create unique index if not exists app_envios_um_por_vez on app_envios (advogado, contato)
  where situacao in ('pendente', 'enviando', 'conferindo');

create table if not exists app_conversa (          -- conversa com o Secretário dentro do aplicativo
  id        bigint generated always as identity primary key,
  advogado  text not null default app_eu() check (advogado in ('danielle', 'fernanda', 'lucas')),
  de        text not null default 'advogado' check (de in ('advogado', 'secretario')),
  texto     text not null check (length(texto) between 1 and 6000),
  plano     bigint,                                -- plano que esta mensagem mostra (secretário) ou responde (advogado)
  situacao  text not null default 'nova' check (situacao in ('nova', 'lendo', 'lida')),
  criado_em timestamptz not null default now()
);
create index if not exists app_conversa_adv on app_conversa (advogado, id desc);

alter table app_envios   enable row level security;
alter table app_conversa enable row level security;
revoke all on app_envios, app_conversa from anon, authenticated;
grant select on app_envios, app_conversa to authenticated;
grant insert (id, acao, contato, texto, base) on app_envios to authenticated;   -- situação e dono não vêm do aparelho
grant insert (texto, plano) on app_conversa to authenticated;

drop policy if exists app_envios_ler on app_envios;
create policy app_envios_ler on app_envios for select to authenticated
  using (advogado = (select app_eu()) or (select app_gestor()));
drop policy if exists app_envios_pedir on app_envios;
create policy app_envios_pedir on app_envios for insert to authenticated
  with check (advogado = (select app_eu()) and exists (select 1 from app_itens i
    where i.advogado = (select app_eu()) and i.tipo = 'resposta' and i.chave = contato));
-- a conversa com o Secretário é só da própria pessoa: nem o gestor lê a dos outros
drop policy if exists app_conversa_ler on app_conversa;
create policy app_conversa_ler on app_conversa for select to authenticated using (advogado = (select app_eu()));
drop policy if exists app_conversa_falar on app_conversa;
create policy app_conversa_falar on app_conversa for insert to authenticated
  with check (advogado = (select app_eu()) and de = 'advogado' and situacao = 'nova');
