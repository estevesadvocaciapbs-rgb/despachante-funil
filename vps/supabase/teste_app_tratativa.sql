-- Teste de acesso da tratativa de aviso (roda e desfaz tudo; o resultado sai na mensagem de "erro" do final).
do $$
declare f uuid := gen_random_uuid(); l uuid := gen_random_uuid(); d uuid := gen_random_uuid(); r text := ''; n int; foi boolean; c record;
  af bigint; al bigint; ad bigint;
begin
  delete from app_usuarios;      -- desfeito no fim
  insert into auth.users (id, email) values (f, 'f@teste.invalid'), (l, 'l@teste.invalid'), (d, 'd@teste.invalid');
  insert into app_usuarios (id, advogado, nome, gestor) values (f, 'fernanda', 'F', false), (l, 'lucas', 'L', true), (d, 'diva', 'D', false);
  insert into app_avisos (chave, advogado, assunto, titulo, texto, criado_em) values ('teste:f', 'fernanda', 'prazo', 'x', 'x', now()) returning id into af;
  insert into app_avisos (chave, advogado, assunto, titulo, texto, criado_em) values ('teste:l', 'lucas', 'prazo', 'x', 'x', now()) returning id into al;
  insert into app_avisos (chave, advogado, assunto, titulo, texto, criado_em) values ('teste:d', 'diva', 'prazo', 'x', 'x', now()) returning id into ad;
  create temp table casos (quem uuid, nome text, deve boolean, aviso bigint) on commit drop;
  insert into casos values (f, 'aviso_meu', true, af), (f, 'aviso_do_outro', false, al), (l, 'gestor_no_seu', true, al), (l, 'gestor_no_do_outro', false, af),
    (f, 'sem_aviso', true, null), (d, 'diva', false, ad), (f, 'aviso_inventado', false, 999999999);
  grant select on casos to authenticated;
  set local role authenticated;
  for c in select * from casos loop
    perform set_config('request.jwt.claims', json_build_object('sub', c.quem, 'role', 'authenticated')::text, true);
    begin insert into app_conversa (texto, aviso) values ('x', c.aviso); foi := true;
    exception when insufficient_privilege or check_violation or foreign_key_violation then foi := false; end;
    r := r || ' ' || c.nome || '=' || case when foi = c.deve then 'ok' else 'ERRADO' end;
  end loop;
  perform set_config('request.jwt.claims', json_build_object('sub', f, 'role', 'authenticated')::text, true);
  begin insert into app_conversa (texto, opcoes) values ('x', '["y"]'); r := r || ' grava_opcoes=ERRADO'; exception when insufficient_privilege then r := r || ' grava_opcoes=ok'; end;
  update app_avisos set lido_em = now() where advogado = 'fernanda'; get diagnostics n = row_count; r := r || ' marca_os_seus=' || case when n >= 1 then 'ok' else 'ERRADO' end;
  update app_avisos set lido_em = null where id = af; get diagnostics n = row_count; r := r || ' desfaz=' || case when n = 1 then 'ok' else 'ERRADO' end;
  update app_avisos set lido_em = now() where id = al; get diagnostics n = row_count; r := r || ' marca_do_outro=' || case when n = 0 then 'ok' else 'ERRADO' end;
  raise exception 'RESULTADO:%', r;
end $$;
