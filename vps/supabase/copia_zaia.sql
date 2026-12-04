-- Cópia diária, só de leitura, dos dados da Za.Ia (fase 1 do plano da Za.Ia própria, 28/11/2026).
-- Rodar uma vez no SQL Editor do projeto escritorio, depois do schema.sql. Pode rodar de novo sem estrago.
--
-- Modelo: o esquema da Laura (pessoas no centro, telefone como chave, CPF só como HMAC).
-- As tabelas zaia_* são o espelho da Za.Ia: a chave é o id da Za.Ia (claude-contato-N, claude-conversa-N...),
-- então regravar o mesmo dado não duplica nada. Quem grava é o copia_zaia.py, no VPS, com a chave de serviço.
-- Segurança: RLS ligado em tudo e nenhuma política. A chave pública não lê nada.
-- LGPD: apagar a pessoa apaga em cascata o espelho dela (contato, conversas, mensagens, cards).
--
-- A tabela contatos (schema.sql) continua como está, com o espelho do Não contatar; ela será juntada a pessoas
-- quando o agente próprio entrar (fase 2).

create extension if not exists pgcrypto;

-- ---------------------------------------------------------------- pessoas (centro de tudo)
create table if not exists pessoas (
  id             uuid primary key default gen_random_uuid(),
  telefone       text not null unique,          -- só dígitos, 55 + DDD + número (celular com o 9)
  nome           text,
  cpf_hash       text,                          -- HMAC-SHA256 do CPF com a chave CPF_HMAC_CHAVE do VPS; nunca o CPF
  tipo           text not null default 'lead'
                 check (tipo in ('lead', 'cliente', 'ex_cliente', 'outro')),
  optout         boolean not null default false, -- etiqueta Não contatar
  optout_em      timestamptz,
  criado_em      timestamptz not null default now(),
  atualizado_em  timestamptz not null default now()
);
create index if not exists pessoas_cpf_hash_idx on pessoas (cpf_hash);

-- ---------------------------------------------------------------- equipe, etiquetas e contatos
create table if not exists zaia_membros (
  zaia_id      text primary key,                -- claude-usuario-N
  nome         text,
  papel        text,                            -- OWNER, ADMIN, MEMBER
  sumiu_em     timestamptz,
  copiado_em   timestamptz not null default now()
);

create table if not exists zaia_etiquetas (
  zaia_id          text primary key,            -- claude-etiqueta-N
  nome             text not null,
  descricao        text,
  cor              text,
  padrao           boolean,
  sistema          boolean,
  bloqueia_ia      boolean,
  agente_responde  boolean,
  modo_audio       text,
  agente_id        text,
  total_contatos   int,
  sumiu_em         timestamptz,
  copiado_em       timestamptz not null default now()
);

create table if not exists zaia_contatos (
  zaia_id        text primary key,              -- claude-contato-N
  pessoa_tel     text references pessoas (telefone) on update cascade on delete cascade,
  nome           text,
  telefone       text,                          -- como veio da Za.Ia
  email          text,
  status         text,                          -- LEAD, CLIENTE...
  origem         text,
  etiquetas      text[] not null default '{}',  -- ids das etiquetas (zaia_etiquetas.zaia_id)
  criado_zaia    timestamptz,
  sumiu_em       timestamptz,                   -- saiu da lista da Za.Ia (arquivado ou fundido)
  copiado_em     timestamptz not null default now()
);
create index if not exists zaia_contatos_pessoa on zaia_contatos (pessoa_tel);
create index if not exists zaia_contatos_etiquetas on zaia_contatos using gin (etiquetas);

create or replace view zaia_contato_etiquetas with (security_invoker = true) as
  select c.zaia_id as contato_id, c.pessoa_tel, e.zaia_id as etiqueta_id, e.nome as etiqueta
  from zaia_contatos c cross join lateral unnest(c.etiquetas) as t(etiqueta_id)
  join zaia_etiquetas e on e.zaia_id = t.etiqueta_id
  where c.sumiu_em is null;

