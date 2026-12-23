/**
 * Ponte do despachante com o Google Agenda do escritório — Esteves Advocacia.
 *
 * Roda DENTRO da conta Google do escritório (script.google.com), publicado como
 * "App da Web". O despachante (GitHub) chama este endereço para criar a reunião
 * no Google Agenda, com link do Google Meet, e recebe o link de volta.
 *
 * Segurança: só responde a quem mandar a CHAVE gravada nas propriedades do
 * script (rode a função configurar() uma vez; ela cria a chave e mostra no
 * registro). Nenhuma senha do Google sai daqui.
 *
 * Chamada aberta: a sala do Meet nasce pela API do Google Meet já com acesso
 * ABERTO (quem tem o link entra sem pedir permissão) e é presa ao evento da
 * agenda. O Google não deixa abrir depois uma sala criada pela própria Agenda
 * (caso de 28/10). Se a API falhar, cai na sala normal da Agenda (aberta=false).
 * A API do Meet precisa estar ativada no projeto do Google Cloud ligado ao
 * script ("Ponte Agenda Escritorio", criado em 28/10).
 */

var CALENDARIO = 'primary';  // agenda principal da conta que instala o script
var FUSO = 'America/Belem';

function configurar() {
  var props = PropertiesService.getScriptProperties();
  var chave = props.getProperty('CHAVE');
  if (!chave) {
    chave = Utilities.getUuid().replace(/-/g, '') + Utilities.getUuid().replace(/-/g, '');
    props.setProperty('CHAVE', chave);
  }
  Logger.log('Copie esta chave para o segredo GOOGLE_AGENDA_CHAVE do GitHub: ' + chave);
  // Força a autorização de todas as permissões na primeira execução.
  CalendarApp.getDefaultCalendar();
  UrlFetchApp.getRequest('https://meet.googleapis.com/v2/spaces');
}

/**
 * Versão 12 (04/12/2026, D85): o Redator trabalhista roda na nuvem do Claude e não consegue subir arquivo binário
 * pelo conector do Drive. Ele manda o DOCX e o PDF do Revisor para cá. Chave PRÓPRIA (CHAVE_UPLOAD), que só vale para
 * subir_arquivo e só grava dentro de uma pasta "RT - rascunho" de cliente em Processos. Rode configurarUpload() uma
 * vez e copie a chave mostrada para a variável PONTE_CHAVE_UPLOAD do ambiente da nuvem (nunca para o chat).
 */
function configurarUpload() {
  var props = PropertiesService.getScriptProperties();
  var chave = props.getProperty('CHAVE_UPLOAD');
  if (!chave) {
    chave = Utilities.getUuid().replace(/-/g, '') + Utilities.getUuid().replace(/-/g, '');
    props.setProperty('CHAVE_UPLOAD', chave);
  }
  Logger.log('Copie esta chave para PONTE_CHAVE_UPLOAD no ambiente da nuvem do Claude: ' + chave);
}

var PASTA_RASCUNHO = 'RT - rascunho';
var LIMITE_UPLOAD = 25 * 1024 * 1024;

/** subir_arquivo {pasta_id, nome, mime, base64}: cria o arquivo na pasta "RT - rascunho" de um cliente. Se já houver
 * um arquivo com o mesmo nome, o antigo fica, renomeado "(anterior DD-MM HHmm)"; nada vai para a lixeira. */
function subirArquivo(p) {
  var pasta = DriveApp.getFolderById(String(p.pasta_id || ''));
  if (pasta.getName() !== PASTA_RASCUNHO || !dentroDeProcessos(pasta)) {
    return { ok: false, erro: 'só sobe para "RT - rascunho" dentro de uma pasta de cliente em Processos' };
  }
  var nome = String(p.nome || '').trim();
  if (!nome || nome.length > 200 || /[\\\/]/.test(nome)) return { ok: false, erro: 'nome inválido' };
  var dados = Utilities.base64Decode(String(p.base64 || ''));
  if (!dados.length || dados.length > LIMITE_UPLOAD) return { ok: false, erro: 'tamanho inválido' };
  var quando = Utilities.formatDate(new Date(), FUSO, 'dd-MM HHmm'), antigos = pasta.getFilesByName(nome);
  while (antigos.hasNext()) {
    var a = antigos.next();
    if (!a.isTrashed()) a.setName(nome.replace(/(\.[^.]+)?$/, ' (anterior ' + quando + ')$1'));
  }
  var arq = pasta.createFile(Utilities.newBlob(dados, String(p.mime || 'application/octet-stream'), nome));
  return { ok: true, id: arq.getId(), url: arq.getUrl(), tamanho: dados.length };
}

/** Teste à mão no editor: cria uma sala e mostra se ela nasceu aberta. */
function testarSalaAberta() {
  var sala = criarSalaAberta();
  Logger.log(sala ? 'sala ' + sala.meetingUri + ' com acesso ' + sala.config.accessType : 'a API do Meet recusou');
}

function doPost(e) {
  try {
    var p = JSON.parse(e.postData.contents);
    if (p.acao === 'subir_arquivo') {   // versão 12 (04/12, D85): chave PRÓPRIA, só esta ação
      var cu = PropertiesService.getScriptProperties().getProperty('CHAVE_UPLOAD');
      if (!cu || p.chave !== cu) return saida({ ok: false, erro: 'chave inválida' });
      return saida(subirArquivo(p));
    }
    if (p.chave !== PropertiesService.getScriptProperties().getProperty('CHAVE')) {
      return saida({ ok: false, erro: 'chave inválida' });
    }
    if (p.acao === 'criar') return saida(criar(p));
    if (p.acao === 'buscar') return saida(buscar(p));
    if (p.acao === 'procurar_pasta') return saida({ ok: true, candidatos: procurarPasta(p.nome, p.area) });
    if (p.acao === 'guardar') return saida(guardar(p));
    if (p.acao === 'listar_docs') return saida(listarDocs(p));
    if (p.acao === 'conferir') return saida(conferir(p));
    if (p.acao === 'arquivos_desde') return saida(arquivosDesde(p));   // versão 3 (03/12): confirmação de protocolo
    if (p.acao === 'juntar') return saida(juntarPastas(p));                 // versão 5 (03/12): pasta do cliente
    if (p.acao === 'renomear') return saida(renomear(p));
    if (p.acao === 'descartar') return saida(descartar(p));
    if (p.acao === 'marcar_telefone') return saida(marcarTelefone(p));  // versão 6 (04/12): telefone na pasta
    if (p.acao === 'pasta_do_telefone') return saida(pastaDoTelefone(p));
    if (p.acao === 'resgatar') return saida(resgatar(p));              // versão 8 (04/12): resgate de Mídias
    if (p.acao === 'ver_midia') return saida(verMidia(p));
    if (p.acao === 'limpar_escritorio') return saida(limparEscritorio(p));   // versão 10 (04/12)
    if (p.acao === 'espelhar') return saida(espelhar(p));            // versão 13 (04/12): agenda do advogado
    if (p.acao === 'midia_da_mensagem') return saida(midiaDaMensagem(p));   // versão 14 (04/12): encaminhar mídia
    if (p.acao === 'audios_sem_texto') return saida(audiosSemTexto(p));    // versão 15 (23/12): atendimento presencial
    if (p.acao === 'ler_audio') return saida(lerAudio(p));
    if (p.acao === 'gravar_texto') return saida(gravarTexto(p));
    if (p.acao === 'pecas_ler') return saida(pecasLer(p));                 // versão 16 (23/12): painel Criador de peças
    if (p.acao === 'pecas_fila') return saida(pecasFila());
    if (p.acao === 'teste') return saida({ ok: true, calendario: CALENDARIO, versao: VERSAO });
    return saida({ ok: false, erro: 'ação desconhecida' });
  } catch (err) {
    return saida({ ok: false, erro: String(err).slice(0, 300) });
  }
}

