// Teste offline de marcar_telefone/pasta_do_telefone da ponte do Google Agenda (versão 6). Só dados inventados.
// Rodar: node teste_ponte_telefone.js
const fs = require('fs');
const assert = require('assert');
const src = fs.readFileSync(__dirname + '/ponte_google_agenda.gs', 'utf8');

const todos = {};
let seq = 0;
function it(lista) { let i = 0; return { hasNext: () => i < lista.length, next: () => lista[i++] }; }
function pasta(nome, pai) {
  const f = { id: 'p' + (++seq), nome, pai, filhos: [], desc: '' };
  f.getId = () => f.id; f.getName = () => f.nome; f.getParents = () => it(f.pai ? [f.pai] : []);
  f.getDescription = () => f.desc; f.setDescription = v => { f.desc = v; };
  f.getLastUpdated = () => new Date('2026-12-04T10:00:00Z');
  if (pai) pai.filhos.push(f);
  todos[f.id] = f;
  return f;
}
const raiz = pasta('Meu Drive', null);
const processos = pasta('Processos', raiz);
const trab = pasta('TRABALHISTA', processos);
const cli = pasta('Fulana Souza Lima', trab);
const fora = pasta('Pessoal', raiz);
const DriveApp = {
  getFolderById: id => todos[id],
  // a busca do Drive acha pelo texto da descrição; o filtro de verdade é feito pela ponte
  searchFolders: q => it(Object.values(todos).filter(f => f.desc && q.includes(f.desc.replace(/\D/g, '').slice(-13)))),
};
const g = new Function('DriveApp', 'CacheService', src.replace(/var PASTA_PROCESSOS = '[^']+'/, "var PASTA_PROCESSOS = '" + processos.id + "'")
  + ';return {marcarTelefone, pastaDoTelefone};')(DriveApp, {});

cli.desc = 'Caso de horas extras';
assert.strictEqual(g.marcarTelefone({ pasta_id: cli.id, tel: '55 (00) 90000-0011' }).ok, true);
assert.strictEqual(cli.desc, 'Caso de horas extras\nWhatsApp: 5500900000011');
assert.strictEqual(g.marcarTelefone({ pasta_id: cli.id, tel: '5500900000011' }).ja_tinha, true);   // não repete
assert.strictEqual(cli.desc.split('5500900000011').length, 2);
assert.strictEqual(g.marcarTelefone({ pasta_id: fora.id, tel: '5500900000011' }).ok, false);
assert.strictEqual(g.marcarTelefone({ pasta_id: cli.id, tel: '123' }).ok, false);
const r = g.pastaDoTelefone({ tel: '5500900000011' });
assert.deepStrictEqual(r.pastas.map(p => [p.id, p.caminho]), [[cli.id, 'Processos › TRABALHISTA › Fulana Souza Lima']]);
fora.desc = 'WhatsApp: 5500900000011';                       // fora de Processos não conta
assert.strictEqual(g.pastaDoTelefone({ tel: '5500900000011' }).pastas.length, 1);
console.log('ok — ponte: telefone gravado na descrição da pasta e pasta achada pelo telefone');
