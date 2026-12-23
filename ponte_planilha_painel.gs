/**
 * Painel de Gestão (27/11/2026) — Esteves Advocacia. Arquivo "painel.gs" do projeto "Ponte Planilha" (o mesmo
 * da ponte_planilha.gs), na conta do escritório. Sem IA: só lê nomes, datas e autores dos arquivos do Drive
 * (nunca o conteúdo) e monta a planilha "Painel de Gestão – produtividade e custos" (id em PAINEL_ID; vazio no
 * GitHub).
 *
 * Fontes:
 *  - Drive (aqui mesmo, nos servidores do Google): arquivos criados ou editados nas pastas dos clientes. O histórico
 *    de versões (Documentos Google e também Word/PDF salvos pelo Drive para computador) dá quem editou e quando; as
 *    versões da mesma pessoa com menos de 30 min de intervalo formam uma sessão (mínimo de 5 min por sessão). Sem
 *    histórico, conta só criação e última alteração, com 0 minuto.
 *  - EasyJur: o despachante (GitHub, painel_easyjur.py) manda os prazos da semana e os clientes com processo ativo
 *    pela ação "painel_easyjur" do doPost (ver ponte_planilha.gs); o EasyJur recusa o IP do VPS.
 *  - WhatsApp: a planilha "Conversas WhatsApp – banco diário" (PLANILHA_ID, da ponte_planilha.gs).
 *
 * O Google não registra o tempo em que um arquivo ficou só aberto, sem edição, em nenhuma conta; isso não entra.
 *
 * Timesheet (28/11/2026): "quem fez" = responsável do item no EasyJur (cada um tem login lá; no Drive o login é um
 * só). Tempo de um prazo ou tarefa = sessões de edição na pasta do cliente entre o lançamento e a conclusão (a
 * janela fecha 2 dias depois do prazo fatal, para prazo esquecido aberto não puxar trabalho de outro). Audiência e
 * reunião = duração da agenda. Sem sessão medida, vale a aba "Tempo padrão" (o histórico desde 2023 entra assim).
 * Quando alguém salva com o próprio Google (e-mail na aba Equipe), a sessão vai para essa pessoa.
 * Valor da hora = honorários recebidos do cliente (planos 1., todos os de honorários) ÷ horas de todo o trabalho naquele cliente, desde o
 * início; cada pessoa leva a parte proporcional às horas dela. Recebido por hora = repasses que a pessoa recebeu
 * (despesas 3.4.02/3.4.03) ÷ horas dela.
 * Rodar uma vez no editor: painelConfigurar() (abas e gatilhos das 7h e 20h) e painelInicial() (últimos 30 dias).
 */
var PAINEL_ID = '';
var PAINEL_DIAS_DIARIO = 3;      // cada rodada refaz os 3 últimos dias (pega edição tardia sem duplicar)
var PAINEL_GAP_MIN = 30;         // pausa que fecha uma sessão de edição (decisão de 27/11: menos de 30 min)
var PAINEL_MIN_SESSAO = 5;       // minutos mínimos de uma sessão (uma versão só não tem duração no Drive)
var PAINEL_PARADO_DIAS = 30;     // 16/12: sem ação do escritório há mais de 30 dias e nada em aberto = parado
var PAINEL_RAIZES = {            // pasta-raiz -> como achar o cliente no caminho
  '12fAiFgU-TracmvfpMvoDGJ6QVqqMOiBw': 'processos',   // Processos › ÁREA › Cliente
  '1x8EkMbdFFHt8Bl4uF-QRHxi8t9jfbYH8': 'whatsapp',    // Mídias - Whatsapp › telefone (salvo pela Za.Ia)
  '1jqVqavdpzNcFqCORzqfJCX1LY7Nm7mGS': 'oc',          // OC PARAUAPEBAS DIRETO 2 › grupo › Cliente
  '1wZTPc2o0awmByhqYJQUp8MQ3b72O7NWN': 'escritorio'   // resto do Escritório (modelos, petições; sem cliente)
};
var PAINEL_FORA = ['Painel de Gestão'];   // pastas do Escritório que não são trabalho de cliente
var PAINEL_COMPARTILHAR = ['1wZTPc2o0awmByhqYJQUp8MQ3b72O7NWN'];  // pasta Escritório (decisão de 28/11: pasta principal da equipe)
var PAINEL_FOLGA_FATAL = 2;      // dias depois do prazo fatal em que a janela do prazo ainda conta
var PAINEL_EVENTOS = { AUDIENCIA: 1, REUNIAO: 1, ATENDIMENTO: 1, LIGACAO: 1, DILIGENCIA: 1, PERICIA: 1, JULGAMENTO: 1,
  VIAGEM: 1, EVENTOS: 1, CONSULTORIA: 1 };   // tempo = duração lançada na agenda
var PAINEL_COMERCIAL = { ATENDIMENTO: 1, REUNIAO: 1, LIGACAO: 1, CONSULTORIA: 1 };   // sem cliente = captação
var PAINEL_TEMPO_PADRAO = [   // palavra na descrição (sem acento) ou TIPO do EasyJur -> minutos
  ['peticao inicial', 240], ['inicial', 240], ['contestacao', 240], ['replica', 120], ['recurso de revista', 300],
  ['recurso ordinario', 240], ['apelacao', 240], ['contrarraz', 180], ['contraminuta', 180], ['agravo', 180],
  ['embargos', 120], ['alegacoes finais', 120], ['razoes finais', 120], ['calculo', 120], ['quesito', 60],
  ['impugna', 90], ['emenda', 60], ['execucao', 120], ['cumprimento de sentenca', 120], ['recurso', 240],
  ['manifesta', 60], ['revis', 30], ['protocol', 20],
  ['PRAZO', 60], ['TAREFA', 30], ['AUDITORIA', 30], ['SOLICITACAO', 20], ['OUTROS', 30], ['AUDIENCIA', 90],
  ['REUNIAO', 45], ['ATENDIMENTO', 45], ['LIGACAO', 15], ['DILIGENCIA', 120], ['PERICIA', 120], ['JULGAMENTO', 60],
  ['CONSULTORIA', 60], ['VIAGEM', 240], ['EVENTOS', 120]
];
var PAINEL_COLS = ['data', 'cliente', 'área', 'origem', 'pessoa', 'email', 'ação', 'início', 'fim', 'minutos',
  'custo (R$)', 'arquivo', 'tipo', 'caminho', 'link', 'id_arquivo', 'id_pasta_cliente', 'gravado em'];
var PAINEL_PECAS = [  // palavra no prazo -> expressão que o nome do arquivo (sem acento) deve ter
  ['replica', 'replica|manifesta.*contesta|contestacao e doc'], ['impugnacao', 'impugna'], ['contestacao', 'contesta'], ['contrarrazo', 'contrarraz'],
  ['contraminuta', 'contraminuta'], ['recurso ordinario', 'recurso'], ['recurso de revista', 'revista'],
  ['agravo', 'agravo'], ['embargos', 'embargo'], ['quesito', 'quesito'], ['calculo', 'calculo'],
  ['alegacoes finais', 'alegac'], ['razoes finais', 'razoes'], ['emenda', 'emenda'], ['apelacao', 'apela'],
  ['manifesta', 'manifesta'], ['peticao inicial', 'inicial'], ['inicial', 'inicial'], ['recurso', 'recurso']
];

// ------------------------------------------------------------------ utilidades

function pPlanilha() {
  var pl = SpreadsheetApp.openById(PAINEL_ID);
  if (pl.getSpreadsheetTimeZone() !== FUSO) pl.setSpreadsheetTimeZone(FUSO);  // nasceu no fuso do Pacífico: datas viravam o dia
  return pl;
}

function pAba(nome) {
  var pl = pPlanilha();
  return pl.getSheetByName(nome) || pl.insertSheet(nome);
}

function pNormal(s) {
  return String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
    .replace(/[^a-z0-9 ]/g, ' ').replace(/\s+/g, ' ').trim();
}

var P_VAZIAS = { de: 1, da: 1, do: 1, dos: 1, das: 1, e: 1, ltda: 1, sa: 1, me: 1, epp: 1, eireli: 1, cia: 1 };

function pPalavras(s) {
  return pNormal(s).split(' ').filter(function (w) { return w.length > 1 && !P_VAZIAS[w]; });
}

function pDia(d) { return Utilities.formatDate(d, FUSO, 'yyyy-MM-dd'); }
function pHora(d) { return Utilities.formatDate(d, FUSO, 'HH:mm'); }
function pData(txt) {  // 'AAAA-MM-DD' -> Date à 00h de Belém (a planilha guarda como data, sem hora)
  var p = String(txt).slice(0, 10).split('-');
  return new Date(Date.UTC(+p[0], +p[1] - 1, +p[2], 3));
}

function pTodas(params) {
  var lista = [], token;
  do {
    params.pageToken = token;
    var r = Drive.Files.list(params);
    lista = lista.concat(r.files || []);
    token = r.nextPageToken;
  } while (token);
  return lista;
}

var P_EQ_CAB = ['email (login do Google)', 'nome', 'custo da hora (R$, opcional)', 'função', 'id EasyJur',
  'outros e-mails do Google', 'compartilhar o Drive? (SIM)'];

/** e-mail -> {nome, custo}. Coluna A e coluna F (vários, separados por vírgula). */
function pEquipe() {
  var sh = pAba('Equipe'), mapa = {};
  if (sh.getLastRow() > 1) {
    sh.getRange(2, 1, sh.getLastRow() - 1, 7).getValues().forEach(function (l) {
      var p = { nome: String(l[1] || l[0]), custo: Number(l[2]) || 0 };
      [l[0]].concat(String(l[5] || '').split(/[,;\s]+/)).forEach(function (e) {
        e = String(e || '').trim().toLowerCase();
        if (e) mapa[e] = p;
      });
    });
  }
  return mapa;
}

/** Põe na aba Equipe quem é usuário ativo do EasyJur e ainda não está lá (não mexe no que já foi escrito). */
function pEquipeSincronizar() {
  var sh = pAba('Equipe'), us = pLerTabela('_equipe_easyjur');
  if (!us.length) return;
  sh.getRange(1, 1, 1, P_EQ_CAB.length).setValues([P_EQ_CAB]).setFontWeight('bold');
  var linhas = sh.getLastRow() > 1 ? sh.getRange(2, 1, sh.getLastRow() - 1, 7).getValues() : [];
  var temId = {}, temNome = {};
  linhas.forEach(function (l, i) { if (l[4]) temId[String(l[4])] = i; temNome[pNormal(l[1])] = i; });
  us.forEach(function (u) {
    var i = temId[String(u['id'])];
    if (i === undefined) i = temNome[pNormal(u['nome'])];
    if (i !== undefined) { if (!linhas[i][4]) sh.getRange(i + 2, 5).setValue(String(u['id'])); return; }
    sh.appendRow([u['email'] || '', u['nome'], '', u['tipo'] || '', String(u['id']), '', '']);
  });
}

// ------------------------------------------------------------------ onde está o arquivo (cliente pelo caminho)

var P_PASTAS = {};

function pPasta(id) {
  if (!P_PASTAS[id]) {
    try {
      P_PASTAS[id] = Drive.Files.get(id, { fields: 'id,name,parents' });
    } catch (e) {
      P_PASTAS[id] = { id: id, name: '', parents: [] };  // pasta sem acesso: fora do painel
    }
  }
  return P_PASTAS[id];
}