-- ---------------------------------------------------------------- CRM: funis, etapas, cards e histórico
create table if not exists zaia_funis (
  zaia_id      text primary key,                -- claude-database-N
  nome         text not null,
  descricao    text,
  campos       jsonb not null default '[]',     -- campos do funil (slug, tipo, opções)
  criado_zaia  timestamptz,
  sumiu_em     timestamptz,
  copiado_em   timestamptz not null default now()
);

create table if not exists zaia_etapas (         -- as opções do campo Status, na ordem das colunas do funil
  funil_id     text not null references zaia_funis (zaia_id) on delete cascade,
  ordem        int not null,
  rotulo       text not null,
  opcao_id     text,                            -- id da opção, quando a cópia consegue deduzir pelo histórico
  sumiu_em     timestamptz,
  copiado_em   timestamptz not null default now(),
  primary key (funil_id, rotulo)
);

create table if not exists zaia_cards (
  zaia_id        text primary key,              -- claude-contatocrm-N
  funil_id       text not null references zaia_funis (zaia_id) on delete cascade,
  pessoa_tel     text references pessoas (telefone) on update cascade on delete cascade,
  nome           text,
  telefone       text,
  email          text,
  etapa          text,                          -- etapa atual (último CARD_MOVED do histórico ou opção do Status)
  valores        jsonb not null default '[]',   -- propertyValues como vieram (CPF mascarado nos textos)
  anuncio        jsonb,                         -- anuncioMeta e cliquesAnuncio, quando a Za.Ia manda
  criado_zaia    timestamptz,
  historico_em   timestamptz,                   -- quando o histórico deste card foi lido pela última vez
  cpf_pendente   boolean not null default false,-- havia CPF no texto e a chave do HMAC ainda não estava no VPS
  sumiu_em       timestamptz,
  copiado_em     timestamptz not null default now()
);
create index if not exists zaia_cards_funil on zaia_cards (funil_id, etapa);
create index if not exists zaia_cards_pessoa on zaia_cards (pessoa_tel);

create table if not exists zaia_card_historico (
  zaia_id      text primary key,                -- id do evento
  card_id      text not null references zaia_cards (zaia_id) on delete cascade,
  evento       text not null,                   -- CARD_MOVED, PROPERTY_CHANGED, CONTACT_CREATED...
  de_etapa     text,                            -- em CARD_MOVED: dados.from
  para_etapa   text,                            -- em CARD_MOVED: dados.to
  dados        jsonb,
  autor        text,
  via          text,
  data_hora    timestamptz,
  copiado_em   timestamptz not null default now()
);
create index if not exists zaia_card_historico_card on zaia_card_historico (card_id, data_hora);

-- ---------------------------------------------------------------- tarefas
create table if not exists zaia_colunas_tarefa (
  zaia_id        text primary key,
  nome           text,
  slug           text,
  ordem          int,
  total_tarefas  int,
  sumiu_em       timestamptz,
  copiado_em     timestamptz not null default now()
);

create table if not exists zaia_tarefas (
  zaia_id           text primary key,           -- claude-tarefa-N
  titulo            text,
  descricao         text,                       -- CPF mascarado
  prioridade        text,
  prazo             timestamptz,
  concluida_em      timestamptz,
  criado_zaia       timestamptz,
  coluna_id         text,
  coluna_slug       text,
  responsavel_id    text,
  responsavel_nome  text,
  contato_id        text,                       -- zaia_contatos.zaia_id
  card_id           text,                       -- zaia_cards.zaia_id
  pessoa_tel        text references pessoas (telefone) on update cascade on delete set null,
  sumiu_em          timestamptz,
  copiado_em        timestamptz not null default now()
);
create index if not exists zaia_tarefas_coluna on zaia_tarefas (coluna_slug, prazo);

