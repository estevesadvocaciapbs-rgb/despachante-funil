"""Radar da reforma: leitura, filtro, memória, aviso de falha e envio. Nada sai para a rede."""
import json
import sys
import types
from datetime import datetime, timedelta

import radar_reforma as r

AGORA = datetime(2026, 12, 22, 7, 40, tzinfo=r.BRT)        # terça
SEG = datetime(2026, 12, 28, 7, 40, tzinfo=r.BRT)


def rss(*itens):
    return "<rss>" + "".join(f"<item><title><![CDATA[{t}]]></title><link>http://x/{n}</link><pubDate>{d}</pubDate>"
                             f'<source url="{o}">f</source></item>' for n, (t, d, o) in enumerate(itens)) + "</rss>"


HOJE, VELHO = "Tue, 22 Dec 2026 06:00:00 -0300", "Tue, 01 Dec 2026 06:00:00 -0300"
F = {"nome": "Teste", "tipo": "rss", "url": "u"}
xml = rss(("STF adia a CBS", HOJE, ""), ("Futebol das crianças", HOJE, ""), ("IBS antigo", VELHO, ""))
e = {}
novos, avisos = r.coletar(e, AGORA, lambda u: xml, [F])
assert [n["titulo"] for n in novos] == ["STF adia a CBS"] and novos[0]["urgente"] and not avisos
assert r.coletar(e, AGORA, lambda u: xml, [F])[0] == []                       # não repete
assert "CBS" not in json.dumps(e)                                             # a memória só tem hash

# busca restrita: só entra o que é do próprio domínio
s = dict(F, site="stf.jus.br", vazio_ok=True)
x = rss(("CBS a", HOJE, "https://noticias.stf.jus.br"), ("CBS b", HOJE, "https://falsostf.jus.br"))
assert [n["titulo"] for n in r.coletar({}, AGORA, lambda u: x, [s])[0]] == ["CBS a"]


# falha: avisa no 3º dia, depois só na segunda, e volta ao normal
def cai(u):
    raise OSError("fora")


e = {}
assert [bool(r.coletar(e, AGORA, cai, [F])[1]) for _ in range(4)] == [False, False, True, False]
assert r.coletar(e, SEG, cai, [F])[1]
r.coletar(e, AGORA, lambda u: xml, [F])
assert e["falhas"] == {}


# STJ: a 1ª leitura só decora; mudança de situação vira novidade; usa o arquivo mais recente
def stj(situacao):
    pacote = {"result": {"resources": [
        {"name": "dicionario-temas.csv", "url": "dic", "last_modified": "2027"},
        {"name": "Temas.csv", "url": "velho", "last_modified": "2026-11-13"},
        {"name": "Temas.csv", "url": "novo", "last_modified": "2026-12-21"}]}}
    csvs = "\ufeffsequencialPrecedente;tipoPrecedente;numeroPrecedente;situacao;questaoSubmetidaAJulgamento\r\n" \
           f"1;Tema Repetitivo;9999;{situacao};Exclusão do ISS da base de cálculo do PIS e da Cofins: exclusão\r\n" \
           "2;Tema Repetitivo;8888;Afetado;Matéria penal\r\n"
    return lambda u: {"p": json.dumps(pacote), "novo": csvs}[u]


J, e = {"nome": "J", "tipo": "stj", "url": "p"}, {}
assert r.coletar(e, AGORA, stj("Afetado"), [J])[0] == []
n = r.coletar(e, AGORA, stj("Trânsito em Julgado"), [J])[0]
assert len(n) == 1 and "9999" in n[0]["titulo"]

# DJEN: só decisão, sem nome de parte
dj = {"items": [{"numeroprocessocommascara": "0000001-00.2026.8.14.0000", "tipoDocumento": "Decisão", "link": "http://d",
                 "texto": "<p>FULANO DE TAL. IBS e CBS. INDEFIRO a liminar.</p>", "data_disponibilizacao": "2026-12-21"},
                {"numeroprocessocommascara": "0000002-00.2026.8.14.0000", "texto": "IBS e CBS. Intime-se."}]}
D = {"nome": "D", "tipo": "djen", "tribunal": "TJPA", "frase": "IBS e CBS"}
n = r.coletar({}, AGORA, lambda u: json.dumps(dj), [D])[0]
assert len(n) == 1 and "FULANO" not in json.dumps(n) and not n[0]["urgente"]

# texto: vazio sem novidade, linha de vida na segunda; corte de tamanho
assert r.montar([], [], AGORA) == "" and "funcionando" in r.montar([], [], SEG)
muitos = [{"titulo": "t" * 300, "link": "l" * 500, "fonte": "f", "oficial": True, "urgente": True, "k": str(i)} for i in range(30)]
hoje, ficam = r.dividir(muitos)
assert hoje and len(hoje) + len(ficam) == 30 and len(r.montar(hoje, ["a (3 dias)"], AGORA)) < 3900

# envio: só ao Dr. Lucas, uma vez por dia; o que sobra volta; se o envio falha, a memória não é gravada
guardado, enviados = {}, []
falso = types.SimpleNamespace(disponivel=lambda: True, ler_estado=lambda c: json.loads(json.dumps(guardado.get(c))),
                              gravar_estado=lambda c, v: guardado.__setitem__(c, json.loads(json.dumps(v))))
sys.modules["banco"] = falso
import matinal  # noqa: E402
sys.modules["despachante"] = types.SimpleNamespace(MCP=lambda *a: None, ZAIA_URL="")
r.FONTES = [F]
hj = datetime.now(r.BRT).isoformat()
r.baixar = r.coletar.__defaults__[0]
doze = rss(*[(f"CBS novidade {i}", hj, "") for i in range(12)])
r.coletar.__defaults__ = (lambda u: doze, None)


def quebra(*a):
    raise RuntimeError("Za.Ia fora")


matinal.entregar = quebra
try:
    r.main([])
    raise SystemExit("deveria falhar")
except RuntimeError:
    assert guardado == {}
matinal.entregar = lambda z, tel, sec, txt: enviados.append((tel, sec, txt))
r.main([])
r.main([])
assert len(enviados) == 1 and enviados[0][0] == r.LUCAS_TEL and "Mais 2 no próximo aviso" in enviados[0][2][0]
guardado[r.CHAVE]["dia"] = "2026-01-01"
r.main([])
assert len(enviados) == 2 and enviados[1][2][0].count("CBS novidade") == 2
falso.disponivel = lambda: False
guardado[r.CHAVE]["dia"] = "2026-01-01"
r.main([])
assert len(enviados) == 2
print("ok radar da reforma")
