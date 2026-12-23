// Teste offline da ponte v15: áudio de atendimento presencial. Rodar: node teste_ponte_atendimento.js
const fs = require('fs'), assert = require('assert');
const src = fs.readFileSync(__dirname + '/ponte_google_agenda.gs', 'utf8');
const todos = {}; let seq = 0;
const it = l => { let i = 0; return { hasNext: () => i < l.length, next: () => l[i++] }; };
function pasta(nome, pai) {
  const f = { id: 'p' + (++seq), nome, arquivos: [] };
  f.getId = () => f.id; f.getName = () => nome; f.getParents = () => it(pai ? [pai] : []);
  f.getFiles = () => it(f.arquivos); f.getFilesByName = n => it(f.arquivos.filter(a => a.nome === n));
  f.createFile = (n, texto) => arquivo(n, f, texto);
  todos[f.id] = f; return f;
}
function arquivo(nome, p, conteudo, criado) {
  const a = { id: 'a' + (++seq), nome, conteudo: conteudo || 'abc' };
  a.getId = () => a.id; a.getName = () => nome; a.getParents = () => it([p]); a.isTrashed = () => false;
  a.getSize = () => a.conteudo.length; a.getDateCreated = () => new Date(criado || '2026-12-20T12:00:00Z');
  a.getBlob = () => ({ getBytes: () => Array.from(Buffer.from(a.conteudo)) });
  p.arquivos.push(a); todos[a.id] = a; return a;
}
const processos = pasta('Processos', pasta('Meu Drive'));
const trab = pasta('TRABALHISTA', processos), cli = pasta('Fulano (teste)', trab);
const at = pasta('Atendimento', cli), re = pasta('Reuniões', cli), prova = pasta('Docs de Prova', cli);
const fora = pasta('Atendimento', pasta('Outra')), civel = pasta('Atendimento', pasta('Beltrano', pasta('CÍVEL', processos)));
const direto = pasta('Atendimento', trab);
const novo = arquivo('Conversa.m4a', at, 'audio ficticio');
arquivo('Pronto.mp3', at); arquivo('pronto.TXT', at);
arquivo('Velho.m4a', at, 'x', '2026-11-01T12:00:00Z'); arquivo('Reuniao 2026-12-20.mp3', re); arquivo('foto.jpg', re);
const naProva = arquivo('prova.ogg', prova), deFora = arquivo('fora.m4a', fora);
arquivo('c.m4a', civel); arquivo('d.m4a', direto);
const g = new Function('DriveApp', 'PropertiesService', 'Utilities', 'ContentService', 'Logger', src
  .replace(/var PASTA_PROCESSOS = '[^']+'/, "var PASTA_PROCESSOS = '" + processos.id + "'") + ';return {doPost};')(
  { getFileById: id => todos[id], getFolderById: id => todos[id],
    searchFolders: q => it(Object.values(todos).filter(f => f.arquivos && q.includes('"' + f.nome + '"'))) },
  { getScriptProperties: () => ({ getProperty: k => ({ CHAVE: 'c', CHAVE_UPLOAD: 'u' })[k] }) },
  { base64Encode: b => Buffer.from(b).toString('base64') },
  { createTextOutput: s => ({ s, setMimeType() { return this; } }), MimeType: {} }, { log() {} });
const post = p => JSON.parse(g.doPost({ postData: { contents: JSON.stringify(Object.assign({ chave: 'c' }, p)) } }).s);
const lista = () => post({ acao: 'audios_sem_texto', desde: '2026-12-10T00:00:00Z' });

assert.deepStrictEqual(lista().audios.map(a => a.id), [novo.id]);
assert.strictEqual(post({ acao: 'audios_sem_texto', desde: '2026-12-10', chave: 'u' }).ok, false, 'chave de upload não vale');
let r = post({ acao: 'ler_audio', id: novo.id, inicio: 6 });
assert.strictEqual(Buffer.from(r.base64, 'base64').toString(), 'ficticio');
assert.strictEqual(post({ acao: 'ler_audio', id: novo.id, inicio: 99 }).ok, false);
for (const a of [naProva, deFora]) {
  assert.strictEqual(post({ acao: 'ler_audio', id: a.id }).ok, false);
  assert.strictEqual(post({ acao: 'gravar_texto', id: a.id, texto: 'x' }).ok, false);
}
assert.strictEqual(post({ acao: 'gravar_texto', id: novo.id, texto: ' ' }).ok, false);
assert.strictEqual(post({ acao: 'gravar_texto', id: novo.id, texto: 'primeiro' }).ja_existia, false);
assert.strictEqual(post({ acao: 'gravar_texto', id: novo.id, texto: 'segundo' }).ja_existia, true, 'não sobrescreve');
assert.strictEqual(at.arquivos.filter(a => a.nome === 'Conversa.txt').length, 1);
assert.strictEqual(lista().audios.length, 0);
console.log('ok — ponte v15: áudio de atendimento');