/** {raiz, cliente, area, caminho, idCliente} ou null quando o arquivo não é das pastas varridas. */
function pOnde(paiId) {
  var cadeia = [], id = paiId, n = 0;
  while (id && n++ < 15) {
    if (PAINEL_RAIZES[id]) break;
    var f = pPasta(id);
    cadeia.unshift(f);
    id = (f.parents || [])[0];
  }
  var raiz = PAINEL_RAIZES[id];
  if (!raiz) return null;
  var nomes = cadeia.map(function (f) { return f.name; });
  var caminho = nomes.join(' › ');
  if (raiz === 'processos' && cadeia.length >= 2) {
    return { raiz: raiz, area: nomes[0], cliente: nomes[1], idCliente: cadeia[1].id, caminho: caminho };
  }
  if (raiz === 'oc' && cadeia.length >= 2 && /CLIENTES/i.test(nomes[0])) {
    return { raiz: raiz, area: 'OC ' + nomes[0], cliente: nomes[1], idCliente: cadeia[1].id, caminho: caminho };
  }
  if (raiz === 'whatsapp' && cadeia.length >= 1) {
    return { raiz: raiz, area: 'WhatsApp', cliente: nomes[0], idCliente: cadeia[0].id, caminho: caminho };
  }
  if (raiz === 'escritorio' && cadeia.length >= 1 && PAINEL_FORA.indexOf(nomes[0]) < 0) {
    return { raiz: raiz, area: nomes[0], cliente: '', idCliente: '', caminho: caminho };
  }
  return null;
}

// ------------------------------------------------------------------ atividades de um arquivo

function pSessoes(revs) {
  var porPessoa = {}, sessoes = [];
  revs.forEach(function (r) {
    var u = r.lastModifyingUser || {};
    var k = (u.emailAddress || u.displayName || '?').toLowerCase();
    (porPessoa[k] = porPessoa[k] || { u: u, horas: [] }).horas.push(new Date(r.modifiedTime));
  });
  Object.keys(porPessoa).forEach(function (k) {
    var h = porPessoa[k].horas.sort(function (a, b) { return a - b; }), ini = h[0], fim = h[0];
    for (var i = 1; i <= h.length; i++) {
      if (i < h.length && h[i] - fim <= PAINEL_GAP_MIN * 60000 && pDia(h[i]) === pDia(ini)) { fim = h[i]; continue; }
      sessoes.push({ u: porPessoa[k].u, ini: ini, fim: fim });
      if (i < h.length) { ini = h[i]; fim = h[i]; }
    }
  });
  return sessoes;
}

function pAtividades(f, desde, automatico) {
  var criado = new Date(f.createdTime), mod = new Date(f.modifiedTime), lista = [];
  // Word e PDF também têm versões quando são salvos pelo Google Drive para computador (cada salvamento = 1 versão)
  if (!automatico) {
    try {
      var revs = (Drive.Revisions.list(f.id, {
        fields: 'revisions(modifiedTime,lastModifyingUser(displayName,emailAddress))', pageSize: 1000
      }).revisions || []).filter(function (r) { return new Date(r.modifiedTime) >= desde; });
      pSessoes(revs).forEach(function (s) {
        var min = Math.max(Math.round((s.fim - s.ini) / 60000), PAINEL_MIN_SESSAO);
        var acao = (criado >= new Date(s.ini.getTime() - 60000) && criado <= s.fim) ? 'criou' : 'editou';
        lista.push({ u: s.u, quando: s.ini, fim: s.fim, minutos: min, acao: acao });
      });
      if (lista.length) return lista;
    } catch (e) { /* sem histórico: cai no caso simples */ }
  }
  var dono = (f.owners || [])[0] || {};
  if (criado >= desde) {
    lista.push({ u: (mod - criado < 10 * 60000) ? (f.lastModifyingUser || dono) : dono, quando: criado,
      fim: criado, minutos: 0, acao: 'criou' });
  }
  if (mod - criado >= 10 * 60000 && mod >= desde) {
    lista.push({ u: f.lastModifyingUser || {}, quando: mod, fim: mod, minutos: 0, acao: 'editou' });
  }
  return lista;
}

// ------------------------------------------------------------------ varredura

/** Refaz as linhas da aba Arquivos dos últimos `dias` dias (o que é mais antigo fica como está). */
function painelVarrer(dias) {
  dias = dias || PAINEL_DIAS_DIARIO;
  var t0 = Date.now();
  var desde = pData(pDia(new Date(Date.now() - (dias - 1) * 864e5)));
  var equipe = pEquipe(), escritorio = Session.getEffectiveUser().getEmail().toLowerCase();
  var arquivos = pTodas({
    q: "modifiedTime > '" + desde.toISOString() + "' and trashed = false and " +
      "mimeType != 'application/vnd.google-apps.folder'",
    fields: 'nextPageToken,files(id,name,mimeType,createdTime,modifiedTime,parents,webViewLink,' +
      'owners(displayName,emailAddress),lastModifyingUser(displayName,emailAddress))',
    pageSize: 1000
  });
  var gravado = Utilities.formatDate(new Date(), FUSO, 'yyyy-MM-dd HH:mm'), novas = [], deOutros = [];
  arquivos.forEach(function (f) {
    if (Date.now() - t0 > 300000) throw new Error('varredura passou de 5 min; rode com menos dias');
    if (f.id === PAINEL_ID || f.id === PLANILHA_ID || !(f.parents || []).length) return;
    var onde = pOnde(f.parents[0]);
    if (!onde) return;
    var automatico = onde.raiz === 'whatsapp' || /^Conversa - /.test(f.name);
    var dono = String(((f.owners || [])[0] || {}).emailAddress || '').toLowerCase();
    if (dono && dono !== escritorio) deOutros.push([dono, (equipe[dono] || {}).nome || '', onde.cliente, f.name,
      f.webViewLink || '', pDia(new Date(f.modifiedTime))]);
    pAtividades(f, desde, automatico).forEach(function (a) {
      var email = String((a.u || {}).emailAddress || '').toLowerCase();
      var origem = automatico ? 'automático (WhatsApp)'
        : (email === escritorio || equipe[email]) ? 'equipe' : 'cliente/terceiro';
      var pessoa = equipe[email] ? equipe[email].nome
        : email === escritorio ? 'conta do escritório' : ((a.u || {}).displayName || email || '?');
      novas.push([pData(pDia(a.quando)), onde.cliente, onde.area, origem, pessoa, email, a.acao, pHora(a.quando),
        pHora(a.fim), a.minutos, '', f.name, f.mimeType.split('/').pop().replace('vnd.google-apps.', 'google '),
        onde.caminho, f.webViewLink || '', f.id, onde.idCliente, gravado]);
    });
  });
  var sh = pAba('Arquivos'), largura = PAINEL_COLS.length;
  var atuais = sh.getLastRow() > 1 ? sh.getRange(2, 1, sh.getLastRow() - 1, largura).getValues() : [];
  var corte = pDia(desde);
  var todas = atuais.filter(function (l) { return l[0] !== '' && dataTexto(l[0]) < corte; }).concat(novas);
  todas.sort(function (a, b) {
    var x = dataTexto(a[0]) + a[7], y = dataTexto(b[0]) + b[7];
    return x < y ? 1 : x > y ? -1 : 0;   // mais novo em cima
  });
  todas.forEach(function (l, i) {  // custo ao vivo: muda sozinho quando o custo da hora é trocado na aba Equipe
    var r = i + 2;
    if (l[9] === '' || l[9] === null) l[9] = 0;  // coluna só de números: com vazio o QUERY não soma
    l[10] = '=IF(J' + r + '="";0;J' + r + '/60*IFERROR(VLOOKUP(F' + r + ';Equipe!A:C;3;FALSE);0))';
  });
  sh.clearContents();
  sh.getRange(1, 1, 1, largura).setValues([PAINEL_COLS]).setFontWeight('bold');
  sh.setFrozenRows(1);
  if (todas.length) {
    sh.getRange(2, 1, todas.length, 1).setNumberFormat('dd/MM/yyyy');
    sh.getRange(2, 8, todas.length, 2).setNumberFormat('@');
    sh.getRange(2, 16, todas.length, 2).setNumberFormat('@');
    sh.getRange(2, 1, todas.length, largura).setValues(todas);
    sh.getRange(2, 11, todas.length, 1).setNumberFormat('R$ #,##0.00');
  }
  pEscrever('Arquivos de outras contas', ['dono do arquivo', 'pessoa da equipe', 'cliente', 'arquivo', 'link',
    'última alteração'], deOutros);
  Logger.log('Arquivos: ' + novas.length + ' atividade(s) desde ' + corte + ' em ' + arquivos.length +
    ' arquivo(s) alterado(s); total na aba ' + todas.length);
  return novas.length;
}

// ------------------------------------------------------------------ cadastro de clientes (pastas) e EasyJur

function pPastasClientes() {
  var lista = [];
  Object.keys(PAINEL_RAIZES).forEach(function (raizId) {
    var raiz = PAINEL_RAIZES[raizId];
    if (raiz !== 'processos' && raiz !== 'oc') return;
    pTodas({ q: "'" + raizId + "' in parents and mimeType = 'application/vnd.google-apps.folder' and trashed = false",
      fields: 'nextPageToken,files(id,name)', pageSize: 1000 }).forEach(function (area) {
      if (raiz === 'oc' && !/CLIENTES/i.test(area.name)) return;  // fichas e kits não são clientes
      pTodas({ q: "'" + area.id + "' in parents and mimeType = 'application/vnd.google-apps.folder' and trashed = false",
        fields: 'nextPageToken,files(id,name,webViewLink)', pageSize: 1000 }).forEach(function (c) {
        lista.push({ id: c.id, nome: c.name, area: (raiz === 'oc' ? 'OC ' : '') + area.name, link: c.webViewLink });
      });
    });
  });
  return lista;
}

/** Partes do nome da pasta ('Alexander x ENGEMON RJ' -> [[alexander], [engemon, rj]]), sem sufixo '- FERNANDA'. */
function pPartes(nomePasta) {
  return pNormal(String(nomePasta).replace(/\s+-\s+.*$/, '')).split(/ x /).map(pPalavras)
    .filter(function (p) { return p.length; });
}

/** Melhor pasta para um texto (nome do cliente ou descrição do prazo): todas as palavras de uma parte do nome
 * da pasta precisam estar no texto; ganha a parte com mais palavras (empate: a 1ª). Parte de uma palavra só vale
 * se a palavra tiver 6 letras ou mais ('Alexander' sim, 'Maria' não). */
function pAcharPasta(texto, pastas) {
  var alvo = {}, melhor = null, nota = 0;
  pPalavras(texto).forEach(function (w) { alvo[w] = 1; });
  pastas.forEach(function (p) {
    p.partes.forEach(function (parte) {
      var n = parte.length;
      if (n === 1 && parte[0].length < 6) return;
      if (n > nota && parte.every(function (w) { return alvo[w]; })) { melhor = p; nota = n; }
    });
  });
  return melhor;
}

/** Como pAcharPasta e, se não achar, por nome e sobrenome: a pasta precisa começar pelo 1º nome do cliente e ter
 * mais 1 palavra do nome dele; com duas pastas empatadas, nenhuma (melhor sem pasta do que pasta errada). */
function pAcharPasta2(texto, pastas) {
  var m = pAcharPasta(texto, pastas);
  if (m) return { p: m, como: 'automático' };
  var w = pPalavras(texto);
  if (w.length < 2) return null;
  var melhor = null, nota = 0, empate = false;
  pastas.forEach(function (p) {
    p.partes.forEach(function (parte) {
      if (parte[0] !== w[0]) return;
      var comum = parte.filter(function (x) { return w.indexOf(x) >= 0; }).length;
      if (comum < 2) return;
      if (comum > nota) { melhor = p; nota = comum; empate = false; } else if (comum === nota && melhor !== p) empate = true;
    });
  });
  return melhor && !empate ? { p: melhor, como: 'nome e sobrenome' } : null;
}

/** Como pAcharPasta, mas só responde se o texto casar com UMA pasta (conversa do Claude que cita dois clientes
 * não é de nenhum). */
function pAcharUnica(texto, pastas) {
  var alvo = {}, achadas = [];
  pPalavras(texto).forEach(function (w) { alvo[w] = 1; });
  pastas.forEach(function (p) {
    var ok = p.partes.some(function (parte) {
      return !(parte.length === 1 && parte[0].length < 6) && parte.every(function (w) { return alvo[w]; });
    });
    if (ok) achadas.push(p);
  });
  return achadas.length === 1 ? achadas[0] : null;
}

