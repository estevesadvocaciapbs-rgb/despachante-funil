-- Teste de acesso das baixas, receitas e despesas (roda e desfaz tudo; o resultado sai na mensagem de "erro" do final).
do $$
declare
  f uuid := gen_random_uuid(); l uuid := gen_random_uuid(); x uuid := gen_random_uuid(); r text := ''; n int; hoje date := (now() at time zone 'America/Belem')::date;
begin
  delete from app_usuarios; delete from app_itens; delete from app_lancamentos;      -- desfeito no fim
  insert into auth.users (id, email) values (f, 'f@teste.invalid'), (l, 'l@teste.invalid'), (x, 'x@teste.invalid');
  insert into app_usuarios (id, advogado, nome, gestor) values (f, 'fernanda', 'F', false), (l, 'lucas', 'L', true);
  insert into app_itens (advogado, tipo, chave, dados) values
    ('fernanda', 'financeiro', 'resumo', '{"parcelas":[{"id":"11","valor":5}],"receber":[{"id":"12"}],"fazer":[{"id":"13"}]}'),
    ('danielle', 'financeiro', 'resumo', '{"parcelas":[{"id":"21"}],"receber":[{"id":"22"}],"fazer":[]}'), ('lucas', 'despesa', '31', '{"valor":9}');
  set local role authenticated;
  perform set_config('request.jwt.claims', json_build_object('sub', f, 'role', 'authenticated')::text, true);
  select count(*) into n from app_itens where tipo = 'despesa'; r := r || ' ela_ve_despesa=' || n || '(0)';
  insert into app_lancamentos (id, operacao, alvo, pago_em, forma) values (gen_random_uuid(), 'baixa_receita', '11', hoje, 'pix'), (gen_random_uuid(), 'baixa_repasse', '12', hoje, 'pix'), (gen_random_uuid(), 'baixa_repasse', '13', hoje, 'pix'); r := r || ' baixas_dela=ok';
  begin insert into app_lancamentos (id, operacao, alvo, pago_em, forma) values (gen_random_uuid(), 'baixa_receita', '11', hoje, 'pix'); r := r || ' repetida=SIM(ERRADO)';
  exception when unique_violation then r := r || ' repetida=negado'; end;
  begin insert into app_lancamentos (id, operacao, alvo, pago_em, forma) values (gen_random_uuid(), 'baixa_receita', '21', hoje, 'pix'); r := r || ' parcela_da_outra=SIM(ERRADO)';
  exception when insufficient_privilege then r := r || ' parcela_da_outra=negado'; end;
  begin insert into app_lancamentos (id, operacao, alvo, pago_em, forma) values (gen_random_uuid(), 'baixa_repasse', '22', hoje, 'pix'); r := r || ' repasse_da_outra=SIM(ERRADO)';
  exception when insufficient_privilege then r := r || ' repasse_da_outra=negado'; end;
  begin insert into app_lancamentos (id, operacao, alvo, pago_em, forma) values (gen_random_uuid(), 'baixa_repasse', '11', hoje, 'pix'); r := r || ' parcela_como_repasse=SIM(ERRADO)';
  exception when insufficient_privilege then r := r || ' parcela_como_repasse=negado'; end;
  begin insert into app_lancamentos (id, operacao, alvo, pago_em, forma) values (gen_random_uuid(), 'baixa_despesa', '31', hoje, 'pix'); r := r || ' baixa_despesa=SIM(ERRADO)';
  exception when insufficient_privilege then r := r || ' baixa_despesa=negado'; end;
  begin insert into app_lancamentos (id, operacao, nome, valor, vencimento, plano) values (gen_random_uuid(), 'despesa', 'Loja', 5, hoje, '3.2.03'); r := r || ' cria_despesa=SIM(ERRADO)';
  exception when insufficient_privilege then r := r || ' cria_despesa=negado'; end;
  insert into app_lancamentos (id, operacao, nome, valor, vencimento, plano, rateio) values (gen_random_uuid(), 'receita', 'Fulano de Tal', 5, hoje, 'pro_labore', '70/30'); r := r || ' cria_receita=ok';
  begin insert into app_lancamentos (id, operacao, nome, valor, vencimento, plano) values (gen_random_uuid(), 'receita', 'Outro Nome', 5, hoje, 'pro_labore'); r := r || ' sem_rateio=SIM(ERRADO)';
  exception when check_violation then r := r || ' sem_rateio=negado'; end;
  begin insert into app_lancamentos (id, operacao, nome, valor, vencimento, plano, rateio, pago_em, forma) values (gen_random_uuid(), 'receita', 'Outro Nome', 5, hoje, 'pro_labore', 'x', hoje + 1, 'pix'); r := r || ' pago_no_futuro=SIM(ERRADO)';
  exception when insufficient_privilege then r := r || ' pago_no_futuro=negado'; end;
  begin insert into app_lancamentos (id, operacao, alvo, valor, pago_em, forma) values (gen_random_uuid(), 'baixa_receita', '11', 1, hoje, 'pix'); r := r || ' valor_do_aparelho=SIM(ERRADO)';
  exception when check_violation then r := r || ' valor_do_aparelho=negado'; end;
  begin insert into app_lancamentos (id, advogado, operacao, nome, valor, vencimento, plano) values (gen_random_uuid(), 'danielle', 'receita', 'Outro Nome', 5, hoje, 'pro_labore'); r := r || ' em_nome_alheio=SIM(ERRADO)';
  exception when insufficient_privilege then r := r || ' em_nome_alheio=negado'; end;
  begin update app_lancamentos set situacao = 'feito'; r := r || ' forja_situacao=SIM(ERRADO)';
  exception when insufficient_privilege then r := r || ' forja_situacao=negado'; end;
  perform set_config('request.jwt.claims', json_build_object('sub', l, 'role', 'authenticated')::text, true);
  insert into app_lancamentos (id, operacao, alvo, pago_em, forma) values (gen_random_uuid(), 'baixa_despesa', '31', hoje, 'pix'), (gen_random_uuid(), 'baixa_receita', '21', hoje, 'pix');
  insert into app_lancamentos (id, operacao, nome, valor, vencimento, plano) values (gen_random_uuid(), 'despesa', 'Loja', 5, hoje, '3.2.03'); r := r || ' gestor_faz=ok';
  begin insert into app_lancamentos (id, operacao, nome, valor, vencimento, plano) values (gen_random_uuid(), 'despesa', 'Loja', 6, hoje, '3.4.03'); r := r || ' repasse_avulso=SIM(ERRADO)';
  exception when check_violation then r := r || ' repasse_avulso=negado'; end;
  select count(*) into n from app_lancamentos; r := r || ' gestor_ve=' || n || '(7)';
  perform set_config('request.jwt.claims', json_build_object('sub', x, 'role', 'authenticated')::text, true);
  select count(*) into n from app_lancamentos; r := r || ' estranho_ve=' || n || '(0)';
  begin insert into app_lancamentos (id, operacao, nome, valor, vencimento, plano) values (gen_random_uuid(), 'receita', 'Fulano', 5, hoje, 'pro_labore'); r := r || ' estranho_cria=SIM(ERRADO)';
  exception when others then r := r || ' estranho_cria=negado'; end;
  raise exception 'RESULTADO:%', r;
end $$;
