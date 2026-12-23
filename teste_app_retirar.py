"""Testes de tirar cliente da lista sem enviar nada (app_tela.py e app_itens.py), sem rede. Dados inventados."""
import contextlib
import io
from datetime import timedelta

with contextlib.redirect_stdout(io.StringIO()):
    from teste_app_tela import AG, BASE, CID, CLI, Banco, Zaia, app_itens, t

pede = lambda alvo, tipo="retirar", adv="lucas", motivo="resolvido", i="1": {"id": i, "advogado": adv, "tipo": tipo, "alvo": alvo, "contato": None,
    "motivo": motivo if tipo == "retirar" else None, "situacao": "pendente", "criado_em": AG.isoformat(), "atualizado_em": AG.isoformat()}
PLAN = {"parados": [{"id": 50, "cliente": "A", "ultima": "2026-10-01", "dias": 60, "area": "x"}, {"id": 51, "cliente": "B", "ultima": "2026-10-01", "dias": 60}],
        "donos": {"50": 344269, "51": 344269}}
ponte = lambda acao: PLAN
parados = lambda b: sorted(l["chave"] for l in b.t["app_itens"] if l["tipo"] == "parado")
def faz(b, za, p, agora=AG):
    b.t["app_pedidos"] = [p]; return t.rodada(b, lambda: za, agora=agora)[0][1]

# ---- Sem movimento: o gestor tira o da Dra. Danielle, e a atualização seguinte não traz de volta
b, za = Banco(), Zaia(); app_itens.rodada(b, ponte, None, AG); assert parados(b) == ["50", "51"]
assert not faz(b, za, pede("50", adv="fernanda")) and not faz(b, za, pede("999")) and parados(b) == ["50", "51"]
assert faz(b, za, pede("50")) and parados(b) == ["51"] and not za.feito, "nada vai ao WhatsApp"
depois = lambda d: (app_itens.rodada(b, ponte, None, AG + timedelta(days=d)), parados(b))[1]
assert depois(1) == ["51"] and depois(90) == ["51"], "resolvido não volta sozinho"
PLAN["parados"][0]["ultima"] = "2026-12-01"; assert depois(91) == ["50", "51"], "parou de novo depois de ação nova: volta"
PLAN["parados"][0]["ultima"] = "2026-10-01"; assert depois(92) == ["51"]
assert faz(b, za, pede("51", motivo="sem_providencia")) and depois(29) == [] and depois(31) == ["51"], "sem providência descansa 30 dias"
# desfazer: só quem tirou, no mesmo dia
assert not faz(b, za, pede("50", "repor", "danielle")) and not faz(b, za, pede("50", "repor"), AG + timedelta(days=2))
assert faz(b, za, pede("50", "repor")) and parados(b) == ["50", "51"] and depois(1)[0] == "50"

# ---- A responder de outra advogada: tira a etiqueta dela, sem mensagem; desfazer devolve
item = {"advogado": "danielle", "tipo": "resposta", "chave": CLI, "quando": BASE, "dados": {"nome": "Beltrana", "mexeu": BASE, "texto": "x"}}
b, za = Banco(app_itens=[dict(item)]), Zaia(); za.etq = ["PENDÊNCIA DANI"]
assert not faz(b, za, pede("c" + CLI, adv="fernanda")) and b.t["app_itens"]
assert faz(b, za, pede("c" + CLI)) and not b.t["app_itens"] and za.fez("remover_etiqueta_contato") and not za.fez("enviar_mensagem")
assert faz(b, za, pede("c" + CLI, "repor")) and b.t["app_itens"][0]["advogado"] == "danielle" and za.fez("adicionar_etiqueta_contato")[0]["contatoId"] == CID
# escreveu de novo depois do que estava na tela: não tira, mostra a conversa atual
b, za = Banco(app_itens=[dict(item, dados=dict(item["dados"], mexeu="2026-01-01T00:00:00Z"))]), Zaia()
assert not faz(b, za, pede("c" + CLI)) and b.t["app_itens"][0]["dados"]["texto"] == "Saiu novidade?" and not za.fez("remover_etiqueta_contato")
print("retirar: ok")
