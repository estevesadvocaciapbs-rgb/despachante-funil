-- Teste de acesso das publicações do Diário (roda e desfaz tudo; o resultado sai na mensagem de "erro" do final).
do $$
declare
  f uuid := gen_random_uuid(); l uuid := gen_random_uuid(); x uuid := gen_random_uuid(); r text := ''; n int; q text;
begin
  delete from app_usuarios; delete from app_publicacoes;      -- desfeito no fim
  insert into auth.users (id, email) values (f, 'f@teste.invalid'), (l, 'l@teste.invalid'), (x, 'x@teste.invalid');
  insert into app_usuarios (id, advogado, nome, gestor) values (f, 'fernanda', 'F', false), (l, 'lucas', 'L', true);
  insert into app_publicacoes (chave, advogados, dia, texto) values ('a', '{fernanda}', current_date, 'x'), ('b', '{danielle,fernanda}', current_date, 'x'), ('c', '{danielle}', current_date, 'x');
  set local role authenticated;
  perform set_config('request.jwt.claims', json_build_object('sub', f, 'role', 'authenticated')::text, true);
  select count(*) into n from app_publicacoes; r := r || ' ela_ve=' || n || '(2)';
  update app_publicacoes set lida_em = '2000-01-01'; get diagnostics n = row_count; r := r || ' marca_as_dela=' || n || '(2)';
  select lida_por || ' ' || (lida_em > now() - interval '1 hour') into q from app_publicacoes where chave = 'a'; r := r || ' por=' || q || '(fernanda true)';
  begin update app_publicacoes set texto = 'y'; r := r || ' muda_texto=SIM(ERRADO)'; exception when insufficient_privilege then r := r || ' muda_texto=negado'; end;
  begin update app_publicacoes set lida_por = 'danielle'; r := r || ' forja_quem=SIM(ERRADO)'; exception when insufficient_privilege then r := r || ' forja_quem=negado'; end;
  begin insert into app_publicacoes (chave, advogados, dia, texto) values ('z', '{fernanda}', current_date, 'x'); r := r || ' cria=SIM(ERRADO)'; exception when insufficient_privilege then r := r || ' cria=negado'; end;
  update app_publicacoes set lida_em = null where chave = 'a'; select coalesce(lida_por, 'ninguem') into q from app_publicacoes where chave = 'a'; r := r || ' desmarca=' || q || '(ninguem)';
  perform set_config('request.jwt.claims', json_build_object('sub', l, 'role', 'authenticated')::text, true);
  select count(*) into n from app_publicacoes; r := r || ' gestor_ve=' || n || '(3)';
  update app_publicacoes set lida_em = now(); get diagnostics n = row_count; r := r || ' gestor_marca_das_outras=' || n || '(0)';
  perform set_config('request.jwt.claims', json_build_object('sub', x, 'role', 'authenticated')::text, true);
  select count(*) into n from app_publicacoes; r := r || ' estranho_ve=' || n || '(0)';
  raise exception 'RESULTADO:%', r;
end $$;
