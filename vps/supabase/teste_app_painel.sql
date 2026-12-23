-- Teste de acesso do Painel de Gestão no aplicativo (roda e desfaz tudo; o resultado sai na mensagem de "erro" do final).
do $$
declare f uuid := gen_random_uuid(); l uuid := gen_random_uuid(); x uuid := gen_random_uuid(); r text := ''; n int;
begin
  delete from app_usuarios;      -- desfeito no fim
  insert into auth.users (id, email) values (f, 'f@teste.invalid'), (l, 'l@teste.invalid'), (x, 'x@teste.invalid');
  insert into app_usuarios (id, advogado, nome, gestor) values (f, 'fernanda', 'F', false), (l, 'lucas', 'L', true);
  insert into app_painel (parte, dados) values ('teste_acesso', '{}');
  set local role authenticated;
  perform set_config('request.jwt.claims', json_build_object('sub', l, 'role', 'authenticated')::text, true);
  select count(*) into n from app_painel where parte = 'teste_acesso'; r := r || ' gestor_le=' || case when n = 1 then 'ok' else 'ERRO' end;
  begin insert into app_painel (parte, dados) values ('z', '{}'); r := r || ' gestor_nao_grava=ERRO'; exception when others then r := r || ' gestor_nao_grava=ok'; end;
  perform set_config('request.jwt.claims', json_build_object('sub', f, 'role', 'authenticated')::text, true);
  select count(*) into n from app_painel; r := r || ' advogada_nao_le=' || case when n = 0 then 'ok' else 'ERRO' end;
  perform set_config('request.jwt.claims', json_build_object('sub', x, 'role', 'authenticated')::text, true);
  select count(*) into n from app_painel; r := r || ' sem_cadastro=' || case when n = 0 then 'ok' else 'ERRO' end;
  reset role; set local role anon;
  begin select count(*) into n from app_painel; r := r || ' sem_login=ERRO'; exception when others then r := r || ' sem_login=ok'; end;
  reset role;
  raise exception 'RESULTADO:%', r;
end $$;
