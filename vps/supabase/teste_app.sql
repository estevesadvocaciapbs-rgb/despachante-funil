-- Teste do acesso por pessoa (roda e desfaz tudo; o resultado sai na mensagem de "erro" do final, de propósito).
do $$
declare
  f uuid := gen_random_uuid(); l uuid := gen_random_uuid(); x uuid := gen_random_uuid();
  r text := ''; n int;
begin
  delete from app_usuarios;                                       -- desfeito no fim
  insert into auth.users (id, email) values (f, 'f@teste.invalid'), (l, 'l@teste.invalid'), (x, 'x@teste.invalid');
  insert into app_usuarios (id, advogado, nome, gestor) values (f, 'fernanda', 'F', false), (l, 'lucas', 'L', true);
  insert into app_avisos (chave, advogado, assunto, titulo, texto, criado_em) values
    ('teste:1', 'fernanda', 't', 't', 't', now()), ('teste:2', 'danielle', 't', 't', 't', now());
  set local role authenticated;
  perform set_config('request.jwt.claims', json_build_object('sub', f, 'role', 'authenticated')::text, true);
  select count(*) into n from app_avisos where chave = 'teste:1';  r := r || ' fernanda_ve_o_seu=' || n || '(1)';
  select count(*) into n from app_avisos where advogado <> 'fernanda'; r := r || ' fernanda_ve_dos_outros=' || n || '(0)';
  update app_avisos set lido_em = now() where chave = 'teste:2'; get diagnostics n = row_count; r := r || ' fernanda_marca_do_outro=' || n || '(0)';
  update app_avisos set lido_em = now() where chave = 'teste:1'; get diagnostics n = row_count; r := r || ' fernanda_marca_o_seu=' || n || '(1)';
  begin update app_avisos set texto = 'x' where chave = 'teste:1'; r := r || ' muda_texto=SIM(ERRADO)';
  exception when insufficient_privilege then r := r || ' muda_texto=negado'; end;
  begin update app_usuarios set gestor = true where id = f; r := r || ' vira_gestor=SIM(ERRADO)';
  exception when insufficient_privilege then r := r || ' vira_gestor=negado'; end;
  perform set_config('request.jwt.claims', json_build_object('sub', l, 'role', 'authenticated')::text, true);
  select count(*) into n from app_avisos where chave like 'teste:%'; r := r || ' gestor_ve=' || n || '(2)';
  perform set_config('request.jwt.claims', json_build_object('sub', x, 'role', 'authenticated')::text, true);
  select count(*) into n from app_avisos;                          r := r || ' estranho_ve=' || n || '(0)';
  set local role anon;
  begin perform 1 from app_avisos; r := r || ' sem_login=LEU(ERRADO)';
  exception when insufficient_privilege then r := r || ' sem_login=negado'; end;
  raise exception 'RESULTADO:%', r;
end $$;
