-- Teste de acesso da aba "Casos para decidir" (roda e desfaz tudo; o resultado sai na mensagem de "erro" do final).
do $$
declare
  f uuid := gen_random_uuid(); l uuid := gen_random_uuid(); x uuid := gen_random_uuid(); r text := ''; n int;
begin
  delete from app_usuarios; delete from app_itens; delete from app_decisoes;      -- desfeito no fim
  insert into auth.users (id, email) values (f, 'f@teste.invalid'), (l, 'l@teste.invalid'), (x, 'x@teste.invalid');
  insert into app_usuarios (id, advogado, nome, gestor) values (f, 'fernanda', 'F', false), (l, 'lucas', 'L', true);
  insert into app_itens (advogado, tipo, chave, dados) values ('fernanda', 'caso', '5500900000001', '{"base":"analise|1"}'),
    ('lucas', 'caso', '5500900000002', '{"base":"parecer|1"}'), ('danielle', 'caso', '5500900000003', '{"base":"parecer|1"}');
  set local role authenticated;
  perform set_config('request.jwt.claims', json_build_object('sub', f, 'role', 'authenticated')::text, true);
  select count(*) into n from app_itens where tipo = 'caso'; r := r || ' ela_ve=' || n || '(1)';
  begin insert into app_decisoes (id, chave, base, acao) values (gen_random_uuid(), '5500900000002', 'parecer|1', 'seguir'); r := r || ' decide_do_outro=SIM(ERRADO)';
  exception when insufficient_privilege then r := r || ' decide_do_outro=negado'; end;
  begin insert into app_decisoes (id, chave, base, acao) values (gen_random_uuid(), '5500900000001', 'parecer|1', 'seguir'); r := r || ' etapa_velha=SIM(ERRADO)';
  exception when insufficient_privilege then r := r || ' etapa_velha=negado'; end;
  begin insert into app_decisoes (id, chave, base, acao) values (gen_random_uuid(), '5500900000001', 'analise|1', 'nao'); r := r || ' nao_sem_motivo=SIM(ERRADO)';
  exception when check_violation then r := r || ' nao_sem_motivo=negado'; end;
  begin insert into app_decisoes (id, chave, base, acao, situacao) values (gen_random_uuid(), '5500900000001', 'analise|1', 'seguir', 'feito'); r := r || ' forja_situacao=SIM(ERRADO)';
  exception when insufficient_privilege then r := r || ' forja_situacao=negado'; end;
  insert into app_decisoes (id, chave, base, acao) values (gen_random_uuid(), '5500900000001', 'analise|1', 'seguir'); r := r || ' decide_o_seu=ok';
  begin insert into app_envios (id, acao, contato, texto, base) values (gen_random_uuid(), 'documento', '5500900000002', 'x', 'x'); r := r || ' pede_do_outro=SIM(ERRADO)';
  exception when insufficient_privilege then r := r || ' pede_do_outro=negado'; end;
  begin insert into app_envios (id, acao, contato, texto, base) values (gen_random_uuid(), 'enviar', '5500900000001', 'x', 'x'); r := r || ' enviar_sem_pendencia=SIM(ERRADO)';
  exception when insufficient_privilege then r := r || ' enviar_sem_pendencia=negado'; end;
  insert into app_envios (id, acao, contato, texto, base) values (gen_random_uuid(), 'documento', '5500900000001', 'x', 'x'); r := r || ' pede_o_seu=ok';
  perform set_config('request.jwt.claims', json_build_object('sub', l, 'role', 'authenticated')::text, true);
  select count(*) into n from app_itens where tipo = 'caso'; r := r || ' gestor_ve=' || n || '(3)';
  begin insert into app_decisoes (id, chave, base, acao) values (gen_random_uuid(), '5500900000001', 'analise|1', 'seguir'); r := r || ' duas_decisoes=SIM(ERRADO)';
  exception when unique_violation then r := r || ' duas_decisoes=negado'; end;
  insert into app_decisoes (id, chave, base, acao, motivo) values (gen_random_uuid(), '5500900000003', 'parecer|1', 'nao', 'sem prova'); r := r || ' gestor_decide=ok';
  perform set_config('request.jwt.claims', json_build_object('sub', x, 'role', 'authenticated')::text, true);
  select count(*) into n from app_itens; r := r || ' estranho_ve=' || n || '(0)';
  select count(*) into n from app_decisoes; r := r || ' estranho_le=' || n || '(0)';
  raise exception 'RESULTADO:%', r;
end $$;
