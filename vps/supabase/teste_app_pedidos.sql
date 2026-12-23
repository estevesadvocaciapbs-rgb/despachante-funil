-- Teste de acesso de app_pedidos (roda e desfaz tudo; o resultado sai na mensagem de "erro" do final).
do $$
declare
  f uuid := gen_random_uuid(); l uuid := gen_random_uuid(); x uuid := gen_random_uuid(); r text := ''; n int;
begin
  delete from app_usuarios; delete from app_envios; delete from app_pedidos;      -- desfeito no fim
  insert into auth.users (id, email) values (f, 'f@teste.invalid'), (l, 'l@teste.invalid'), (x, 'x@teste.invalid');
  insert into app_usuarios (id, advogado, nome, gestor) values (f, 'fernanda', 'F', false), (l, 'lucas', 'L', true);
  insert into app_envios (id, advogado, acao, contato, base, situacao) values
    (gen_random_uuid(), 'fernanda', 'dispensar', '5500900000001', 'x', 'dispensado'), (gen_random_uuid(), 'lucas', 'dispensar', '5500900000002', 'x', 'dispensado');
  set local role authenticated;
  perform set_config('request.jwt.claims', json_build_object('sub', f, 'role', 'authenticated')::text, true);
  insert into app_pedidos (id, tipo) values (gen_random_uuid(), 'atualizar'); r := r || ' atualiza=ok';
  begin insert into app_pedidos (id, tipo) values (gen_random_uuid(), 'atualizar'); r := r || ' dois_juntos=SIM(ERRADO)';
  exception when unique_violation then r := r || ' dois_juntos=negado'; end;
  insert into app_pedidos (id, tipo, contato) values (gen_random_uuid(), 'voltar', '5500900000001'); r := r || ' desfaz_o_seu=ok';
  begin insert into app_pedidos (id, tipo, contato) values (gen_random_uuid(), 'voltar', '5500900000002'); r := r || ' desfaz_do_outro=SIM(ERRADO)';
  exception when insufficient_privilege then r := r || ' desfaz_do_outro=negado'; end;
  begin insert into app_pedidos (id, tipo, advogado) values (gen_random_uuid(), 'atualizar', 'lucas'); r := r || ' em_nome_do_outro=SIM(ERRADO)';
  exception when insufficient_privilege then r := r || ' em_nome_do_outro=negado'; end;
  begin update app_pedidos set situacao = 'feito'; r := r || ' muda_situacao=SIM(ERRADO)';
  exception when insufficient_privilege then r := r || ' muda_situacao=negado'; end;
  perform set_config('request.jwt.claims', json_build_object('sub', l, 'role', 'authenticated')::text, true);
  select count(*) into n from app_pedidos; r := r || ' outro_ve=' || n || '(0)';
  perform set_config('request.jwt.claims', json_build_object('sub', x, 'role', 'authenticated')::text, true);
  begin insert into app_pedidos (id, tipo) values (gen_random_uuid(), 'atualizar'); r := r || ' estranho=SIM(ERRADO)';
  exception when insufficient_privilege or not_null_violation then r := r || ' estranho=negado'; end;
  raise exception 'RESULTADO:%', r;
end $$;
