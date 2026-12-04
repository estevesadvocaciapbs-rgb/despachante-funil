// Teste offline de juntar/renomear/descartar da ponte do Google Agenda (versão 5). Só nomes inventados.
// Rodar: node teste_ponte_juntar.js
const fs = require('fs');
const assert = require('assert');
const src = fs.readFileSync(__dirname + '/ponte_google_agenda.gs', 'utf8');

const todos = {};
let seq = 0;
function it(lista) { let i = 0; return { hasNext: () => i < lista.length, next: () => lista[i++] }; }
function pasta(nome, pai) {
  const f = { id: 'p' + (++seq), nome, pai, filhos: [], arquivos: [], lixo: false };
  f.getId = () => f.id; f.getName = () => f.nome; f.setName = n => { f.nome = n; };
  f.getParents = () => it(f.pai ? [f.pai] : []);
  f.getFolders = () => it(f.filhos.slice()); f.getFiles = () => it(f.arquivos.slice());
  f.createFolder = n => pasta(n, f);
  f.setTrashed = v => { f.lixo = v; };
  if (pai) pai.filhos.push(f);
  todos[f.id] = f;
  return f;
}
function arquivo(nome, onde) {
  const a = { id: 'a' + (++seq), nome, onde };
  a.getId = () => a.id; a.getName = () => a.nome;
  a.moveTo = destino => { a.onde.arquivos = a.onde.arquivos.filter(x => x !== a); destino.arquivos.push(a); a.onde = destino; };
  onde.arquivos.push(a);
  return a;
}

const raiz = pasta('Meu Drive', null);
const processos = pasta('Processos', raiz);
const trab = pasta('TRABALHISTA', processos);
const certa = pasta('Fulana Souza Lima', trab);
const docsCerta = pasta('Docs de Prova', certa);
arquivo('RG antigo.jpg', docsCerta);
const errada = pasta('Fulana (5500000000011)', trab);
const docsErrada = pasta('Docs de Prova', errada);
const conferir = pasta('A conferir', docsErrada);
arquivo('CTPS.pdf', docsErrada);
arquivo('Extrato.jpg', docsErrada);
arquivo('Print.jpg', conferir);
const fora = pasta('Pessoal', raiz);

const DriveApp = { getFolderById: id => todos[id] };
const g = new Function('DriveApp', 'CacheService', src.replace(/var PASTA_PROCESSOS = '[^']+'/, "var PASTA_PROCESSOS = '" + processos.id + "'")
  + ';return {juntarPastas, renomear, descartar};')(DriveApp, {});

// juntar: tudo vai para a pasta certa, nas mesmas subpastas, e a pasta vazia vai para a lixeira
let r = g.juntarPastas({ de_id: errada.id, para_id: certa.id });
assert.strictEqual(r.ok, true); assert.strictEqual(r.n, 3); assert.strictEqual(r.origem_na_lixeira, true);
assert.deepStrictEqual(docsCerta.arquivos.map(a => a.nome).sort(), ['CTPS.pdf', 'Extrato.jpg', 'RG antigo.jpg']);
const confCerta = docsCerta.filhos.find(x => x.nome === 'A conferir');
assert.deepStrictEqual(confCerta.arquivos.map(a => a.nome), ['Print.jpg']);
assert.strictEqual(errada.lixo, true);
// fora de Processos e a própria pasta da área: recusado
assert.strictEqual(g.juntarPastas({ de_id: fora.id, para_id: certa.id }).ok, false);
assert.strictEqual(g.renomear({ pasta_id: trab.id, nome: 'X' }).ok, false);
// renomear
assert.strictEqual(g.renomear({ pasta_id: certa.id, nome: 'Fulana Souza Lima Costa' }).nome, 'Fulana Souza Lima Costa');
// descartar: com arquivo dentro só com confirmado=true
const lead = pasta('Beltrano (5500000000022)', trab);
arquivo('bilhete.jpg', pasta('Docs de Prova', lead));
assert.strictEqual(g.descartar({ pasta_id: lead.id }).ok, false); assert.strictEqual(lead.lixo, false);
assert.strictEqual(g.descartar({ pasta_id: lead.id, confirmado: true }).ok, true); assert.strictEqual(lead.lixo, true);
console.log('ok — ponte: juntar, renomear e descartar só dentro de Processos e sem apagar arquivo');
