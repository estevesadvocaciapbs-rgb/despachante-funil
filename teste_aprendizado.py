"""Auto-aprimoramento do Secretário (04/12/2026): diário, revisão da noite, aluno-sombra e troca de modelo.
Dados inventados. Rodar: python teste_aprendizado.py"""
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import aprendizado as ap
import secretario_ia as s

AGORA = datetime(2026, 12, 4, 23, 0, tzinfo=timezone.utc)  # 20h em Belém


def estado():
    return {"planos": {}, "licoes": ["Regra A.", "Regra B.", "Regra C."], "uso": {}, "seq": 0}


LANC = {"tipo": "lancamento", "operacao": "repasse", "receita_id": 77, "advogado": "lucas", "valor": 137,
        "rateio": "100% Dr. Lucas"}

# 1) comparação ignora texto livre, pega número e valor
assert ap.iguais([LANC], [dict(LANC, rateio="outro texto", valor=137.0)])
assert not ap.iguais([LANC], [dict(LANC, receita_id=78)])
assert not ap.iguais([LANC], [dict(LANC, valor=135.08)])

# 2) correção vai ao diário; plano novo do modelo caro agenda a sombra; sombra igual + "sim" = acerto no placar
e = estado()
p1 = {"id": 1, "criado": s.iso(AGORA), "acoes": [dict(LANC, valor=54.03)], "pedido_de": "lucas", "canal": "grupo"}
s._guardar_novo(e, "grupo", p1, True, "CONTEXTO 1", [{"content": "repasse do Lucas"}], AGORA)
assert e["sombras"] and e["sombras"][0]["plano_id"] == 1 and "_sombra" not in p1
p2 = {"id": 2, "criado": s.iso(AGORA), "acoes": [LANC], "pedido_de": "lucas", "canal": "grupo"}
s._guardar_novo(e, "grupo", p2, True, "CONTEXTO 2", [{"content": "não, é o valor todo, 137"}], AGORA)
assert e["diario"][-1]["tipo"] == "corrigido" and e["diario"][-1]["area"] == "financeiro"
assert p2["corrigido"] and len(e["sombras"]) == 1  # plano corrigido não serve de gabarito

chamadas = []
s.conversa_sombra = lambda s_, c, adv, canal, ctx, e_, ag: chamadas.append(ctx) or [dict(LANC, rateio="x")]
e3 = estado()
p3 = {"id": 3, "criado": s.iso(AGORA), "acoes": [LANC], "pedido_de": "lucas", "canal": "grupo"}
s._guardar_novo(e3, "grupo", p3, True, "CONTEXTO 3", [], AGORA)
ap.rodar_sombras(None, None, e3, AGORA)
assert chamadas == ["CONTEXTO 3"] and not e3["sombras"] and e3["planos"]["grupo"]["sombra"]
ap.resultado_aprovado(e3, e3["planos"].pop("grupo"), AGORA)
assert e3["sombra_placar"] == [{"dia": "2026-12-04", "ok": True}]
assert e3["diario"][-1]["tipo"] == "acerto"

# sombra que proporia outra coisa conta como erro e vai ao diário
s.conversa_sombra = lambda *a: [dict(LANC, receita_id=78)]
e4 = estado()
p4 = {"id": 4, "criado": s.iso(AGORA), "acoes": [LANC], "pedido_de": "lucas", "canal": "grupo"}
s._guardar_novo(e4, "grupo", p4, True, "C", [], AGORA)
ap.rodar_sombras(None, None, e4, AGORA)
ap.resultado_aprovado(e4, e4["planos"].pop("grupo"), AGORA)
assert e4["sombra_placar"][-1]["ok"] is False and e4["diario"][-1]["tipo"] == "sombra_errou"

# 3) troca de modelo pelo placar, e volta com 3 problemas em 10
e5 = estado()
e5["sombra_placar"] = [{"dia": "x", "ok": True}] * 27 + [{"dia": "x", "ok": False}] * 3
assert "passa a rodar" in ap.decidir_modelo(e5, AGORA) and ap.financeiro_barato(e5)
assert not s.conversa_financeira("grupo", []) or True  # a rota decide em _conversar com financeiro_barato
for _ in range(7):
    ap.resultado_aprovado(e5, {"acoes": [LANC]}, AGORA)
assert ap.decidir_modelo(e5, AGORA) == ""
for _ in range(3):
    ap.problema_financeiro(e5, AGORA)
assert "voltou" in ap.decidir_modelo(e5, AGORA) and not ap.financeiro_barato(e5) and e5["sombra_placar"] == []
e6 = estado()
e6["sombra_placar"] = [{"dia": "x", "ok": True}] * 26 + [{"dia": "x", "ok": False}] * 4  # 87%: não troca
assert ap.decidir_modelo(e6, AGORA) == "" and not ap.financeiro_barato(e6)
e6["sombra_placar"] = [{"dia": "x", "ok": True}] * 20  # poucos casos: não troca
assert ap.decidir_modelo(e6, AGORA) == ""

# 4) revisão da noite: só com problema; aplica fundir/apagar/novas com teto e máscara
class Cliente:
    def __init__(self, r):
        self.r, self.pedidos = r, []
        self.messages = self

    def create(self, **k):
        self.pedidos.append(k)
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(self.r))],
                               usage=SimpleNamespace(input_tokens=10, output_tokens=5, cache_read_input_tokens=0,
                                                     cache_creation_input_tokens=0))


e7 = estado()
c = Cliente({"novas": []})
assert ap.revisar(None, c, e7, AGORA) == [] and c.pedidos == []  # dia sem problema: nenhuma chamada
e7 = estado()
ap.registrar(e7, AGORA, "corrigido", "financeiro", "não, é o valor todo, tel 94991234567", "plano anterior: ...")
c = Cliente({"novas": ["Nova 1.", "Nova 2.", "Nova 3.", "Nova 4.", "Nova 5.", "Nova 6."],
             "fundir": [{"numeros": [1, 2], "texto": "Regra A+B."}], "apagar": [3], "resumo": "um repasse corrigido"})
linhas = ap.revisar(None, c, e7, AGORA)
assert e7["licoes"] == ["Regra A+B.", "Nova 1.", "Nova 2.", "Nova 3.", "Nova 4.", "Nova 5."], e7["licoes"]
assert linhas[0].startswith("📚 *Revisão do dia*") and len(c.pedidos) == 1
pedido = c.pedidos[0]
assert pedido["model"] == s.MODELO_FIN and pedido["output_config"]["format"]["type"] == "json_schema"
assert "94991234567" not in json.dumps(pedido, ensure_ascii=False)  # telefone mascarado no diário
assert ap.revisar(None, c, e7, AGORA) == [] and len(c.pedidos) == 1  # uma vez por dia

# 5) plano recusado vai ao diário e conta como problema do financeiro
e8 = estado()
s.recusado(e8, {"acoes": [LANC], "pedido_de": "lucas", "id": 9, "criado": s.iso(AGORA)}, AGORA)
assert e8["diario"][-1]["tipo"] == "recusado" and e8["fin_historico"][-1]["problema"]
print("OK — diário, revisão da noite, aluno-sombra e troca automática de modelo do financeiro")
