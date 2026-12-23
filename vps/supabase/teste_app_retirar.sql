-- Teste de acesso de tirar da lista (roda e desfaz tudo; o resultado sai na mensagem de "erro" do final).
do $$
declare f uuid := gen_random_uuid(); l uuid := gen_random_uuid(); d uuid := gen_random_uuid(); r text := ''; foi boolean; c record;
begin
  delete from app_usuarios; delete from app_pedidos;      -- desfeito no fim
  insert into auth.users (id, email) values (f, 'f@teste.invalid'), (l, 'l@teste.invalid'), (d, 'd@teste.invalid');
  insert into app_usuarios (id, advogado, nome, gestor) values (f, 'fernanda', 'F', false), (l, 'lucas', 'L', true), (d, 'diva', 'D', false);
  insert into app_itens (advogado, tipo, chave, dados) values ('fernanda', 'parado', '990000001', '{}'), ('lucas', 'parado', '990000002', '{}'), ('diva', 'parado', '990000003', '{}'),
    ('fernanda', 'resposta', '5500900000031', '{}'), ('lucas', 'resposta', '5500900000032', '{}');
  insert into app_pedidos (id, advogado, tipo, alvo, motivo, situacao) values (gen_random_uuid(), 'fernanda', 'retirar', '990000009', 'resolvido', 'feito');
  create temp table casos (quem uuid, nome text, deve boolean, tipo text, alvo text, motivo text) on commit drop;
  insert into casos values (f, 'parado_meu', true, 'retirar', '990000001', 'resolvido'), (f, 'parado_do_outro', false, 'retirar', '990000002', 'resolvido'),
    (l, 'gestor_parado', true, 'retirar', '990000001', 'sem_providencia'), (l, 'gestor_dois_seguidos', true, 'retirar', '990000002', 'resolvido'),
    (d, 'diva_o_seu', true, 'retirar', '990000003', 'resolvido'), (l, 'gestor_responder_do_outro', true, 'retirar', 'c5500900000031', 'resolvido'),
    (l, 'gestor_responder_seu', false, 'retirar', 'c5500900000032', 'resolvido'), (f, 'responder_sem_gestor', false, 'retirar', 'c5500900000031', 'resolvido'),
    (l, 'sem_motivo', false, 'retirar', '990000001', null), (l, 'motivo_inventado', false, 'retirar', '990000001', 'x'), (l, 'inexistente', false, 'retirar', '999', 'resolvido'),
    (f, 'desfaz_o_seu', true, 'repor', '990000009', null), (l, 'desfaz_do_outro', false, 'repor', '990000009', null), (f, 'desfaz_sem_tirar', false, 'repor', '990000001', null),
    (f, 'ainda_prepara', true, 'preparar', '990000001', null), (f, 'ainda_prepara_so_o_seu', false, 'preparar', '990000002', null), (d, 'diva_nao_prepara', false, 'preparar', '990000003', null), (l, 'ainda_atualiza', true, 'atualizar', null, null);
  grant select on casos to authenticated;
  set local role authenticated;
  for c in select * from casos loop
    perform set_config('request.jwt.claims', json_build_object('sub', c.quem, 'role', 'authenticated')::text, true);
    begin insert into app_pedidos (id, tipo, alvo, motivo) values (gen_random_uuid(), c.tipo, c.alvo, c.motivo); foi := true;
    exception when insufficient_privilege or check_violation then foi := false; when unique_violation then foi := false; end;
    r := r || ' ' || c.nome || '=' || case when foi = c.deve then 'ok' else 'ERRADO' end;
  end loop;
  raise exception 'RESULTADO:%', r;
end $$;
