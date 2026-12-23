-- Aplicativo do advogado, fase 4 (23/12/2026): a chave "avisos no WhatsApp ou só no aplicativo". Rodar no SQL Editor depois
-- de app.sql. Pode rodar de novo sem estrago. Todos começam em 'whatsapp': nada muda até alguém virar a chave.
alter table app_usuarios add column if not exists avisos_em text not null default 'whatsapp'
  check (avisos_em in ('whatsapp', 'app'));
alter table app_usuarios add column if not exists app_desde timestamptz;   -- 1º aviso que foi só para o aplicativo (servidor)

grant update (avisos_em) on app_usuarios to authenticated;                 -- nome, gestor e ativo continuam fechados
-- o gestor vira a chave de qualquer um; cada pessoa só pode religar o próprio WhatsApp
drop policy if exists app_usuarios_chave on app_usuarios;
create policy app_usuarios_chave on app_usuarios for update to authenticated
  using ((select app_gestor()) or advogado = (select app_eu()))
  with check ((select app_gestor()) or (advogado = (select app_eu()) and avisos_em = 'whatsapp'));
