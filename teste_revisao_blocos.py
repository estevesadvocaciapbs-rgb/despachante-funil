"""Testes da revisão de blocos pela Dra. Danielle (D60, 03/12). Sem Za.Ia nem GitHub. Dados fictícios.
Rodar: python teste_revisao_blocos.py"""
import json
from datetime import datetime, timedelta, timezone

import revisao_blocos as rb

T0 = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)  # sexta, 9h BRT
erros = []


def ok(cond, msg):
    if not cond:
        erros.append(msg)
        print("FALHOU:", msg)


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def msg(n, sender, texto, minutos, tipo="CHAT"):
    return {"id": f"m{n}", "sender": sender, "content": texto, "contentType": tipo,
            "createdAt": iso(T0 + timedelta(minutes=minutos))}


BLOCOS = [msg(1, "USER", "*Dr. Lucas*:\n📚 Bloco 1 (rodada 4)\nVerbas rescisórias...\nPode usar assim?", 0),
          msg(2, "USER", "*Dr. Lucas*:\n📚 Bloco 2 (rodada 4)\nMulta do art. 467...\nEstá certo?", 1),
          msg(3, "USER", "*Dr. Lucas*:\n📚 Bloco 3 (rodada 4)\nSeguro-desemprego...\nUsamos?", 2)]
agora = T0 + timedelta(hours=3)

# 1. rodada aberta: número da rodada, blocos e nada respondido
r = rb.rodada_aberta(BLOCOS + [msg(0, "USER", "*Dr. Lucas*:\n📚 Bloco 3 velho", -60 * 80)], agora)
ok(r and r["rodada"] == 4 and r["blocos"] == [1, 2, 3], f"rodada errada: {r}")
ok(rb.rodada_aberta(BLOCOS, T0 + timedelta(days=11)) is None, "rodada de mais de 10 dias continua aberta")

# 2. respostas em texto livre: "1 ok", "no 2 troca", áudio "o 3 não usa"; número no meio do texto não confunde
msgs = BLOCOS + [
    msg(4, "CONTACT", "1 ok", 30),
    msg(5, "CONTACT", "no 2 troca o art. 467 por 477 e tira a frase final", 31),
    msg(6, "AGENT", "🧭 📚 Anotado", 32),
    msg(7, "CONTACT", "O 3 não usa, já está revogado", 40, tipo="PTT"),
]
rodada, rs = rb.respostas(msgs, agora)
por = {x["msg_id"]: x for x in rs}
ok(por["m4"]["bloco"] == 1 and por["m5"]["bloco"] == 2 and por["m7"]["bloco"] == 3, f"blocos ligados errado: {rs}")
ok(len(rs) == 3 and "477" in por["m5"]["texto"], f"texto ou número errado: {rs}")
c = json.loads(rb.conteudo(msgs, agora))
ok(c["rodada"] == 4 and len(c["respostas"]) == 3 and "msg_id" not in c["respostas"][0], f"json errado: {c}")

# 3. várias numa mensagem só
rodada, rs = rb.respostas(BLOCOS + [msg(8, "CONTACT", "1 ok; 2 troca a palavra dobro por em dobro; 3 pode", 30)],
                          agora)
ok([x["bloco"] for x in rs] == [1, 2, 3] and rs[1]["texto"].startswith("2 troca"), f"mensagem com 3: {rs}")

# 4. resposta sem número logo depois dos blocos: bloco null; com um bloco só, liga a ele
rodada, rs = rb.respostas(BLOCOS + [msg(9, "CONTACT", "Tudo certo, pode seguir", 30)], agora)
ok(len(rs) == 1 and rs[0]["bloco"] is None, f"sem número: {rs}")
rodada, rs = rb.respostas(BLOCOS[:1] + [msg(9, "CONTACT", "Pode usar", 30)], agora)
ok(len(rs) == 1 and rs[0]["bloco"] == 1, f"bloco único: {rs}")

# 5. "ok" a outro aviso do escritório que chegou depois dos blocos não vira resposta
msgs = BLOCOS + [msg(10, "AGENT", "*Annie*: 📌 Controladoria · 04/12 ...", 20), msg(11, "CONTACT", "ok", 25)]
ok(rb.respostas(msgs, agora)[1] == [], "ok à controladoria virou resposta de bloco")
ok(rb.respostas(msgs + [msg(12, "CONTACT", "sobre o bloco 2: ok", 26)], agora)[1][0]["bloco"] == 2,
   "bloco citado pelo nome depois de outro aviso não entrou")

# 6. grava só quando muda (não repete) e mascara CPF/telefone
gravados = []
msgs = BLOCOS + [msg(4, "CONTACT", "1 ok, fone 94 99999-0000", 30)]
f = lambda arq, txt, m: gravados.append((arq, txt)) or True  # noqa: E731
rb._gravado["conteudo"] = None
rb.olhar(msgs, agora, f, print)
rb.olhar(msgs, agora + timedelta(minutes=2), f, print)
ok(len(gravados) == 1 and gravados[0][0] == "revisao_blocos.json", f"gravou {len(gravados)} vezes")
ok("99999" not in gravados[0][1] and "[telefone]" in gravados[0][1], "telefone foi ao ramo público")
rb.olhar(msgs + [msg(5, "CONTACT", "2 ok", 35)], agora, f, print)
ok(len(gravados) == 2 and len(json.loads(gravados[1][1])["respostas"]) == 2, "resposta nova não regravou")

# 6b. depois de 72 h só vale o que cita o número e decide; Dr. Lucas sempre assim (D135)
tarde = T0 + timedelta(hours=100)
r2 = rb.respostas(BLOCOS + [msg(20, "CONTACT", "2 ok", 60 * 90), msg(21, "CONTACT", "2 audiências amanhã?", 60 * 91),
                            msg(22, "CONTACT", "tudo certo", 60 * 92)], tarde)[1]
ok([x["msg_id"] for x in r2] == ["m20"], f"resposta tardia: {r2}")
lu = BLOCOS + [msg(23, "CONTACT", "sim", 5), msg(24, "CONTACT", "1 processo novo, cadastra", 6), msg(25, "CONTACT", "1 ok e o 3 não usa", 7)]
ok([(x["bloco"], x["msg_id"]) for x in rb.respostas(lu, agora, True)[1]] == [(1, "m25"), (3, "m25")], f"Dr. Lucas: {rb.respostas(lu, agora, True)}")
g2 = []
rb.olhar(lu, agora, lambda arq, txt, m: g2.append(arq) or True, print, lucas=True)
ok(g2 == ["revisao_blocos_lucas.json"], f"arquivo do Dr. Lucas: {g2}")

# 7. e_resposta: só mensagem dela que responde
ok(rb.e_resposta(msgs[-1], msgs, agora) and not rb.e_resposta(BLOCOS[0], msgs, agora), "e_resposta errado")

print("OK" if not erros else f"{len(erros)} falha(s)")
raise SystemExit(1 if erros else 0)