function saida(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

/** Procura evento já existente no dia com o nome do lead no título (evita duplicar). */
function buscar(p) {
  var inicioDia = new Date(p.dia + 'T00:00:00-03:00');
  var fimDia = new Date(p.dia + 'T23:59:59-03:00');
  var itens = Calendar.Events.list(CALENDARIO, {
    timeMin: inicioDia.toISOString(), timeMax: fimDia.toISOString(), singleEvents: true, q: p.nome
  }).items || [];
  var achados = itens.filter(function (ev) { return ev.status !== 'cancelled'; }).map(function (ev) {
    var local = ev.location || '';
    return { id: ev.id, titulo: ev.summary, inicio: ev.start.dateTime,
             link: ev.hangoutLink || (local.indexOf('meet.google.com') >= 0 ? local : '') };
  });
  return { ok: true, eventos: achados };
}

/** Cria a reunião com Meet; convida o advogado (se vier e-mail); tenta abrir a sala. */
function criar(p) {
  var existentes = buscar({ dia: p.inicio.slice(0, 10), nome: p.nome }).eventos.filter(function (ev) {
    return ev.inicio && ev.inicio.slice(11, 16) === p.inicio.slice(11, 16);
  });
  if (existentes.length) {
    return { ok: true, id: existentes[0].id, link: existentes[0].link, ja_existia: true, aberta: null };
  }
  var evento = {
    summary: p.titulo,
    description: p.descricao || '',
    location: 'Online',
    start: { dateTime: p.inicio, timeZone: FUSO },
    end: { dateTime: p.fim, timeZone: FUSO },
    reminders: { useDefault: false, overrides: [
      { method: 'popup', minutes: 1440 }, { method: 'popup', minutes: 60 }, { method: 'email', minutes: 60 }
    ] },
    conferenceData: { createRequest: { requestId: Utilities.getUuid(),
                                       conferenceSolutionKey: { type: 'hangoutsMeet' } } }
  };
  if (p.convidado) evento.attendees = [{ email: p.convidado }];
  var sala = criarSalaAberta();
  var criado = null;
  if (sala) {
    evento.location = sala.meetingUri;
    evento.conferenceData = { conferenceId: sala.meetingCode, conferenceSolution: { key: { type: 'hangoutsMeet' } },
                              entryPoints: [{ entryPointType: 'video', uri: sala.meetingUri,
                                              label: sala.meetingUri.replace('https://', '') }] };
    try {
      criado = Calendar.Events.insert(evento, CALENDARIO, { conferenceDataVersion: 1, sendUpdates: 'all' });
    } catch (err) {  // a Agenda recusou prender a sala: o link vai só no local do evento
      delete evento.conferenceData;
      criado = Calendar.Events.insert(evento, CALENDARIO, { sendUpdates: 'all' });
    }
    return { ok: true, id: criado.id, link: sala.meetingUri, ja_existia: false, aberta: true };
  }
  criado = Calendar.Events.insert(evento, CALENDARIO, { conferenceDataVersion: 1, sendUpdates: 'all' });
  var link = criado.hangoutLink || '';
  for (var i = 0; !link && i < 5; i++) {  // o Meet às vezes leva alguns segundos para ficar pronto
    Utilities.sleep(1500);
    criado = Calendar.Events.get(CALENDARIO, criado.id);
    link = criado.hangoutLink || '';
  }
  return { ok: true, id: criado.id, link: link, ja_existia: false, aberta: abrirSala(link) };
}

/**
 * Versão 13 (04/12/2026, aprovado pelo Dr. Lucas): compromisso que o Secretário grava no EasyJur também aparece no
 * Google Agenda do advogado que pediu (agenda_advogado.py). {calendario, marca, op: criar|mover|cancelar,
 * modo: auto|direto|convite, titulo, inicio, fim, local, descricao}.
 * direto = grava na agenda do advogado (ela precisa estar compartilhada com esta conta com "Fazer alterações nos
 * eventos"); convite = grava na agenda do escritório com o advogado convidado; auto = direto e, sem permissão, convite.
 * A marca (ej<nº da agenda do EasyJur>) fica nas propriedades privadas do evento: não duplica e acha para mover/cancelar.
 */
function espelhar(p) {
  var alvo = String(p.calendario || '').trim().toLowerCase();
  var marca = String(p.marca || '').trim();
  if (!/^[^@\s]+@[^@\s]+\.[a-z]{2,}$/.test(alvo)) return { ok: false, erro: 'agenda inválida' };
  if (!/^[a-z0-9_-]{2,60}$/i.test(marca)) return { ok: false, erro: 'marca inválida' };
  var modo = ['direto', 'convite'].indexOf(p.modo) >= 0 ? p.modo : 'auto';
  var op = p.op || 'criar';
  var achado = acharEspelho(alvo, marca);
  if (op === 'cancelar') {
    if (!achado) return { ok: true, feito: 'nada' };
    Calendar.Events.remove(achado.cal, achado.ev.id, { sendUpdates: achado.cal === alvo ? 'none' : 'all' });
    return { ok: true, feito: 'cancelado', modo: achado.cal === alvo ? 'direto' : 'convite' };
  }
  var quando = { start: { dateTime: p.inicio, timeZone: FUSO }, end: { dateTime: p.fim, timeZone: FUSO } };
  if (op === 'mover') {
    if (!achado) return { ok: true, feito: 'nada' };
    Calendar.Events.patch(quando, achado.cal, achado.ev.id, { sendUpdates: achado.cal === alvo ? 'none' : 'all' });
    return { ok: true, feito: 'movido', modo: achado.cal === alvo ? 'direto' : 'convite' };
  }
  if (achado) return { ok: true, feito: 'ja_existia', id: achado.ev.id, modo: achado.cal === alvo ? 'direto' : 'convite' };
  var evento = {
    summary: String(p.titulo || 'Compromisso').slice(0, 200), description: String(p.descricao || '').slice(0, 2000),
    location: String(p.local || '').slice(0, 300), start: quando.start, end: quando.end,
    extendedProperties: { private: { espelho: marca, origem: 'secretario' } }
  };
  if (modo !== 'convite') {
    try {
      var direto = Calendar.Events.insert(evento, alvo, { sendUpdates: 'none' });
      return { ok: true, feito: 'criado', modo: 'direto', id: direto.id };
    } catch (err) {
      if (modo === 'direto') return { ok: false, erro: 'sem permissão na agenda do advogado: ' + String(err).slice(0, 150) };
    }
  }
  evento.attendees = [{ email: alvo }];
  evento.guestsCanModify = true;
  var convite = Calendar.Events.insert(evento, CALENDARIO, { sendUpdates: 'all' });
  return { ok: true, feito: 'criado', modo: 'convite', id: convite.id };
}

/** Evento com a marca: primeiro na agenda do advogado (se esta conta enxerga), depois na do escritório. */
function acharEspelho(alvo, marca) {
  var lugares = [alvo, CALENDARIO];
  for (var i = 0; i < lugares.length; i++) {
    try {
      var itens = Calendar.Events.list(lugares[i], { privateExtendedProperty: 'espelho=' + marca, maxResults: 5 }).items || [];
      itens = itens.filter(function (ev) { return ev.status !== 'cancelled'; });
      if (itens.length) return { cal: lugares[i], ev: itens[0] };
    } catch (err) { /* agenda não compartilhada com esta conta: procura na próxima */ }
  }
  return null;
}

/** Cria a sala pela API do Meet já ABERTA. Devolve a sala ({meetingUri, meetingCode, config}) ou null. */
function criarSalaAberta() {
  try {
    var r = UrlFetchApp.fetch('https://meet.googleapis.com/v2/spaces', {
      method: 'post', contentType: 'application/json', muteHttpExceptions: true,
      headers: { Authorization: 'Bearer ' + ScriptApp.getOAuthToken() },
      payload: JSON.stringify({ config: { accessType: 'OPEN' } })
    });
    if (r.getResponseCode() !== 200) {
      Logger.log('Meet recusou a sala: ' + r.getResponseCode() + ' ' + r.getContentText().slice(0, 300));
      return null;
    }
    var sala = JSON.parse(r.getContentText());
    return sala.meetingUri && sala.config && sala.config.accessType === 'OPEN' ? sala : null;
  } catch (err) {
    Logger.log('Meet falhou: ' + String(err).slice(0, 300));
    return null;
  }
}

/**
 * Limpeza da pasta "Mídias - Whatsapp" (pedido da usuária, 29/10): a integração do Drive da Za.Ia salva TODA mídia
 * que chega no WhatsApp, numa subpasta por telefone. A rotina Pós-reunião move os arquivos de cliente para
 * Processos › Área › Nome; o que sobra aqui há mais de DIAS_MIDIAS dias vai para a LIXEIRA (o Google guarda 30 dias).
 * A folga cobre documento mandado antes da assinatura, que a rotina só move depois. Pastas de cliente nunca são tocadas.
 * Desde 28/11 só o ÁUDIO sai em 7 dias; foto, PDF e vídeo ficam 30 dias (documento de cliente foi parar na lixeira
 * enquanto esperava resposta; agora o despachante guarda sozinho, e a folga cobre falha da ponte).
 * Versão 7 (04/12, Dr. Lucas): o áudio ENCAMINHADO (prova) vai para a pasta do cliente com os documentos; o áudio
 * gravado pelo próprio cliente (fala dele com o escritório, já transcrito na Za.Ia) fica aqui e sai em 30 dias (era 7,
 * e prova encaminhada por lead que ainda não era cliente se perdia). Mídia de GRUPO (pasta com o número do grupo,
 * 18 dígitos, não telefone) não interessa: vai para a lixeira na limpeza seguinte, de qualquer idade.
 */
var VERSAO = 16;
var PASTA_MIDIAS = '1x8EkMbdFFHt8Bl4uF-QRHxi8t9jfbYH8';
var DIAS_MIDIAS = 30;
var DIAS_DOCS = 30;

function limparMidias() {
  var limite = new Date(Date.now() - DIAS_MIDIAS * 864e5);
  var limiteDocs = new Date(Date.now() - DIAS_DOCS * 864e5);
  var raiz = DriveApp.getFolderById(PASTA_MIDIAS);
  var pastas = [raiz], n = 0;
  var subs = raiz.getFolders();
  while (subs.hasNext()) pastas.push(subs.next());
  var grupo = 0;
  pastas.forEach(function (pasta) {
    var arqs = pasta.getFiles();
    var deGrupo = pasta !== raiz && ehGrupo(pasta.getName());
    while (arqs.hasNext()) {
      var a = arqs.next();
      if (deGrupo) { a.setTrashed(true); grupo++; continue; }
      // Desde 03/12 (Dr. Lucas: documento de cliente nunca pode ser apagado) só o ÁUDIO vai para a lixeira.
      // Foto, PDF e vídeo ficam aqui até o despachante guardar na pasta do cliente. DIAS_DOCS não é mais usado.
      var audio = /^audio\//.test(a.getMimeType());
      if (audio && a.getDateCreated() < limite) { a.setTrashed(true); n++; }
    }
  });
  Logger.log(n + ' áudio(s) com mais de ' + DIAS_MIDIAS + ' dias e ' + grupo +
             ' arquivo(s) de grupo foram para a lixeira (documento de cliente nunca sai daqui)');
  return { ok: true, audios: n, grupo: grupo };
}

/** Pasta de grupo em "Mídias - Whatsapp": o número do grupo (120363…, 15+ dígitos) ou "@g.us"; telefone tem 10 a 13. */
function ehGrupo(nome) {
  nome = String(nome || '');
  return /@g\.us/.test(nome) || /^\d{15,}$/.test(nome.trim());
}

/**
 * Quais áudios são prova (v7). O despachante manda a hora de cada áudio da conversa: `audios` = encaminhados
 * (contentType AUDIO na Za.Ia) e `ptts` = gravados pelo cliente. Os arquivos de áudio e as mensagens são casados em
 * ordem de tempo (o arquivo chega ao Drive segundos depois da mensagem). Só o arquivo casado com áudio encaminhado
 * é prova; o que não casar com nada fica em Mídias (melhor não mover do que mover errado).
 */
function audiosDeProva(arquivos, audios, ptts) {
  var marca = casar(arquivos, [[audios, 'prova'], [ptts, 'fica']], 600e3), prova = {};
  Object.keys(marca).forEach(function (id) { if (marca[id] === 'prova') prova[id] = true; });
  return prova;
}

/** Casa cada mensagem (em ordem de tempo) com o 1º arquivo ainda livre que chegou entre 15 s antes e `janela` ms
 * depois dela. grupos = [[lista de horas, marca], ...]. Devolve {id do arquivo: marca}. */
/** Na dúvida fica: arquivo marcado como do escritório volta a ser do cliente se houver mídia do cliente
 *  na mesma janela (o print do escritório pode nem estar na pasta e "roubar" o do cliente). v11, 04/12. */
function naDuvidaCliente(quem, arquivos, cli, janela) {
  var ts = (cli || []).map(function (t) { return new Date(t).getTime(); });
  arquivos.forEach(function (a) {
    if (quem[a.id] !== 'escritorio') return;
    if (ts.some(function (c) { return a.t >= c - 15e3 && a.t <= c + janela; })) quem[a.id] = 'cliente';
  });
  return quem;
}

function casar(arquivos, grupos, janela) {
  var msgs = [];
  grupos.forEach(function (g) {
    (g[0] || []).forEach(function (t) { msgs.push({ t: new Date(t).getTime(), marca: g[1] }); });
  });
  msgs.sort(function (a, b) { return a.t - b.t; });
  var arqs = arquivos.slice().sort(function (a, b) { return a.t - b.t; }), usados = {}, marca = {};
  msgs.forEach(function (m) {
    for (var i = 0; i < arqs.length; i++) {
      if (usados[i] || arqs[i].t < m.t - 15e3) continue;
      if (arqs[i].t > m.t + janela) break;
      usados[i] = true;
      marca[arqs[i].id] = m.marca;
      break;
    }
  });
  return marca;
}

/** Rode uma vez no editor: agenda limparMidias todo dia às 21h (depois da última rodada da Pós-reunião). */
function instalarLimpeza() {
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'limparMidias') ScriptApp.deleteTrigger(t);
  });
  ScriptApp.newTrigger('limparMidias').timeBased().everyDays(1).atHour(21).inTimezone(FUSO).create();
  limparMidias();
}

