// Teste offline da ponte v8: resgatar tira da lixeira e move só de Mídias para dentro de Processos. Rodar: node teste_ponte_resgate.js
const fs = require('fs');
const assert = require('assert');
const src = fs.readFileSync(__dirname + '/ponte_google_agenda.gs', 'utf8');
const todos = {};
let seq = 0;
function it(l) { let i = 0; return { hasNext: () => i < l.length, next: () => l[i++] }; }
function pasta(nome, pai) {
  const f = { id: 'p' + (++seq), nome, pai, arquivos: [] };
  f.getId = () => f.id; f.getName = () => f.nome; f.getParents = () => it(f.pai ? [f.pai] : []);
  todos[f.id] = f; return f;
}
function arquivo(nome, onde, lixo) {
  const a = { id: 'a' + (++seq), nome, onde, lixo };
  a.getId = () => a.id; a.getName = () => a.nome; a.isTrashed = () => a.lixo; a.setTrashed = v => { a.lixo = v; };
  a.getParents = () => it([a.onde]); a.moveTo = d => { a.onde = d; };
  todos[a.id] = a; return a;
}
const raiz = pasta('Meu Drive', null);
const processos = pasta('Processos', raiz);
const cli = pasta('Fulana', pasta('TRABALHISTA', processos));
const midias = pasta('Mídias - Whatsapp', raiz);
const tel = pasta('5500900000011', midias);
const outra = pasta('Outra', raiz);
const naLixeira = arquivo('print.jpg', tel, true), vivo = arquivo('rg.jpg', tel, false), alheio = arquivo('x.pdf', outra, false);
const DriveApp = { getFileById: id => todos[id], getFolderById: id => todos[id] };
const g = new Function('DriveApp', 'CacheService', 'Logger', src
  .replace(/var PASTA_PROCESSOS = '[^']+'/, "var PASTA_PROCESSOS = '" + processos.id + "'")
  .replace(/var PASTA_MIDIAS = '[^']+'/, "var PASTA_MIDIAS = '" + midias.id + "'")
  + ';return {resgatar};')(DriveApp, {}, { log: () => {} });
const r = g.resgatar({ itens: [{ id: naLixeira.id, pasta_id: cli.id }, { id: vivo.id, pasta_id: cli.id },
                              { id: alheio.id, pasta_id: cli.id }, { id: vivo.id, pasta_id: outra.id }] });
assert.strictEqual(naLixeira.lixo, false); assert.strictEqual(naLixeira.onde, cli); assert.strictEqual(vivo.onde, cli);
assert.strictEqual(r.itens[0].da_lixeira, true);
assert.strictEqual(alheio.onde, outra); assert.strictEqual(r.itens[2].erro, 'fora de Mídias');
assert.strictEqual(r.itens[3].ok, false);   // já saiu de Mídias e destino fora de Processos
console.log('ok — ponte: resgate tira da lixeira e move só de Mídias para Processos');
