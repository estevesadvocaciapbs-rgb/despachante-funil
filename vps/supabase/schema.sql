-- Banco privado do escritório no Supabase (região São Paulo, sa-east-1). Preparado em 28/11/2026.
-- Rodado em 28/11/2026 no projeto escritorio (okbbxwvwvvqyslngeqfp). Nenhuma tabela fica aberta: o RLS está ligado e não há política
-- pública, então só a chave de serviço (que fica no VPS, em segredos.json) lê e grava.
--
-- Uso agora: o estado do despachante sai do ramo "sinal" do repositório público e vem para cá.
-- Uso futuro: memória do agente próprio, se um dia o Dr. Lucas quiser montar (mensagens, leads, eventos).

create table if not exists estado (            -- estado das rotinas (o que hoje está no ramo sinal)
  chave        text primary key,                -- ex.: 'financeiro/lancamentos', 'teto/slots'
  valor        jsonb not null,
  atualizado   timestamptz not null default now()
);

create table if not exists contatos (           -- um por telefone; só o necessário
  id           bigint generated always as identity primary key,
  telefone     text unique not null,
  nome         text,
  zaia_id      text,                            -- claude-contato-N
  cliente      boolean not null default false,
  nao_contatar boolean not null default false,  -- espelho da etiqueta 🔕 Não contatar
  criado       timestamptz not null default now(),
  ultimo_contato timestamptz,
  apagar_apos  date                             -- LGPD: lead que não virou cliente, 180 dias após o último contato
);

create table if not exists mensagens (          -- para o agente próprio (não é preenchida agora)
  id           bigint generated always as identity primary key,
  contato_id   bigint references contatos(id) on delete cascade,
  papel        text not null check (papel in ('cliente', 'annie', 'equipe')),
  texto        text,                            -- CPF e telefone mascarados antes de gravar
  criado       timestamptz not null default now()
);
create index if not exists mensagens_contato on mensagens (contato_id, criado);

create table if not exists eventos (            -- trilha das automações (o que foi feito, sem conteúdo)
  id           bigint generated always as identity primary key,
  contato_id   bigint references contatos(id) on delete set null,
  tipo         text not null,                   -- ex.: 'followup_f2', 'nao_contatar', 'proposta_segurada'
  detalhe      jsonb,
  criado       timestamptz not null default now()
);
create index if not exists eventos_tipo on eventos (tipo, criado);

alter table estado    enable row level security;
alter table contatos  enable row level security;
alter table mensagens enable row level security;
alter table eventos   enable row level security;

-- LGPD: lista mensal do que já passou do prazo (o código lê esta visão e manda ao Dr. Lucas).
create or replace view para_apagar with (security_invoker = true) as
  select id, telefone, nome, ultimo_contato from contatos
  where not cliente and apagar_apos is not null and apagar_apos <= current_date;

-- apagar de verdade (cascade leva as mensagens); só depois do OK do Dr. Lucas
-- delete from contatos where id in (select id from para_apagar);