/**
 * Arquivos do cliente para a pasta dele (pedido da usuária, 12/11): o despachante manda o nome do contato
 * (já limpo, só palavras do nome) e o telefone; a ponte acha a pasta Processos › ÁREA › Nome e move para
 * "Docs de Prova" os arquivos daquele telefone em "Mídias - Whatsapp" criados na janela [de, ate].
 * Pasta nova só quando o despachante pede (criar=true: documentos pedidos depois da reunião).
 */
var PASTA_PROCESSOS = '12fAiFgU-TracmvfpMvoDGJ6QVqqMOiBw';
var DOCS = 'Docs de Prova';

function normal(s) {
  return String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
    .replace(/\s+-\s+.*$/, '').replace(/[^a-z0-9 ]/g, ' ').replace(/\s+/g, ' ').trim();
}

function areas(area) {
  var lista = [], it = DriveApp.getFolderById(PASTA_PROCESSOS).getFolders();
  while (it.hasNext()) {
    var f = it.next();
    if (!area || normal(f.getName()) === normal(area)) lista.push(f);
  }
  return lista;
}

/**
 * Pastas de cliente cujo nome tem TODAS as palavras do nome do contato (mínimo 2 palavras), em Processos › Área ›
 * Nome ou um nível abaixo (Processos › Área › Família › Nome: cliente dentro da pasta de um parente, 23/11).
 * Usa a busca do Drive pela palavra mais longa e confere se a pasta está mesmo dentro de Processos.
 */
