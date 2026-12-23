/**
 * Painel de Gestão — site (27/11/2026) — Esteves Advocacia.
 *
 * Projeto Apps Script PRÓPRIO ("Painel de Gestão - site"), separado da Ponte Planilha, publicado como App da Web:
 *   Executar como: "Eu" (conta do escritório)  |  Quem pode acessar: "Qualquer pessoa".
 * A porta é a SENHA DO PAINEL, que o próprio Dr. Lucas cadastra em Configurações do projeto > Propriedades do
 * script > SENHA_PAINEL (ninguém mais vê). O login do Google por pessoa não serve aqui: com duas contas no mesmo
 * Chrome o Google não abre o app. Errou 10 vezes, bloqueia 15 minutos. Trocar a senha desconecta todos os aparelhos.
 * A planilha continua sendo o banco de dados (montada pelo painel.gs, 7h e 20h15).
 *
 * Arquivos no editor: Código.gs (este) e index.html (painel_site.html no GitHub).
 * Endereço principal: GitHub Pages (repo painel-escritorio), que chama o doPost daqui sem cookies; o /exec
 * do Google também abre, mas falha em Chrome com duas contas logadas.
 * Repositório PÚBLICO: aqui só o código; o id da planilha fica vazio no GitHub e é colado no editor.
 */
var SITE_PLANILHA = '';   // id da planilha "Painel de Gestão – produtividade e custos"
var SITE_FUSO = 'America/Belem';
var SITE_DIAS = 120;      // até quantos dias de arquivos o site carrega

function doGet() {
  return HtmlService.createHtmlOutputFromFile('index')
    .setTitle('Painel de Gestão · Esteves Advocacia')
    .addMetaTag('viewport', 'width=device-width, initial-scale=1');
}

function sTexto(v, fmt) {
  if (v instanceof Date) return Utilities.formatDate(v, SITE_FUSO, fmt || 'yyyy-MM-dd');
  return v === null || v === undefined ? '' : v;
}

function sAba(pl, nome) {
  var sh = pl.getSheetByName(nome);
  if (!sh || sh.getLastRow() < 2) return [];
  var v = sh.getDataRange().getValues();
  v.shift();
  return v;
}

function sSenha() { return PropertiesService.getScriptProperties().getProperty('SENHA_PAINEL') || ''; }
function sFicha(senha) {  // o aparelho guarda só esta ficha, nunca a senha
  return Utilities.base64EncodeWebSafe(Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256,
    'painel-gestao|' + senha, Utilities.Charset.UTF_8));
}

/** Porta para a página hospedada fora do Google (GitHub Pages): POST com {acao, arg}, sem cookies. */
function doPost(e) {
  var r;
  try {
    var q = JSON.parse(e.postData.contents);
    r = q.acao === 'entrar' ? entrar(q.arg) : q.acao === 'dados' ? dados(q.arg) : q.acao === 'djen' ? djen(q.arg)
      : JSON.stringify({ erro: 'Ação desconhecida.' });
  } catch (x) { r = JSON.stringify({ erro: 'Pedido inválido.' }); }
  return ContentService.createTextOutput(r).setMimeType(ContentService.MimeType.JSON);
}

/** Confere a senha digitada e devolve a ficha que o navegador guarda. */
function entrar(senha) {
  var cache = CacheService.getScriptCache(), tent = Number(cache.get('tentativas') || 0), certa = sSenha();
  if (!certa) return JSON.stringify({ erro: 'A senha do painel ainda não foi cadastrada no Google.' });
  if (tent >= 10) return JSON.stringify({ erro: 'Muitas tentativas erradas. Espere 15 minutos.' });
  if (String(senha) !== certa) {
    cache.put('tentativas', String(tent + 1), 900);
    Utilities.sleep(700);
    return JSON.stringify({ erro: 'Senha incorreta.' });
  }
  return JSON.stringify({ ficha: sFicha(certa) });
}

