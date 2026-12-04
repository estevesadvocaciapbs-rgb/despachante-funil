// Teste offline da ponte v8: resgatar tira da lixeira e move só de Mídias para dentro de Processos. Rodar: node teste_ponte_resgate.js
const fs = require('fs');
const assert = require('assert');
const src = fs.readFileSync(__dirname + '/ponte_google_agenda.gs', 'utf8');
const todos = {};
let seq = 0;
function it(l) { let i = 0; return { hasNext: () => i < l.length, next: () => l[i++] }; }
function pasta(nome, pai) {
  const f = { id: 'p' + (++seq), nome, pai, arquivos: [] };
  f.filhos = [];
  f.getId = () => f.id; f.getName = () => f.nome; f.getParents = () => it(f.pai ? [f.pai] : []);
  f.getFolders = () => it(f.filhos.slice()); f.getFiles = () => it((f.arquivos || []).slice());
  f.getFoldersByName = n => it(f.filhos.filter(x => x.nome === n)); f.createFolder = n => pasta(n, f);
  if (pai) pai.filhos.push(f);
  todos[f.id] = f; return f;
}
function arquivo(nome, onde, lixo, quando, mime) {
  const a = { id: 'a' + (++seq), nome, onde, lixo };
  a.getDateCreated = () => new Date(quando || '2026-11-01T00:00:00Z'); a.getMimeType = () => mime || 'image/jpeg';
  onde.arquivos = onde.arquivos || []; onde.arquivos.push(a);
  a.getId = () => a.id; a.getName = () => a.nome; a.isTrashed = () => a.lixo; a.setTrashed = v => { a.lixo = v; };
  a.getParents = () => it([a.onde]);
  a.moveTo = dd => { a.onde.arquivos = a.onde.arquivos.filter(x => x !== a); dd.arquivos = dd.arquivos || []; dd.arquivos.push(a); a.onde = dd; };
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
  + ';return {resgatar, limparEscritorio};')(DriveApp, {}, { log: () => {} });
const r = g.resgatar({ itens: [{ id: naLixeira.id, pasta_id: cli.id }, { id: vivo.id, pasta_id: cli.id },
                              { id: alheio.id, pasta_id: cli.id }, { id: vivo.id, pasta_id: outra.id }] });
assert.strictEqual(naLixeira.lixo, false); assert.strictEqual(naLixeira.onde, cli); assert.strictEqual(vivo.onde, cli);
assert.strictEqual(r.itens[0].da_lixeira, true);
assert.strictEqual(alheio.onde, outra); assert.strictEqual(r.itens[2].erro, 'fora de Mídias');
assert.strictEqual(r.itens[3].ok, false);   // já saiu de Mídias e destino fora de Processos
// v9: de uma pasta de cliente para outra, e para uma pasta nova ao lado de outra (nova ação do mesmo cliente)
const familia = pasta('Fulano', pasta('FAMÍLIA', processos)), civel = pasta('CÍVEL', processos);
const revisional = pasta('Fulano - Revisional', civel), bb = pasta('Fulano x Banco', civel);
const doc = arquivo('print banco.jpg', pasta('A conferir', pasta('Docs de Prova', familia)), false);
const lance = arquivo('lance.pdf', tel, true);
const r2 = g.resgatar({ itens: [{ id: doc.id, pasta_id: revisional.id },
                               { id: lance.id, nova_pasta: { ao_lado_de: bb.id, nome: 'Fulano x Consórcio' } }] });
assert.strictEqual(doc.onde, revisional);
assert.strictEqual(lance.onde.nome, 'Fulano x Consórcio'); assert.strictEqual(lance.onde.pai, civel);
assert.strictEqual(lance.lixo, false); assert.ok(r2.itens.every(x => x.ok));
// v10: limpeza das pastas antigas — o comprovante que o escritório mandou sai, o documento do cliente fica
const velha = pasta('Beltrano', pasta('PREVIDENCIÁRIO', processos)), dp = pasta('Docs de Prova', velha);
const pixEsc = arquivo('Comprovante Pix.jpg', dp, false, '2026-11-12T16:44:30Z');
const rgCli = arquivo('RG.jpg', pasta('A conferir', dp), false, '2026-11-12T16:50:05Z');
const fora = arquivo('Petição.pdf', velha, false, '2026-11-12T16:44:40Z');   // fora de Docs de Prova: nunca mexe
let r3 = g.limparEscritorio({ pasta_id: velha.id, docs_cli: ['2026-11-12T16:50:00Z'], docs_esc: ['2026-11-12T16:44:22Z'],
                              simular: true });
assert.deepStrictEqual(r3.escritorio.map(x => x.nome), ['Comprovante Pix.jpg']); assert.strictEqual(pixEsc.lixo, false);
r3 = g.limparEscritorio({ pasta_id: velha.id, docs_cli: ['2026-11-12T16:50:00Z'], docs_esc: ['2026-11-12T16:44:22Z'] });
assert.strictEqual(pixEsc.lixo, true); assert.strictEqual(rgCli.lixo, false); assert.strictEqual(fora.lixo, false);
// v11: o print do escritório não está na pasta e o da cliente chegou 1 min depois: na dúvida, fica
const outraVelha = pasta('Sicrana', pasta('TRABALHISTA', processos));
const meetCli = arquivo('Print Google Meet.jpg', pasta('Docs de Prova', outraVelha), false, '2026-11-23T21:05:30Z');
const r4 = g.limparEscritorio({ pasta_id: outraVelha.id, docs_cli: ['2026-11-23T21:05:22Z'], docs_esc: ['2026-11-23T21:03:59Z'] });
assert.deepStrictEqual(r4.escritorio, []); assert.strictEqual(meetCli.lixo, false);
console.log('ok — ponte: resgate tira da lixeira e move só de Mídias para Processos');