var FORA_DA_BUSCA = ['docs de prova', 'a conferir'];

function procurarPasta(nome, area) {
  var palavras = normal(nome).split(' ').filter(function (w) { return w.length > 1; });
  if (palavras.length < 2) return [];
  var bate = function (f) {
    var nf = normal(f.getName()), tem = ' ' + nf + ' ';
    return FORA_DA_BUSCA.indexOf(nf) < 0 && palavras.every(function (w) { return tem.indexOf(' ' + w + ' ') >= 0; });
  };
  var achados = [], vistos = {};
  // 1) Processos › Área › Nome, pasta por pasta (não depende da busca do Drive, que pode tropeçar em acento)
  areas(area).forEach(function (a) {
    var it = a.getFolders();
    while (it.hasNext()) {
      var f = it.next();
      if (!bate(f)) continue;
      vistos[f.getId()] = true;
      achados.push({ id: f.getId(), caminho: 'Processos › ' + a.getName() + ' › ' + f.getName(), area: a.getName(),
                     nivel: 1, modificado: f.getLastUpdated().toISOString() });
    }
  });
  // 2) um nível abaixo, pela busca do Drive com as palavras mais longas
  var chaves = palavras.filter(function (w) { return w.length > 3; })
    .sort(function (a, b) { return b.length - a.length; }).slice(0, 2);
  chaves.forEach(function (chave) { maisFundo(chave, bate, area, vistos, achados); });
  return achados;
}

