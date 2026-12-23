-- Aplicativo do advogado (23/12/2026): "atualizar" e "desfazer" pedidos na tela. Rodar no SQL Editor depois de
-- app_fase3.sql. Pode rodar de novo sem estrago. O aplicativo só grava o pedido; quem executa é o servidor (app_tela.py).
create table if not exists app_pedidos (
  id            uuid primary key,
  advogado      text not null default app_eu() check (advogado in ('danielle', 'fernanda', 'diva', 'lucas')),
  tipo          text not null check (tipo in ('atualizar', 'voltar')),
  contato       text check (contato ~ '^[0-9]{10,13}$'),
  situacao      text not null default 'pendente' check (situacao in ('pendente', 'fazendo', 'feito', 'falhou')),
  criado_em     timestamptz not null default now(),
  atualizado_em timestamptz not null default now(),
  constraint app_pedidos_contato check ((tipo = 'voltar') = (contato is not null))
);
create index if not exists app_pedidos_adv on app_pedidos (advogado, criado_em desc);
create unique index if not exists app_pedidos_um_por_vez on app_pedidos (advogado, tipo, coalesce(contato, ''))
  where situacao in ('pendente', 'fazendo');

alter table app_pedidos enable row level security;
revoke all on app_pedidos from anon, authenticated;
grant select on app_pedidos to authenticated;
grant insert (id, tipo, contato) on app_pedidos to authenticated;      -- situação e dono não vêm do aparelho

drop policy if exists app_pedidos_ler on app_pedidos;
create policy app_pedidos_ler on app_pedidos for select to authenticated using (advogado = (select app_eu()));
drop policy if exists app_pedidos_pedir on app_pedidos;
create policy app_pedidos_pedir on app_pedidos for insert to authenticated
  with check (advogado = (select app_eu()) and (tipo = 'atualizar' or exists (select 1 from app_envios e
    where e.advogado = (select app_eu()) and e.contato = app_pedidos.contato and e.situacao = 'dispensado'
      and e.criado_em > now() - interval '1 day')));
