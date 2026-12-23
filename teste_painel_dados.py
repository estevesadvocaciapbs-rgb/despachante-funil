import painel_dados as p

D = {"arquivos": [[1]], "prazos": [[2]], "timesheet": [], "ctrl": {"em": {}}, "atualizado": "2026-12-23 07:00", "djenEm": "2026-12-16 10:00", "planilha": "u"}


class Banco:
    def __init__(s): s.estado, s.linhas, s.n = {}, {}, 0
    def ler_estado(s, k): return s.estado.get(k)
    def gravar_estado(s, k, v): s.estado[k] = dict(v)
    def _req(s, m, c, corpo, cab): s.linhas[corpo["parte"]] = corpo["dados"]; s.n += 1


b, pedidos = Banco(), []
def ponte(acao, parte): pedidos.append(parte); return {"ok": True, "dados": D} if parte == "dados" else {"ok": True, "html": "<p>x</p>", "em": D["djenEm"]}
assert p.rodada(b, ponte) == 7 and pedidos == ["dados", "djen"]
assert b.linhas["resumo"] == {"atualizado": "2026-12-23 07:00", "djenEm": "2026-12-16 10:00", "planilha": "u"}
assert b.linhas["arquivos"] == [[1]] and b.linhas["djen"]["html"]
assert p.rodada(b, ponte) == 0 and pedidos[-1] == "dados"            # nada mudou: não regrava nem baixa as teses
D["prazos"] = [[3]]; assert p.rodada(b, ponte) == 1 and b.linhas["prazos"] == [[3]]
D.update(arquivos=[], prazos=[], timesheet=[])
try: p.rodada(b, ponte); raise SystemExit("devia recusar planilha vazia")
except RuntimeError: assert b.linhas["prazos"] == [[3]]
from datetime import date
G = {"financeiro": {"em": "2026-12-16 10:00", "receitas": [["2026-12-02", "1", 100, "1.1 Honorários"], ["2026-12-03", "1", 50, "1.2 Reembolso"], ["2026-11-10", "2", 600, "1.1.1 Êxito"], ["2026-05-31", "2", 999, "1.1"]]},
     "rendCaso": [["A", "1", "sim", 0, 0, 0, 0, "2026-12-20"], ["B", "2", "sim", 0, 0, 0, 0, "2026-11-10"], ["C", "3", "sim", 0, 0, 0, 0, ""]],
     "conversas": [["2026-12-22", "x", "Lead", 1], ["2026-12-22", "y", "Cliente", 1]],
     "ctrl": {"em": {"vencidos": "2026-12-17 15:01"}, "pecas": [["Cli", "Dr. Lucas", "e", "decisao", "m", "q", 3], ["Cli2", "x", "e", "manual", "m", "q", 3]]}}
g = p.geral(G, date(2026, 12, 23))
assert (g["recebido"], g["media"], g["casos"], g["casos_antes"], g["leads"], len(g["pecas"])) == (100, 100, 1, 1, 1, 1), g
assert p.geral({}, date(2026, 1, 5))["recebido"] == 0
print("teste_painel_dados: OK")
