-- Teste de acesso da mensagem a qualquer cliente (roda e desfaz tudo; o resultado sai na mensagem de "erro" do final).
do $$
declare
  f uuid := gen_random_uuid(); l uuid := gen_random_uuid(); d uuid := gen_random_uuid(); r text := ''; n int;
  op jsonb := '[{"nome": "A", "telefone": "5500900000021"}]';
begin
  delete from app_usuarios; delete from app_envios; delete from app_pedidos;      -- desfeito no fim
  insert into auth.users (id, email) values (f, 'f@teste.invalid'), (l, 'l@teste.invalid'), (d, 'd@teste.invalid');
  insert into app_usuarios (id, advogado, nome, gestor) values (f, 'fernanda', 'F', false), (l, 'lucas', 'L', true), (d, 'diva', 'D', false);
  insert into app_itens (advogado, tipo, chave, dados) values ('fernanda', 'parado', '990000001', '{}'), ('lucas', 'parado', '990000002', '{}'), ('diva', 'parado', '990000003', '{}'),
    ('fernanda', 'resposta', '5500900000031', '{}'),
    ('fernanda', 'mensagem', '990000001', jsonb_build_object('etapa', 'escolher', 'opcoes', op)),
    ('lucas', 'mensagem', '990000002', jsonb_build_object('etapa', 'pronto', 'telefone', '5500900000021', 'opcoes', op));
  create temp table casos (quem uuid, nome text, deve boolean, sql text) on commit drop;
  insert into casos values
    (f, 'parado_meu', true, 'P:990000001:'), (f, 'parado_do_outro', false, 'P:990000002:'), (l, 'gestor_no_do_outro', true, 'P:990000001:'),
    (d, 'diva', false, 'P:990000003:'), (d, 'diva_nova', false, 'P:nova:'), (f, 'nova', true, 'P:nova:'),
    (f, 'escolhe_oferecido', true, 'P:990000001:5500900000021'), (f, 'escolhe_qualquer', false, 'P:990000001:5500900000099'),
    (l, 'gestor_responde', true, 'P:c5500900000031:5500900000031'), (f, 'c_sem_gestor', false, 'P:c5500900000031:5500900000031'),
    (l, 'c_inventado', false, 'P:c5500900000099:5500900000099'),
    (l, 'envia_pronto', true, 'E:990000002:5500900000021'), (l, 'envia_outro_tel', false, 'E:990000002:5500900000099'),
    (f, 'envia_sem_escolher', false, 'E:990000001:5500900000021'), (f, 'envia_ficha_do_outro', false, 'E:990000002:5500900000021');
  grant select on casos to authenticated;
  set local role authenticated;
  declare c record; p text[]; foi boolean; begin
    for c in select * from casos loop
      perform set_config('request.jwt.claims', json_build_object('sub', c.quem, 'role', 'authenticated')::text, true);
      p := string_to_array(c.sql, ':');
      begin
        if p[1] = 'P' then insert into app_pedidos (id, tipo, alvo, contato) values (gen_random_uuid(), 'preparar', p[2], nullif(p[3], ''));
        else insert into app_envios (id, acao, alvo, contato, texto, base) values (gen_random_uuid(), 'mensagem', p[2], p[3], 'x', 'x'); end if;
        foi := true;
      exception when insufficient_privilege then foi := false; when unique_violation then foi := true; end;   -- a regra de acesso vem antes do índice
      r := r || ' ' || c.nome || '=' || case when foi = c.deve then 'ok' else 'ERRADO' end;
    end loop;
    -- quem é dono da ficha não a altera
    begin insert into app_itens (advogado, tipo, chave, dados) values ('fernanda', 'mensagem', 'nova', '{}'); r := r || ' cria_ficha=ERRADO';
    exception when insufficient_privilege then r := r || ' cria_ficha=ok'; end;
  end;
  raise exception 'RESULTADO:%', r;
end $$;