/** Nome da pessoa como está no EasyJur ('Lucas Seoane' -> responsável da agenda que tem essas palavras). */
function pNomeAdv(nome, advs) {
  var w = pPalavras(nome || '');
  var ach = Object.keys(advs).filter(function (a) { var x = pPalavras(a); return w.length && w.every(function (y) { return x.indexOf(y) >= 0; }); });
  return ach.length === 1 ? ach[0] : String(nome || '');
}

var P_ACHADAS = {};
/** Pasta de um cliente pelo nome: aba Ajustes de pasta primeiro, depois as duas buscas automáticas. */
function pPastaDe(nome, pastas, porId, ajustes) {
  var k = pNormal(nome);
  if (!k) return null;
  if (P_ACHADAS[k] !== undefined) return P_ACHADAS[k];
  var r = ajustes[k] && porId[ajustes[k]] ? { p: porId[ajustes[k]], como: 'ajuste manual' } : pAcharPasta2(nome, pastas);
  P_ACHADAS[k] = r;
  return r;
}

function pAjustes() {
  var sh = pAba('Ajustes de pasta'), mapa = {};
  if (sh.getLastRow() === 0) {
    sh.getRange(1, 1, 1, 3).setValues([['nome no EasyJur (como aparece no prazo)', 'link ou id da pasta do cliente',
      'observação']]).setFontWeight('bold');
  }
  if (sh.getLastRow() > 1) {
    sh.getRange(2, 1, sh.getLastRow() - 1, 2).getValues().forEach(function (l) {
      var m = String(l[1]).match(/[-\w]{25,}/);
      if (l[0] && m) mapa[pNormal(l[0])] = m[0];
    });
  }
  return mapa;
}

function pLerTabela(nome) {
  var sh = pPlanilha().getSheetByName(nome);
  if (!sh || sh.getLastRow() < 2) return [];
  var v = sh.getDataRange().getValues(), cab = v.shift();
  return v.map(function (l) { var o = {}; cab.forEach(function (c, i) { o[c] = l[i]; }); return o; });
}

/** Ação "painel_easyjur" do doPost: o despachante manda prazos e clientes ativos; fica em abas ocultas. */
function painelGravarEasyjur(prazos, clientes, extras) {
  extras = extras || {};
  var total = 0;
  [['_prazos_easyjur', prazos], ['_clientes_easyjur', clientes], ['_equipe_easyjur', extras.equipe],
    ['_agenda_easyjur', extras.agenda], ['_receitas_easyjur', extras.receitas],
    ['_repasses_easyjur', extras.repasses], ['_timesheet_easyjur', extras.timesheets], ['_andamentos_easyjur', extras.andamentos],
    ['_abertos_easyjur', extras.abertos]].forEach(function (par, i) {
    if (i > 1) total += (par[1] || []).length;
    var linhas = par[1] || [];
    if (!linhas.length) return;
    if (par[0] === '_andamentos_easyjur') {   // chega uma fatia por vez: junta com o que já está gravado
      var por = {};
      pLerTabela(par[0]).forEach(function (o) { por[String(o['id_pessoa'])] = o; });
      linhas.forEach(function (o) { por[String(o['id_pessoa'])] = o; });
      linhas = Object.keys(por).map(function (k) { return por[k]; });
    }
    var cab = Object.keys(linhas[0]), sh = pAba(par[0]);
    sh.clearContents();
    sh.getRange(1, 1, 1, cab.length).setValues([cab]);
    sh.getRange(2, 1, linhas.length, cab.length).setNumberFormat('@')
      .setValues(linhas.map(function (o) { return cab.map(function (c) { return o[c] == null ? '' : String(o[c]); }); }));
    sh.hideSheet();
  });
  var p = PropertiesService.getScriptProperties();
  p.setProperty('PAINEL_EASYJUR_EM', Utilities.formatDate(new Date(), FUSO, 'yyyy-MM-dd HH:mm'));
  return { ok: true, prazos: (prazos || []).length, clientes: (clientes || []).length, extras: total };
}

/**
 * Ação "painel_controladoria" do doPost (12/12/2026): controladoria_painel.py manda uma parte por vez (prazos,
 * vencidos, publicacoes, protocolo, semana). Cada parte troca inteira a aba oculta "_ctrl_<parte>"; a aba "_ctrl_em"
 * guarda quando cada parte foi gravada. O site do painel lê essas abas na seção Controladoria.
 */
var CTRL_PARTES = ['prazos', 'vencidos', 'publicacoes', 'protocolo', 'semana', 'computador',
  'pecas', 'pecas_fila', 'pecas_saude'];  // pecas*: pecas_painel.py, seção Criador de peças (23/12); computador: tempo_computador.py (15/12)
function painelGravarControladoria(parte, colunas, linhas) {
  if (CTRL_PARTES.indexOf(parte) < 0) return { ok: false, erro: 'parte desconhecida' };
  colunas = colunas || [];
  linhas = linhas || [];
  if (!colunas.length) return { ok: false, erro: 'sem colunas' };
  var sh = pAba('_ctrl_' + parte);
  sh.clearContents();
  sh.getRange(1, 1, 1, colunas.length).setValues([colunas]);
  if (linhas.length) {
    sh.getRange(2, 1, linhas.length, colunas.length).setNumberFormat('@')
      .setValues(linhas.map(function (l) { return colunas.map(function (_, i) { return l[i] == null ? '' : String(l[i]); }); }));
  }
  sh.hideSheet();
  var em = pAba('_ctrl_em'), v = em.getLastRow() ? em.getDataRange().getValues() : [['parte', 'gravado_em', 'linhas']];
  var agora = Utilities.formatDate(new Date(), FUSO, 'yyyy-MM-dd HH:mm'), achou = false;
  v.forEach(function (l) { if (l[0] === parte) { l[1] = agora; l[2] = linhas.length; achou = true; } });
  if (!achou) v.push([parte, agora, linhas.length]);
  em.clearContents();
  em.getRange(1, 1, v.length, 3).setNumberFormat('@').setValues(v.map(function (l) { return [String(l[0]), String(l[1]), String(l[2])]; }));
  em.hideSheet();
  return { ok: true, parte: parte, linhas: linhas.length };
}

/**
 * Ação "app_ler" do doPost (23/12/2026): o que o aplicativo do advogado mostra (app_itens.py, no VPS). Só leitura.
 * donos: id do cliente -> id do advogado do item de agenda mais recente, para saber de quem é o cliente parado.
 */
function painelAppLer() {
  function txt(o) {
    var r = {};
    Object.keys(o).forEach(function (k) { var v = o[k]; r[k] = v instanceof Date ? pDia(v) : v == null ? '' : v; });
    return r;
  }
  function ler(nome) { return pLerTabela(nome).map(txt); }
  var donos = {}, quando = {};
  ler('_agenda_easyjur').concat(ler('_abertos_easyjur')).forEach(function (a) {
    var k = String(a['id_cliente'] || ''), d = String(a['conclusao'] || a['data'] || ''), adv = String(a['id_advogado'] || '');
    if (k && adv && (!quando[k] || d > quando[k])) { quando[k] = d; donos[k] = adv; }
  });
  var parados = ler('Clientes parados').map(function (l) {
    return { id: String(l['id_cliente'] || ''), cliente: l['cliente (EasyJur)'], area: l['área'],
      ultima: l['última ação do escritório'], dias: l['dias sem ação'], situacao: l['situação'],
      proximo: l['próximo item em aberto'] };
  });
  return { ok: true, prazos: ler('_prazos_easyjur'), abertos: ler('_abertos_easyjur'), publicacoes: ler('_ctrl_publicacoes'),
    protocolo: ler('_ctrl_protocolo'), parados: parados, donos: donos,
    easyjur_em: PropertiesService.getScriptProperties().getProperty('PAINEL_EASYJUR_EM') || '' };
}

/**
 * Ação "painel_ler" do doPost (23/12/2026): tudo o que as telas do Painel de Gestão mostram, para o painel_dados.py (VPS)
 * levar ao banco do aplicativo. Só leitura. parte 'djen' = página das teses (aba oculta _djen).
 * O Painel de Gestão mora no aplicativo do advogado (aba Gestão, só o gestor); painel_site.gs ficou aposentado.
 */
