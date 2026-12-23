-- Aplicativo do advogado, aba Financeiro (23/12/2026): baixas, receitas e despesas. Rodar no SQL Editor depois de app_casos.sql.
-- Pode rodar de novo sem estrago. O aplicativo só GRAVA O PEDIDO; quem lança no EasyJur é o servidor (app_lancar.py).
-- Cada advogado: baixa do que está na lista dele e receita em nome próprio. Despesa do escritório: só o gestor.
create table if not exists app_lancamentos (
  id            uuid primary key,                -- gerado no aparelho: repetir não duplica
  advogado      text not null default app_eu() check (advogado in ('danielle', 'fernanda', 'diva', 'lucas')),
  operacao      text not null check (operacao in ('baixa_receita', 'baixa_repasse', 'receita', 'despesa', 'baixa_despesa')),
  alvo          text check (alvo ~ '^[0-9]{1,12}$'),          -- número do lançamento no EasyJur (só nas baixas)
  nome          text check (length(trim(nome)) between 3 and 120),
  valor         numeric(12, 2) check (valor > 0),             -- na baixa não vem: o servidor usa o da lista dele
  vencimento    date,
  parcelas      int not null default 1 check (parcelas between 1 and 120),
  plano         text check (length(plano) <= 20),
  descricao     text not null default '' check (length(descricao) <= 200),
  rateio        text not null default '' check (length(rateio) <= 120),
  pago_em       date,
  forma         text check (forma in ('pix', 'boleto', 'ted', 'transferencia', 'deposito', 'dinheiro', 'cartao_credito',
                                      'cartao_debito', 'debito_automatico', 'cheque')),
  situacao      text not null default 'pendente' check (situacao in ('pendente', 'fazendo', 'esperando', 'robo', 'feito', 'recusado', 'nao_confirmado')),
  motivo        text,
  ficha         text,
  tentar_em     timestamptz,
  criado_em     timestamptz not null default now(),
  atualizado_em timestamptz not null default now(),
  constraint app_lanc_pago check ((pago_em is null) = (forma is null)),
  constraint app_lanc_baixa check ((operacao like 'baixa%') = (alvo is not null) and (operacao not like 'baixa%' or (pago_em is not null and valor is null and nome is null))),
  constraint app_lanc_novo check (operacao like 'baixa%' or (nome is not null and valor is not null and vencimento is not null and plano is not null)),
  constraint app_lanc_receita check (operacao <> 'receita' or (plano in ('pro_labore', 'exito', 'por_ato', 'honorarios_gerais')
    and (advogado <> 'fernanda' or length(trim(rateio)) > 0) and (parcelas = 1 or pago_em is null))),
  constraint app_lanc_despesa check (operacao <> 'despesa' or (plano ~ '^3\.[0-9]+\.[0-9]+$' and plano !~ '^3\.4\.0' and parcelas = 1))
);
create index if not exists app_lanc_adv on app_lancamentos (advogado, criado_em desc);
-- a mesma baixa não entra duas vezes, nem o mesmo lançamento novo enquanto o primeiro não terminou
create unique index if not exists app_lanc_uma_baixa on app_lancamentos (operacao, alvo) where alvo is not null and situacao in ('pendente', 'fazendo', 'esperando', 'robo', 'feito');
create unique index if not exists app_lanc_um_novo on app_lancamentos (advogado, operacao, lower(nome), valor, vencimento) where alvo is null and situacao in ('pendente', 'fazendo', 'esperando', 'robo');

alter table app_lancamentos enable row level security;
revoke all on app_lancamentos from anon, authenticated;
grant select on app_lancamentos to authenticated;
-- situação, dono e motivo não vêm do aparelho
grant insert (id, operacao, alvo, nome, valor, vencimento, parcelas, plano, descricao, rateio, pago_em, forma) on app_lancamentos to authenticated;

drop policy if exists app_lanc_ler on app_lancamentos;
create policy app_lanc_ler on app_lancamentos for select to authenticated using (advogado = (select app_eu()) or (select app_gestor()));
drop policy if exists app_lanc_pedir on app_lancamentos;
create policy app_lanc_pedir on app_lancamentos for insert to authenticated with check (
  advogado = (select app_eu()) and (pago_em is null or pago_em <= (now() at time zone 'America/Belem')::date) and (
    operacao = 'receita'
    or (operacao = 'despesa' and (select app_gestor()))
    or (operacao = 'baixa_despesa' and (select app_gestor()) and exists (select 1 from app_itens i where i.tipo = 'despesa' and i.chave = alvo))
    or (operacao = 'baixa_receita' and exists (select 1 from app_itens i where i.tipo = 'financeiro' and (i.advogado = (select app_eu()) or (select app_gestor()))
      and i.dados -> 'parcelas' @> jsonb_build_array(jsonb_build_object('id', alvo))))
    or (operacao = 'baixa_repasse' and exists (select 1 from app_itens i where i.tipo = 'financeiro' and (i.advogado = (select app_eu()) or (select app_gestor()))
      and (i.dados -> 'receber' @> jsonb_build_array(jsonb_build_object('id', alvo)) or i.dados -> 'fazer' @> jsonb_build_array(jsonb_build_object('id', alvo)))))));
select count(*) as regras from pg_policies where tablename = 'app_lancamentos';