function maisFundo(chave, bate, area, vistos, achados) {
  var it = DriveApp.searchFolders('title contains "' + chave.replace(/"/g, '') + '" and trashed = false');
  while (it.hasNext()) {
    var f = it.next();
    if (vistos[f.getId()] || !bate(f)) continue;
    vistos[f.getId()] = true;
    var cadeia = [f.getName()], pai = f, dentro = false;
    for (var nivel = 0; nivel < 3 && !dentro; nivel++) {
      var pais = pai.getParents();
      if (!pais.hasNext()) break;
      pai = pais.next();
      if (pai.getId() === PASTA_PROCESSOS) dentro = true; else cadeia.unshift(pai.getName());
    }
    if (!dentro || cadeia.length < 2) continue;              // fora de Processos, ou é a própria pasta da área
    if (area && normal(cadeia[0]) !== normal(area)) continue;
    achados.push({ id: f.getId(), caminho: 'Processos › ' + cadeia.join(' › '), area: cadeia[0],
                   nivel: cadeia.length - 1, modificado: f.getLastUpdated().toISOString() });
  }
  return achados;
}

function subpasta(pai, nome) {
  var it = pai.getFolders();
  while (it.hasNext()) {
    var f = it.next();
    if (normal(f.getName()) === normal(nome)) return f;
  }
  return pai.createFolder(nome);
}

function guardar(p) {
  // pasta_id: o despachante já escolheu a pasta (desde 28/11 ele decide sozinho, sem esperar o advogado)
  var cand = p.pasta_id ? [{ id: p.pasta_id, caminho: p.caminho || '' }]
    : procurarPasta(p.nome, p.criar ? '' : p.area);  // antes de criar, procura em todas as áreas
  var alvo = null, caminho = '';
  if (p.escolha && cand[p.escolha - 1]) cand = [cand[p.escolha - 1]];
  if (cand.length > 1) return { ok: true, status: 'varias', candidatos: cand };
  if (cand.length === 1) {
    alvo = DriveApp.getFolderById(cand[0].id);
    caminho = cand[0].caminho;
  } else if (p.criar && p.area && p.nome_pasta) {
    var a = areas(p.area);
    if (!a.length) return { ok: true, status: 'sem_area' };
    alvo = a[0].createFolder(p.nome_pasta);
    caminho = 'Processos › ' + a[0].getName() + ' › ' + p.nome_pasta;
  } else {
    return { ok: true, status: 'nenhuma' };
  }
  var de = new Date(p.de), ate = new Date(p.ate), n = 0, movidos = [];
  var pastas = DriveApp.getFolderById(PASTA_MIDIAS).getFoldersByName(String(p.tel));
  var docs = null, achados = [];
  while (pastas.hasNext()) {
    var arqs = pastas.next().getFiles();
    while (arqs.hasNext()) {
      var arq = arqs.next(), criado = arq.getDateCreated();
      if (criado >= de && criado <= ate) achados.push(arq);
    }
  }
  // v7: áudio só quando o despachante diz quais são encaminhados (prova); sem a lista, nenhum áudio (como antes)
  var sons = achados.filter(function (a) { return /^audio\//.test(a.getMimeType()); })
    .map(function (a) { return { id: a.getId(), t: a.getDateCreated().getTime() }; });
  var prova = p.audios ? audiosDeProva(sons, p.audios, p.ptts) : {};
  // v9 (04/12, Dr. Lucas): o que o ESCRITÓRIO mandou ao cliente (comprovante de Pix, foto, documento) não vai para a
  // pasta e vai para a lixeira. O arquivo é casado com a mensagem pela hora; o que não casar vai para a pasta.
  var outros = achados.filter(function (a) { return !/^audio\//.test(a.getMimeType()); })
    .map(function (a) { return { id: a.getId(), t: a.getDateCreated().getTime() }; });
  var quem = p.docs_esc ? naDuvidaCliente(casar(outros, [[p.docs_cli, 'cliente'], [p.docs_esc, 'escritorio']], 120e3), outros, p.docs_cli, 120e3) : {};
  var doEscritorio = [];
  for (var k = 0; k < achados.length; k++) {
    var arq = achados[k];
    if (/^audio\//.test(arq.getMimeType()) && !prova[arq.getId()]) continue;
    if (quem[arq.getId()] === 'escritorio') {
      arq.setTrashed(true);
      doEscritorio.push({ id: arq.getId(), nome: arq.getName() });
      continue;
    }
    if (!docs) docs = subpasta(alvo, DOCS);
    arq.moveTo(docs);
    movidos.push({ id: arq.getId(), nome: arq.getName() });
    n++;
  }
  return { ok: true, status: 'movido', caminho: caminho + ' › ' + DOCS, n: n, criada: !cand.length,
           pasta_id: alvo.getId(), arquivos: movidos, do_escritorio: doEscritorio };
}

/** Arquivos de Docs de Prova da pasta do cliente (para o revisor), sem os que já estão em "A conferir". */
var CONFERIR = 'A conferir';

function listarDocs(p) {
  var pasta = DriveApp.getFolderById(p.pasta_id), docs = pasta.getFoldersByName(DOCS), lista = [];
  if (docs.hasNext()) {
    var arqs = docs.next().getFiles();
    while (arqs.hasNext()) {
      var a = arqs.next();
      lista.push({ id: a.getId(), nome: a.getName(), criado: a.getDateCreated().toISOString(),
                   tipo: a.getMimeType() });
    }
  }
  return { ok: true, nome_pasta: pasta.getName(), arquivos: lista };
}

/** Revisor: põe os arquivos em dúvida em Docs de Prova › A conferir, com o motivo na descrição do arquivo. */
function conferir(p) {
  var docs = subpasta(DriveApp.getFolderById(p.pasta_id), DOCS), destino = subpasta(docs, CONFERIR), n = 0;
  (p.itens || []).forEach(function (it) {
    var a = DriveApp.getFileById(it.id);
    a.setDescription(String(it.motivo || '').slice(0, 900));
    a.moveTo(destino);
    n++;
  });
  return { ok: true, n: n };
}

/**
 * Versão 3 (03/12/2026), confirmação de protocolo da controladoria: arquivos criados ou editados desde `desde` nas
 * pastas do cliente (Processos › Área › Nome, achadas pelo nome como em procurarPasta), em qualquer subpasta até 3
 * níveis, fora de "Docs de Prova" (lá ficam os documentos que o cliente manda, não as peças). Só nomes e datas.
 */
function arquivosDesde(p) {
  var desde = new Date(p.desde), achou = pastasDoCliente(p.nome), pastas = achou.pastas, arquivos = [];
  var varrer = function (pasta, nivel) {
    var arqs = pasta.getFiles();
    while (arqs.hasNext() && arquivos.length < 200) {
      var a = arqs.next(), criado = a.getDateCreated(), mexido = a.getLastUpdated();
      if (criado >= desde || mexido >= desde) {
        arquivos.push({ nome: a.getName(), criado: criado.toISOString(), mexido: mexido.toISOString() });
      }
    }
    if (nivel >= 3) return;
    var subs = pasta.getFolders();
    while (subs.hasNext()) {
      var s = subs.next();
      if (normal(s.getName()) !== normal(DOCS)) varrer(s, nivel + 1);
    }
  };
  pastas.forEach(function (c) { varrer(DriveApp.getFolderById(c.id), 1); });
  return { ok: true, pastas: pastas.length, como: achou.como, arquivos: arquivos };
}

/**
 * Versão 4 (03/12/2026): a pasta do cliente com a busca tolerante do Painel de Gestão (painel.gs). 1º a busca de
 * sempre (todas as palavras do nome); sem pasta, o catálogo de pastas de cliente (Processos › Área › Cliente e
 * OC PARAUAPEBAS DIRETO 2 › CLIENTES… › Cliente, guardado 6 h no cache): (a) todas as palavras de uma parte do
 * nome da pasta ("Fulano x EMPRESA" tem duas partes; sufixo " - FERNANDA" fora) estão no nome do EasyJur; parte de
 * uma palavra só vale com 6 letras ou mais; (b) senão, pasta que começa pelo 1º nome e tem mais uma palavra do nome;
 * empate em (b) = nenhuma (melhor sem pasta do que pasta errada).
 */
var PASTA_OC = '1jqVqavdpzNcFqCORzqfJCX1LY7Nm7mGS';
var VAZIAS = { de: 1, da: 1, do: 1, dos: 1, das: 1, e: 1, ltda: 1, sa: 1, me: 1, epp: 1, eireli: 1, cia: 1 };

function palavras(s) {
  return String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
    .replace(/[^a-z0-9 ]/g, ' ').split(' ').filter(function (w) { return w.length > 1 && !VAZIAS[w]; });
}

function partesDaPasta(nome) {
  return String(nome).replace(/\s+-\s+.*$/, '').split(/\s+x\s+/i).map(palavras)
    .filter(function (p) { return p.length; });
}

function catalogoPastas() {
  var cache = CacheService.getScriptCache(), guardado = cache.get('catalogo_pastas');
  if (guardado) return JSON.parse(guardado);
  var lista = [];
  var juntar = function (raiz, filtro, prefixo) {
    var areas = DriveApp.getFolderById(raiz).getFolders();
    while (areas.hasNext()) {
      var a = areas.next();
      if (filtro && !filtro.test(a.getName())) continue;
      var cs = a.getFolders();
      while (cs.hasNext()) {
        var c = cs.next();
        lista.push([c.getId(), c.getName(), prefixo + a.getName()]);
      }
    }
  };
  juntar(PASTA_PROCESSOS, null, 'Processos › ');
  try { juntar(PASTA_OC, /CLIENTES/i, 'OC › '); } catch (e) { /* sem acesso à pasta OC: segue só com Processos */ }
  var texto = JSON.stringify(lista);
  if (texto.length < 95000) cache.put('catalogo_pastas', texto, 21600);
  return lista;
}

function acharNoCatalogo(nome) {
  var w = palavras(nome), alvo = {};
  w.forEach(function (x) { alvo[x] = 1; });
  var cat = catalogoPastas(), melhor = null, nota = 0;
  cat.forEach(function (c) {
    partesDaPasta(c[1]).forEach(function (parte) {
      if (parte.length === 1 && parte[0].length < 6) return;
      if (parte.length > nota && parte.every(function (x) { return alvo[x]; })) { melhor = c; nota = parte.length; }
    });
  });
  if (melhor) return { c: melhor, como: 'partes do nome' };
  if (w.length < 2) return null;
  var empate = false;
  nota = 0;
  cat.forEach(function (c) {
    partesDaPasta(c[1]).forEach(function (parte) {
      if (parte[0] !== w[0]) return;
      var comum = parte.filter(function (x) { return alvo[x]; }).length;
      if (comum < 2) return;
      if (comum > nota) { melhor = c; nota = comum; empate = false; } else if (comum === nota && melhor !== c) empate = true;
    });
  });
  return melhor && !empate ? { c: melhor, como: 'nome e sobrenome' } : null;
}

function pastasDoCliente(nome) {
  var achadas = procurarPasta(nome, '');
  if (achadas.length) return { pastas: achadas, como: 'nome completo' };
  var r = acharNoCatalogo(nome);
  if (!r) return { pastas: [], como: '' };
  return { pastas: [{ id: r.c[0], caminho: r.c[2] + ' › ' + r.c[1] }], como: r.como };
}

/** Reserva: tenta abrir uma sala já existente (o Google só deixa nas salas criadas pela API). */
function abrirSala(link) {
  if (!link) return false;
  var codigo = link.split('/').pop();
  try {
    var r = UrlFetchApp.fetch('https://meet.googleapis.com/v2/spaces/' + codigo + '?updateMask=config.accessType', {
      method: 'patch', contentType: 'application/json', muteHttpExceptions: true,
      headers: { Authorization: 'Bearer ' + ScriptApp.getOAuthToken() },
      payload: JSON.stringify({ config: { accessType: 'OPEN' } })
    });
    return r.getResponseCode() === 200;
  } catch (err) {
    return false;
  }
}

/** Teste à mão no editor: cria um evento de teste amanhã às 23h, mostra o link e apaga o evento. */
function testarCriarEvento() {
  var amanha = Utilities.formatDate(new Date(Date.now() + 86400000), FUSO, 'yyyy-MM-dd');
  var r = criar({ titulo: 'TESTE sala aberta (apagar)', nome: 'TESTE sala aberta', inicio: amanha + 'T23:00:00',
                  fim: amanha + 'T23:30:00', descricao: 'teste' });
  var ev = Calendar.Events.get(CALENDARIO, r.id);
  Logger.log(JSON.stringify({ link: r.link, aberta: r.aberta, linkDaAgenda: ev.hangoutLink || '', local: ev.location }));
  Calendar.Events.remove(CALENDARIO, r.id);
}


/**
 * Versão 5 (03/12/2026), pedido do Dr. Lucas: a automação precisa mover sozinha, sem ninguém entrar na pasta.
 * Em 28/11 o despachante criou pastas "Nome (telefone)" ao lado da pasta que o cliente já tinha.
 * juntar: leva TUDO de uma pasta de cliente para outra (mesmas subpastas: Docs de Prova, A conferir...) e só manda a
 * pasta de origem para a lixeira quando ela fica sem nenhum arquivo. Nada é apagado.
 * renomear: troca o nome da pasta (ex.: "Carlos (55...)" -> nome completo).
 * descartar: lixeira de uma pasta de cliente; com arquivo dentro, só com confirmado=true (o despachante nunca manda).
 * As três só mexem em pastas DENTRO de Processos (e nunca na pasta de uma área).
 */
function dentroDeProcessos(pasta) {
  var atual = pasta;
  for (var nivel = 0; nivel < 5; nivel++) {
    var pais = atual.getParents();
    if (!pais.hasNext()) return false;
    atual = pais.next();
    if (atual.getId() === PASTA_PROCESSOS) return nivel >= 1;   // nível 0 = a própria pasta da área
  }
  return false;
}

function contarArquivos(pasta) {
  var n = 0, arqs = pasta.getFiles();
  while (arqs.hasNext()) { arqs.next(); n++; }
  var subs = pasta.getFolders();
  while (subs.hasNext()) n += contarArquivos(subs.next());
  return n;
}

function moverTudo(de, para, movidos) {
  var arqs = de.getFiles();
  while (arqs.hasNext()) {
    var a = arqs.next();
    a.moveTo(para);
    movidos.push({ id: a.getId(), nome: a.getName() });
  }
  var subs = de.getFolders();
  while (subs.hasNext()) {
    var s = subs.next();
    moverTudo(s, subpasta(para, s.getName()), movidos);
  }
}

function juntarPastas(p) {
  var de = DriveApp.getFolderById(p.de_id), para = DriveApp.getFolderById(p.para_id);
  if (p.de_id === p.para_id) return { ok: false, erro: 'mesma pasta' };
  if (!dentroDeProcessos(de) || !dentroDeProcessos(para)) return { ok: false, erro: 'fora de Processos' };
  var movidos = [];
  moverTudo(de, para, movidos);
  var sobrou = contarArquivos(de);
  if (!sobrou) de.setTrashed(true);
  return { ok: true, n: movidos.length, arquivos: movidos, sobrou: sobrou, origem_na_lixeira: !sobrou,
           destino: para.getName() };
}

function renomear(p) {
  var pasta = DriveApp.getFolderById(p.pasta_id);
  if (!dentroDeProcessos(pasta)) return { ok: false, erro: 'fora de Processos' };
  if (!String(p.nome || '').trim()) return { ok: false, erro: 'nome vazio' };
  pasta.setName(String(p.nome).trim());
  return { ok: true, nome: pasta.getName() };
}

function descartar(p) {
  var pasta = DriveApp.getFolderById(p.pasta_id);
  if (!dentroDeProcessos(pasta)) return { ok: false, erro: 'fora de Processos' };
  var n = contarArquivos(pasta);
  if (n && p.confirmado !== true) return { ok: false, erro: 'pasta com ' + n + ' arquivo(s)', n: n };
  pasta.setTrashed(true);
  return { ok: true, n: n };
}


/**
 * Versão 6 (04/12/2026), pedido do Dr. Lucas: o telefone do WhatsApp do cliente fica gravado na DESCRIÇÃO da pasta
 * dele ("WhatsApp: 5594..."), na assinatura do contrato. Assim o documento que chega daquele número vai direto para a
 * pasta, sem depender do nome salvo na Za.Ia, e a equipe também pode escrever o telefone na descrição de uma pasta
 * criada à mão. pasta_do_telefone devolve as pastas de cliente (dentro de Processos) com aquele número na descrição.
 */
var MARCA_TEL = 'WhatsApp: ';

function soDigitos(s) {
  return String(s || '').replace(/\D/g, '');
}

function caminhoDe(pasta) {
  var cadeia = [pasta.getName()], atual = pasta;
  for (var nivel = 0; nivel < 5; nivel++) {
    var pais = atual.getParents();
    if (!pais.hasNext()) break;
    atual = pais.next();
    if (atual.getId() === PASTA_PROCESSOS) return 'Processos › ' + cadeia.join(' › ');
    cadeia.unshift(atual.getName());
  }
  return cadeia.join(' › ');
}

function marcarTelefone(p) {
  var pasta = DriveApp.getFolderById(p.pasta_id), tel = soDigitos(p.tel);
  if (!dentroDeProcessos(pasta)) return { ok: false, erro: 'fora de Processos' };
  if (tel.length < 10) return { ok: false, erro: 'telefone inválido' };
  var desc = pasta.getDescription() || '';
  if (desc.indexOf(tel) < 0) pasta.setDescription((desc ? desc + '\n' : '') + MARCA_TEL + tel);
  return { ok: true, ja_tinha: desc.indexOf(tel) >= 0 };
}

function pastaDoTelefone(p) {
  var tel = soDigitos(p.tel), achadas = [];
  if (tel.length < 10) return { ok: true, pastas: [] };
  var it = DriveApp.searchFolders('fullText contains "' + tel + '" and trashed = false');
  while (it.hasNext()) {
    var f = it.next();
    if (soDigitos(f.getDescription()).indexOf(tel) < 0 || !dentroDeProcessos(f)) continue;
    achadas.push({ id: f.getId(), caminho: caminhoDe(f), modificado: f.getLastUpdated().toISOString() });
  }
  return { ok: true, pastas: achadas };
}


/**
 * Versão 8 (04/12/2026), resgate de "Mídias - Whatsapp" decidido pelo Dr. Lucas na planilha.
 * resgatar: tira da lixeira (se estiver) e move para a pasta do cliente. Só arquivo que está (ou estava) em Mídias e
 * só para pasta DENTRO de Processos. Nunca apaga nada.
 * ver_midia: devolve o conteúdo (base64) de uma imagem de Mídias até 3 MB, para conferir se é comprovante de pagamento.
 */
function deMidias(a) {
  var pais = a.getParents();
  while (pais.hasNext()) {
    var atual = pais.next();
    for (var n = 0; n < 3 && atual; n++) {
      if (atual.getId() === PASTA_MIDIAS) return true;
      var cima = atual.getParents();
      atual = cima.hasNext() ? cima.next() : null;
    }
  }
  return false;
}

function resgatar(p) {
  var feitos = [];
  (p.itens || []).forEach(function (it) {
    try {
      var a = DriveApp.getFileById(it.id), destino;
      if (it.nova_pasta) {   // v9: pasta nova ao lado de uma pasta de cliente (ex.: nova ação do mesmo cliente)
        var irma = DriveApp.getFolderById(it.nova_pasta.ao_lado_de);
        if (!dentroDeProcessos(irma)) { feitos.push({ id: it.id, ok: false, erro: 'pasta irmã fora de Processos' }); return; }
        var pai = irma.getParents().next(), ja = pai.getFoldersByName(it.nova_pasta.nome);
        destino = ja.hasNext() ? ja.next() : pai.createFolder(it.nova_pasta.nome);
      } else {
        destino = DriveApp.getFolderById(it.pasta_id);
      }
      if (!deMidias(a) && !emPastaDeCliente(a)) { feitos.push({ id: it.id, ok: false, erro: 'fora de Mídias' }); return; }
      if (!dentroDeProcessos(destino)) { feitos.push({ id: it.id, ok: false, erro: 'destino fora de Processos' }); return; }
      var estava = a.isTrashed();
      if (estava) a.setTrashed(false);
      a.moveTo(destino);
      feitos.push({ id: it.id, ok: true, nome: a.getName(), da_lixeira: estava, destino: destino.getName(),
                    pasta_id: destino.getId() });
    } catch (e) {
      feitos.push({ id: it.id, ok: false, erro: String(e) });
    }
  });
  return { ok: true, itens: feitos };
}

function emPastaDeCliente(a) {   // v9: arquivo dentro de uma pasta de cliente (qualquer nível abaixo da área)
  var pais = a.getParents();
  while (pais.hasNext()) { if (dentroDeProcessos(pais.next())) return true; }
  return false;
}

function verMidia(p) {
  var a = DriveApp.getFileById(p.id);
  if (!deMidias(a)) return { ok: false, erro: 'fora de Mídias' };
  var b = a.getBlob();
  if (!/^image\//.test(b.getContentType()) || b.getBytes().length > 3 * 1024 * 1024) return { ok: false, erro: 'não é imagem pequena' };
  return { ok: true, nome: a.getName(), tipo: b.getContentType(), base64: Utilities.base64Encode(b.getBytes()) };
}


/**
 * Versão 10 (04/12/2026), pedido do Dr. Lucas: limpa das pastas ANTIGAS o que o escritório mandou ao cliente pela
 * Za.Ia (comprovante de Pix, foto, documento) e foi parar em Docs de Prova antes da regra da v9. O despachante manda a
 * hora das mídias do cliente (docs_cli) e do escritório (docs_esc); o arquivo de Docs de Prova casado com mídia do
 * escritório (até 2 min) vai para a lixeira. simular=true só lista. Áudio não entra (antes da v7 nenhum era movido).
 */
function limparEscritorio(p) {
  var pasta = DriveApp.getFolderById(p.pasta_id);
  if (!dentroDeProcessos(pasta)) return { ok: false, erro: 'fora de Processos' };
  var arquivos = [], porId = {};
  var varrer = function (f) {
    var arqs = f.getFiles();
    while (arqs.hasNext()) {
      var a = arqs.next();
      if (/^audio\//.test(a.getMimeType())) continue;
      porId[a.getId()] = a;
      arquivos.push({ id: a.getId(), t: a.getDateCreated().getTime() });
    }
    var subs = f.getFolders();
    while (subs.hasNext()) varrer(subs.next());
  };
  var docs = pasta.getFoldersByName(DOCS);
  while (docs.hasNext()) varrer(docs.next());
  var quem = naDuvidaCliente(casar(arquivos, [[p.docs_cli, 'cliente'], [p.docs_esc, 'escritorio']], 120e3), arquivos, p.docs_cli, 120e3), saiu = [];
  Object.keys(quem).forEach(function (id) {
    if (quem[id] !== 'escritorio') return;
    var a = porId[id];
    if (p.simular !== true) a.setTrashed(true);
    saiu.push({ id: id, nome: a.getName(), criado: a.getDateCreated().toISOString() });
  });
  return { ok: true, vistos: arquivos.length, escritorio: saiu, simulado: p.simular === true };
}

/**
 * Versão 14 (04/12/2026), pedido do Dr. Lucas: o Secretário encaminha ao advogado o áudio, a foto ou o documento de
 * uma conversa de cliente. A API da Za.Ia não deixa baixar a mídia (o link dela pede o login do painel), mas a
 * integração do Google Drive da Za.Ia guarda TODA mídia em "Mídias - Whatsapp" › telefone (ou ela já foi movida para
 * a pasta do cliente em Processos). midia_da_mensagem {tel, t (hora ISO da mensagem na Za.Ia), tipo audio|image|
 * video|document} acha o arquivo pela hora: o nome que a Za.Ia dá ("Audio_<telefone>_<milissegundos>.ogg") traz a hora
 * exata; sem ela, vale a hora de criação no Drive. Devolve o arquivo em base64 até 5 MB (limite de envio da Za.Ia).
 * Só LÊ: nunca move, renomeia nem apaga.
 */
var LIMITE_MIDIA = 5 * 1024 * 1024;

function tipoDoMime(m) {
  if (/^audio\//.test(m)) return 'audio';
  if (/^image\//.test(m)) return 'image';
  if (/^video\//.test(m)) return 'video';
  return 'document';
}

function arquivoEmProcessos(a) {
  var pais = a.getParents();
  while (pais.hasNext()) {
    var pasta = pais.next();
    if (dentroDeProcessos(pasta)) return true;
    var cima = pasta.getParents();   // Docs de Prova › subpasta: a pasta do cliente fica mais acima
    while (cima.hasNext()) { if (dentroDeProcessos(cima.next())) return true; }
  }
  return false;
}

function midiaDaMensagem(p) {
  var tel = soDigitos(p.tel), t = new Date(p.t).getTime();
  if (tel.length < 10 || tel.length > 13 || isNaN(t)) return { ok: false, erro: 'telefone ou hora inválidos' };
  var vistos = {}, cands = [];
  var olhar = function (a) {
    var id = a.getId();
    if (vistos[id] || a.isTrashed()) return;
    vistos[id] = 1;
    if (p.tipo && tipoDoMime(a.getMimeType()) !== p.tipo) return;
    var carimbo = (a.getName().match(/_(\d{13})\./) || [])[1], dif;
    if (carimbo) {
      dif = Math.abs(Number(carimbo) - t);
      if (dif > 120e3) return;
    } else {
      var c = a.getDateCreated().getTime() - t;
      if (c < -60e3 || c > 15 * 60e3) return;
      dif = Math.abs(c) + 1;
    }
    cands.push({ a: a, dif: dif });
  };
  var varrer = function (pasta, nivel) {
    var arqs = pasta.getFiles();
    while (arqs.hasNext()) olhar(arqs.next());
    if (nivel >= 4) return;
    var subs = pasta.getFolders();
    while (subs.hasNext()) varrer(subs.next(), nivel + 1);
  };
  var midias = DriveApp.getFolderById(PASTA_MIDIAS).getFoldersByName(tel);
  while (midias.hasNext()) varrer(midias.next(), 1);
  if (!cands.length) {
    pastaDoTelefone({ tel: tel }).pastas.forEach(function (c) { varrer(DriveApp.getFolderById(c.id), 1); });
  }
  if (!cands.length) {   // movido para pasta sem o telefone na descrição: o nome dado pela Za.Ia traz o telefone
    var it = DriveApp.searchFiles('title contains "' + tel + '" and trashed = false');
    for (var n = 0; it.hasNext() && n < 300; n++) {
      var a = it.next();
      if (deMidias(a) || arquivoEmProcessos(a)) olhar(a);
    }
  }
  if (!cands.length) return { ok: true, achou: false };
  cands.sort(function (x, y) { return x.dif - y.dif; });
  var arq = cands[0].a, tamanho = arq.getSize();
  if (tamanho > LIMITE_MIDIA) return { ok: true, achou: true, grande: true, tamanho: tamanho, nome: arq.getName() };
  return { ok: true, achou: true, nome: arq.getName(), mime: arq.getMimeType(), tamanho: tamanho,
           base64: Utilities.base64Encode(arq.getBlob().getBytes()) };
}

/**
 * Versão 15 (23/12/2026), atendimento presencial: o áudio posto à mão em Atendimento ou Reuniões do cliente trabalhista
 * é transcrito pelo VPS, sem depender de computador ligado (pedido do Dr. Lucas). Três ações, com a chave de sempre:
 * audios_sem_texto: áudios criados desde `desde` que ainda não têm um .txt de mesmo nome ao lado (só id, tamanho e data);
 * ler_audio: um pedaço do arquivo, a partir de `inicio`; gravar_texto: cria o .txt ao lado do áudio.
 * Só valem dentro dessas duas subpastas; nada é apagado, movido nem sobrescrito.
 */
var PASTAS_ATENDIMENTO = ['Atendimento', 'Reuniões'];
var AREA_ATENDIMENTO = 'trabalhista';
var EXT_AUDIO = /\.(m4a|mp3|ogg|opus|wav|aac)$/i;
var DO_GRAVADOR = /^(Reuniao|Aula) /;   // esses o próprio gravador transcreve
var PEDACO_AUDIO = 8 * 1024 * 1024;

function ehPastaDeAtendimento(pasta) {   // Processos › TRABALHISTA › Cliente [› Família] › Atendimento
  if (PASTAS_ATENDIMENTO.indexOf(pasta.getName().normalize('NFC')) < 0) return false;
  var atual = pasta;
  for (var nivel = 0; nivel < 4; nivel++) {
    var pais = atual.getParents();
    if (!pais.hasNext()) return false;
    var pai = pais.next();
    if (pai.getId() === PASTA_PROCESSOS) return nivel >= 2 && normal(atual.getName()) === AREA_ATENDIMENTO;
    atual = pai;
  }
  return false;
}

function nomeDoTexto(nome) { return nome.replace(/\.[^.]+$/, '') + '.txt'; }

function audiosSemTexto(p) {
  var desde = new Date(p.desde), achados = [];
  if (isNaN(desde.getTime())) return { ok: false, erro: 'data inválida' };
  PASTAS_ATENDIMENTO.forEach(function (nome) {
    var it = DriveApp.searchFolders('title = "' + nome + '" and trashed = false');
    while (it.hasNext()) {
      var pasta = it.next();
      if (!ehPastaDeAtendimento(pasta)) continue;
      var arqs = pasta.getFiles(), audios = [], textos = {};
      while (arqs.hasNext()) {
        var a = arqs.next(), n = a.getName();
        if (/\.txt$/i.test(n)) textos[n.toLowerCase()] = 1;
        else if (EXT_AUDIO.test(n) && !DO_GRAVADOR.test(n) && a.getDateCreated() >= desde) audios.push(a);
      }
      audios.forEach(function (a) {
        if (textos[nomeDoTexto(a.getName()).toLowerCase()]) return;
        achados.push({ id: a.getId(), nome: a.getName(), tamanho: a.getSize(), criado: a.getDateCreated().toISOString() });
      });
    }
  });
  achados.sort(function (x, y) { return x.criado < y.criado ? -1 : 1; });
  return { ok: true, audios: achados };
}

/** {arquivo, pasta} do áudio, se ele estiver mesmo numa pasta de atendimento; senão, erro. */
function audioDeAtendimento(id) {
  var a = DriveApp.getFileById(String(id || ''));
  if (a.isTrashed() || !EXT_AUDIO.test(a.getName())) throw new Error('não é áudio de atendimento');
  var pais = a.getParents();
  while (pais.hasNext()) {
    var pasta = pais.next();
    if (ehPastaDeAtendimento(pasta)) return { arquivo: a, pasta: pasta };
  }
  throw new Error('áudio fora de Atendimento/Reuniões de cliente');
}

function lerAudio(p) {
  var a = audioDeAtendimento(p.id).arquivo, total = a.getSize(), ini = Math.floor(Number(p.inicio) || 0);
  if (ini < 0 || ini >= total) return { ok: false, erro: 'posição inválida' };
  var fim = Math.min(ini + PEDACO_AUDIO, total);
  var bytes = a.getBlob().getBytes().slice(ini, fim);   // o Google entrega até 50 MB por arquivo
  return { ok: true, total: total, inicio: ini, fim: fim, base64: Utilities.base64Encode(bytes) };
}

function gravarTexto(p) {
  var achado = audioDeAtendimento(p.id), texto = String(p.texto || ''), nome = nomeDoTexto(achado.arquivo.getName());
  if (!texto.trim() || texto.length > 2 * 1024 * 1024) return { ok: false, erro: 'texto vazio ou grande demais' };
  var iguais = achado.pasta.getFilesByName(nome);
  while (iguais.hasNext()) if (!iguais.next().isTrashed()) return { ok: true, ja_existia: true };
  achado.pasta.createFile(nome, texto, 'text/plain');
  return { ok: true, ja_existia: false };
}

/**
 * Versão 16 (23/12/2026): painel "Criador de peças" (pecas_painel.py, no VPS). Só leitura.
 * pecas_ler {pastas: [id]}: de cada pasta de cliente dentro de Processos, os nomes dos arquivos de Atendimento, Reuniões e
 * "RT - rascunho" e o texto dos arquivos de controle do Redator (lista fechada). O documento do cliente não é lido.
 * pecas_fila: a fila da revisão dos blocos, da cópia do montador no Drive.
 */
var PECAS_TEXTOS = ['PENDENCIAS.md', 'RT - rascunho.revisor.md', 'fatos.json', 'sem_bloco.txt', 'blocos_fora.txt', 'conferencia.md',
  'lacunas.slots.txt', 'travado.md', 'recusado.md', 'aprovacao.md', 'montado.md'];
var PECAS_LIMITE = 60000;   // caracteres por arquivo

function pecasArquivos(pasta, textos, saidaTextos) {
  var it = pasta.getFiles(), nomes = [];
  while (it.hasNext()) {
    var a = it.next(), n = a.getName().normalize('NFC');
    if (n === 'desktop.ini') continue;
    nomes.push([n, a.getLastUpdated().toISOString()]);
    if (textos && PECAS_TEXTOS.indexOf(n) >= 0) saidaTextos[n] = a.getBlob().getDataAsString('UTF-8').slice(0, PECAS_LIMITE);
  }
  return nomes;
}

function pecasLer(p) {
  var casos = {};
  (p.pastas || []).slice(0, 40).forEach(function (id) {
    try {
      var pasta = DriveApp.getFolderById(String(id));
      if (pasta.isTrashed() || !dentroDeProcessos(pasta)) { casos[id] = { erro: 'fora de Processos' }; return; }
      var c = { nome: pasta.getName(), link: pasta.getUrl(), relato: [], rascunho: null, caso: [], textos: {} }, subs = pasta.getFolders();
      while (subs.hasNext()) {
        var s = subs.next(), n = s.getName().normalize('NFC');
        if (PASTAS_ATENDIMENTO.indexOf(n) >= 0) c.relato = c.relato.concat(pecasArquivos(s));
        if (n !== 'RT - rascunho') continue;
        c.rascunho = pecasArquivos(s, true, c.textos);
        c.link_rascunho = s.getUrl();
        var k = s.getFoldersByName('caso');
        if (k.hasNext()) c.caso = pecasArquivos(k.next(), true, c.textos);
      }
      casos[id] = c;
    } catch (err) { casos[id] = { erro: String(err).slice(0, 120) }; }
  });
  return { ok: true, casos: casos };
}

function pecasFila() {
  var it = DriveApp.getFoldersByName('montador-teses');
  while (it.hasNext()) {
    var b = it.next().getFoldersByName('biblioteca');
    if (!b.hasNext()) continue;
    var r = b.next().getFoldersByName('_revisao');
    if (!r.hasNext()) continue;
    var f = r.next().getFilesByName('fila.yaml');
    if (!f.hasNext()) continue;
    var a = f.next();
    return { ok: true, texto: a.getBlob().getDataAsString('UTF-8'), em: a.getLastUpdated().toISOString() };
  }
  return { ok: false, erro: 'fila da revisão não achada' };
}
