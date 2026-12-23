# Despachante do funil — Esteves Advocacia

Programa pequeno, **sem IA**, que fica de plantão no GitHub **24 horas por dia,
todos os dias** (sábado, domingo e madrugada inclusive) e confere a Za.Ia **a cada 60 segundos**. Quando um lead triado aparece (tarefa ou
resumo no grupo), ele confere a agenda do advogado no EasyJur e manda ao lead
2 horários livres — o mais próximo de manhã e o mais próximo à tarde. Quando o
lead escolhe, grava a reunião no EasyJur e avisa o grupo só para conhecimento.
Não gasta tokens.

Casos que pedem julgamento (atendimento incompleto, criminal urgente, filtro de
viabilidade trabalhista, lead já atendido por alguém da equipe) ficam com as
rotinas do Claude, como hoje.

## Como colocar no ar (feito uma vez, por você)

1. Entre em https://github.com com a conta do escritório e crie um repositório
   novo chamado `despachante-funil`.
2. Envie para ele os arquivos desta pasta (`despachante.py`, `teste_regras.py`,
   `LEIA-ME.md` e a pasta `.github`). O Claude pode fazer este envio se você autorizar.
3. No repositório: **Settings › Secrets and variables › Actions › New repository secret**.
   Crie dois segredos (cole os valores direto ali, nunca no chat):
   - `ZAIA_TOKEN` — token novo gerado na Za.Ia (Configurações › Integrações › Novo token)
   - `EASYJUR_TOKEN` — token novo da API do EasyJur (chave "Despachante VPS" em Minha Assinatura → Integrações; as chaves antigas foram revogadas em 05/12/2026 e o servidor ficou sem EasyJur até 07/12. Ao trocar: segredo no GitHub → workflow "Segredos para o VPS" → `vps/receber_segredos.sh` no VPS)
4. Aba **Actions** › "Despachante do funil" › **Run workflow** com "Só simular"
   marcado. O resultado mostra o que ele faria, sem enviar nada.
5. Se a simulação estiver certa, ele passa a rodar sozinho (três plantões por
   dia, checando a cada minuto). Repositório **público** = minutos ilimitados e
   grátis. Atenção: o GitHub desliga agendamentos de repositório parado há 60
   dias; se isso acontecer, é só clicar em "Enable workflow".

## Segurança e privacidade

O repositório é público (é o que dá minutos ilimitados e gratuitos no GitHub
Actions). Por isso vale a regra: **nada de dado de cliente ou do escritório
pode entrar aqui**. O que garante isso:

- Os dados dos clientes nunca passam pelo GitHub. Ficam na Za.Ia, no EasyJur e
  no Google; o programa só os lê na hora, em memória, e descarta.
- O código e os testes não têm nome, telefone, e-mail nem caso real (os testes
  usam nomes e números inventados).
- O registro de execução (log) nunca escreve nome, telefone ou conteúdo de
  conversa. Como proteção extra, qualquer sequência que pareça telefone ou
  e-mail é mascarada automaticamente antes de sair, inclusive em mensagens de
  erro, e cada linha é cortada em 300 caracteres.
- Recomendado: em **Settings › Actions › General › Artifact and log retention**,
  colocar 1 dia, para o GitHub apagar os logs antigos sozinho.

- As chaves ficam só nos segredos do GitHub; o código não guarda nenhuma.
- O registro de execução (log) não mostra nome, telefone nem conversa de cliente.
- Para desligar: aba Actions › "Despachante do funil" › "Disable workflow".

## Lembretes, horário fora da oferta e comando GRAVAR

- Ao gravar uma reunião, o despachante agenda dois lembretes ao cliente: às 8h
  do dia (só quando a reunião é às 10h ou depois) e 1 hora antes.
- Lead que pede outro dia/hora depois da oferta (desde 23/10/2026): 1 minuto depois a
  automação manda **mais 2 horários livres**, respeitando o dia, o turno ou a hora que
  ele citou (até 2 vezes por oferta). Não vai nada ao grupo.
- **Exceção de horário** (noite, almoço, sábado/domingo, depois das 18h), **lead sem
  horário** (viajando, "essa semana não dá", "depois eu vejo"), lead que recusou as 2
  novas ofertas ou agenda sem vaga: 5 minutos depois da última mensagem dele, o
  advogado da oferta recebe no **privado** o que o lead disse, os próximos horários
  livres dele e os comandos prontos `OFERECER` e `GRAVAR`.
- Se a equipe propõe um horário fora da oferta e o lead aceita, sai no grupo
  "📌 HORÁRIO COMBINADO FORA DA OFERTA" com o comando pronto.
- Um advogado escreve no grupo (Firma 2026 ou AUTOMAÇÃO) **ou no privado dele com o
  escritório** `GRAVAR Hana 19/10 13h` (opcional: `com Fernanda`) e o despachante grava
  pessoa, oportunidade e atendimento no EasyJur, agenda os lembretes e confirma no
  mesmo canal, sem IA. O advogado padrão é o dono do privado ou o da última oferta.
