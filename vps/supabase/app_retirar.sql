-- Aplicativo do advogado (23/12/2026): tirar cliente da lista sem enviar nada, e desfazer. Rodar depois de app_mensagens.sql.
-- Pode rodar de novo sem estrago. Cada um tira o que é seu; o gestor, também o dos outros.
alter table app_pedidos add column if not exists motivo text check (motivo in ('resolvido', 'sem_providencia'));
alter table app_pedidos drop constraint if exists app_pedidos_tipo_check;
alter table app_pedidos add constraint app_pedidos_tipo_check check (tipo in ('atualizar', 'voltar', 'preparar', 'retirar', 'repor'));
alter table app_pedidos drop constraint if exists app_pedidos_contato;
alter table app_pedidos add constraint app_pedidos_contato check (
  (tipo = 'atualizar' and contato is null and alvo is null) or (tipo = 'voltar' and contato is not null and alvo is null)
  or (tipo = 'preparar' and alvo is not null)
  or (tipo in ('retirar', 'repor') and alvo is not null and alvo <> 'nova' and contato is null and (tipo = 'repor') = (motivo is null)));
grant insert (motivo) on app_pedidos to authenticated;
-- dois clientes tirados em seguida não esperam um pelo outro
drop index if exists app_pedidos_um_por_vez;
create unique index app_pedidos_um_por_vez on app_pedidos (advogado, tipo, coalesce(contato, ''), (case when tipo in ('retirar', 'repor') then alvo else '' end))
  where situacao in ('pendente', 'fazendo');
-- a regra de app_pedidos não pode consultar a própria tabela: a consulta fica nesta função, que só responde sobre quem pergunta
create or replace function app_retirou(a text) returns boolean language sql stable security definer set search_path = public as
$$ select exists (select 1 from app_pedidos where advogado = app_eu() and tipo = 'retirar' and alvo = a and situacao = 'feito'
     and criado_em > now() - interval '1 day') $$;
revoke all on function app_retirou(text) from public, anon;
grant execute on function app_retirou(text) to authenticated;

drop policy if exists app_pedidos_pedir on app_pedidos;
create policy app_pedidos_pedir on app_pedidos for insert to authenticated
  with check (advogado = (select app_eu()) and (tipo = 'atualizar'
    or (tipo = 'voltar' and exists (select 1 from app_envios e
      where e.advogado = (select app_eu()) and e.contato = app_pedidos.contato and e.situacao = 'dispensado'
        and e.criado_em > now() - interval '1 day'))
    or (tipo = 'preparar' and (select app_eu()) <> 'diva'
      -- o alvo: busca livre, cliente parado da própria lista, ou (gestor) cliente da lista de outra pessoa
      and (alvo = 'nova'
        or exists (select 1 from app_itens i where i.tipo = 'parado' and i.chave = app_pedidos.alvo
          and (i.advogado = (select app_eu()) or (select app_gestor())))
        or (alvo = 'c' || contato and (select app_gestor())
          and exists (select 1 from app_itens i where i.tipo = 'resposta' and i.chave = app_pedidos.contato)))
      -- o contato: um dos que o servidor ofereceu para este alvo
      and (contato is null or alvo = 'c' || contato or exists (select 1 from app_itens i
        where i.advogado = (select app_eu()) and i.tipo = 'mensagem' and i.chave = app_pedidos.alvo
          and i.dados -> 'opcoes' @> jsonb_build_array(jsonb_build_object('telefone', app_pedidos.contato))))))
    or (tipo = 'retirar' and (exists (select 1 from app_itens i where i.tipo = 'parado' and i.chave = app_pedidos.alvo
          and (i.advogado = (select app_eu()) or (select app_gestor())))
        or ((select app_gestor()) and exists (select 1 from app_itens i where i.tipo = 'resposta' and 'c' || i.chave = app_pedidos.alvo
          and i.advogado <> (select app_eu())))))
    or (tipo = 'repor' and app_retirou(alvo))));
select count(*) as regras from pg_policies where tablename = 'app_pedidos';
