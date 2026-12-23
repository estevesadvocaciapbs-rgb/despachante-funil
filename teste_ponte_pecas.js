// Teste offline da ponte v16: leitura para o painel "Criador de peças". Só dados inventados. Rodar: node teste_ponte_pecas.js
const fs = require('fs'), assert = require('assert');
const src = fs.readFileSync(__dirname + '/ponte_google_agenda.gs', 'utf8');
const todos = {}; let seq = 0;
const it = l => { let i = 0; return { hasNext: () => i < l.length, next: () => l[i++] }; };
function pasta(nome, pai) {
  const f = { id: 'p' + (++seq), nome, arquivos: [], subs: [] };
  Object.assign(f, { getId: () => f.id, getName: () => nome, getUrl: () => 'http://' + f.id, isTrashed: () => false,
    getParents: () => it(pai ? [pai] : []), getFiles: () => it(f.arquivos), getFolders: () => it(f.subs),
    getFoldersByName: n => it(f.subs.filter(s => s.nome === n)), getFilesByName: n => it(f.arquivos.filter(a => a.getName() === n)) });
  if (pai) pai.subs.push(f); todos[f.id] = f; return f;
}
let lidos = [];
function arquivo(nome, p, texto) {
  p.arquivos.push({ getName: () => nome, getLastUpdated: () => new Date('2026-12-20T12:00:00Z'),
    getBlob: () => ({ getDataAsString: () => { lidos.push(nome); return texto || ''; } }) });
}
const drive = pasta('Meu Drive'), processos = pasta('Processos', drive), trab = pasta('TRABALHISTA', processos);
const cli = pasta('Fulano (teste)', trab), at = pasta('Atendimento', cli), ra = pasta('RT - rascunho', cli), ca = pasta('caso', ra);
const pessoais = pasta('Docs Pessoais', cli), fora = pasta('Particular', drive);
arquivo('fala.m4a', at); arquivo('desktop.ini', at); arquivo('RT - rascunho.docx', ra); arquivo('PENDENCIAS.md', ra, 'x'.repeat(70000));
arquivo('fatos.json', ca, '{}'); arquivo('outro.txt', ca, 'segredo'); arquivo('rg.pdf', pessoais);
arquivo('fila.yaml', pasta('_revisao', pasta('biblioteca', pasta('montador-teses', drive))), 'itens: []');
const g = new Function('DriveApp', 'PropertiesService', 'ContentService', 'Utilities', 'Logger', src
  .replace(/var PASTA_PROCESSOS = '[^']+'/, "var PASTA_PROCESSOS = '" + processos.id + "'") + ';return {doPost};')(
  { getFolderById: id => { if (!todos[id]) throw new Error('não existe'); return todos[id]; },
    getFoldersByName: n => it(Object.values(todos).filter(f => f.nome === n)) },
  { getScriptProperties: () => ({ getProperty: k => ({ CHAVE: 'c', CHAVE_UPLOAD: 'u' })[k] }) },
  { createTextOutput: s => ({ s, setMimeType() { return this; } }), MimeType: {} }, {}, { log() {} });
const post = p => JSON.parse(g.doPost({ postData: { contents: JSON.stringify(Object.assign({ chave: 'c' }, p)) } }).s);
const r = post({ acao: 'pecas_ler', pastas: [cli.id, fora.id, 'nada'] }), c = r.casos[cli.id];
assert.deepStrictEqual(c.relato.map(a => a[0]), ['fala.m4a']);
assert.deepStrictEqual(c.rascunho.map(a => a[0]), ['RT - rascunho.docx', 'PENDENCIAS.md']);
assert.strictEqual(c.textos['PENDENCIAS.md'].length, 60000);
assert.deepStrictEqual(lidos, ['PENDENCIAS.md', 'fatos.json'], 'só lê a lista fechada');
assert.ok(!JSON.stringify(r).includes('rg.pdf'));
assert.ok(r.casos[fora.id].erro && r.casos.nada.erro);
assert.strictEqual(post({ acao: 'pecas_ler', pastas: [cli.id], chave: 'u' }).ok, false);
assert.strictEqual(post({ acao: 'pecas_fila' }).texto, 'itens: []');
console.log('ok — ponte v16: criador de peças');
