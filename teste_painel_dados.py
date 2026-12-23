import painel_dados as p

D = {"arquivos": [[1]], "prazos": [[2]], "timesheet": [], "ctrl": {"em": {}}, "atualizado": "2026-12-23 07:00", "djenEm": "2026-12-16 10:00", "planilha": "u"}


class Banco:
    def __init__(s): s.estado, s.linhas, s.n = {}, {}, 0
    def ler_estado(s, k): return s.estado.get(k)
    def gravar_estado(s, k, v): s.estado[k] = dict(v)
    def _req(s, m, c, corpo, cab): s.linhas[corpo["parte"]] = corpo["dados"]; s.n += 1


b, pedidos = Banco(), []
def ponte(acao, parte): pedidos.append(parte); return {"ok": True, "dados": D} if parte == "dados" else {"ok": True, "html": "<p>x</p>", "em": D["djenEm"]}
assert p.rodada(b, ponte) == 6 and pedidos == ["dados", "djen"]
assert b.linhas["resumo"] == {"atualizado": "2026-12-23 07:00", "djenEm": "2026-12-16 10:00", "planilha": "u"}
assert b.linhas["arquivos"] == [[1]] and b.linhas["djen"]["html"]
assert p.rodada(b, ponte) == 0 and pedidos[-1] == "dados"            # nada mudou: não regrava nem baixa as teses
D["prazos"] = [[3]]; assert p.rodada(b, ponte) == 1 and b.linhas["prazos"] == [[3]]
D.update(arquivos=[], prazos=[], timesheet=[])
try: p.rodada(b, ponte); raise SystemExit("devia recusar planilha vazia")
except RuntimeError: assert b.linhas["prazos"] == [[3]]
print("teste_painel_dados: OK")