var PAINEL_SITE_DIAS = 120;      // até quantos dias de arquivos o painel carrega
function pSiteTexto(v, fmt) {
  if (v instanceof Date) return Utilities.formatDate(v, FUSO, fmt || 'yyyy-MM-dd');
  return v === null || v === undefined ? '' : v;
}
function pSiteAba(pl, nome) {
  var sh = pl.getSheetByName(nome);
  if (!sh || sh.getLastRow() < 2) return [];
  var v = sh.getDataRange().getValues();
  v.shift();
  return v;
}
function painelLer(parte) {
  if (parte === 'djen') {
    var sh = pPlanilha().getSheetByName('_djen');
    if (!sh || sh.getLastRow() < 2) return { ok: false, erro: 'sem teses' };
    return { ok: true, html: sh.getRange(2, 1, sh.getLastRow() - 1, 1).getValues().map(function (l) { return String(l[0]); }).join(''),
      em: String(pSiteTexto(sh.getRange(1, 1).getValue(), 'yyyy-MM-dd HH:mm')) };
  }
  var pl = pPlanilha();
  var corte = Utilities.formatDate(new Date(Date.now() - PAINEL_SITE_DIAS * 864e5), FUSO, 'yyyy-MM-dd');
  var gravado = '';
  // Arquivos: data, cliente, área, origem, pessoa, ação, início, fim, minutos, custo, arquivo, tipo, link
  var arquivos = pSiteAba(pl, 'Arquivos').filter(function (l) { return pSiteTexto(l[0]) >= corte; }).map(function (l) {
    var g = String(pSiteTexto(l[17], 'yyyy-MM-dd HH:mm'));
    if (g > gravado) gravado = g;
    return [pSiteTexto(l[0]), l[1], l[2], l[3], l[4], l[6], String(pSiteTexto(l[7], 'HH:mm')), String(pSiteTexto(l[8], 'HH:mm')),
      Number(l[9]) || 0, Number(l[10]) || 0, l[11], l[12], l[14]];
  });
  // Prazos: prazo, status, advogado, cliente, descrição, peça, pasta achada, nº arquivos novos, exemplos, alerta, pasta,
  // fatal, concluído em, processo, id (16/12)
  var prazos = pSiteAba(pl, 'Prazos da semana').map(function (l) {
    return [pSiteTexto(l[0]), l[1], l[2], l[3], l[4], l[5], l[6], l[7], l[8], l[9], l[10], pSiteTexto(l[11]), pSiteTexto(l[12]),
      String(l[13] || ''), String(l[14] || '')];
  });
  // Parados (regra de 16/12): cliente, área, última ação, dias sem ação, processos ativos, última conversa, pasta,
  // situação (parado/aguardando), próximo item em aberto, movimentações 12 meses, de onde vem a última ação, id
  var parados = pSiteAba(pl, 'Clientes parados').map(function (l) {
    return [l[0], l[1], String(pSiteTexto(l[2])), l[3], l[4], pSiteTexto(l[5]), l[6], String(l[7] || 'parado'), String(l[8] || ''),
      l[9] === '' || l[9] == null ? '' : Number(l[9]), String(l[10] || ''), String(l[11] || '')];
  });
  // Conversas: data, nome, tipo, total msgs, sem resposta, quem respondeu, 1ª msg, última msg (telefone fica de fora)
  var conversas = pSiteAba(pl, 'Conversas (WhatsApp)').map(function (l) {
    return [pSiteTexto(l[0]), l[1], l[3], Number(l[5]) || 0, l[6], l[7], String(pSiteTexto(l[8], 'HH:mm')),
      String(pSiteTexto(l[9], 'HH:mm'))];
  });
  var equipe = pSiteAba(pl, 'Equipe').map(function (l) { return [l[1], Number(l[2]) || 0, l[3], String(l[0] || ''), String(l[6] || '')]; });
  // Timesheet (365 dias): dia, pessoa, cliente, id_cliente, tipo, descrição, categoria, minutos, fonte, atrasado, fatal
  var corte365 = Utilities.formatDate(new Date(Date.now() - 365 * 864e5), FUSO, 'yyyy-MM-dd');
  var timesheet = pSiteAba(pl, 'Timesheet').filter(function (l) { return pSiteTexto(l[0]) >= corte365; }).map(function (l) {
    return [pSiteTexto(l[0]), l[1], l[2], String(l[3] || ''), l[5], String(l[6] || '').slice(0, 90), l[7], Number(l[8]) || 0,
      l[9], l[10], pSiteTexto(l[12]), String(l[15] || ''), String(l[16] || ''), Number(l[17]) || 0,
      String(l[18] || '').slice(0, 300), Number(l[19]) || 0];
  });
  // Valor da hora: pessoa, horas, horas 90d, itens, % atrasados, gerado, gerado/h, recebido, recebido/h, comerciais, internas
  var valorHora = pSiteAba(pl, 'Valor da hora');
  // Rentabilidade: cliente, id, honorários, 12 meses, horas, R$/h, repasses, R$/h líquido, itens, quem, último
  var rentab = pSiteAba(pl, 'Rentabilidade por cliente').map(function (l) {
    return [l[0], String(l[1]), Number(l[2]) || 0, Number(l[3]) || 0, Number(l[4]) || 0, Number(l[5]) || 0,
      Number(l[6]) || 0, Number(l[7]) || 0, Number(l[8]) || 0, l[9], pSiteTexto(l[10]), Number(l[11]) || 0, Number(l[12]) || 0,
      Number(l[13]) || 0, Number(l[14]) || 0, Number(l[15]) || 0, Number(l[16]) || 0, Number(l[17]) || 0, Number(l[18]) || 0,
      Number(l[19]) || 0, Number(l[20]) || 0];
  });
  // Rendimento por entrega (04/12): por advogado e por caso, sem medir tempo
  var rendAdv = pSiteAba(pl, 'Rendimento por advogado').map(function (l) {
    return [l[0]].concat(l.slice(1, 13).map(function (v) { return Number(v) || 0; }));
  });
  var rendCaso = pSiteAba(pl, 'Rendimento por caso').map(function (l) {
    return [l[0], String(l[1]), String(l[2]), Number(l[3]) || 0, Number(l[4]) || 0, Number(l[5]) || 0, Number(l[6]) || 0,
      pSiteTexto(l[7]), Number(l[8]) || 0, Number(l[9]) || 0, Number(l[10]) || 0, Number(l[11]) || 0, Number(l[12]) || 0,
      Number(l[13]) || 0, String(l[14] || ''), pSiteTexto(l[15])];
  });
  var pastas = pSiteAba(pl, 'Pastas dos clientes');
  // Controladoria (12/12): abas ocultas _ctrl_* gravadas pelo despachante (controladoria_painel.py)
  var ctrl = { em: {} };
  ['prazos', 'vencidos', 'publicacoes', 'protocolo', 'semana', 'pecas', 'pecas_fila', 'pecas_saude'].forEach(function (p) {
    ctrl[p] = pSiteAba(pl, '_ctrl_' + p).map(function (l) { return l.map(function (c) { return String(pSiteTexto(c)); }); });
  });
  pSiteAba(pl, '_ctrl_em').forEach(function (l) { ctrl.em[String(l[0])] = String(pSiteTexto(l[1], 'yyyy-MM-dd HH:mm')); });
  // Financeiro (23/12): receitas pagas (dia, id do cliente, valor, plano) e repasses (dia, valor, grupo, quem recebe, situação,
  // id do cliente, id da receita, id do repasse); a receita leva o id no fim. Colunas novas sempre no fim: o painel lê pela posição
  var financeiro = { em: PropertiesService.getScriptProperties().getProperty('PAINEL_EASYJUR_EM') || '',
    receitas: pLerTabela('_receitas_easyjur').map(function (r) {
      return [String(pSiteTexto(r['pagamento'])).slice(0, 10), String(r['id_cliente'] || ''), Number(r['valor']) || 0, String(r['plano'] || ''), String(r['id'] || '')]; }),
    repasses: pLerTabela('_repasses_easyjur').map(function (r) {
      return [String(pSiteTexto(r['data'])).slice(0, 10), Number(r['valor']) || 0, String(r['grupo'] || ''), String(r['recebedor'] || ''), String(r['status'] || ''),
        String(r['id_cliente'] || ''), String(r['id_receita'] || ''), String(r['id'] || '')]; }) };
  return { ok: true, dados: {
    financeiro: financeiro, arquivos: arquivos, prazos: prazos, parados: parados, conversas: conversas, equipe: equipe,
    timesheet: timesheet, valorHora: valorHora, rentab: rentab, rendAdv: rendAdv, rendCaso: rendCaso,
    pastasAchadas: pastas.filter(function (l) { return l[2]; }).length, pastasTotal: pastas.length,
    deOutros: pSiteAba(pl, 'Arquivos de outras contas').length,
    clientesAtivos: pSiteAba(pl, '_clientes_easyjur').length, atualizado: gravado, ctrl: ctrl, comercial: pSiteComercial(pl),
    djenEm: (function () { var sh = pl.getSheetByName('_djen'); return sh ? String(pSiteTexto(sh.getRange(1, 1).getValue(), 'yyyy-MM-dd HH:mm')) : ''; })(),
    planilha: pl.getUrl()
  } };
}

function pSiteComercial(pl) {
  var sh = pl.getSheetByName('Custo comercial');
  if (!sh) {
    sh = pl.insertSheet('Custo comercial');
    sh.getRange(1, 1, 1, 4).setValues([['mês (AAAA-MM)', 'custo do mês (R$)', 'horas contratadas no mês', 'quem (opcional)']])
      .setFontWeight('bold');
    sh.getRange('A:A').setNumberFormat('@');
    sh.setFrozenRows(1);
    return [];
  }
  return pSiteAba(pl, 'Custo comercial').filter(function (l) { return l[0]; }).map(function (l) {
    return [String(pSiteTexto(l[0], 'yyyy-MM')).slice(0, 7), Number(l[1]) || 0, Number(l[2]) || 0, String(l[3] || '')];
  });
}

// ------------------------------------------------------------------ abas montadas pelo script

function pEscrever(nome, cab, linhas, formatos) {
  var sh = pAba(nome);
  sh.clearContents();
  sh.getRange(1, 1, 1, cab.length).setValues([cab]).setFontWeight('bold');
  sh.setFrozenRows(1);
  if (linhas.length) {
    (formatos || []).forEach(function (fm) { sh.getRange(2, fm[0], linhas.length, 1).setNumberFormat(fm[1]); });
    sh.getRange(2, 1, linhas.length, cab.length).setValues(linhas);
  }
  return sh;
}

function painelMontar() {
  var hoje = pData(pDia(new Date())), pastas = pPastasClientes();
  pastas.forEach(function (p) { p.partes = pPartes(p.nome); });
  var porId = {};
  pastas.forEach(function (p) { porId[p.id] = p; });
  var ajustes = pAjustes();
  var arqs = pLerTabela('Arquivos');

  // último trabalho da equipe por pasta
  var ultimo = {}, conta30 = {};
  arqs.forEach(function (a) {
    if (a['origem'] !== 'equipe' || !a['id_pasta_cliente']) return;
    var k = String(a['id_pasta_cliente']), d = new Date(a['data']);
    if (!ultimo[k] || d > ultimo[k]) ultimo[k] = d;
    if (hoje - d <= 30 * 864e5) conta30[k] = (conta30[k] || 0) + 1;
  });

  // clientes com processo ativo no EasyJur -> pasta
  var ativos = {};  // id da pasta -> {id_pessoa, processos}
  var achadas = [];
  pLerTabela('_clientes_easyjur').forEach(function (c) {
    var r = pPastaDe(c['nome'], pastas, porId, ajustes), p = r && r.p;
    if (p) ativos[p.id] = { id_pessoa: c['id_pessoa'], processos: Number(c['processos']) || 0 };
    achadas.push([c['nome'], Number(c['processos']) || 0, p ? p.nome : '', p ? p.area : '',
      r ? r.como : 'sem pasta no Drive (o cliente ainda não tem documento salvo)', p ? p.link : '']);
  });
  achadas.sort(function (a, b) { return (a[2] ? 1 : 0) - (b[2] ? 1 : 0) || String(a[0]).localeCompare(String(b[0])); });
  pEscrever('Pastas dos clientes', ['cliente (EasyJur)', 'processos ativos', 'pasta no Drive', 'área', 'como foi achada',
    'link'], achadas);

  // última conversa no WhatsApp por cliente (id da pessoa no EasyJur)
  var conversa = {};
  try {
    var conv = SpreadsheetApp.openById(PLANILHA_ID).getSheetByName('Conversas').getDataRange().getValues();
    conv.shift();
    conv.forEach(function (l) {
      var pid = String(l[6] || ''), d = new Date(l[0]);
      if (pid && (!conversa[pid] || d > conversa[pid])) conversa[pid] = d;
    });
    pEscrever('Conversas (WhatsApp)', ['data', 'nome', 'telefone', 'tipo', 'id_pessoa_easyjur', 'total msgs',
      'sem resposta', 'quem respondeu', '1ª msg', 'última msg'],
      conv.filter(function (l) { return hoje - new Date(l[0]) <= 60 * 864e5; })
        .map(function (l) { return [l[0], l[3], String(l[4]), l[5], String(l[6] || ''), l[11], l[16], l[18], l[13], l[14]]; }),
      [[1, 'dd/MM/yyyy'], [3, '@'], [5, '@']]);
  } catch (e) { Logger.log('planilha das conversas não lida: ' + e); }

  // Clientes parados (regra de 16/12, pedido do Dr. Lucas). Antes: qualquer pasta sem arquivo novo em 7 dias (107 de 107).
  // Agora, para cada cliente com processo ativo no EasyJur:
  //   última ação do escritório = item concluído no EasyJur (prazo, tarefa, audiência, reunião...) ou arquivo da equipe na pasta;
  //   "parado" = nada disso há mais de PAINEL_PARADO_DIAS e nenhum item em aberto marcado no EasyJur;
  //   "aguardando" = sem ação recente, mas com prazo/audiência/tarefa em aberto (não conta como parado).
  // Movimentações do processo nos últimos 12 meses vão junto (0 = processo sem andamento no tribunal: pede impulso).
  var acaoEj = {}, abertos = {}, mov12 = {};
  pLerTabela('_agenda_easyjur').forEach(function (a) {
    var k = String(a['id_cliente'] || ''), d = String(a['conclusao'] || a['data'] || '').slice(0, 10);
    if (k && d && (!acaoEj[k] || d > acaoEj[k])) acaoEj[k] = d;
  });
  pLerTabela('_abertos_easyjur').forEach(function (a) {
    var k = String(a['id_cliente'] || ''), d = String(a['fatal'] || a['data'] || '').slice(0, 10);
    if (!k) return;
    var x = abertos[k] || (abertos[k] = { n: 0, prox: '', tipo: '' });
    x.n++;
    if (d && (!x.prox || d < x.prox)) { x.prox = d; x.tipo = String(a['tipo'] || ''); }
  });
  pLerTabela('_andamentos_easyjur').forEach(function (a) { mov12[String(a['id_pessoa'])] = Number(a['andamentos_12m']) || 0; });
  var parados = [], hojeTxt = pDia(hoje);
  pLerTabela('_clientes_easyjur').forEach(function (c) {
    var id = String(c['id_pessoa']), r = pPastaDe(c['nome'], pastas, porId, ajustes), p = r && r.p;
    var dEj = acaoEj[id] || '', dDr = p && ultimo[p.id] ? pDia(ultimo[p.id]) : '';
    var ult = dEj > dDr ? dEj : dDr, onde = !ult ? '' : (ult === dEj ? 'EasyJur' : 'pasta no Drive');
    var dias = ult ? Math.round((hoje - pData(ult)) / 864e5) : '';
    if (dias !== '' && dias <= PAINEL_PARADO_DIAS) return;
    var ab = abertos[id], sit = ab && ab.n ? 'aguardando' : 'parado';
    var prox = ab && ab.prox ? ab.prox.split('-').reverse().join('/') + ' · ' + String(ab.tipo).toLowerCase() +
      (ab.prox < hojeTxt ? ' (vencido)' : '') + (ab.n > 1 ? ' · ' + ab.n + ' em aberto' : '') : '';
    var cv = conversa[id];
    parados.push([c['nome'], p ? p.area : '', ult ? pData(ult) : 'sem registro', dias, Number(c['processos']) || 0, cv || '',
      p ? p.link : '', sit, prox, id in mov12 ? mov12[id] : '', onde, id]);
  });
  parados.sort(function (a, b) { return (a[7] === b[7] ? 0 : a[7] === 'parado' ? -1 : 1) ||
    (b[3] === '' ? 9999 : b[3]) - (a[3] === '' ? 9999 : a[3]); });
  pEscrever('Clientes parados', ['cliente (EasyJur)', 'área', 'última ação do escritório', 'dias sem ação',
    'processos ativos', 'última conversa WhatsApp', 'pasta', 'situação', 'próximo item em aberto',
    'movimentações no tribunal (12 meses)', 'de onde vem a última ação', 'id_cliente'], parados,
    [[3, 'dd/MM/yyyy'], [6, 'dd/MM/yyyy']]);

  // Prazos da semana x documento novo na pasta
  var linhas = [];
  pLerTabela('_prazos_easyjur').forEach(function (pz) {
    var nome = pz['nome_cliente'], desc = String(pz['descricao'] || '').replace(/\s+/g, ' ').trim();
    var achou = pPastaDe(nome, pastas, porId, ajustes), pasta = achou ? achou.p : pAcharPasta(desc, pastas);
    var texto = pNormal(desc), peca = null;
    for (var i = 0; i < PAINEL_PECAS.length; i++) if (texto.indexOf(PAINEL_PECAS[i][0]) >= 0) { peca = PAINEL_PECAS[i]; break; }
    var desde = pz['data_cadastro'] ? pData(pz['data_cadastro']) : new Date(hoje - 15 * 864e5);
    var novos = [], comPeca = [];
    if (pasta) {
      novos = pArquivosDesde(pasta.id, desde);
      comPeca = peca ? novos.filter(function (n) { return new RegExp(peca[1]).test(pNormal(n)); }) : [];
    }
    var alerta;
    if (pz['status'] === 'C') alerta = '✔ concluído';
    else if (pz['status'] === 'S') alerta = 'cancelado';
    else if (!pasta) alerta = '⚠ pasta do cliente não encontrada';
    else if (peca && !comPeca.length) alerta = '🔴 sem documento de ' + peca[0];
    else if (!novos.length) alerta = '🔴 sem documento novo';
    else alerta = '🟢 tem documento novo';
    linhas.push([pData(pz['data']), pz['status'], pz['advogado'], nome || '(sem cliente no EasyJur)', desc.slice(0, 160),
      peca ? peca[0] : '', pasta ? pasta.nome : '', novos.length, (comPeca.length ? comPeca : novos).slice(0, 3).join(' | '),
      alerta, pasta ? pasta.link : '', pz['fatal'] ? pData(String(pz['fatal']).slice(0, 10)) : '',
      pz['conclusao'] ? pData(String(pz['conclusao']).slice(0, 10)) : '', String(pz['processo'] || ''), String(pz['id'] || '')]);
  });
  linhas.sort(function (a, b) { return a[0] - b[0]; });
  pEscrever('Prazos da semana', ['prazo', 'status', 'advogado', 'cliente (EasyJur)', 'descrição', 'peça',
    'pasta encontrada', 'arquivos novos desde o lançamento', 'exemplos', 'alerta', 'pasta', 'fatal', 'concluído em',
    'processo', 'id EasyJur'], linhas, [[1, 'dd/MM/yyyy'], [12, 'dd/MM/yyyy'], [13, 'dd/MM/yyyy']]);

  pEquipeSincronizar();
  pTimesheet(pastas, porId, ajustes, arqs);
  pValorHora();
  pRendimento();
  try { pDjen(); } catch (e) { Logger.log('Teses do DJEN não copiadas: ' + e); }
  pResumos();
  PropertiesService.getScriptProperties().setProperty('PAINEL_MONTADO_EM',
    Utilities.formatDate(new Date(), FUSO, 'yyyy-MM-dd HH:mm'));
  Logger.log('Painel: ' + pastas.length + ' pasta(s) de cliente, ' + Object.keys(ativos).length +
    ' com processo ativo achada(s), ' + parados.length + ' parado(s), ' + linhas.length + ' prazo(s)');
}

