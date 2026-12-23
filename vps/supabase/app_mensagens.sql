-- Aplicativo do advogado (23/12/2026): mensagem a qualquer cliente. Rodar depois de app_pedidos.sql e app_casos.sql.
-- Pode rodar de novo sem estrago. A pessoa só manda para contato que o servidor preparou para ela.
alter table app_pedidos add column if not exists alvo  text check (alvo ~ '^([0-9]{1,15}|nova|c[0-9]{12,13})$');
alter table app_pedidos add column if not exists busca text check (length(busca) <= 60);
alter table app_pedidos drop constraint if exists app_pedidos_tipo_check;
alter table app_pedidos add constraint app_pedidos_tipo_check check (tipo in ('atualizar', 'voltar', 'preparar'));
alter table app_pedidos drop constraint if exists app_pedidos_contato;
alter table app_pedidos add constraint app_pedidos_contato check (
  (tipo = 'atualizar' and contato is null and alvo is null) or (tipo = 'voltar' and contato is not null and alvo is null)
  or (tipo = 'preparar' and alvo is not null));
grant insert (alvo, busca) on app_pedidos to authenticated;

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
          and i.dados -> 'opcoes' @> jsonb_build_array(jsonb_build_object('telefone', app_pedidos.contato)))))));

alter table app_envios add column if not exists alvo text check (length(alvo) <= 20);
grant insert (alvo) on app_envios to authenticated;
alter table app_envios drop constraint if exists app_envios_acao_check;
alter table app_envios add constraint app_envios_acao_check check (acao in ('enviar', 'dispensar', 'documento', 'mensagem'));
drop policy if exists app_envios_pedir on app_envios;
create policy app_envios_pedir on app_envios for insert to authenticated
  with check (advogado = (select app_eu()) and (
    (acao in ('enviar', 'dispensar') and exists (select 1 from app_itens i
      where i.advogado = (select app_eu()) and i.tipo = 'resposta' and i.chave = contato))
    or (acao = 'documento' and exists (select 1 from app_itens i
      where i.tipo = 'caso' and i.chave = contato and (i.advogado = (select app_eu()) or (select app_gestor()))))
    or (acao = 'mensagem' and exists (select 1 from app_itens i
      where i.advogado = (select app_eu()) and i.tipo = 'mensagem' and i.chave = app_envios.alvo
        and i.dados ->> 'etapa' = 'pronto' and i.dados ->> 'telefone' = contato))));
select count(*) as regras from pg_policies where tablename in ('app_pedidos', 'app_envios');
