// Teste offline do timesheet e do valor da hora (ponte_planilha_painel.gs). Só dados inventados.
// Rodar: node teste_painel_timesheet.js
const fs = require('fs'), vm = require('vm'), assert = require('assert');
const ctx = {
  FUSO: 'America/Belem', Logger: { log() {} },
  Utilities: { formatDate: (d, fuso, f) => {
    const x = new Date(d.getTime() - 3 * 3600e3).toISOString();
    return f === 'yyyy-MM-dd' ? x.slice(0, 10) : f === 'HH:mm' ? x.slice(11, 16) : x.slice(0, 16).replace('T', ' ');
  } },
  Session: { getEffectiveUser: () => ({ getEmail: () => 'escritorio@exemplo.com' }) },
  dataTexto: v => v instanceof Date ? new Date(v.getTime() - 3 * 3600e3).toISOString().slice(0, 10) : String(v).slice(0, 10)
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(__dirname + '/ponte_planilha_painel.gs', 'utf8'), ctx);

const igual = (a, b) => assert.strictEqual(JSON.stringify(a), JSON.stringify(b));  // arrays de outro contexto do vm
const abas = {}, escritas = {};
function tabela(nome, linhas) { abas[nome] = linhas; }
ctx.pLerTabela = nome => abas[nome] || [];
ctx.pEscrever = (nome, cab, linhas) => {
  escritas[nome] = linhas;
  abas[nome] = linhas.map(l => { const o = {}; cab.forEach((c, i) => o[c] = l[i]); return o; });
};
ctx.pTempoPadrao = () => ctx.PAINEL_TEMPO_PADRAO;
ctx.pEquipe = () => ({ 'beatriz@exemplo.com': { nome: 'Beatriz Inventada Souza', custo: 0 } });

const pasta = { id: 'P1', nome: 'Cliente Teste x Empresa', area: 'TRABALHISTA', link: 'http://p1' };
pasta.partes = ctx.pPartes(pasta.nome);
tabela('_clientes_easyjur', [{ id_pessoa: '900', nome: 'Cliente Teste da Silva', processos: 1 }]);
tabela('_agenda_easyjur', [
  // réplica lançada 01/11, fatal 10/11, concluída 20/11 (atrasada): janela vai até 12/11
  { id: 1, tipo: 'PRAZO', advogado: 'Ana Inventada Lima', id_cliente: '900', nome_cliente: 'Cliente Teste da Silva',
    cadastro: '2026-11-01', fatal: '2026-11-10', conclusao: '2026-11-20', descricao: 'Réplica à contestação' },
  // audiência com duração de 1h30
  { id: 2, tipo: 'AUDIENCIA', advogado: 'Ana Inventada Lima', id_cliente: '900', nome_cliente: 'Cliente Teste da Silva',
    cadastro: '2026-10-01', fatal: '2026-11-15', conclusao: '2026-11-15', hora_inicio: '09:00', hora_fim: '10:30' },
  // prazo antigo, sem Drive: tabela (recurso ordinário = 240)
  { id: 3, tipo: 'PRAZO', advogado: 'Ana Inventada Lima', id_cliente: '900', nome_cliente: 'Cliente Teste da Silva',
    cadastro: '2024-03-01', fatal: '2024-03-10', conclusao: '2024-03-09', descricao: 'Recurso ordinário' },
  // reunião sem cliente = comercial; prazo sem cliente com nº de processo = corrigir
  { id: 4, tipo: 'REUNIAO', advogado: 'Ana Inventada Lima', id_cliente: '0', cadastro: '2026-11-02', conclusao: '2026-11-02' },
  { id: 5, tipo: 'PRAZO', advogado: 'Ana Inventada Lima', id_cliente: '', cadastro: '2026-11-02', conclusao: '2026-11-03',
    descricao: 'Manifestação 0001234-56.2026.5.08.0131' },
  { id: 6, tipo: 'PRAZO', advogado: 'Sem Data', conclusao: '' }
]);
const arqs = [
  { origem: 'equipe', id_pasta_cliente: 'P1', data: '2026-11-05', minutos: 40, email: 'escritorio@exemplo.com', 'início': '14:00', fim: '14:40' },
  { origem: 'equipe', id_pasta_cliente: 'P1', data: '2026-11-06', minutos: 20, email: 'beatriz@exemplo.com' },
  { origem: 'equipe', id_pasta_cliente: 'P1', data: '2026-11-25', minutos: 30, email: 'escritorio@exemplo.com' },
  { origem: 'automático (WhatsApp)', id_pasta_cliente: 'P1', data: '2026-11-05', minutos: 99 }
];
tabela('_receitas_easyjur', [
  { id: 50, id_cliente: '900', valor: 3000, pagamento: '2026-11-20', plano: '1.1.01 - Êxito' },
  { id: 51, id_cliente: '900', valor: 500, pagamento: '2026-11-20', plano: '2.1 - Reembolso de custas' }
]);
tabela('_repasses_easyjur', [{ grupo: 'associados', id_receita: 50, recebedor: 'ANA INVENTADA (CADASTRO ANTIGO)', valor: 900, data: '2026-11-21', status: 'Pago' },
  { grupo: 'associados', id_receita: 50, recebedor: 'Ana Lima', valor: 100, data: '2026-11-22', status: 'Aberto' }]);