- `OFERECER Ana 28/10 19h e 29/10 12h30` (grupo ou privado): manda ao lead esses
  horários, que podem ser fora do expediente ("o advogado separou um horário especial
  para você"). Antes confere se o advogado já tem compromisso nesse horário. Quando o
  lead escolhe, a reunião é gravada normalmente.
  Acrescente `presencial` (ex.: `GRAVAR Hana 19/10 13h presencial`) para gravar
  como atendimento no escritório.

## Atendimento presencial (desde 23/10/2026)

A oferta continua sendo **por videochamada**. Se depois dela o lead disser que
quer atendimento presencial ("presencial", "pessoalmente", "posso ir no
escritório?"), a conversa não para:

- A Annie já é orientada (Recepção, passo 1) a repetir os mesmos horários, agora
  presencial. Se em 3 minutos ninguém repetir os horários, o despachante manda
  "Claro, Fulano! O Dr. X pode te atender presencialmente, aqui no escritório,
  nos mesmos horários. Tenho estes horários: …" (só se nenhum humano da equipe
  tiver assumido a conversa).
- Quando o lead escolhe, a reunião é gravada como presencial: no EasyJur, local
  "Presencial — escritório"; confirmação, lembretes (8h e 1h antes) e aviso ao
  advogado dizem "aqui no escritório" e **não levam link**. O evento do Google
  Agenda do escritório continua sendo criado (título "Reunião PRESENCIAL …").
- "Não precisa ser presencial" ou "pode ser online" volta para videochamada.
- **Dr. Lucas só atende online.** Se o lead de uma oferta dele pedir presencial, o
  despachante (1 minuto depois) oferece os horários livres da **Dra. Danielle**,
  presencial, e avisa o grupo Firma 2026 ("🔁 PRESENCIAL COM A DRA. DANIELLE"). Nunca
  confirma presencial com o Dr. Lucas. Sem horário livre da Dra. Danielle, avisa o
  grupo ("📍 PRESENCIAL SEM HORÁRIO") para a equipe combinar.

## Google Agenda pelo despachante (ponte na conta do escritório)

Ao gravar uma reunião, o despachante cria o evento no Google Agenda do
escritório com link do Meet (convida a Dra. Fernanda ou o Dr. Lucas; a Dra.
Danielle não, porque usa Outlook), põe o link na descrição e no local do
atendimento no EasyJur, manda ao cliente a confirmação com o link, coloca o
link nos lembretes (8h e 1 hora antes) e avisa o advogado no privado.
Quando o cliente responde "sim/confirmo" ao lembrete de 1 hora antes, o
advogado recebe de novo o link no privado.

A ponte é o script `ponte_google_agenda.gs`, instalado UMA vez em
https://script.google.com com a conta do escritório:
1. Novo projeto › colar o conteúdo de `ponte_google_agenda.gs`.
2. Configurações do projeto › marcar "Mostrar arquivo de manifesto
   appsscript.json" › colar nele o conteúdo de `ponte_google_agenda.appsscript.json`.
3. Executar a função `configurar` › autorizar › copiar a chave mostrada no
   registro de execução.
4. Implantar › Nova implantação › App da Web › Executar como: eu · Quem pode
   acessar: qualquer pessoa › copiar o endereço do app.
5. No GitHub, Settings › Secrets › Actions: criar `GOOGLE_AGENDA_URL` (o
   endereço) e `GOOGLE_AGENDA_CHAVE` (a chave).
Sem esses dois segredos, nada quebra: o auditor continua criando o evento.

Sala aberta (desde 28/10/2026): a sala do Meet nasce pela API do Google Meet já
com acesso aberto (quem tem o link entra sem pedir permissão) e é presa ao evento
da agenda. O Google não deixa abrir depois uma sala criada pela própria Agenda.
Para isso o script está ligado ao projeto "Ponte Agenda Escritorio" do Google
Cloud (APIs do Meet e do Calendar ativadas, app OAuth em produção; a conta do
escritório precisa da verificação em duas etapas para entrar no Cloud). A
política de privacidade exigida pelo Google está em calctrab-pro/privacidade.html.
Se a API falhar, a ponte cai na sala normal da Agenda e o aviso no grupo diz
"controle de entrada padrão". No editor do script, `testarSalaAberta` e
`testarCriarEvento` conferem tudo. Contas Gmail comuns não permitem pôr o
advogado como co-organizador da chamada.

## Depois da reunião: avaliação, resgate e comprovantes (desde 23/10/2026)

- **Avaliação no Google** (`despachante.py`, junto com o encerramento dos
  atendimentos concluídos, de hora em hora): atendimento marcado como Concluído no
  EasyJur → o cliente recebe uma vez o agradecimento com o link de avaliação do
  Google e as redes da Dra. Danielle (das 8h às 20h). Se o cliente estiver
  esperando resposta, espera; depois a conversa é encerrada como antes.
- **Resgate de reunião que não aconteceu** (`resgate.py`, de hora em hora, 8h–19h,
  seg–sex), para reunião de lead (atendimento com telefone na descrição; desde 27/10
  também a gravada à mão pela equipe, com o telefone tirado do cadastro do cliente
  vinculado — só reuniões de 25 dias atrás a 30 dias à frente, não canceladas) a partir
  de 23/10/2026, em dois casos: (1) o cliente recebeu o lembrete/pedido de
  confirmação do dia e NÃO respondeu nada até 2 horas depois do horário → R1 2 horas
  depois; (2) o cliente avisou no dia que não vai poder → R1 ("Sem problema...")
  15 minutos depois do aviso. O R1 traz 2 horários do mesmo advogado; se o cliente
  não marcar, a Annie volta a chamar 3, 5 e 10 dias úteis depois da data da reunião
  (R2, R3, R4 — o último diz que é a última mensagem), nunca antes de 2 dias úteis
  depois da última mensagem do cliente. A resposta do cliente segue o fluxo normal
  da oferta (escolha → gravação no EasyJur). Não entra: reunião cancelada pelo
  próprio advogado (sem lembrete no dia, ou o escritório avisou cancelamento antes
  do cliente), cliente que confirmou, equipe falando com o cliente, contrato,
  desistência, atendimento concluído ou reunião nova. O advogado recebe 📵 no
  privado no R1 e um aviso final 5 dias úteis depois do R4.
- **Lead parado na triagem** (`followup_lead.py`, a cada 15 min, 24 horas (desde 27/10), desde
  26/10/2026, caso Edson): conversa de lead novo (criada há até 14 dias, status
  OPEN, sem ninguém da equipe escrevendo há 30 dias, sem oferta de horários) cuja
  última mensagem é uma pergunta da Annie e o lead não respondeu → a Annie chama de
  novo: F1 1 hora depois ("Ainda está por aí?"), F2 no dia seguinte e F3 3 dias
  depois (última mensagem). Pergunta com mais de 3 dias sem follow-up não começa.
  Quando o lead responde, a Annie continua o roteiro. A retomada (Annie sem pergunta,
  2–4 min) não dispara mais em conversa de cliente já atendido pela equipe.
- **Reunião online gravada à mão sem link** (`reuniao_sem_link.py`, a cada 30 min, desde 27/10/2026,
  caso Janilza): ATENDIMENTO dos próximos 3 dias no EasyJur com local sem link e não presencial → cria o
  evento com Meet na agenda do escritório, grava o link no local do EasyJur, manda o link ao cliente (7h–21h;
  de noite fica agendado para as 7h) com os lembretes de sempre e avisa o advogado no privado. Se a equipe já
  mandou um link na conversa, só copia para o EasyJur. Sem telefone do cliente: 📵 no grupo, uma vez.
- **Lead novo tratado no roteiro de cliente** (27/10, caso Vera): tarefa com "Departamento: suporte/recepcao"
  sem "NOVA OPORTUNIDADE" vale como lead se o contato foi criado há até 7 dias, não tem etiqueta
  Cliente (a etiqueta "Finalizado" que a Annie põe ao encerrar não barra), ninguém da equipe escreveu e o título diz a área → recebe oferta de horários normal.
- **Audiência designada em publicação** (`audiencias.py`, a cada 2 horas, 7h–19h, desde 26/10/2026):
  lê as publicações dos últimos 3 dias da Dra. Danielle e da Dra. Fernanda; quando acha a designação de
  audiência ("designo audiência...", "inclusão em pauta do dia...") com UMA data e hora futuras, cadastra
  a AUDIENCIA na agenda do EasyJur do advogado, ligada ao processo e à publicação, com o link da sala do
  TRIBUNAL no local (nunca Meet), e avisa o advogado no privado com ⚠️🗓️. Se a publicação já tem agenda
  ligada, ou já existe audiência do processo no dia, não faz nada. Data ambígua ou ilegível: só avisa para
  conferir. Não marca a publicação como lida.
- **Sinal da pós-reunião** (`porteiro.avisar_posreuniao`, arquivo `posreuniao.json`
  no ramo "sinal", só hora e tipo): o despachante avisa quando há novidade —
  link do ZapSign na conversa, arquivo novo de cliente com reunião recente,
  reunião concluída no EasyJur, lista/encerramento de documentos de advogado no
  Firma 2026 e tarefa "Revisão da documentação" concluída. A rotina pós-reunião
  (Claude) só roda inteira na rodada das 9h ou quando há esse sinal ou e-mail novo
  de assinatura do ZapSign; nas outras rodadas encerra em segundos.
- **Comprovante de cliente** (`comprovantes.py`, a cada 5 min): imagem/PDF que a
  Za.Ia descreve como Pix/transferência/depósito para o escritório (Dra. Danielle,
  Dr. Lucas ou Dra. Fernanda como recebedor; ou sem recebedor legível quando o
  cliente fala em pagamento) → aviso "🧾 COMPROVANTE DE CLIENTE" no grupo
  Financeiro Escritório, sem CPF/agência/conta, e a rotina financeira é acordada.
  A rotina confere o cadastro e as receitas do cliente no EasyJur, diz qual parcela
  bate com o valor e publica o rascunho F; nada é lançado sem o OK de um advogado.
  Comprovante de salário/compra (recebedor de fora) é ignorado.

## Arquivos do cliente na pasta do Drive (`pasta_cliente.py`, desde 12/11/2026)

Áudio e grupo (04/12, ponte v7): a Za.Ia marca o áudio gravado na hora pelo cliente como PTT e o encaminhado como
AUDIO. O encaminhado é prova (conversa com o patrão, recado do banco) e vai para Docs de Prova com os documentos: o
`aviso_documento` põe na fila também o lote de áudio encaminhado, com a hora de cada áudio da conversa, e a ponte casa
arquivo e mensagem pela ordem de tempo (lote do contrato lê a conversa inteira). O gravado pelo cliente fica em Mídias
(o texto já está na conversa da Za.Ia). Mídia de grupo (pasta com o número do grupo, 15+ dígitos) vai inteira para a
lixeira na limpeza das 21h.

Mídia do escritório e resgate (04/12, ponte v8/v9): o despachante manda à ponte a hora de cada mídia da conversa,
separando cliente (CONTACT) e escritório (USER/AGENT). O que o escritório mandou (comprovante de Pix, foto, documento)
é casado com a mensagem pela hora (até 2 min) e vai para a lixeira em vez da pasta; áudio do escritório fica em Mídias
e sai em 30 dias. `resgatar` tira da lixeira e move de Mídias ou de uma pasta de cliente para outra (ou para uma pasta
nova ao lado, `nova_pasta`), sempre dentro de Processos; `ver_midia` devolve a imagem para conferência.
`limpar_escritorio` (v10) faz o mesmo casamento nas pastas antigas: o que o escritório mandou e estava em Docs de Prova
vai para a lixeira (`simular` só lista).
v11: na dúvida fica — se há mídia do cliente na mesma janela, o arquivo é tratado como do cliente (o print do
escritório pode nem estar na pasta e "roubar" o casamento do print do cliente).

Fechador com 2º caso do mesmo cliente (04/12): se a conversa já teve um atendimento do fechador antes do briefing novo,
a etapa conta só a partir dele. Fila de casos no estado do VPS (`fechador_fila.json`, fora do repositório): o próximo
caso vira tarefa de briefing na Za.Ia quando o atual termina (motivo do fechamento no grupo, ou etapa final sem mensagem
nova do escritório há 24 h).

Acompanhamento (04/12, `acompanha_caso.py`): cliente marcado em `acompanhar.json` (estado do VPS) tem cada mudança de
etapa no fechador avisada ao Dr. Lucas no privado (e uma vez se o cliente ficar 24 h sem responder), um caso de cada
vez na ordem da fila. Cron do VPS de 20 em 20 min, das 8h às 20h.

A Za.Ia salva toda mídia do WhatsApp em "Mídias - Whatsapp" › telefone. A limpeza das 21h manda para a lixeira só o
áudio com mais de 30 dias (7 até 04/12) e tudo o que veio de grupo. Desde 03/12 (ponte v5) foto, PDF e vídeo nunca são apagados: documento de cliente não pode
sumir (era tudo em 7 dias até 28/11 e o resto em 30 até 03/12).

Pasta criada com o telefone ("Ana (55...)", 8 pastas em 28/11 das 21h36 às 21h40, ao lado da pasta que o cliente já
tinha): `consolidar()` procura de novo a cada 6 h a pasta do nome completo pelo cadastro do EasyJur. Achando, a ponte
(ação `juntar`, v5) leva tudo para lá, nas mesmas subpastas, e só manda a pasta do telefone para a lixeira quando ela
fica vazia. Ponte recusou: tenta de novo na rodada seguinte. A ponte também tem `renomear` e `descartar` (só pastas
dentro de Processos; `descartar` com arquivo dentro só com `confirmado=true`, que o despachante nunca manda).

Telefone ligado à pasta do cliente (04/12, ponte v6). Quando o contrato é assinado no ZapSign, `ficha_cliente._ligar`
chama `pasta_cliente.ligar_pelo_contrato`: acha em Processos a pasta com o nome completo do contrato (uma só; "Lead" e
pasta com telefone no nome não contam), liga o telefone de quem assinou a ela e põe na fila tudo o que esse número já
mandou em Mídias desde sempre (lote "contrato", já confirmado). Número já ligado a outra pasta de cliente não é trocado.
Sem pasta ainda (a Pós-reunião cria depois), tenta a cada 2 h por 7 dias. A cada 6 h `consolidar()` grava
"WhatsApp: <telefone>" na descrição de toda pasta já ligada a um número (as antigas também, até 40 por vez; ação
`marcar_telefone`). Na escolha da pasta, a pasta de Processos com o telefone na descrição vale antes da busca pelo nome
(ação `pasta_do_telefone`), e isso vale também para o número que a equipe escrever à mão na descrição da pasta.

Desde 28/11 ninguém precisa responder nada (o código D e o `PASTA D3` acabaram):

- o `aviso_documento.py` não manda mais mensagem ao advogado por arquivo: só põe o lote numa fila (estado
  `pasta_cliente` no Supabase, ou `~/despachante/estado/pasta_cliente.json` no VPS). O advogado é avisado quando
  a documentação fica completa (rotina pós-reunião);
- só ganha pasta, ou tem arquivo movido, quem o EasyJur confirma como cliente: pessoa achada pelo telefone ou pelo
  nome completo com o tipo "cliente" ou com uma oportunidade Fechada (o contrato assinado no ZapSign). A etiqueta
  Cliente da Za.Ia não basta. Sem confirmação, o lote espera (nova consulta a cada 2 h). Depois de 3 dias, se já
  existe pasta, os arquivos vão para ela, mas em "A conferir" com o motivo. Sem pasta, o lote fica em
  "Mídias - Whatsapp" e sai da fila em 28 dias;
- cadastro do EasyJur sem telefone (comum nos clientes cadastrados à mão) recebe o telefone do WhatsApp quando a
  ligação é segura: nome completo igual a uma pessoa só, ou contato com só o primeiro nome e o nome completo do
  único cliente com esse nome aparecendo no que a Za.Ia leu dos documentos. Número que já está lá nunca é trocado;
- a cada 5 minutos a fila é guardada em "Docs de Prova". A pasta é escolhida assim: a já usada para o telefone;
  senão a busca em Processos (Área › Nome e um nível abaixo) com o nome da Za.Ia e o do EasyJur pelo telefone;
  com várias, a da área do caso (empate: a mexida por último); sem nenhuma, cria Processos › ÁREA › Nome (só o
  primeiro nome: leva o telefone no nome). Arquivo que a Za.Ia ainda não salvou no Drive: tenta por 6 h;
- revisor: a 1ª revisão (na hora, IA barata com o nome dos arquivos) e a 2ª (todo dia depois das 7h, com a pasta
  inteira) põem o que parece de outra pessoa, de outro caso ou não é documento em "Docs de Prova › A conferir",
  com o motivo na descrição do arquivo. Pasta escolhida com dúvida também vai para lá;
- o advogado confere "A conferir" na hora do protocolo.

Quem move é a ponte do Google (ações `procurar_pasta`, `guardar`, `listar_docs` e `conferir`; versão 2).

## Ficha do cliente pelo contrato assinado (`ficha_cliente.py`, desde 28/11/2026)

A cada 30 minutos o despachante lê no ZapSign (API, produção) os contratos assinados dos últimos 90 dias. Os kits
de modelo trazem os campos preenchidos (nome completo, CPF, RG, endereço, CEP, UF, estado civil, profissão,
nacionalidade, telefone e e-mail), e o signatário traz o telefone da assinatura. A pessoa do EasyJur é achada pelo
telefone (com o primeiro nome igual) ou pelo nome completo, uma só. Só os campos vazios são preenchidos, o nome
curto vira o completo e a pessoa ganha o tipo "cliente". E-mail só entra se tiver o nome ou um sobrenome do cliente.
Sem cadastro achado, tenta por 7 dias. Sem IA; o log não leva nome, CPF nem telefone.

## Análise da documentação na agenda (`analise_documentacao.py`, desde 04/12/2026)

Usa a mesma leitura do ZapSign do `ficha_cliente`. Contrato assinado depois de `NO_AR` (04/12, 18h de Belém): a IA
(modelo e base da `lista_documentos`) monta a lista básica de documentos pela tese, conferida com os nomes dos
arquivos de Docs de Prova, e cria no EasyJur uma TAREFA "Analisar documentação - <cliente>" no dia útil seguinte à
assinatura, para quem atendeu (último ATENDIMENTO; sem ele, o advogado da área), com briefing, tese, análise prévia,
lista pedida, o que falta, dúvidas e próximos passos. O advogado recebe só um aviso breve no WhatsApp; com o
Secretário com IA no ar, a lista básica vira plano dele e só vai ao cliente com o "pode mandar". No trabalhista o
aviso sugere a reunião complementar. A lista básica fica em `estado/lista_basica.json` (60 dias): a lista da reunião
passa a ser complementar (não repete a básica) e é comentada na mesma agenda. Só roda no VPS. Desligar: segredo
`ANALISE_DOCUMENTACAO=0`. Teste: `python teste_analise_documentacao.py`.

## Secretaria sem IA (`secretaria.py`)

Roda dentro do mesmo plantão, a cada 2 minutos, e substitui duas rotinas com IA:

- **Comandos do resumo matinal** (Dra. Fernanda e Dra. Danielle, no privado do
  escritório): `LIDA 1 3 A2`, `LIDA TODAS`, `MANTER 2`, `PRAZO 2 13/10 texto`,
  `TAREFA 4 05/10 texto`, `AGENDAR 10/10 14h assunto`, `MINHA AGENDA`,
  `AGENDA Lucas`. No PRAZO o advogado escolhe as duas datas: `PRAZO 2 fatal 29/10
  interno 27/10 texto` (ou `PRAZO 2 29/10 27/10`: a maior é a fatal). Com uma data só,
  ela é a fatal e a interna fica 2 dias úteis antes. Desde 23/10 o LIDA confere no
  EasyJur se a publicação/andamento ficou marcado como lido e avisa ⚠️ se não ficou
  (itens 🔖 E- são avisos só do PJe: não existem no EasyJur para marcar).
- **Aprovações do relatório de pendências do Dr. Lucas**: `OK 2`, `OK 1 3`,
  `OK TODAS`, `EDITAR 2: texto`, `NÃO 2`.
- **Aviso ao cliente** (os três advogados): `CLIENTE 1 A2` envia ao cliente o
  rascunho "📲 Para o cliente" do item; `CLIENTE 3: texto` envia o texto do
  advogado; `CLIENTE TODOS` (itens do resumo) e `CLIENTE T TODOS` (retorno
  mensal). Sai assinado pelo advogado. Item já enviado não sai de novo.

## Acompanhamento de clientes (desde 20/10/2026)

1. **Andamento ou publicação**: o resumo matinal (rotina com IA, 7h30) põe, em
   cada item com cliente do escritório, um rascunho em linguagem simples para o
   cliente. Nada sai sem `CLIENTE n` do advogado.
2. **Retorno mensal** (`retorno.py`, sem IA): de segunda a sexta, entre 9h e 11h,
   pega a fatia do dia dos clientes com processo ativo (cada cliente cai num dia a
   cada 20 dias úteis). Quem não recebeu mensagem assinada por advogado nos
   últimos 25 dias entra numa lista "🗓️ Retorno mensal aos clientes" (itens T1,
   T2...) enviada ao advogado responsável, com rascunho montado da última
   movimentação. Custo: ~8 chamadas ao EasyJur por dia.

Só entende esses formatos exatos; qualquer outra frase fica para o assistente
com IA. Cada comando é executado uma vez: a resposta leva a marca `#número` da
mensagem do comando. Áudio não é tratado aqui. Só baixa a conversa inteira
quando chegou mensagem nova (confere antes a hora da última mensagem).

## Etiqueta Tráfego Pago (`origem_trafego.py`, desde 13/11/2026)

A cada 10 minutos, no plantão, o despachante lê as conversas novas dos últimos 8 dias e põe a etiqueta "Tráfego
Pago" (claude-etiqueta-14) no lead que chegou com a mensagem pronta do anúncio ("Olá! Quero sair do meu emprego e
receber todos os meus benefícios", "saber mais sobre rescisão indireta", o texto padrão do Meta) ou que diz ter visto
o anúncio. Só acrescenta a etiqueta. Anúncio novo com outra mensagem pronta: incluir em `FRASES_PRONTAS`. O funil
da semana conta os leads do tráfego por essa etiqueta.

## Funil da semana (`funil_semanal.py`, desde 13/11/2026)

Toda sexta às 17h30 de Belém (workflow "Funil da semana", com repetições às 18h e 18h30 que não duplicam), vai ao
grupo Firma 2026 o funil da semana (segunda a sexta): leads novos no WhatsApp (relatório da Za.Ia), casos triados
(oportunidades criadas no EasyJur), reuniões agendadas, reuniões marcadas para a semana (realizadas = concluídas,
canceladas, sem baixa, ainda vão acontecer), contratos fechados e recusados (oportunidade com status 4/5 encerrada na
semana), a conversão de cada etapa e o mesmo funil só do tráfego pago. A origem vem do nome da oportunidade
("Tráfego pago", "Indicação ..."). Envio fora de hora sem clique: commit em `funil-semanal-agora.txt`. O log mostra
só contagens.

## Conversas do dia (`conversas_dia.py`, desde 27/11/2026)

Todo dia às 19h (repete às 19h20 e às 19h40), o workflow "Conversas do dia" grava uma linha por conversa de
WhatsApp do dia na planilha **"Conversas WhatsApp – banco diário"** do Drive do escritório, para o painel de gestão.
Não usa IA e só usa as ferramentas oficiais da Za.Ia (`listar_conversas` e `ler_conversa`).

- **O que vai para a planilha** (só números e horários, nunca o texto das mensagens): data, conversa e contato da
  Za.Ia, nome, telefone, tipo, id da pessoa no EasyJur, nº de processos ativos, mensagens do cliente, da equipe e
  da Annie, retomadas (mensagem depois de 1 h parada), 1ª e última mensagem, quem iniciou, sem resposta (1/0) e há
  quantos minutos, quem respondeu (pela assinatura) e mensagens por pessoa.
- **Tipo:** "cliente ativo" = o telefone é de cliente com processo ativo no EasyJur; "lead" = conversa aberta há
  até 60 dias, sem processo ativo e sem etiqueta Cliente ou Reclamada; "outro" = o resto. Os números da equipe
  ficam de fora.
- **Ontem é regravado:** cada execução grava hoje (até a hora da execução) e regrava ontem inteiro, para pegar o
  que chegou depois das 19h. Regravar um dia troca as linhas dele, sem duplicar.
- **Cota do EasyJur:** o telefone de cada cliente fica guardado na aba oculta `_clientes` da própria planilha, e
  só pessoa nova vai ao `get_pessoa` (no máximo 60 por execução).
- **Ponte:** `ponte_planilha.gs`, um projeto do Apps Script na conta do escritório que só abre essa planilha (id em `PLANILHA_ID`, vazio na cópia do GitHub). Segredos
  `GOOGLE_PLANILHA_URL` e `GOOGLE_PLANILHA_CHAVE` (a chave aparece rodando a função `mostrarChave()` no editor do script).
- **Refazer ou preencher dias passados:** Actions › "Conversas do dia" › Run workflow, com as datas
  (AAAA-MM-DD). "Só simular" lê tudo e mostra só as contagens, sem gravar. Um commit em `conversas-dia-agora.txt`
  roda na hora.
- **Log:** só contagens. Falha avisa o Dr. Lucas no privado, uma vez por dia.
- Teste: `python teste_conversas_dia.py`.

## Contatos da Za.Ia a cada 2 horas (`contatos_zaia.py`, desde 30/11/2026)

Pedido do Dr. Lucas: de 2 em 2 horas, dizer no grupo **Firma 2026** quem escreveu na Za.Ia e o que deseja, para a
equipe dar andamento. Roda no VPS pelo cron (`vps/crontab-rotinas.txt`), **dias úteis, às 8h, 10h, 12h, 14h, 16h, 18h
e 20h**. A rodada das 8h de segunda cobre o fim de semana. Sem contato novo, não manda nada. Sem IA.

- **Quem entra:** quem mandou mensagem desde a rodada anterior. Ficam de fora a equipe, os advogados, a Dra. Diva,
  grupos e conversas em que só a Annie ou a equipe escreveram.
- **Um bloco por responsável** ("Para Dra. Danielle Esteves", "Para Dr. Lucas", "Para definir quem responde") e
  uma linha por pessoa: nome, cliente, lead, contato antigo ou parte contrária, área, final do telefone (só 4
  dígitos), o que deseja e como está ("sem resposta há 40 min", "respondido por Thalyta", "Annie já ofereceu
  horários", "reunião marcada", "briefing já no grupo"). Leads primeiro dentro de cada bloco.
- **Responsável** (a API da Za.Ia não diz a quem a conversa está atribuída), nesta ordem: nome salvo ("... Cliente
  Fernanda"), etiqueta PENDÊNCIA, tarefa aberta no kanban, advogado que escreveu na conversa nos últimos 30 dias,
  advogado citado pela Annie nos últimos 2 dias e, por fim, a área (Trabalhista e Previdenciário com a Dra. Danielle,
  Família e Criminal com a Dra. Fernanda, Cível, Consumidor e Tributário com o Dr. Lucas, marcado "Indicado pela área").
- **O que deseja:** o resumo que a Annie já escreve ("o pedido é ..."); se não houver, a categoria pelas
  palavras-chave (andamento, reunião, pagamento, documento para analisar, contrato, audiência) mais um trecho curto
  da mensagem mais longa, sem o cumprimento do começo, números longos, e-mails e links. Áudio entra pela transcrição
  que a Za.Ia já faz (até 30/11 era ignorado e virava "só cumprimentou"). Trecho com dado sensível (saúde, CPF, senha, conta) vira "detalhes na Za.Ia".
- **Cliente:** etiqueta Cliente na Za.Ia ou telefone no cache de clientes da planilha "Conversas do dia" (não gasta
  EasyJur). **Lead:** conversa aberta há até 60 dias. **Área:** nome do contato, etiquetas e palavras das mensagens.
- **Briefing:** quem já teve o briefing publicado pela Za.Ia no grupo aparece com "briefing já no grupo", sem repetir o caso.
- **Freio:** este processo lê no máximo 12 vezes por minuto (o plantão usa 40; a Za.Ia aceita 60).
- **Conversa longa:** quando o `ler_conversa` volta "resposta vazia" (histórico muito grande), a conversa vem pela
  exportação em JSON. Se nem ela ler, a pessoa aparece assim mesmo, com "o robô não conseguiu ler a conversa".
- **Estado:** só o horário da última rodada, em `~/despachante/estado/contatos_rodada.json` no VPS (fora do clone).
  Se o envio falhar, o horário não avança e a próxima rodada cobre o período (até 72 h). Falha avisa o Dr. Lucas no
  privado, uma vez por dia.
- **Simular:** `~/despachante/rotina.sh contatos-zaia contatos_zaia.py --simular` grava a prévia em
  `~/despachante/estado/contatos_previa.txt`, sem enviar. `--desde 2026-11-30T08:00` escolhe o início.
- **Sem reserva no GitHub:** o estado e o texto ficam só no VPS (repositório público).
- Teste: `python teste_contatos_zaia.py`.

## Painel de Gestão (`painel_easyjur.py` + `ponte_planilha_painel.gs`, desde 27/11/2026)

Planilha "Painel de Gestão – produtividade e custos" (pasta Escritório › Painel de Gestão, conta do escritório).
Sem IA, só código. Duas partes:

- **GitHub (`painel_easyjur.py`, workflow "Painel - prazos do EasyJur", 6h40 e 19h55):** lê no EasyJur os prazos
  de 7 dias atrás a 7 dias à frente e os clientes com processo ativo e manda à ponte (ação `painel_easyjur`). O log
  mostra só contagens. Roda no GitHub porque o EasyJur recusa o IP do VPS.
- **Google (`painel.gs` no projeto "Ponte Planilha", gatilhos 7h e 20h15):** varre as pastas Processos, Mídias -
  Whatsapp, OC Parauapebas e Escritório (arquivos criados e alterados, autor pelo próprio Drive, sessões de trabalho
  nos arquivos Google) e monta as abas Arquivos, Atividades por cliente, Por pessoa e dia, Clientes parados (+7
  dias), Prazos da semana (prazo x documento novo na pasta), Custo por cliente, Conversas (WhatsApp) e Visão do
  cliente.
- **Limites:** Word, PDF e imagem contam como atividade com 0 minuto (o Drive não guarda histórico deles); tempo
  só aberto o Google não registra; com login comum tudo sai como "conta do escritório".
- **Configurar:** custo da hora na aba Equipe; nome do EasyJur que não acha a pasta vai na aba "Ajustes de pasta".
- **Atualizar o código no Google:** colar `ponte_planilha_painel.gs` no arquivo painel.gs trocando `PAINEL_ID`
  pelo id da planilha; `painelInicial()` refaz os últimos 30 dias.
- **Site (`painel_site.gs` + `painel_site.html`):** projeto Apps Script próprio "Painel de Gestão - site"
  (conta do escritório), App da Web executando como "Eu" e aberto a "Qualquer pessoa"; a porta é a senha
  `SENHA_PAINEL` nas Propriedades do script (só o Dr. Lucas cadastra; ninguém escreve a senha em chat ou no
  repositório). O aparelho guarda só uma ficha (hash); 10 erros bloqueiam 15 min; trocar a senha desconecta todos.
  O `/exec` do Google falha em Chrome com duas contas logadas ("Não foi possível abrir o arquivo"), por isso a
  página principal fica em https://estevesadvocaciapbs-rgb.github.io/painel-escritorio/ (repo `painel-escritorio`, index.html = cópia de `painel_site.html`; atualizar os dois juntos) e chama o `doPost` por fetch sem cookies (variável `API` no html). No editor:
  Código.gs = `painel_site.gs` com `SITE_PLANILHA` preenchido; index.html = `painel_site.html`. Depois de colar,
  Implantar › Gerenciar implantações › editar › Nova versão (o endereço não muda).

## Parcelas do mês (`recebimentos.py`, desde 21/10/2026)

No 1º dia útil de cada mês (8h de Belém; nova tentativa às 11h), o workflow
"Parcelas do mês" lê no EasyJur as receitas em aberto e manda ao grupo
"Financeiro Escritório" uma planilha .xlsx com duas abas: as parcelas que vencem
no mês (vencimento, cliente, valor, parcela x/y, especificação, advogado, forma
de pagamento, situação e nº da receita) e as **atrasadas de meses anteriores**
(com dias em atraso), cada uma com total. Junto vai um resumo com o total por
semana, por advogado e das atrasadas. O advogado vem do filtro `id_advogado` da
listagem (a listagem em si não traz o campo); receita sem advogado aparece com
"—". Se a Za.Ia recusar o arquivo no grupo, a mesma lista vai em texto. Não
repete no mês (procura o resumo "📊 Parcelas a receber — mês/ano" no grupo).
Para mandar de novo ou ver outro mês: Actions → "Parcelas do mês" → Run
workflow, mês `AAAA-MM` (com "prévia" marcado, não conta como o envio oficial).
Custo: ~55 chamadas ao EasyJur por mês. A planilha é montada em memória; nada
fica no repositório nem no log. O arquivo vai pelo `enviar_midia`, que só aceita
número: o código usa o ID de WhatsApp do grupo guardado no contato "Financeiro
Escritório" da Za.Ia, e o upload precisa de User-Agent próprio (Cloudflare).

## Porteiro (`porteiro.py`)

Também no plantão, a cada 2 minutos. Olha o privado dos 3 advogados e os grupos
"Firma 2026" e "AUTOMAÇÃO Firma". Quando chega pedido novo de advogado que a
secretaria sem IA não resolve (texto livre, OK S3, EDITAR R2, comprovante,
áudio), grava a hora no arquivo `sinal.json` do ramo `sinal` (só a hora, sem
nenhum dado). As rotinas do Claude "Secretário geral" e "Respostas pelo grupo"
leem esse arquivo no primeiro passo e encerram na hora se não houver pedido
novo; assim a rodada vazia quase não gasta. Em grupo, só conta mensagem de
advogado dirigida ao sistema (verbo de ordem, código ou menção ao assistente).
Pedido de mensagem programada ao cliente ("quero agendar uma mensagem para…") também conta.
Teste manual: Actions › "Gravar sinal para o Claude (teste manual)" › Run workflow.

Grupo "Financeiro Escritório" (claude-grupo-18, desde 20/10/2026): qualquer mensagem
de advogado ali grava a hora em `financeiro.json` (mesmo ramo), que só a rotina
financeira lê. Assim a conversa do financeiro não acorda o Secretário nem as Respostas.

O porteiro também grava, a cada 5 minutos, o arquivo `despesas.json` no mesmo ramo
`sinal`: a lista de códigos de despesas e repasses já aprovados no grupo Financeiro
Escritório (ou, para os antigos, no AUTOMAÇÃO)
("✅ F7 despesa aprovada…") e ainda não lançados ("🧾 F7 de 19/10 lançada…"). Só
códigos, sem nenhum dado. A tarefa noturna do computador do escritório (22h) lê esse
arquivo e só abre o EasyJur no Chrome quando a lista não está vazia.

**Aviso da manhã no grupo do financeiro (desde 22/10/2026).** Nos dias úteis, a
partir das 8h, o porteiro manda uma vez ao grupo Financeiro Escritório a lista
"⏰ Pendências do financeiro — DD/MM" com: despesas aprovadas que nenhum lançamento
das 22h confirmou com 🧾 (separando as que já deviam ter entrado das aprovadas depois
das 22h da véspera) e rascunhos F parados há mais de 2 h sem resposta de advogado nem
decisão (✅/⏭️/🧾), dizendo o que falta. Sem pendência, não manda nada. Nasceu do caso
de 21/10: F4 ficou esperando a forma de pagamento sem ninguém lembrar, e F5/F6 ficaram
"aprovadas" no grupo enquanto o lançamento da noite avisava só o Dr. Lucas no privado.

## Consumo da API do EasyJur (cota mensal de 20.000 chamadas, plano lite; conferido em 03/12/2026)

- O despachante lê a Za.Ia a cada minuto, mas só chama o EasyJur quando precisa:
  ao montar uma oferta de horários, ao gravar uma reunião confirmada e, uma vez
  por hora (7h–19h), ao conferir atendimentos concluídos. Uso normal: ~40
  chamadas por dia.
- Trava de segurança: no máximo `EASYJUR_MAX_HORA` chamadas por hora (padrão 80,
  janela móvel) e `EASYJUR_MAX_PLANTAO` por plantão (padrão 250). Se estourar, ele
  avisa o Dr. Lucas no privado e espera só até a janela liberar; a leitura do WhatsApp
  continua e o que ficou pendente sai logo depois.
- Se a gravação de uma reunião confirmada falhar, ele avisa o Dr. Lucas no privado uma vez
  ("NÃO CONSEGUI GRAVAR A REUNIÃO") e não tenta de novo sozinho (antes ele repetia
  a cada minuto e gastava a cota).
- Cota mensal esgotada (erro 429): ele espera 60 minutos antes de tentar de novo.
- O resumo de cada rodada no log mostra `easyjur_no_plantao`, o total de
  chamadas feitas no plantão.

## Erros da automação vão só ao Dr. Lucas (desde 19/10/2026)

O Dr. Lucas é o responsável por corrigir os erros da automação. Por isso os avisos de
erro do despachante (EasyJur pausado, reunião que não deu para gravar) e os defeitos
encontrados pelo auditor vão só para o privado dele. Os grupos ficam como informe do
que acontece nos contatos da Za.Ia; o auditor manda no máximo 4 informes por dia.

## Regras de agenda (iguais às das rotinas)

- Dra. Danielle: seg–qui, só 10h30, 14h30, 15h30 e 16h30 (definido pela usuária em 26/10).
- Quem atende (26/10): Trabalhista e Previdenciário → Dra. Danielle; sem horário livre dela nos próximos
  5 dias úteis → Dr. Lucas. Família, VD e Criminal (e quem pediu a Dra. Fernanda) → Dra. Fernanda.
  Cível/Consumidor/Tributário → Dr. Lucas. Nunca se oferece horário fora da grade de quem atende.
- GRAVAR (26/10): não grava se o advogado já tem compromisso no horário; responde ⚠️ e pede outro horário.
- Dra. Fernanda: seg–qui, 09h30, 10h30, 14h30 e 15h30; dia com audiência fica bloqueado.
- Dr. Lucas: seg–qui, 10h30–16h30.
- Ninguém na sexta, fim de semana ou feriado do escritório. Mínimo de 3 horas
  de antecedência. Só compromissos reais ocupam; VIAGEM sem hora bloqueia o dia.

## Em alta da sexta (27/11/2026)
A tarefa `em-alta-da-sexta` (computador do escritório, segunda 8h20) pergunta no privado do Dr. Lucas se pode
produzir o post de sexta. Ele responde começando por **EA** (EA SIM, EA SIM AGENDA, EA RESERVA, EA GRAVO,
EA AJUSTE ..., EA NÃO). O porteiro grava só o código e a hora em `em_alta.json` (ramo `sinal`), confirma o
recebimento a ele e não acorda o Secretário. A sessão do computador espera esse arquivo e lê o texto pela Za.Ia.
Teste: `python teste_em_alta.py`.

## Story do dia (27/11/2026)

`story_do_dia.py` + `.github/workflows/story-do-dia.yml`: manda ao privado do Dr. Lucas uma ideia pronta de story
leve (o que gravar, texto na tela, sticker). Dias úteis 7h30, 14h e 19h; sábado e domingo 9h e 19h (Belém). Banco
de ideias fixo no código, rotação por data, sem IA. Para mudar ou acrescentar ideias, editar as listas MANHA,
TARDE, NOITE, FIM_DE_SEMANA e DATAS. Envio na hora: commit em `story-agora.txt`.

## Alma da Annie (`alma.py`, desde 28/11/2026)

Uma vez por dia, entre 20h e 22h de Belém, relê as conversas das últimas 24 horas em que alguém da equipe escreveu
depois da Annie (até 12 conversas, 30 mensagens cada, CPF/telefone/e-mail mascarados). Uma chamada ao Haiku compara o
que a Annie disse com o que a equipe fez e devolve até 5 regras gerais, sem nome nem detalhe do caso. A lista
numerada vai ao privado do Dr. Lucas ("🧠 Aprendizados da Annie"); sem correção no dia, nada é enviado.
`APRENDE 1` (ou `APRENDE 1 3`) no privado dele cria a FAQ na Za.Ia (categoria "Aprendizados"), com resposta marcada
`#id` para não repetir. Sugestão que fala de valor vem com alerta do Provimento 205. Vale 3 dias. O porteiro trata
o comando como resolvido pelo código (não acorda a IA). Ideia da skill "agente-atendimento-advocacia" da mentoria MAI.

## Guarda de envios, Não contatar e LGPD (desde 28/11/2026, aula MAI)
- `guarda_envio.py` fica dentro de `MCP.chamar`: toda mensagem a número de fora da equipe passa por ela.
  Quem chama marca o tipo com `_guarda=` ("ativo", "janela", "reuniao", "humano"); sem marca, agendamento é
  "ativo" e mensagem imediata só confere a lista. Puxada ("ativo") não sai para quem tem a etiqueta 🔕 Não contatar
  e respeita o teto (40/dia, 1 min entre elas, 8h-19h59 seg-sáb). Estado em `~/despachante/estado/teto.json`.
- `nao_contatar.py`: pedido claro para parar vira etiqueta + aviso ao advogado; a FAQ da Annie responde sem pergunta.
- Fechador: revisor do texto da IA (promessa, Pix, processo, valor, CPF, telefone); CPF e RG só no link do ZapSign.
- `lgpd_retencao.py`: dia 1, lista ao Dr. Lucas quem passou de 180 dias sem virar cliente (a Za.Ia não apaga pela API).
- `banco.py` + `vps/supabase/schema.sql`: banco privado no Supabase (projeto escritorio, São Paulo; RLS, só a chave
  secreta `sb_secret_`, que vai só no cabeçalho apikey). Ligado em 28/11 no VPS e na reserva do GitHub:
  - o teto mora na chave `teto` da tabela estado (arquivo do VPS e memória como reserva);
  - `plantao` recebe um batimento por dia (o Supabase grátis pausa com 7 dias parado);
  - `eventos` recebe teto_atingido, nao_contatar e proposta_segurada, sem dado de cliente;
  - `contatos` espelha a etiqueta Não contatar (telefone e id da Za.Ia).
  - Falha do banco nunca derruba o plantão: 8 s de espera e 10 min sem tentar.
  - O ramo "sinal" continua público de propósito: só horários, e as rotinas da nuvem leem ali.

## Cópia da Za.Ia no Supabase (`copia_zaia.py`, desde 28/11/2026, fase 1 da Za.Ia própria)
- Lê a Za.Ia e grava no Supabase: equipe, etiquetas, contatos (tabela `pessoas` no centro, telefone como chave),
  funis com etapas, cards e histórico, tarefas, roteiros e conhecimento (JSON inteiro), conversas e mensagens.
  Tabelas em `vps/supabase/copia_zaia.sql` (RLS ligado, sem políticas).
- Lê pelo MCP da Za.Ia (token `ZAIA_TOKEN`). A API REST `/api/v1` responde 403 "API não habilitada para este tenant".
- Só leitura: o `Leitor` recusa qualquer ferramenta fora de `LEITURAS`. 8 leituras/min (folga para o plantão); no 429 espera 1, 2 e 4 min.
- Incremental: mensagens só das conversas com `updatedAt` novo; histórico só dos cards alterados (`alteradosDesde`).
  Contatos, tarefas, cards, etiquetas e roteiros não têm data de alteração: a lista inteira é regravada (poucas leituras),
  e o que some da Za.Ia ganha `sumiu_em` (nada é apagado).
- Idempotente e retomável: tudo pelo id da Za.Ia; cada conversa e cada card ficam marcados quando terminam.
- CPF: nunca gravado. No texto vira `[CPF]`; na pessoa vira HMAC com `CPF_HMAC_CHAVE`. Sem a chave, a conversa fica
  com `cpf_pendente` e é relida quando a chave chegar ao VPS.
- Cron: 3h10 de Belém, até 25 min (o que faltar segue no dia seguinte). Registro de cada rodada (só números) em
  `copia_execucoes`. Relatório: `python vps/com_segredos.py copia_zaia.py --relatorio`.
- Testes: `python teste_copia_zaia.py` (só dados fictícios).

## Radar da reforma tributária (`radar_reforma.py`)

Dias úteis, 7h40 (Belém), no VPS. Lê fontes públicas (Comitê Gestor do IBS, Receita, Fazenda, AGU, Congresso, STF,
STJ, Diário Oficial, DJEN e imprensa jurídica), sem IA, e manda **só ao Dr. Lucas** o que ainda não foi mandado, dentro
da mensagem única da manhã. Sem novidade não manda nada; na segunda-feira confirma que está funcionando. Fonte com 3
falhas seguidas aparece no aviso. Ver sem enviar: `python radar_reforma.py --simular`.

## Funções novas do Secretário (23/12/2026, `secretario_extra.py`)
Tiradas dos pedidos que os advogados fizeram e ele não atendia. Consultas na hora: valores a receber e a pagar por período,
publicação com o texto, base de informações do escritório, tarefas da Za.Ia, mensagens programadas, ZapSign (assinado ou não,
modelos), documentos do cliente no Drive e leitura de PDF, foto e Word. Com o "sim": concluir ou mudar tarefa, cancelar mensagem
programada, guardar documentos na pasta do cliente e ensinar regra à Annie (só o Dr. Lucas). Sem cota no EasyJur, agenda e
prazos vêm da última cópia, com aviso. Trello (`trello.py`): ver, criar, mover, mudar e comentar cartão, com o "sim"; ligado em 23/12 com TRELLO_CHAVE e TRELLO_TOKEN, guardados só no VPS (para trocar: janela guardar-chave-trello.ps1, no computador do escritório, e renovar o plantão). Teste:
`python teste_secretario_extra.py`.

## Avisos só no aplicativo (fase 4, `app_desvio.py`, 23/12/2026)
Chave por advogado em `app_usuarios.avisos_em` (tela de conta do aplicativo; nasce em `whatsapp`). Em `app`, o aviso assinado como Annie vai só para `app_avisos`, e `ler_conversa` devolve WhatsApp + aplicativo. Na dúvida (banco fora, nenhum aparelho), sai no WhatsApp. Urgente sem abrir por 1 h vai ao WhatsApp uma vez (7h às 20h). Comparação diária às 19h (`app_itens`, tipo `conferencia`). `APP_DESVIO=0` desliga tudo. SQL: `vps/supabase/app_fase4.sql`. Teste: `teste_app_desvio.py`.

## Casos para decidir (`app_casos.py`, 23/12/2026)
Aba do aplicativo com o parecer que espera resposta e o contrato assinado que espera confirmação. O fechador continua dono da regra: `manter` publica em `app_itens` (tipo `caso`) o mesmo texto que foi ao grupo Firma 2026, e `decisao` faz o toque no aplicativo (`app_decisoes`) valer como o "OK V1234" do grupo. Decidido em um lugar, some do outro. A decisão leva a `base` (etapa + hora): a de uma etapa não vale na seguinte. "Pedir documento" é envio assinado (`app_envios`, ação `documento`, `app_ordens.py`). Notificação: `app_push.rodada_casos`, só a quantidade, das 7h às 20h. Sem decisão em 7 dias, o caso fica marcado e não some. `APP_CASOS=0` desliga. SQL: `vps/supabase/app_casos.sql`. Testes: `teste_app_casos.py`, `vps/supabase/teste_app_casos.sql`.

## Áudio de atendimento presencial (`transcrever_atendimentos.py`, 23/12/2026)
- **O que faz:** nos dias úteis, às 10h e às 15h de Belém, transcreve o áudio posto à mão em `Atendimento` ou `Reuniões` do cliente trabalhista e grava o .txt ao lado, antes das rodadas do Redator. Sem Claude e sem computador ligado.
- **Caminho:** ponte v15 (`audios_sem_texto`, `ler_audio`, `gravar_texto`) e o transcritor do VPS. Nada é apagado nem sobrescrito.
- **Limites:** 3 áudios por rodada, 50 MB por arquivo, 3 tentativas (na 3ª falha, avisa o Dr. Lucas uma vez).
- **Precisa no VPS:** `imageio-ffmpeg` no venv do despachante.
- **Testes:** `teste_transcrever_atendimentos.py` e `teste_ponte_atendimento.js`.