/** Tudo que a página precisa, numa chamada só (a página filtra e soma no navegador). */
function dados(ficha) {
  var certa = sSenha();
  if (!certa || ficha !== sFicha(certa)) return JSON.stringify({ sair: true });
  var pl = SpreadsheetApp.openById(SITE_PLANILHA);
  var corte = Utilities.formatDate(new Date(Date.now() - SITE_DIAS * 864e5), SITE_FUSO, 'yyyy-MM-dd');
  var gravado = '';
  // Arquivos: data, cliente, área, origem, pessoa, ação, início, fim, minutos, custo, arquivo, tipo, link
  var arquivos = sAba(pl, 'Arquivos').filter(function (l) { return sTexto(l[0]) >= corte; }).map(function (l) {
    var g = String(sTexto(l[17], 'yyyy-MM-dd HH:mm'));
    if (g > gravado) gravado = g;
    return [sTexto(l[0]), l[1], l[2], l[3], l[4], l[6], String(sTexto(l[7], 'HH:mm')), String(sTexto(l[8], 'HH:mm')),
      Number(l[9]) || 0, Number(l[10]) || 0, l[11], l[12], l[14]];
  });
  // Prazos: prazo, status, advogado, cliente, descrição, peça, pasta achada, nº arquivos novos, exemplos, alerta, pasta,
  // fatal, concluído em, processo, id (16/12)
  var prazos = sAba(pl, 'Prazos da semana').map(function (l) {
    return [sTexto(l[0]), l[1], l[2], l[3], l[4], l[5], l[6], l[7], l[8], l[9], l[10], sTexto(l[11]), sTexto(l[12]),
      String(l[13] || ''), String(l[14] || '')];
  });
  // Parados (regra de 16/12): cliente, área, última ação, dias sem ação, processos ativos, última conversa, pasta,
  // situação (parado/aguardando), próximo item em aberto, movimentações 12 meses, de onde vem a última ação, id
  var parados = sAba(pl, 'Clientes parados').map(function (l) {
    return [l[0], l[1], String(sTexto(l[2])), l[3], l[4], sTexto(l[5]), l[6], String(l[7] || 'parado'), String(l[8] || ''),
      l[9] === '' || l[9] == null ? '' : Number(l[9]), String(l[10] || ''), String(l[11] || '')];
  });
  // Conversas: data, nome, tipo, total msgs, sem resposta, quem respondeu, 1ª msg, última msg (telefone fica de fora)
  var conversas = sAba(pl, 'Conversas (WhatsApp)').map(function (l) {
    return [sTexto(l[0]), l[1], l[3], Number(l[5]) || 0, l[6], l[7], String(sTexto(l[8], 'HH:mm')),
      String(sTexto(l[9], 'HH:mm'))];
  });
  var equipe = sAba(pl, 'Equipe').map(function (l) { return [l[1], Number(l[2]) || 0, l[3], String(l[0] || ''), String(l[6] || '')]; });
  // Timesheet (365 dias): dia, pessoa, cliente, id_cliente, tipo, descrição, categoria, minutos, fonte, atrasado, fatal
  var corte365 = Utilities.formatDate(new Date(Date.now() - 365 * 864e5), SITE_FUSO, 'yyyy-MM-dd');
  var timesheet = sAba(pl, 'Timesheet').filter(function (l) { return sTexto(l[0]) >= corte365; }).map(function (l) {
    return [sTexto(l[0]), l[1], l[2], String(l[3] || ''), l[5], String(l[6] || '').slice(0, 90), l[7], Number(l[8]) || 0,
      l[9], l[10], sTexto(l[12]), String(l[15] || ''), String(l[16] || ''), Number(l[17]) || 0,
      String(l[18] || '').slice(0, 300), Number(l[19]) || 0];
  });
  // Valor da hora: pessoa, horas, horas 90d, itens, % atrasados, gerado, gerado/h, recebido, recebido/h, comerciais, internas
  var valorHora = sAba(pl, 'Valor da hora');
  // Rentabilidade: cliente, id, honorários, 12 meses, horas, R$/h, repasses, R$/h líquido, itens, quem, último
  var rentab = sAba(pl, 'Rentabilidade por cliente').map(function (l) {
    return [l[0], String(l[1]), Number(l[2]) || 0, Number(l[3]) || 0, Number(l[4]) || 0, Number(l[5]) || 0,
      Number(l[6]) || 0, Number(l[7]) || 0, Number(l[8]) || 0, l[9], sTexto(l[10]), Number(l[11]) || 0, Number(l[12]) || 0,
      Number(l[13]) || 0, Number(l[14]) || 0, Number(l[15]) || 0, Number(l[16]) || 0, Number(l[17]) || 0, Number(l[18]) || 0,
      Number(l[19]) || 0, Number(l[20]) || 0];
  });
  // Rendimento por entrega (04/12): por advogado e por caso, sem medir tempo
  var rendAdv = sAba(pl, 'Rendimento por advogado').map(function (l) {
    return [l[0]].concat(l.slice(1, 13).map(function (v) { return Number(v) || 0; }));
  });
  var rendCaso = sAba(pl, 'Rendimento por caso').map(function (l) {
    return [l[0], String(l[1]), String(l[2]), Number(l[3]) || 0, Number(l[4]) || 0, Number(l[5]) || 0, Number(l[6]) || 0,
      sTexto(l[7]), Number(l[8]) || 0, Number(l[9]) || 0, Number(l[10]) || 0, Number(l[11]) || 0, Number(l[12]) || 0,
      Number(l[13]) || 0, String(l[14] || ''), sTexto(l[15])];
  });
  var pastas = sAba(pl, 'Pastas dos clientes');
  // Controladoria (12/12): abas ocultas _ctrl_* gravadas pelo despachante (controladoria_painel.py)
  var ctrl = { em: {} };
  ['prazos', 'vencidos', 'publicacoes', 'protocolo', 'semana', 'pecas', 'pecas_fila', 'pecas_saude'].forEach(function (p) {
    ctrl[p] = sAba(pl, '_ctrl_' + p).map(function (l) { return l.map(function (c) { return String(sTexto(c)); }); });
  });
  sAba(pl, '_ctrl_em').forEach(function (l) { ctrl.em[String(l[0])] = String(sTexto(l[1], 'yyyy-MM-dd HH:mm')); });
  return JSON.stringify({
    arquivos: arquivos, prazos: prazos, parados: parados, conversas: conversas, equipe: equipe,
    timesheet: timesheet, valorHora: valorHora, rentab: rentab, rendAdv: rendAdv, rendCaso: rendCaso,
    pastasAchadas: pastas.filter(function (l) { return l[2]; }).length, pastasTotal: pastas.length,
    deOutros: sAba(pl, 'Arquivos de outras contas').length,
    clientesAtivos: sAba(pl, '_clientes_easyjur').length, atualizado: gravado, ctrl: ctrl, comercial: sComercial(pl),
    djenEm: (function () { var sh = pl.getSheetByName('_djen'); return sh ? String(sTexto(sh.getRange(1, 1).getValue(), 'yyyy-MM-dd HH:mm')) : ''; })(),
    planilha: pl.getUrl()
  });
}

