"""Testes offline (dados fictícios). Rodar: python teste_transcrever_atendimentos.py"""
import base64
import os
import tempfile

os.environ["ESTADO_DIR"] = tempfile.mkdtemp()
os.environ["GOOGLE_AGENDA_URL"] = os.environ["GOOGLE_AGENDA_CHAVE"] = "x"
import transcrever_atendimentos as t

s = lambda i, x, sf=0: {"inicio": i, "fim": i + 2, "texto": x, "sem_fala": sf}
f = t.juntar([(0, [s(0, "bom dia"), s(5, "..."), s(6, "hum", 0.9), s(1199, "última"), s(1201, "do próximo")]),
              (1200, [s(1200, "última"), s(1201, "do próximo"), s(1210, "sim"), s(1211, "sim"), s(1212, "sim")])])
assert [x["texto"] for x in f] == ["bom dia", "última", "do próximo", "sim", "sim"], f
assert t.em_loop("a mancha da mancha e dava a mancha e dava a mancha e dava a mancha")
assert not t.em_loop("trabalhei de segunda a sábado, das seis da manhã até as oito da noite")
txt = t.montar("a.m4a", [{"inicio": 3661, "texto": "oi"}], "abc")
assert "de a.m4a" in txt and "[1:01:01] oi\n" in txt and "abc" in txt

audio = {"id": "ID1", "nome": "Fulano.m4a", "tamanho": 5}
dados = b"12345"


def ponte(c, timeout=0):
    if c["acao"] == "audios_sem_texto":
        return {"audios": [audio]}
    return {"inicio": c["inicio"], "base64": base64.b64encode(dados[c["inicio"]:c["inicio"] + 2]).decode()}


t.agenda_google._chamar = ponte
arq = os.path.join(os.environ["ESTADO_DIR"], "x")
t.baixar(audio, arq)
assert open(arq, "rb").read() == dados

avisos, vezes = [], []


def falha(a):
    vezes.append(1)
    raise RuntimeError("nenhuma fala no áudio")


t.transcrever, t.avisar = falha, lambda a, m: avisos.append(m)
for _ in range(5):
    t.main([])
assert len(vezes) == 3 and avisos == ["nenhuma fala no áudio"], (vezes, avisos)
print("ok transcrever atendimentos")
