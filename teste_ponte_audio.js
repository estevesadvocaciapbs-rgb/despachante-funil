// Teste offline da ponte v7: áudio encaminhado (prova) vai para a pasta do cliente, o gravado pelo cliente fica,
// e mídia de grupo vai para a lixeira. Só dados inventados. Rodar: node teste_ponte_audio.js
const fs = require('fs');
const assert = require('assert');
const src = fs.readFileSync(__dirname + '/ponte_google_agenda.gs', 'utf8');

const todos = {};
let seq = 0;
function it(lista) { let i = 0; return { hasNext: () => i < lista.length, next: () => lista[i++] }; }
function pasta(nome, pai) {
  const f = { id: 'p' + (++seq), nome, pai, filhos: [], arquivos: [] };
  f.getId = () => f.id; f.getName = () => f.nome; f.getParents = () => it(f.pai ? [f.pai] : []);
  f.getFolders = () => it(f.filhos.slice()); f.getFiles = () => it(f.arquivos.slice());
  f.getFoldersByName = n => it(f.filhos.filter(x => x.nome === n));
  f.createFolder = n => pasta(n, f);
  if (pai) pai.filhos.push(f);
  todos[f.id] = f;
  return f;
}
function arquivo(nome, onde, mime, quando) {
  const a = { id: 'a' + (++seq), nome, onde, lixo: false };
  a.getId = () => a.id; a.getName = () => a.nome; a.getMimeType = () => mime;
  a.getDateCreated = () => new Date(quando);
  a.setTrashed = v => { a.lixo = v; };
  a.moveTo = d => { a.onde.arquivos = a.onde.arquivos.filter(x => x !== a); d.arquivos.push(a); a.onde = d; };
  onde.arquivos.push(a);
  return a;
}
const raiz = pasta('Meu Drive', null);
const processos = pasta('Processos', raiz);
const cli = pasta('Fulana Souza Lima', pasta('TRABALHISTA', processos));
const midias = pasta('Mídias - Whatsapp', raiz);
const tel = pasta('5500900000011', midias);
const grupo = pasta('120363000000000001', midias);
// o cliente fala (PTT), encaminha 2 áudios do banco (AUDIO), manda um print e fala de novo
const fala1 = arquivo('Audio_1.ogg', tel, 'audio/ogg', '2026-12-03T15:20:03Z');
const banco1 = arquivo('Audio_2.ogg', tel, 'audio/ogg', '2026-12-03T15:26:39Z');
const banco2 = arquivo('Audio_3.ogg', tel, 'audio/ogg', '2026-12-03T15:26:40Z');
const print = arquivo('Print RH.jpg', tel, 'image/jpeg', '2026-12-03T15:26:50Z');
const fala2 = arquivo('Audio_4.ogg', tel, 'audio/ogg', '2026-12-03T15:30:05Z');
const doGrupo = [arquivo('Audio_g.ogg', grupo, 'audio/ogg', '2026-12-03T15:00:00Z'),
                 arquivo('Foto do grupo.jpg', grupo, 'image/jpeg', '2026-12-03T15:00:00Z')];
const velho = arquivo('Audio_0.ogg', tel, 'audio/ogg', '2026-10-01T10:00:00Z');

const DriveApp = { getFolderById: id => todos[id] };
const g = new Function('DriveApp', 'CacheService', 'Logger', src
  .replace(/var PASTA_PROCESSOS = '[^']+'/, "var PASTA_PROCESSOS = '" + processos.id + "'")
  .replace(/var PASTA_MIDIAS = '[^']+'/, "var PASTA_MIDIAS = '" + midias.id + "'")
  + ';return {guardar, limparMidias, ehGrupo};')(DriveApp, {}, { log: () => {} });

// sem a lista (despachante antigo): nenhum áudio, como antes
let r = g.guardar({ pasta_id: cli.id, caminho: 'x', tel: '5500900000011', de: '2026-12-03T15:10:00Z',
                    ate: '2026-12-03T15:40:00Z' });
assert.deepStrictEqual(r.arquivos.map(a => a.nome), ['Print RH.jpg']);
// com a lista: só os dois áudios encaminhados vão; as falas da cliente ficam
r = g.guardar({ pasta_id: cli.id, caminho: 'x', tel: '5500900000011', de: '2026-12-03T15:10:00Z',
                ate: '2026-12-03T15:40:00Z', audios: ['2026-12-03T15:26:35Z', '2026-12-03T15:26:36Z'],
                ptts: ['2026-12-03T15:20:00Z', '2026-12-03T15:30:00Z'] });
assert.deepStrictEqual(r.arquivos.map(a => a.nome).sort(), ['Audio_2.ogg', 'Audio_3.ogg']);
assert.strictEqual(fala1.onde, tel); assert.strictEqual(fala2.onde, tel);
// v9: o comprovante de Pix que o escritório mandou vai para a lixeira; o documento do cliente vai para a pasta
const pix = arquivo('Comprovante Pix.jpg', tel, 'image/jpeg', '2026-12-03T16:00:04Z');
const rg = arquivo('RG.jpg', tel, 'image/jpeg', '2026-12-03T16:01:03Z');
r = g.guardar({ pasta_id: cli.id, caminho: 'x', tel: '5500900000011', de: '2026-12-03T15:55:00Z',
                ate: '2026-12-03T16:10:00Z', audios: [], ptts: [],
                docs_cli: ['2026-12-03T16:01:00Z'], docs_esc: ['2026-12-03T16:00:00Z'] });
assert.deepStrictEqual(r.arquivos.map(a => a.nome), ['RG.jpg']);
assert.strictEqual(pix.lixo, true); assert.strictEqual(r.do_escritorio[0].nome, 'Comprovante Pix.jpg');
// limpeza: tudo do grupo para a lixeira; fala da cliente com mais de 30 dias também; a recente fica
const out = g.limparMidias();
assert.ok(doGrupo.every(a => a.lixo)); assert.strictEqual(velho.lixo, true);
assert.strictEqual(fala2.lixo, false); assert.strictEqual(out.grupo, 2);
assert.ok(g.ehGrupo('120363404082586313') && g.ehGrupo('x@g.us') && !g.ehGrupo('5594991234567'));
console.log('ok — ponte: áudio encaminhado vai, fala do cliente fica, mídia do escritório e de grupo saem');
