"""Teste offline, dados fictícios. Rodar: python teste_sem_relato.py"""
import os
import tempfile
from datetime import datetime, timedelta

os.environ["ESTADO_DIR"] = tempfile.mkdtemp()
os.environ["GOOGLE_AGENDA_URL"] = os.environ["GOOGLE_AGENDA_CHAVE"] = "x"
import analise_documentacao as ad
import despachante as d
import ficha_cliente as fc
import funil_semanal
import pasta_cliente
import secretaria
import sem_relato as r
import zapsign as zs

C = lambda relato=(), caso=(), **k: dict(relato=[[n, "q"] for n in relato], caso=[[n, "q"] for n in caso], **k)  # noqa: E731
assert r.situacao([]) == "sem_pasta" and r.situacao([C()]) == "falta" and r.situacao([C(["a.m4a"])]) == "tem"
assert r.situacao([C(), C(caso=["conversa.md"])]) == "tem" and r.situacao([C(caso=["travado.md"])]) == "redator"
assert r.situacao([C(), {"erro": "x"}]) == "erro"

agora = datetime.now(r.BELEM)
r.NO_AR = agora - timedelta(days=5)
ontem, antigo = agora - timedelta(days=1), agora - timedelta(days=9)
docs = {"t1": ontem, "t2": ontem, "t3": agora, "t4": antigo, "t5": ontem, "t6": ontem, "t7": ontem}
nomes = {"t5": "Kit Previdenciário - INSS"}
por_pasta = {"P1": C(), "P2": C(["Reuniao.txt"]), "P7": {"erro": "x"}}
zs.ativo, zs.ambiente = lambda: True, lambda: "producao"
fc._recentes = lambda z, a: [{"token": t, "name": nomes.get(t, "Kit Trabalhista (reclamante)")} for t in docs]
zs._chamar = lambda m, c: {"token": c.split("/")[2], "signers": [{"status": "signed", "signed_at": docs[c.split("/")[2]].isoformat()}]}
fc.dados_do_contrato = lambda doc, dd: {"nome": "FULANO " + doc["token"], "tels": ["55" + doc["token"]], "campos": {}}
pasta_cliente.ler_estado = lambda: {"pastas": {"55t1": {"id": "P1"}, "55t2": {"id": "P2"}, "55t7": {"id": "P7"}}}
r.agenda_google.pastas_do_telefone = lambda t: []
r.agenda_google.procurar_pasta = lambda n, a: []
r.agenda_google._chamar = lambda c, timeout=0: {"casos": {i: por_pasta[i] for i in c["pastas"]}}


def sem_cota(*a):
    raise RuntimeError("limite de chamadas")


secretaria.e_feriado = fc.achar_pessoa = sem_cota   # EasyJur fora do ar: a pergunta sai assim mesmo
ad.advogado_do_caso = lambda *a: ("danielle", 1)
d.MCP = lambda *a: None
enviadas = []
funil_semanal._z = lambda z, f, **k: enviadas.append((f, k))
r.main(["--seco"])
assert not enviadas and r.ler_estado() == {}
r.main([])
assert len(enviadas) == 2 and all(f == "enviar_mensagem" and k["assinatura"] == "ia" and k["numero"] == "5594992048054" for f, k in enviadas)
assert "FULANO t1" in enviadas[0][1]["texto"] and "não achei a pasta" in enviadas[1][1]["texto"] and "FULANO t6" in enviadas[1][1]["texto"]
assert r.ler_estado() == {"t1": "falta", "t2": "tem", "t4": "antigo", "t6": "sem_pasta"}, r.ler_estado()
r.main([])
assert len(enviadas) == 2, "pergunta uma vez só"
print("ok — contrato sem relato")