// recurso antigo (id 3) tem 2 h lançadas no timesheet do EasyJur: vale mais que a tabela
tabela('_timesheet_easyjur', [{ id_agenda: '3', responsavel: 'Ana Inventada Lima', minutos: 90 },
  { id_agenda: '3', responsavel: 'Ana Inventada Lima', minutos: 30 }]);
ctx.pTimesheet([pasta], { P1: pasta }, {}, arqs);
const ts = escritas['Timesheet'];
const por = id => ts.filter(l => l[13] === String(id));
igual(por(1).map(l => [l[1], l[8], l[9], l[10]]).sort(),
  [['Ana Inventada Lima', 40, 'medido (Drive/computador)', 'sim'], ['Beatriz Inventada Souza', 20, 'medido (Drive/computador)', 'sim']]);
igual(por(2).map(l => [l[8], l[9]]), [[90, 'duração da agenda']]);
igual(por(3).map(l => [l[8], l[9]]), [[120, 'lançado no timesheet do EasyJur']]);
const anaReplica = por(1).find(l => l[1] === 'Ana Inventada Lima');
igual(anaReplica.slice(15, 19), ['05/11/2026 14:00', '05/11/2026 14:40', 1, '05/11 14:00–14:40 (40 min)']);
igual(por(2)[0].slice(15, 17), ['15/11/2026 09:00', '15/11/2026 10:30']);
assert.strictEqual(por(4)[0][7], 'comercial');
assert.strictEqual(por(5)[0][7], 'corrigir (prazo sem cliente)');
assert.strictEqual(por(6).length, 0);
const solta = ts.filter(l => l[5] === 'DRIVE');
igual(solta.map(l => [l[8], l[2], l[3]]), [[30, 'Cliente Teste da Silva', '900']]);

// tempo do computador (15/12): Word da réplica conta para a Ana; conversa do Claude que cita 2 clientes não conta
const outra = { id: 'P2', nome: 'Outro Cliente Inventado', area: 'CIVEL' };
outra.partes = ctx.pPartes(outra.nome);
tabela('_ctrl_computador', [
  { dia: '2026-11-07', inicio: '10:00', fim: '10:25', minutos: '25', origem: 'Word', pessoa: 'Ana Lima', texto: 'Réplica - Cliente Teste x Empresa v3' },
  { dia: '2026-11-07', inicio: '11:00', fim: '11:30', minutos: '30', origem: 'Claude', pessoa: 'Ana Lima', texto: 'Cliente Teste e Outro Cliente Inventado' }]);
ctx.pTimesheet([pasta, outra], { P1: pasta, P2: outra }, {}, arqs);
igual(escritas['Timesheet'].filter(l => l[13] === '1').map(l => [l[1], l[8]]).sort(),
  [['Ana Inventada Lima', 65], ['Beatriz Inventada Souza', 20]]);
tabela('_ctrl_computador', []);
ctx.pTimesheet([pasta], { P1: pasta }, {}, arqs);

tabela('_andamentos_easyjur', [{ id_pessoa: '900', andamentos: '30', andamentos_12m: '6' }]);
ctx.pLerConversas = () => [{ id_pessoa_easyjur: '900', msgs_cliente: 4, msgs_equipe: 2, msgs_annie: 1 },
  { id_pessoa_easyjur: '900', msgs_cliente: 1, msgs_equipe: 0, msgs_annie: 1 }, { id_pessoa_easyjur: '' }];