// ------------------------------------------------------------------ timesheet e valor da hora

function pTempoPadrao() {
  var sh = pAba('Tempo padrão');
  if (sh.getLastRow() < 2) {
    sh.clearContents();
    sh.getRange(1, 1, 1, 2).setValues([['palavra na descrição ou TIPO do EasyJur', 'minutos']]).setFontWeight('bold');
    sh.getRange(2, 1, PAINEL_TEMPO_PADRAO.length, 2).setValues(PAINEL_TEMPO_PADRAO);
    sh.getRange('D1').setValue('Vale só quando não há sessão de edição medida no Drive nem duração na agenda. ' +
      'A primeira palavra da lista que aparecer na descrição ganha; depois, o TIPO. Pode mudar os minutos à vontade.');
  }
  return sh.getRange(2, 1, sh.getLastRow() - 1, 2).getValues().filter(function (l) { return l[0] !== ''; })
    .map(function (l) { return [String(l[0]), Number(l[1]) || 0]; });
}

function pMinPadrao(item, tabela) {
  var desc = pNormal(item['descricao']), tipo = String(item['tipo'] || '');
  for (var i = 0; i < tabela.length; i++) {
    var k = tabela[i][0];
    if (k !== k.toUpperCase() && desc.indexOf(pNormal(k)) >= 0) return tabela[i][1];
  }
  for (var j = 0; j < tabela.length; j++) if (tabela[j][0] === tipo) return tabela[j][1];
  return 30;
}

function pDuracao(item) {
  var a = String(item['hora_inicio'] || '').split(':'), b = String(item['hora_fim'] || '').split(':');
  var m = (+b[0] * 60 + +(b[1] || 0)) - (+a[0] * 60 + +(a[1] || 0));
  return m > 0 && m < 12 * 60 ? m : 0;
}

function pMaisDias(txt, n) { return pDia(new Date(pData(txt).getTime() + n * 864e5)); }

/** Mesmo nome de pessoa? 1º nome igual e todas as palavras do nome mais curto no mais longo
 * ("DANIELLE MARTINS ESTEVES" = "Danielle Martins Esteves Moreira"; o que vem entre parênteses não conta). */
function pMesmaPessoa(a, b) {
  var x = pPalavras(String(a || '').replace(/\(.*?\)/g, ' ')), y = pPalavras(String(b || '').replace(/\(.*?\)/g, ' '));
  if (!x.length || !y.length || x[0] !== y[0]) return false;
  var curto = x.length <= y.length ? x : y, longo = curto === x ? y : x;
  return curto.every(function (w) { return longo.indexOf(w) >= 0; });
}

var P_TS = null;   // última aba Timesheet montada nesta execução (pValorHora completa o valor de cada peça)
var P_TS_CAB = ['concluído em', 'pessoa', 'cliente', 'id_cliente', 'processo', 'tipo', 'descrição',
  'categoria', 'minutos', 'de onde vem o tempo', 'concluído atrasado', 'lançado em', 'prazo fatal', 'id_agenda',
  'pasta', 'começou em', 'terminou em', 'dias em que trabalhou', 'sessões (dia, horário e minutos)',
  'valor desta peça (R$)'];

function pHoraTxt(v) { return v instanceof Date ? Utilities.formatDate(v, FUSO, 'HH:mm') : String(v || '').slice(0, 5); }
function pDiaBr(dia) { return dia.slice(8, 10) + '/' + dia.slice(5, 7) + '/' + dia.slice(0, 4); }

/** Início, fim, dias e o detalhe das sessões de trabalho (ex.: 2 h num dia + 3 h noutro). */
function pResumoSessoes(lista) {
  if (!lista.length) return ['', '', '', ''];
  var l = lista.slice().sort(function (a, b) { var x = a.dia + a.ini, y = b.dia + b.ini; return x < y ? -1 : x > y ? 1 : 0; });
  var dias = {};
  l.forEach(function (s) { dias[s.dia] = 1; });
  var u = l[l.length - 1];
  return [pDiaBr(l[0].dia) + (l[0].ini ? ' ' + l[0].ini : ''), pDiaBr(u.dia) + (u.fim ? ' ' + u.fim : ''),
    Object.keys(dias).length, l.map(function (s) {
      return pDiaBr(s.dia).slice(0, 5) + (s.ini ? ' ' + s.ini + '–' + s.fim : '') + ' (' + s.min + ' min)';
    }).join('; ').slice(0, 1000)];
}

