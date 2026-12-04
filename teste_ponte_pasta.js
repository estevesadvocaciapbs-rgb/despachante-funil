// Teste offline da busca tolerante de pasta da ponte do Google Agenda (versão 4). Só nomes inventados.
// Rodar: node teste_ponte_pasta.js
const fs = require('fs');
const assert = require('assert');
const src = fs.readFileSync(__dirname + '/ponte_google_agenda.gs', 'utf8');
const CAT = [['1', 'Alexandre x EMPRESA INVENTADA RJ', 'Processos › TRABALHISTA'],
  ['2', 'Maria Souza Lima - FERNANDA', 'Processos › FAMÍLIA'], ['3', 'Joao Pedro Alves', 'Processos › CÍVEL'],
  ['4', 'Joao Pedro Costa', 'Processos › CÍVEL'], ['5', 'Maria', 'Processos › CÍVEL'],
  ['6', 'Fulana de Paula Feitosa', 'OC › 03 CLIENTES FECHADOS']];
const CacheService = { getScriptCache: () => ({ get: () => JSON.stringify(CAT), put: () => {} }) };
const f = new Function('CacheService', src + ';return {acharNoCatalogo, partesDaPasta};')(CacheService);
const id = n => { const r = f.acharNoCatalogo(n); return r && r.c[0]; };
assert.deepStrictEqual(f.partesDaPasta('Alexandre x EMPRESA INVENTADA RJ - DANI'), [['alexandre'], ['empresa', 'inventada', 'rj']]);
assert.strictEqual(id('ALEXANDRE SOUZA DUARTE'), '1');      // parte de uma palavra com 6+ letras
assert.strictEqual(id('Maria de Souza Lima'), '2');         // "de" não conta; sufixo "- FERNANDA" fora
assert.strictEqual(id('Fulana de Paula Feitoza'), '6');     // grafia diferente: 1º nome + mais uma palavra
assert.strictEqual(id('JOAO PEDRO'), null);                 // empate: melhor sem pasta do que pasta errada
assert.strictEqual(id('Maria Silva'), null);                // "Maria" sozinha tem menos de 6 letras
assert.strictEqual(id('Fulano Beltrano'), null);
console.log('ok — ponte: busca tolerante de pasta');
