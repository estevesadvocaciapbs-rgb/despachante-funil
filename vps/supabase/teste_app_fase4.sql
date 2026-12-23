-- Teste da chave da fase 4 (roda e desfaz tudo; o resultado sai na mensagem de "erro" do final, de propósito).
do $$
declare
  f uuid := gen_random_uuid(); l uuid := gen_random_uuid(); x uuid := gen_random_uuid(); r text := ''; n int;
begin
  delete from app_usuarios;                                       -- desfeito no fim
  insert into auth.users (id, email) values (f, 'f@teste.invalid'), (l, 'l@teste.invalid'), (x, 'x@teste.invalid');
  insert into app_usuarios (id, advogado, nome, gestor) values (f, 'fernanda', 'F', false), (l, 'lucas', 'L', true);
  set local role authenticated;
  perform set_config('request.jwt.claims', json_build_object('sub', f, 'role', 'authenticated')::text, true);
  begin update app_usuarios set avisos_em = 'app' where id = f; r := r || ' ela_desliga=SIM(ERRADO)';
  exception when insufficient_privilege then r := r || ' ela_desliga=negado'; end;
  update app_usuarios set avisos_em = 'whatsapp' where id = l; get diagnostics n = row_count; r := r || ' mexe_no_outro=' || n || '(0)';
  begin update app_usuarios set gestor = true where id = f; r := r || ' vira_gestor=SIM(ERRADO)';
  exception when insufficient_privilege then r := r || ' vira_gestor=negado'; end;
  begin update app_usuarios set app_desde = now() where id = f; r := r || ' muda_inicio=SIM(ERRADO)';
  exception when insufficient_privilege then r := r || ' muda_inicio=negado'; end;
  perform set_config('request.jwt.claims', json_build_object('sub', l, 'role', 'authenticated')::text, true);
  update app_usuarios set avisos_em = 'app' where id = f; get diagnostics n = row_count; r := r || ' gestor_desliga=' || n || '(1)';
  perform set_config('request.jwt.claims', json_build_object('sub', f, 'role', 'authenticated')::text, true);
  update app_usuarios set avisos_em = 'whatsapp' where id = f; get diagnostics n = row_count; r := r || ' ela_religa=' || n || '(1)';
  perform set_config('request.jwt.claims', json_build_object('sub', x, 'role', 'authenticated')::text, true);
  update app_usuarios set avisos_em = 'whatsapp'; get diagnostics n = row_count; r := r || ' estranho=' || n || '(0)';
  raise exception 'RESULTADO:%', r;
end $$;