function pTimesheet(pastas, porId, ajustes, arqs) {
  var agenda = pLerTabela('_agenda_easyjur');
  if (!agenda.length) return;
  var tabela = pTempoPadrao(), equipe = pEquipe();
  var escritorio = Session.getEffectiveUser().getEmail().toLowerCase();
  var nomeCli = {};
  pLerTabela('_clientes_easyjur').forEach(function (c) { nomeCli[String(c['id_pessoa'])] = c['nome']; });

  // sessões de trabalho da equipe por pasta de cliente
  var sess = {};
  arqs.forEach(function (a) {
    if (a['origem'] !== 'equipe' || !a['id_pasta_cliente']) return;
    var em = String(a['email'] || '').toLowerCase();
    (sess[String(a['id_pasta_cliente'])] = sess[String(a['id_pasta_cliente'])] || []).push({
      dia: dataTexto(a['data']), min: Number(a['minutos']) || 0, arquivo: a['arquivo'],
      ini: pHoraTxt(a['início']), fim: pHoraTxt(a['fim']),
      pessoa: em && em !== escritorio && equipe[em] ? equipe[em].nome : '', usada: false });
  });

  // tempo medido no computador (tempo_computador.py, 15/12/2026): Word, PDF, pasta, PJe, EasyJur e conversas do Claude.
  // Vira sessão da pasta do cliente só quando o texto aponta UM cliente; o resto é trabalho geral e não entra.
  var advs = {};
  agenda.forEach(function (it) { if (it['advogado']) advs[it['advogado']] = 1; });
  pLerTabela('_ctrl_computador').forEach(function (c) {
    var min = Number(c['minutos']) || 0, pa = min > 0 ? pAcharUnica(String(c['texto'] || ''), pastas) : null;
    if (!pa) return;
    (sess[pa.id] = sess[pa.id] || []).push({ dia: String(c['dia']).slice(0, 10), min: min, arquivo: c['origem'],
      ini: String(c['inicio'] || ''), fim: String(c['fim'] || ''), pessoa: pNomeAdv(c['pessoa'], advs), usada: false });
  });

  // itens concluídos: janela, pasta e categoria
  var itens = agenda.filter(function (it) { return /^\d{4}-/.test(String(it['conclusao'])); }).map(function (it) {
    var nome = it['nome_cliente'] || nomeCli[String(it['id_cliente'])] || '';
    var r = it['id_cliente'] && String(it['id_cliente']) !== '0' ? pPastaDe(nome, pastas, porId, ajustes) : null;
    var fim = String(it['conclusao'] || '').slice(0, 10), fatal = String(it['fatal'] || '').slice(0, 10);
    if (fatal && fim > pMaisDias(fatal, PAINEL_FOLGA_FATAL)) fim = pMaisDias(fatal, PAINEL_FOLGA_FATAL);
    var semCli = !it['id_cliente'] || String(it['id_cliente']) === '0';
    return { it: it, nome: nome, pasta: r ? r.p : null, ini: String(it['cadastro'] || '').slice(0, 10) || fim, fim: fim,
      atrasado: fatal && String(it['conclusao']).slice(0, 10) > fatal,
      cat: !semCli ? 'cliente' : PAINEL_COMERCIAL[it['tipo']] ? 'comercial' : 'interno',
      corrigir: semCli && it['tipo'] === 'PRAZO' && /\d{7}-?\d{2}\.?\d{4}/.test(it['descricao']) };
  });
  // cada sessão vai para o item daquela pasta que fecha primeiro e cuja janela a contém
  itens.slice().sort(function (a, b) { return a.fim < b.fim ? -1 : a.fim > b.fim ? 1 : 0; }).forEach(function (x) {
    x.sess = [];
    if (!x.pasta || PAINEL_EVENTOS[x.it['tipo']]) return;
    (sess[x.pasta.id] || []).forEach(function (s) {
      if (!s.usada && s.dia >= x.ini && s.dia <= x.fim) { s.usada = true; x.sess.push(s); }
    });
  });

  // horas lançadas à mão no timesheet do EasyJur, por item da agenda
  var ej = {};
  pLerTabela('_timesheet_easyjur').forEach(function (t) {
    var k = String(t['id_agenda']), n = t['responsavel'] || '';
    (ej[k] = ej[k] || {})[n] = (ej[k][n] || 0) + (Number(t['minutos']) || 0);
  });

  var linhas = [];
  itens.forEach(function (x) {
    var it = x.it, resp = it['advogado'] || '(sem responsável)', base = [String(it['conclusao']).slice(0, 10)];
    var porPessoa = {}, sessDe = {}, medido = 0;
    (x.sess || []).forEach(function (s) {
      var p = s.pessoa || resp;
      porPessoa[p] = (porPessoa[p] || 0) + s.min;
      (sessDe[p] = sessDe[p] || []).push(s);
      medido += s.min;
    });
    var fonte, partes, inf = ej[String(it['id'])];
    if (medido > 0) {
      fonte = 'medido (Drive/computador)';
      partes = Object.keys(porPessoa).filter(function (p) { return porPessoa[p] > 0; })
        .map(function (p) { return [p, porPessoa[p], pResumoSessoes(sessDe[p])]; });
    } else if (inf) {
      fonte = 'lançado no timesheet do EasyJur';
      partes = Object.keys(inf).map(function (n) { return [n || resp, inf[n], ['', '', '', '']]; });
    } else if (PAINEL_EVENTOS[it['tipo']] && pDuracao(it)) {
      var d = String(it['data'] || base[0]).slice(0, 10);
      fonte = 'duração da agenda';
      partes = [[resp, pDuracao(it), pResumoSessoes([{ dia: d, ini: pHoraTxt(it['hora_inicio']),
        fim: pHoraTxt(it['hora_fim']), min: pDuracao(it) }])]];
    } else {
      fonte = (x.sess || []).length ? 'tabela (arquivo sem histórico)' : 'tabela';
      partes = [[resp, pMinPadrao(it, tabela), ['', '', '', '']]];
    }
    partes.forEach(function (pp) {
      linhas.push([pData(base[0]), pp[0], x.nome, String(it['id_cliente'] || ''), String(it['processo'] || ''), it['tipo'],
        String(it['descricao'] || '').slice(0, 120), x.corrigir ? 'corrigir (prazo sem cliente)' : x.cat, pp[1], fonte,
        x.atrasado ? 'sim' : '', it['cadastro'] ? pData(it['cadastro']) : '', it['fatal'] ? pData(it['fatal']) : '',
        String(it['id']), x.pasta ? x.pasta.nome : ''].concat(pp[2], ['']));
    });
  });
  // trabalho na pasta do cliente sem prazo ou tarefa concluída por perto
  var porPasta = {}, cliDaPasta = {};
  itens.forEach(function (x) { if (x.pasta && x.it['id_cliente']) cliDaPasta[x.pasta.id] = [x.nome, String(x.it['id_cliente'])]; });
  Object.keys(sess).forEach(function (pid) {
    sess[pid].forEach(function (s) {
      if (s.usada || s.min <= 0) return;
      var k = pid + '|' + s.dia + '|' + (s.pessoa || '');
      var g = porPasta[k] = porPasta[k] || { pid: pid, dia: s.dia, pessoa: s.pessoa, min: 0, sess: [] };
      g.min += s.min; g.sess.push(s);
    });
  });
  Object.keys(porPasta).forEach(function (k) {
    var g = porPasta[k], pa = porId[g.pid], cl = cliDaPasta[g.pid] || [pa ? pa.nome : '', ''];
    linhas.push([pData(g.dia), g.pessoa || 'sem responsável (conta do escritório)', cl[0], cl[1], '', 'DRIVE',
      'trabalho na pasta sem prazo ou tarefa concluída no EasyJur', 'cliente', g.min, 'medido (Drive/computador)', '', '', '', '',
      pa ? pa.nome : ''].concat(pResumoSessoes(g.sess), ['']));
  });
  linhas.sort(function (a, b) { return b[0] - a[0]; });
  P_TS = linhas;
  pEscreverTimesheet();
  Logger.log('Timesheet: ' + linhas.length + ' linha(s) de ' + itens.length + ' item(ns) concluído(s)');
}

/** Conversas de WhatsApp com cada cliente (planilha das Conversas do dia, desde 27/11/2026). */
function pLerConversas() {
  try {
    var sh = SpreadsheetApp.openById(PLANILHA_ID).getSheetByName(ABA_DADOS);
    if (!sh || sh.getLastRow() < 2) return [];
    var v = sh.getDataRange().getValues(), cab = v.shift();
    return v.map(function (l) { var o = {}; cab.forEach(function (c, i) { o[c] = l[i]; }); return o; });
  } catch (e) { return []; }
}

function pEscreverTimesheet() {
  pEscrever('Timesheet', P_TS_CAB, P_TS, [[1, 'dd/MM/yyyy'], [4, '@'], [5, '@'], [12, 'dd/MM/yyyy'], [13, 'dd/MM/yyyy'],
    [14, '@'], [16, '@'], [17, '@'], [20, 'R$ #,##0']]);
}

function pValorHora() {
  var ts = pLerTabela('Timesheet');
  if (!ts.length) return;
  var hoje = pDia(new Date()), ha90 = pMaisDias(hoje, -90), ha365 = pMaisDias(hoje, -365);
  var rec = pLerTabela('_receitas_easyjur').filter(function (r) { return /^1\./.test(String(r['plano'])); });
  var rep = pLerTabela('_repasses_easyjur');
  var porRec = {};
  rec.forEach(function (r) { porRec[String(r['id'])] = r; });

  // clientes: receita, repasses a associados, horas (todas, desde o início dos registros)
  var cli = {};
  function c(id, nome) {
    id = String(id || '');
    if (!cli[id]) cli[id] = { id: id, nome: nome || '', receita: 0, receita12: 0, repAssoc: 0, min: 0, porPessoa: {},
      ult: '', itens: 0, prazos: 0, outros: 0, prim: '', and: 0, and12: 0, conv: 0, msgCli: 0, msgEsc: 0, ids: {} };
    if (nome && !cli[id].nome) cli[id].nome = nome;
    return cli[id];
  }
  rec.forEach(function (r) {
    if (!r['id_cliente']) return;
    var x = c(r['id_cliente']), v = Number(r['valor']) || 0;
    x.receita += v;
    if (String(r['pagamento']).slice(0, 10) >= ha365) x.receita12 += v;
  });
  rep.forEach(function (r) {
    if (r['grupo'] !== 'associados') return;
    var origem = porRec[String(r['id_receita'])], id = r['id_cliente'] || (origem && origem['id_cliente']);
    if (id) c(id).repAssoc += Number(r['valor']) || 0;
  });
  var pes = {};
  function p(nome) {
    return pes[nome] = pes[nome] || { nome: nome, min: 0, min90: 0, gerado: 0, recebido: 0, recebido12: 0, itens: 0,
      atrasados: 0, comercial: 0, interno: 0 };
  }
  ts.forEach(function (t) {
    var m = Number(t['minutos']) || 0, dia = dataTexto(t['concluído em']), pe = p(String(t['pessoa']));
    pe.min += m; if (dia >= ha90) pe.min90 += m;
    if (t['id_agenda']) { pe.itens++; if (t['concluído atrasado'] === 'sim') pe.atrasados++; }
    if (t['categoria'] === 'comercial') pe.comercial += m;
    if (t['categoria'] === 'interno') pe.interno += m;
    if (!t['id_cliente']) return;
    var x = c(t['id_cliente'], t['cliente']);
    x.min += m; x.itens++; x.porPessoa[pe.nome] = (x.porPessoa[pe.nome] || 0) + m;
    if (dia > x.ult) x.ult = dia;
    if (t['id_agenda'] && !x.ids[t['id_agenda']]) { x.ids[t['id_agenda']] = 1; if (t['tipo'] === 'PRAZO') x.prazos++; else x.outros++; }
    var ini = t['lançado em'] ? dataTexto(t['lançado em']) : dia;
    if (ini && (!x.prim || ini < x.prim)) x.prim = ini;
  });
  // movimentações do processo e conversas com o cliente
  pLerTabela('_andamentos_easyjur').forEach(function (a) {
    var x = c(a['id_pessoa']); x.and = Number(a['andamentos']) || 0; x.and12 = Number(a['andamentos_12m']) || 0;
  });
  pLerConversas().forEach(function (v) {
    if (!v['id_pessoa_easyjur']) return;
    var x = c(v['id_pessoa_easyjur'], v['nome']);
    x.conv++; x.msgCli += Number(v['msgs_cliente']) || 0;
    x.msgEsc += (Number(v['msgs_equipe']) || 0) + (Number(v['msgs_annie']) || 0);
  });
  var nomes = {};
  pLerTabela('_clientes_easyjur').forEach(function (k) { nomes[String(k['id_pessoa'])] = k['nome']; });
  Object.keys(cli).forEach(function (k) { if (!cli[k].nome && nomes[k]) cli[k].nome = nomes[k]; });
  // valor de cada peça = o que o cliente pagou × (minutos da peça ÷ todos os minutos gastos com o cliente)
  if (P_TS) {
    P_TS.forEach(function (l) {
      var x = cli[String(l[3] || '')];
      l[19] = x && x.min && x.receita && l[8] ? Math.round(x.receita * l[8] / x.min) : '';
    });
    pEscreverTimesheet();
  }
  // parte de cada pessoa no que o cliente pagou, pelas horas
  Object.keys(cli).forEach(function (k) {
    var x = cli[k];
    if (!x.min || !x.receita) return;
    Object.keys(x.porPessoa).forEach(function (n) { p(n).gerado += x.receita * x.porPessoa[n] / x.min; });
  });
  rep.forEach(function (r) {   // recebido = só repasse pago
    if (!/^pago/i.test(String(r['status']))) return;
    var quem = Object.keys(pes).filter(function (n) { return pMesmaPessoa(n, r['recebedor']); })[0];
    if (!quem) return;
    pes[quem].recebido += Number(r['valor']) || 0;
    if (String(r['data']).slice(0, 10) >= ha365) pes[quem].recebido12 += Number(r['valor']) || 0;
  });

  var lp = Object.keys(pes).map(function (n) {
    var e = pes[n], h = e.min / 60;
    return [n, Math.round(h * 10) / 10, Math.round(e.min90 / 6) / 10, e.itens, e.itens ? e.atrasados / e.itens : 0,
      Math.round(e.gerado), h ? Math.round(e.gerado / h) : 0, Math.round(e.recebido), h ? Math.round(e.recebido / h) : 0,
      Math.round(e.comercial / 6) / 10, Math.round(e.interno / 6) / 10];
  }).sort(function (a, b) { return b[1] - a[1]; });
  pEscrever('Valor da hora', ['pessoa', 'horas (desde o início)', 'horas (90 dias)', 'prazos e tarefas concluídos',
    '% concluídos atrasados', 'honorários gerados (R$)', 'valor gerado por hora (R$)', 'repasses recebidos (R$)',
    'recebido por hora (R$)', 'horas comerciais', 'horas internas'], lp, [[5, '0%'], [6, 'R$ #,##0'], [7, 'R$ #,##0'],
    [8, 'R$ #,##0'], [9, 'R$ #,##0']]);

  var hojeTxt = pDia(new Date());
  var lc = Object.keys(cli).map(function (k) { return cli[k]; }).filter(function (x) { return x.min || x.receita || x.and; })
    .map(function (x) {
      var h = x.min / 60, liq = x.receita - x.repAssoc;
      var quem = Object.keys(x.porPessoa).sort(function (a, b) { return x.porPessoa[b] - x.porPessoa[a]; })
        .map(function (n) { return n + ' ' + Math.round(x.porPessoa[n] / x.min * 100) + '%'; }).slice(0, 3).join(', ');
      return [x.nome || '(cliente ' + x.id + ')', x.id, Math.round(x.receita), Math.round(x.receita12), Math.round(h * 10) / 10,
        h ? Math.round(x.receita / h) : '', Math.round(x.repAssoc), h ? Math.round(liq / h) : '', x.itens, quem,
        x.ult ? pData(x.ult) : '', x.prazos, x.outros, x.and, x.and12, x.conv, x.msgCli, x.msgEsc,
        x.prim ? Math.round((pData(hojeTxt) - pData(x.prim)) / 864e5) : '',
        x.prazos ? Math.round(x.receita / x.prazos) : '', x.and ? Math.round(x.receita / x.and) : ''];
    }).sort(function (a, b) { return b[2] - a[2] || b[4] - a[4]; });
  pEscrever('Rentabilidade por cliente', ['cliente', 'id_cliente', 'honorários recebidos (R$)', 'honorários 12 meses (R$)',
    'horas trabalhadas', 'valor por hora (R$)', 'repasses a associados (R$)', 'valor por hora líquido (R$)',
    'itens no timesheet', 'quem trabalhou', 'último trabalho', 'prazos e manifestações', 'tarefas, reuniões e audiências',
    'movimentações no processo', 'movimentações 12 meses', 'conversas no WhatsApp (desde 27/11/2026)',
    'mensagens do cliente', 'mensagens do escritório ao cliente', 'dias desde o 1º registro', 'R$ por prazo',
    'R$ por movimentação'], lc, [[2, '@'], [3, 'R$ #,##0'], [4, 'R$ #,##0'],
    [6, 'R$ #,##0'], [7, 'R$ #,##0'], [8, 'R$ #,##0'], [11, 'dd/MM/yyyy'], [20, 'R$ #,##0'], [21, 'R$ #,##0']]);
}