-- ---------------------------------------------------------------- roteiros e conhecimento (JSON inteiro)
create table if not exists zaia_roteiros (
  slug          text primary key,
  nome          text,
  tipo          text,                           -- RECEPCAO, TRIAGEM, SUPORTE...
  ativo         boolean,
  built_in      boolean,
  ordem         int,
  total_passos  int,
  dados         jsonb not null,                 -- o roteiro completo (passos, funil, etapas, transferências)
  sumiu_em      timestamptz,
  copiado_em    timestamptz not null default now()
);

create table if not exists zaia_conhecimento (
  zaia_id      text primary key,
  tipo         text not null,                   -- faq, amei (exemplo bom), erro (exemplo com correção), documento
  pergunta     text,
  resposta     text,
  categoria    text,
  tags         text[],
  regra        text,                            -- ruleType
  dados        jsonb not null,
  sumiu_em     timestamptz,
  copiado_em   timestamptz not null default now()
);

-- ---------------------------------------------------------------- conversas e mensagens
create table if not exists zaia_conversas (
  zaia_id          text primary key,            -- claude-conversa-N
  contato_id       text,                        -- zaia_contatos.zaia_id
  pessoa_tel       text references pessoas (telefone) on update cascade on delete cascade,
  status           text,                        -- OPEN, CLOSED...
  canal            text,
  criado_zaia      timestamptz,
  ultima_msg_em    timestamptz,
  atualizado_zaia  timestamptz,                 -- updatedAt da Za.Ia na última listagem
  msgs_ate         timestamptz,                 -- updatedAt com que as mensagens foram copiadas (incremental)
  total_mensagens  int,
  cpf_pendente     boolean not null default false,
  sumiu_em         timestamptz,
  copiado_em       timestamptz not null default now()
);
create index if not exists zaia_conversas_pessoa on zaia_conversas (pessoa_tel);
create index if not exists zaia_conversas_ultima on zaia_conversas (ultima_msg_em);

create table if not exists zaia_mensagens (
  conversa_id       text not null references zaia_conversas (zaia_id) on delete cascade,
  zaia_id           text not null,              -- id da mensagem no WhatsApp
  de                text not null check (de in ('pessoa', 'agente', 'equipe', 'sistema')),
  remetente         text,                       -- como veio: CONTACT, AGENT, USER...
  tipo              text,                       -- CHAT, AUDIO, PTT, IMAGE, DOCUMENT...
  texto             text,                       -- CPF mascarado; no áudio, a transcrição da Za.Ia
  audio_transcrito  boolean not null default false,
  midia_url         text,
  extra             jsonb,                      -- outros campos que a Za.Ia mandar
  enviada_em        timestamptz,
  copiado_em        timestamptz not null default now(),
  primary key (conversa_id, zaia_id)
);
create index if not exists zaia_mensagens_data on zaia_mensagens (conversa_id, enviada_em);

-- ---------------------------------------------------------------- registro de cada rodada (só números)
create table if not exists copia_execucoes (
  id            bigint generated always as identity primary key,
  iniciado_em   timestamptz not null default now(),
  terminado_em  timestamptz,
  leituras      int,                            -- chamadas feitas à Za.Ia
  completa      boolean,                        -- todas as partes terminaram
  zaia          jsonb,                          -- contagens na Za.Ia
  banco         jsonb,                          -- contagens no Supabase
  erro          text                            -- só o tipo do erro, sem dado de cliente
);

-- ---------------------------------------------------------------- RLS (acesso só pela chave de serviço)
alter table pessoas              enable row level security;
alter table zaia_membros         enable row level security;
alter table zaia_etiquetas       enable row level security;
alter table zaia_contatos        enable row level security;
alter table zaia_funis           enable row level security;
alter table zaia_etapas          enable row level security;
alter table zaia_cards           enable row level security;
alter table zaia_card_historico  enable row level security;
alter table zaia_colunas_tarefa  enable row level security;
alter table zaia_tarefas         enable row level security;
alter table zaia_roteiros        enable row level security;
alter table zaia_conhecimento    enable row level security;
alter table zaia_conversas       enable row level security;
alter table zaia_mensagens       enable row level security;
alter table copia_execucoes      enable row level security;