/**
 * Comercial (16/12/2026): a Thalyta sai da conta da equipe e entra uma linha geral "Comercial (SDR / fechador)".
 * O custo do mês é digitado na aba "Custo comercial" (o site cria a aba na primeira vez, sem valores).
 * Colunas: mês (AAAA-MM), custo do mês (R$), horas contratadas no mês, quem (opcional).
 */
function sComercial(pl) {
  var sh = pl.getSheetByName('Custo comercial');
  if (!sh) {
    sh = pl.insertSheet('Custo comercial');
    sh.getRange(1, 1, 1, 4).setValues([['mês (AAAA-MM)', 'custo do mês (R$)', 'horas contratadas no mês', 'quem (opcional)']])
      .setFontWeight('bold');
    sh.getRange('A:A').setNumberFormat('@');
    sh.setFrozenRows(1);
    return [];
  }
  return sAba(pl, 'Custo comercial').filter(function (l) { return l[0]; }).map(function (l) {
    return [String(sTexto(l[0], 'yyyy-MM')).slice(0, 7), Number(l[1]) || 0, Number(l[2]) || 0, String(l[3] || '')];
  });
}

/** Página das Teses do DJEN (aba oculta _djen, copiada pelo painel.gs), só com a senha. */
function djen(ficha) {
  var certa = sSenha();
  if (!certa || ficha !== sFicha(certa)) return JSON.stringify({ sair: true });
  var sh = SpreadsheetApp.openById(SITE_PLANILHA).getSheetByName('_djen');
  if (!sh || sh.getLastRow() < 2) return JSON.stringify({ erro: 'As teses do DJEN ainda não foram copiadas para o painel.' });
  var v = sh.getRange(2, 1, sh.getLastRow() - 1, 1).getValues();
  return JSON.stringify({ html: v.map(function (l) { return String(l[0]); }).join(''),
    em: String(sTexto(sh.getRange(1, 1).getValue(), 'yyyy-MM-dd HH:mm')) });
}