/** Rendimento por entrega (04/12/2026): sem medir tempo. Cada prazo, audiência ou outra tarefa concluída no EasyJur
 * com cliente é uma entrega de quem é o responsável (com dois responsáveis, metade para cada). O que o cliente pagou
 * é repartido entre os advogados pelo peso das entregas de cada um nele: prazo e audiência valem 1, o resto vale 0,5.
 * Abas: "Rendimento por advogado" e "Rendimento por caso". */
var PAINEL_PESO_ENTREGA = { PRAZO: 1, AUDIENCIA: 1, JULGAMENTO: 1, PERICIA: 1 };
function pRendimento() {
  var agenda = pLerTabela('_agenda_easyjur');
  if (!agenda.length) return;
  var hoje = pDia(new Date()), ha365 = pMaisDias(hoje, -365);
  var rec = pLerTabela('_receitas_easyjur').filter(function (r) { return /^1\./.test(String(r['plano'])); });
  var rep = pLerTabela('_repasses_easyjur'), porRec = {};
  rec.forEach(function (r) { porRec[String(r['id'])] = r; });
  var nomeEq = {}, nomeCli = {}, ativos = {};
  var fora = {};   // 04/12: colaboradores (Thalyta) ficam fora do rendimento; só advogados repartem os honorários
  pLerTabela('_equipe_easyjur').forEach(function (u) {
    nomeEq[String(u['id'])] = u['nome']; if (/colaborador/i.test(String(u['tipo'] || ''))) fora[String(u['id'])] = 1;
  });
  pLerTabela('_clientes_easyjur').forEach(function (k) { nomeCli[String(k['id_pessoa'])] = k['nome']; ativos[String(k['id_pessoa'])] = 1; });

  var cs = {}, ps = {};
  function caso(id) {
    return cs[id] = cs[id] || { id: id, nome: nomeCli[id] || '', receita: 0, receita12: 0, repAssoc: 0, ini: '', ult: '',
      prazos: 0, aud: 0, outras: 0, pontos: 0, porPessoa: {} };
  }
  function pessoa(n) {
    return ps[n] = ps[n] || { nome: n, prazos12: 0, aud12: 0, outras12: 0, itens12: 0, atras12: 0, cli12: {}, pontos: {},
      atrib: 0, atrib12: 0, meses: 0, pontosTot: 0, principal: 0, rep12: 0 };
  }
  function cedo(x, d) { if (d && (!x.ini || d < x.ini)) x.ini = d; }
  rec.forEach(function (r) {
    if (!r['id_cliente'] || String(r['id_cliente']) === '0') return;
    var x = caso(String(r['id_cliente'])), v = Number(r['valor']) || 0, d = String(r['pagamento']).slice(0, 10);
    x.receita += v; if (d >= ha365) x.receita12 += v; cedo(x, d);
  });
  rep.forEach(function (r) {
    if (r['grupo'] !== 'associados') return;
    var o = porRec[String(r['id_receita'])], id = r['id_cliente'] || (o && o['id_cliente']);
    if (id && String(id) !== '0') caso(String(id)).repAssoc += Number(r['valor']) || 0;
  });
  agenda.forEach(function (it) {
    var fim = String(it['conclusao'] || '').slice(0, 10), id = String(it['id_cliente'] || '');
    if (!/^\d{4}-/.test(fim) || !id || id === '0') return;
    var ids = [String(it['id_advogado'] || '')];
    if (it['id_advogado2'] && String(it['id_advogado2']) !== ids[0]) ids.push(String(it['id_advogado2']));
    ids = ids.filter(function (k) { return !fora[k]; });
    if (!ids.length) return;   // só colaborador: não entra na conta
    var x = caso(id), tipo = String(it['tipo'] || ''), peso = PAINEL_PESO_ENTREGA[tipo] || 0.5;
    if (!x.nome) x.nome = it['nome_cliente'] || '';
    if (tipo === 'PRAZO') x.prazos++; else if (PAINEL_PESO_ENTREGA[tipo]) x.aud++; else x.outras++;
    x.pontos += peso; cedo(x, String(it['cadastro'] || '').slice(0, 10) || fim);
    if (fim > x.ult) x.ult = fim;
    var quem = ids.map(function (k, i) { return nomeEq[k] || (i === 0 && it['advogado']) || 'sem responsável'; });
    quem.forEach(function (n) {
      var p = pessoa(n), parte = peso / quem.length;
      p.pontos[id] = (p.pontos[id] || 0) + parte; x.porPessoa[n] = (x.porPessoa[n] || 0) + parte;
      if (fim < ha365) return;
      p.itens12++; p.cli12[id] = 1;
      if (tipo === 'PRAZO') p.prazos12++; else if (PAINEL_PESO_ENTREGA[tipo]) p.aud12++; else p.outras12++;
      var fatal = String(it['fatal'] || '').slice(0, 10);
      if (fatal && fim > fatal) p.atras12++;
    });
  });
  function meses(x) { return x.ini ? Math.max(1, (pData(hoje) - pData(x.ini)) / (30.44 * 864e5)) : 0; }
  Object.keys(ps).forEach(function (n) {
    var p = ps[n];
    Object.keys(p.pontos).forEach(function (id) {
      var x = cs[id], parte = x.pontos ? p.pontos[id] / x.pontos : 0;
      p.atrib += x.receita * parte; p.atrib12 += x.receita12 * parte; p.meses += meses(x) * parte; p.pontosTot += p.pontos[id];
      if (ativos[id] && parte >= 0.5) p.principal++;
    });
  });
  rep.forEach(function (r) {
    if (!/^pago/i.test(String(r['status'])) || String(r['data']).slice(0, 10) < ha365) return;
    var n = Object.keys(ps).filter(function (k) { return pMesmaPessoa(k, r['recebedor']); })[0];
    if (n) ps[n].rep12 += Number(r['valor']) || 0;
  });
  var la = Object.keys(ps).filter(function (n) { return n !== 'sem responsável'; }).map(function (n) {
    var p = ps[n], ent12 = p.prazos12 + p.aud12 + p.outras12;
    return [n, p.prazos12, p.aud12, p.outras12, p.itens12 ? p.atras12 / p.itens12 : 0, Object.keys(p.cli12).length,
      p.principal, Math.round(p.atrib), Math.round(p.atrib12), p.pontosTot ? Math.round(p.atrib / p.pontosTot) : 0,
      p.meses ? Math.round(p.atrib / p.meses) : 0, Math.round(p.rep12), ent12 ? Math.round(p.rep12 / ent12) : 0];
  }).sort(function (a, b) { return b[8] - a[8]; });
  pEscrever('Rendimento por advogado', ['pessoa', 'prazos (12 meses)', 'audiências (12 meses)', 'outras entregas (12 meses)',
    '% concluídas depois do fatal', 'clientes atendidos (12 meses)', 'casos ativos em que é a principal',
    'honorários atribuídos (desde o início)', 'honorários atribuídos (12 meses)', 'R$ por entrega', 'R$ por mês de caso',
    'repasses pagos (12 meses)', 'repasse por entrega (12 meses)'], la,
    [[5, '0%'], [8, 'R$ #,##0'], [9, 'R$ #,##0'], [10, 'R$ #,##0'], [11, 'R$ #,##0'], [12, 'R$ #,##0'], [13, 'R$ #,##0']]);

  var lc = Object.keys(cs).map(function (k) { return cs[k]; }).filter(function (x) { return x.receita || x.pontos; }).map(function (x) {
    var m = meses(x), liq = x.receita - x.repAssoc;
    var quem = Object.keys(x.porPessoa).sort(function (a, b) { return x.porPessoa[b] - x.porPessoa[a]; })
      .map(function (n) { return n + ' ' + Math.round(x.porPessoa[n] / x.pontos * 100) + '%'; }).slice(0, 2).join(', ');
    return [x.nome || '(cliente ' + x.id + ')', x.id, ativos[x.id] ? 'sim' : 'não', Math.round(x.receita), Math.round(x.receita12),
      Math.round(x.repAssoc), Math.round(liq), x.ini ? pData(x.ini) : '', Math.round(m * 10) / 10, x.prazos, x.aud, x.outras,
      x.pontos ? Math.round(liq / x.pontos) : '', m ? Math.round(liq / m) : '', quem, x.ult ? pData(x.ult) : ''];
  }).sort(function (a, b) { return b[3] - a[3]; });
  pEscrever('Rendimento por caso', ['cliente', 'id_cliente', 'processo ativo', 'honorários recebidos (R$)',
    'honorários 12 meses (R$)', 'repasses a associados (R$)', 'líquido para o escritório (R$)', 'início do caso',
    'meses de caso', 'prazos', 'audiências', 'outras entregas', 'líquido por entrega (R$)', 'líquido por mês de caso (R$)',
    'quem trabalhou', 'última entrega'], lc, [[2, '@'], [4, 'R$ #,##0'], [5, 'R$ #,##0'], [6, 'R$ #,##0'], [7, 'R$ #,##0'],
    [8, 'dd/MM/yyyy'], [13, 'R$ #,##0'], [14, 'R$ #,##0'], [16, 'dd/MM/yyyy']]);
}

