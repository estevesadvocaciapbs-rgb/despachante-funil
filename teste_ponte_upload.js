// Teste offline da ponte v12: subir_arquivo (Redator na nuvem, D85). Chave própria; só grava em "RT - rascunho" de
// cliente dentro de Processos; arquivo com o mesmo nome fica, renomeado. Rodar: node teste_ponte_upload.js
const fs = require('fs');
const assert = require('assert');
const src = fs.readFileSync(__dirname + '/ponte_google_agenda.gs', 'utf8');
const todos = {};
let seq = 0;
function it(l) { let i = 0; return { hasNext: () => i < l.length, next: () => l[i++] }; }
function pasta(nome, pai) {
  const f = { id: 'p' + (++seq), nome, pai, arquivos: [], filhos: [] };
  f.getId = () => f.id; f.getName = () => f.nome; f.getParents = () => it(f.pai ? [f.pai] : []);
  f.getFilesByName = n => it(f.arquivos.filter(a => a.nome === n));
  f.createFile = blob => {
    const a = { id: 'a' + (++seq), nome: blob.nome, mime: blob.mime, dados: blob.dados, lixo: false };
    a.getId = () => a.id; a.getUrl = () => 'https://drive/' + a.id; a.isTrashed = () => a.lixo;
    a.setName = n => { a.nome = n; };
    f.arquivos.push(a); todos[a.id] = a; return a;
  };
  if (pai) pai.filhos.push(f);
  todos[f.id] = f; return f;
}
const raiz = pasta('Meu Drive', null);
const processos = pasta('Processos', raiz);
const cli = pasta('Fulana (teste)', pasta('TRABALHISTA', processos));
const rt = pasta('RT - rascunho', cli);
const rtFora = pasta('RT - rascunho', pasta('Outra', raiz));
const props = { CHAVE: 'principal', CHAVE_UPLOAD: 'upload' };
const PropertiesService = { getScriptProperties: () => ({ getProperty: k => props[k] || null, setProperty: (k, v) => { props[k] = v; } }) };
const Utilities = {
  base64Decode: s => Array.from(Buffer.from(s, 'base64')),
  newBlob: (dados, mime, nome) => ({ dados, mime, nome }),
  formatDate: () => '04-12 1030', getUuid: () => 'u-u',
};
const ContentService = { createTextOutput: s => ({ s, setMimeType() { return this; } }), MimeType: { JSON: 'json' } };
const DriveApp = { getFolderById: id => { if (!todos[id]) throw new Error('não achei'); return todos[id]; } };
const g = new Function('DriveApp', 'PropertiesService', 'Utilities', 'ContentService', 'Logger', src
  .replace(/var PASTA_PROCESSOS = '[^']+'/, "var PASTA_PROCESSOS = '" + processos.id + "'")
  + ';return {doPost};')(DriveApp, PropertiesService, Utilities, ContentService, { log: () => {} });
function post(p) { return JSON.parse(g.doPost({ postData: { contents: JSON.stringify(p) } }).s); }
const b64 = Buffer.from('PK docx fictício').toString('base64');
const base = { acao: 'subir_arquivo', pasta_id: rt.id, nome: 'RT - rascunho.docx', mime: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', base64: b64 };

assert.strictEqual(post(Object.assign({}, base, { chave: 'principal' })).ok, false, 'chave principal não sobe');
assert.strictEqual(post(Object.assign({}, base, { chave: 'upload', acao: 'renomear' })).ok, false, 'chave de upload só vale para subir');
let r = post(Object.assign({}, base, { chave: 'upload' }));
assert.ok(r.ok && r.tamanho > 0, JSON.stringify(r));
assert.strictEqual(rt.arquivos.length, 1);
assert.strictEqual(Buffer.from(rt.arquivos[0].dados).toString(), 'PK docx fictício');
r = post(Object.assign({}, base, { chave: 'upload' }));
assert.ok(r.ok);
assert.deepStrictEqual(rt.arquivos.map(a => a.nome).sort(), ['RT - rascunho (anterior 04-12 1030).docx', 'RT - rascunho.docx']);
assert.strictEqual(post(Object.assign({}, base, { chave: 'upload', pasta_id: cli.id })).ok, false, 'só em RT - rascunho');
assert.strictEqual(post(Object.assign({}, base, { chave: 'upload', pasta_id: rtFora.id })).ok, false, 'só dentro de Processos');
assert.strictEqual(post(Object.assign({}, base, { chave: 'upload', nome: '../x.docx' })).ok, false, 'nome com barra');
assert.strictEqual(post(Object.assign({}, base, { chave: 'upload', base64: '' })).ok, false, 'vazio');
delete props.CHAVE_UPLOAD;
assert.strictEqual(post(Object.assign({}, base, { chave: 'upload' })).ok, false, 'sem configurarUpload não sobe');
console.log('ok — ponte v12: subir_arquivo só com a chave própria e só em RT - rascunho de cliente');