ctx.pValorHora();
const vh = escritas['Valor da hora'], ana = vh.find(l => l[0] === 'Ana Inventada Lima');
// horas da Ana no cliente: 40 + 90 + 120 = 250 min; cliente: 250 + 20 (Beatriz) + 30 (sem responsável) = 300
assert.strictEqual(ana[5], 2500);                               // honorários gerados
// valor da réplica da Ana: 3000 × 40 / 300
assert.strictEqual(escritas['Timesheet'].find(l => l[13] === '1' && l[1] === 'Ana Inventada Lima')[19], 400);
assert.strictEqual(ana[7], 900);                                // repasse recebido
const rc = escritas['Rentabilidade por cliente'][0];
assert.strictEqual(rc[2], 3000);                                // reembolso fora
assert.strictEqual(rc[4], 5);                                   // 300 min
assert.strictEqual(rc[5], 600);
assert.strictEqual(rc[7], 400);
igual(rc.slice(11, 18), [2, 1, 30, 6, 2, 5, 4]);                // prazos 1 e 3 (o 1 tem 2 pessoas, conta 1 vez), audiência 2
assert.strictEqual(rc[19], 1500);                               // 3000 ÷ 2 prazos
assert.strictEqual(rc[20], 100);                                // 3000 ÷ 30 movimentações                // repasse em aberto também sai do líquido                // líquido do repasse ao associado

// pasta por nome e sobrenome; empate não escolhe
const pastas = ['Joana Maria Pereira', 'Joana Souza', 'Carlos Alberto x Banco'].map((n, i) => {
  const p = { id: 'x' + i, nome: n }; p.partes = ctx.pPartes(n); return p; });
assert.strictEqual(ctx.pAcharPasta2('JOANA PEREIRA DOS SANTOS', pastas).p.id, 'x0');
assert.strictEqual(ctx.pAcharPasta2('Carlos Alberto Nunes', pastas).p.id, 'x2');
assert.strictEqual(ctx.pAcharPasta2('Joana Lima', pastas), null);
assert.ok(ctx.pMesmaPessoa('Lucas Martins Seoane Rodrigues', 'LUCAS RODRIGUES'));
assert.ok(ctx.pMesmaPessoa('Danielle Martins Esteves Moreira', 'DANIELLE MARTINS ESTEVES'));
assert.ok(!ctx.pMesmaPessoa('Lucas Rodrigues', 'Lucas Souza'));
// rendimento por entrega (sem tempo)
tabela('_equipe_easyjur', [{ id: 7, nome: 'Ana Inventada Lima', tipo: 'advogado' }, { id: 8, nome: 'Tais Colaboradora', tipo: 'colaborador' }]);
abas['_agenda_easyjur'] = abas['_agenda_easyjur'].concat([{ id: 99, tipo: 'ATENDIMENTO', id_advogado: 8, advogado: 'Tais Colaboradora',
  id_cliente: '900', cadastro: '2026-11-02', fatal: '2026-11-02', conclusao: '2026-11-02' }]);
ctx.pRendimento();
const ra = escritas['Rendimento por advogado'].find(l => l[0] === 'Ana Inventada Lima');
const rcs = escritas['Rendimento por caso'].find(l => l[1] === '900');
assert.ok(ra && rcs, 'abas de rendimento');
assert.ok(ra[1] >= 1 && ra[2] >= 1, 'prazo e audiência da Ana em 12 meses');
assert.ok(ra[7] > 0 && ra[7] <= 3000, 'honorários atribuídos dentro do que o cliente pagou');
const somaAtrib = escritas['Rendimento por advogado'].reduce((s, l) => s + l[7], 0);
assert.ok(Math.abs(somaAtrib - 3000) <= 3 || somaAtrib < 3000, 'rateio não passa do recebido');
assert.strictEqual(rcs[2], 'sim'); assert.strictEqual(rcs[3], 3000);
assert.ok(!escritas['Rendimento por advogado'].some(l => l[0] === 'Tais Colaboradora'), 'colaborador fora');
assert.strictEqual(rcs[11], 0, 'atendimento do colaborador não conta no caso');
if (process.env.MOSTRAR) console.log(JSON.stringify(escritas['Rendimento por advogado']), JSON.stringify(rcs));
console.log('ok — timesheet e valor da hora e rendimento');