/**
 * Teses do DJEN no painel (16/12/2026, pedido do Dr. Lucas). O painel.html da base (harness, pasta "teses-djen",
 * gerado por gerar_painel.py) é copiado em pedaços para a aba oculta "_djen" da planilha; o site devolve a página
 * inteira só depois da senha (ação "djen"). A base não vai para o GitHub (regra 11: não publicar fora).
 */
var PAINEL_DJEN_PASTA = 'teses-djen';
function pDjen() {
  var achado = null, it = DriveApp.getFilesByName('painel.html');
  while (it.hasNext()) {
    var f = it.next(), pais = f.getParents();
    if (pais.hasNext() && pais.next().getName() === PAINEL_DJEN_PASTA && (!achado || f.getLastUpdated() > achado.getLastUpdated())) achado = f;
  }
  if (!achado) { Logger.log('Teses do DJEN: painel.html não encontrado'); return 0; }
  var txt = achado.getBlob().getDataAsString('UTF-8'), pedacos = [];
  for (var i = 0; i < txt.length; i += 45000) pedacos.push([txt.slice(i, i + 45000)]);
  var sh = pAba('_djen');
  sh.clearContents();
  sh.getRange(1, 1).setValue(Utilities.formatDate(achado.getLastUpdated(), FUSO, 'yyyy-MM-dd HH:mm'));
  sh.getRange(2, 1, pedacos.length, 1).setNumberFormat('@').setValues(pedacos);
  sh.hideSheet();
  return pedacos.length;
}

/** Rode só depois do ok do Dr. Lucas: dá acesso de edição às pastas Processos e OC para cada e-mail da aba Equipe
 * marcado SIM na coluna G (o Google manda o convite por e-mail). Quem já tem acesso fica como está. */
function painelCompartilhar() {
  var sh = pAba('Equipe'), feitos = [];
  if (sh.getLastRow() < 2) return;
  sh.getRange(2, 1, sh.getLastRow() - 1, 7).getValues().forEach(function (l) {
    var email = String(l[0] || '').trim().toLowerCase();
    if (!email || !/^sim$/i.test(String(l[6]).trim())) return;
    PAINEL_COMPARTILHAR.forEach(function (pasta) {
      var ja = (Drive.Permissions.list(pasta, { fields: 'permissions(emailAddress,role)' }).permissions || [])
        .some(function (x) { return String(x.emailAddress || '').toLowerCase() === email; });
      if (ja) return;
      Drive.Permissions.create({ role: 'writer', type: 'user', emailAddress: email }, pasta,
        { sendNotificationEmail: true, emailMessage: 'Acesso às pastas dos clientes do escritório, para o painel de gestão.' });
      feitos.push(email + ' → ' + pasta);
    });
  });
  Logger.log(feitos.length ? 'Compartilhado: ' + feitos.join('; ') : 'Nada novo para compartilhar.');
}

/** Nomes dos arquivos criados ou alterados desde `desde` na pasta do cliente e subpastas (até 4 níveis). */
function pArquivosDesde(pastaId, desde) {
  var nomes = [], fila = [[pastaId, 0]];
  while (fila.length) {
    var it = fila.shift();
    pTodas({ q: "'" + it[0] + "' in parents and trashed = false", fields: 'nextPageToken,files(id,name,mimeType,createdTime,modifiedTime)',
      pageSize: 1000 }).forEach(function (f) {
      if (f.mimeType === 'application/vnd.google-apps.folder') { if (it[1] < 4) fila.push([f.id, it[1] + 1]); return; }
      if (new Date(f.modifiedTime) >= desde || new Date(f.createdTime) >= desde) nomes.push(f.name);
    });
  }
  return nomes;
}

/** Abas só de fórmulas (recalculam sozinhas, inclusive quando o custo da hora muda). */
function pResumos() {
  var ult30 = '"&TEXT(TODAY()-30;"yyyy-mm-dd")&"';
  var sh = pAba('Atividades por cliente');
  sh.clearContents();
  sh.getRange('A1').setValue('Últimos 30 dias, trabalho da equipe (origem = equipe)').setFontWeight('bold');
  sh.getRange('A2').setFormula('=IFERROR(QUERY(Arquivos!A:R;"select B, C, count(L), sum(J), sum(K), max(A) ' +
    'where D = \'equipe\' and B <> \'\' and A >= date \'' + ult30 + '\' group by B, C order by count(L) desc ' +
    'label B \'cliente\', C \'área\', count(L) \'atividades\', sum(J) \'minutos\', sum(K) \'custo (R$)\', ' +
    'max(A) \'última\' format max(A) \'dd/mm/yyyy\'";1);"sem dados ainda")');
  sh.getRange('F3:F').setNumberFormat('dd/MM/yyyy');  // o QUERY entrega a data como número
  sh.getRange('I1').setValue('Hoje').setFontWeight('bold');
  sh.getRange('I2').setFormula('=IFERROR(QUERY(Arquivos!A:R;"select B, count(L), sum(J) where D = \'equipe\' ' +
    'and A = date \'"&TEXT(TODAY();"yyyy-mm-dd")&"\' group by B order by count(L) desc label B \'cliente\', ' +
    'count(L) \'atividades\', sum(J) \'minutos\'";1);"nada hoje ainda")');

  sh = pAba('Por pessoa e dia');
  sh.clearContents();
  sh.getRange('A1').setValue('Cada pessoa em cada dia (a lista dos arquivos está na aba Arquivos)').setFontWeight('bold');
  sh.getRange('A2').setFormula('=IFERROR(QUERY(Arquivos!A:R;"select A, E, count(L), sum(J), sum(K) ' +
    'where D = \'equipe\' group by A, E order by A desc label A \'dia\', E \'pessoa\', count(L) \'arquivos\', ' +
    'sum(J) \'minutos\', sum(K) \'custo (R$)\'";1);"sem dados ainda")');
  sh.getRange('A:A').setNumberFormat('dd/MM/yyyy');

  sh = pAba('Custo por cliente');
  sh.clearContents();
  sh.getRange('A1').setValue('Custo por cliente e por mês (horas x custo da hora da aba Equipe)').setFontWeight('bold');
  sh.getRange('A2').setFormula('=IFERROR(QUERY(Arquivos!A:R;"select B, year(A), month(A)+1, sum(J), sum(K), count(L) ' +
    'where D = \'equipe\' and B <> \'\' group by B, year(A), month(A)+1 order by year(A) desc, month(A)+1 desc, ' +
    'sum(K) desc label B \'cliente\', year(A) \'ano\', month(A)+1 \'mês\', sum(J) \'minutos\', sum(K) \'custo (R$)\', ' +
    'count(L) \'atividades\'";1);"sem dados ainda")');
  sh.getRange('I1').setValue('Custo por tipo de atividade (arquivo), 30 dias').setFontWeight('bold');
  sh.getRange('I2').setFormula('=IFERROR(QUERY(Arquivos!A:R;"select B, L, sum(J), sum(K) where D = \'equipe\' ' +
    'and J > 0 and A >= date \'' + ult30 + '\' group by B, L order by sum(K) desc label B \'cliente\', ' +
    'L \'arquivo\', sum(J) \'minutos\', sum(K) \'custo (R$)\'";1);"sem dados ainda")');

  sh = pAba('Visão do cliente');
  sh.getRange('A1').setValue('Digite parte do nome do cliente →').setFontWeight('bold');
  if (!sh.getRange('B1').getValue()) sh.getRange('B1').setValue('Alexander');
  sh.getRange('A3').setValue('Arquivos').setFontWeight('bold');
  sh.getRange('A4').setFormula('=IFERROR(FILTER({Arquivos!A2:A\\Arquivos!E2:E\\Arquivos!G2:G\\Arquivos!J2:J\\' +
    'Arquivos!K2:K\\Arquivos!L2:L};ISNUMBER(SEARCH($B$1;Arquivos!B2:B)));"nada")');
  sh.getRange('H3').setValue('Prazos').setFontWeight('bold');
  sh.getRange('H4').setFormula('=IFERROR(FILTER({\'Prazos da semana\'!A2:A\\\'Prazos da semana\'!F2:F\\' +
    '\'Prazos da semana\'!J2:J};ISNUMBER(SEARCH($B$1;\'Prazos da semana\'!D2:D&\'Prazos da semana\'!G2:G)));"nada")');
  sh.getRange('L3').setValue('WhatsApp (60 dias)').setFontWeight('bold');
  sh.getRange('L4').setFormula('=IFERROR(FILTER({\'Conversas (WhatsApp)\'!A2:A\\\'Conversas (WhatsApp)\'!F2:F\\' +
    '\'Conversas (WhatsApp)\'!G2:G\\\'Conversas (WhatsApp)\'!H2:H};ISNUMBER(SEARCH($B$1;' +
    '\'Conversas (WhatsApp)\'!B2:B)));"nada")');
  sh.getRange('M:M').setNumberFormat('0');
  sh.getRange('A:A').setNumberFormat('dd/MM/yyyy');
  sh.getRange('H:H').setNumberFormat('dd/MM/yyyy');
  sh.getRange('L:L').setNumberFormat('dd/MM/yyyy');
}

// ------------------------------------------------------------------ instalação e rodadas

function painelDiario() {
  painelVarrer(PAINEL_DIAS_DIARIO);
  painelMontar();
}

/** Rode uma vez: os 30 últimos dias (se passar de 5 min, rode painelVarrer(15) e depois painelMontar()). */
function painelInicial() {
  painelVarrer(30);
  painelMontar();
}

/** Rode uma vez no editor: cria as abas fixas e os gatilhos das 7h e das 20h. */
function painelConfigurar() {
  var eq = pAba('Equipe');
  if (eq.getLastRow() === 0) {
    eq.getRange(1, 1, 1, P_EQ_CAB.length).setValues([P_EQ_CAB]).setFontWeight('bold');
    eq.getRange(2, 1, 1, 4).setValues([[Session.getEffectiveUser().getEmail(), 'conta do escritório (login comum)',
      '', 'enquanto a equipe usa o mesmo login']]);
  }
  var como = pAba('Como ler');
  como.clearContents();
  como.getRange(1, 1, 9, 1).setValues([
    ['Painel de Gestão: atualizado sozinho às 7h e às 20h (sem IA).'],
    ['Arquivos: cada arquivo criado ou editado nas pastas dos clientes, com quem fez, quando e quanto tempo.'],
    ['Tempo só existe em arquivo do Google (Documentos, Planilhas): sessões de edição, mínimo de 5 min cada.'],
    ['Word, PDF e imagem contam como atividade com 0 minuto. Tempo só aberto, sem editar, o Google não registra.'],
    ['Quem fez = login do Google que salvou. Enquanto todos usam a conta do escritório, aparece "conta do escritório".'],
    ['Origem: equipe (trabalho do escritório), automático (WhatsApp salvo pela Za.Ia) ou cliente/terceiro.'],
    ['Custo = minutos ÷ 60 × custo da hora da pessoa na aba Equipe (muda na hora em que o valor é trocado).'],
    ['Prazos da semana vêm do EasyJur; o alerta diz se a pasta do cliente tem documento novo para o prazo.'],
    ['Pasta errada ou não achada num prazo: escreva o nome do cliente e o link da pasta na aba Ajustes de pasta.']
  ]);
  pAjustes();
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'painelDiario') ScriptApp.deleteTrigger(t);
  });
  ScriptApp.newTrigger('painelDiario').timeBased().everyDays(1).atHour(7).nearMinute(0).inTimezone(FUSO).create();
  ScriptApp.newTrigger('painelDiario').timeBased().everyDays(1).atHour(20).nearMinute(15).inTimezone(FUSO).create();
  var pl = pPlanilha(), s1 = pl.getSheetByName('Página1') || pl.getSheetByName('Sheet1');
  if (s1 && pl.getSheets().length > 1) pl.deleteSheet(s1);
  Logger.log('Painel configurado: abas criadas e gatilhos das 7h e 20h. Agora rode painelInicial.');
}
