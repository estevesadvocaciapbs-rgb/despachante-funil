"""Testes do status ao vivo do painel (status_escritorio.py). Só dados inventados, em pasta temporária."""
import json
import os
import tempfile
from datetime import datetime, timedelta, timezone

for k in ("ESTADO_DIR", "PLANTAO_LOCAL", "STATUS_ESCRITORIO"):
    os.environ.pop(k, None)
import status_escritorio as se

BRT = timezone(timedelta(hours=-3))
AGORA = datetime(2026, 12, 14, 10, 7, tzinfo=BRT)      # segunda-feira, 10h07 de Belém
logs, estado = tempfile.mkdtemp(), tempfile.mkdtemp()
robo = os.path.join(estado, "robo-status.json")


def escrever(nome, linhas):
    with open(os.path.join(logs, nome), "w", encoding="utf-8") as f:
        f.write("\n".join(linhas) + "\n")


escrever("plantao-2026-12-14.log", [
    "[14/12 09:10:00] fechador falhou: KeyError",            # velha (> 30 min): não vira erro
    "[14/12 10:01:00] comprovantes falhou: TimeoutError",     # recente: Cris com erro
    "[14/12 10:02:00] comprovantes falhou: TimeoutError",
    "[14/12 10:03:00] resumo: {'ofertas': 0}",
    "[14/12 08:00:01] secretario_ia: no ar (modelo, esforço baixo, a cada 20 s)",
    "[14/12 10:04:00] Fulano de Tal (94) 99123-4567 falhou",   # linha estranha: não pode vazar
])
escrever("rotinas-2026-12-13.log", [
    "2026-12-13T22:00:00+00:00 [conversas-dia] início",
    "2026-12-13T22:01:00+00:00 [conversas-dia] fim (código 0)",
])
escrever("rotinas-2026-12-14.log", [
    "2026-12-14T04:10:00+00:00 [painel-andamentos] início",
    "2026-12-14T04:20:00+00:00 [painel-andamentos] fim (código 0)",
    "2026-12-14T09:40:00+00:00 [painel-easyjur] início",
    "2026-12-14T09:41:10+00:00 [painel-easyjur] fim (código 0)",
    "2026-12-14T10:30:00+00:00 [story-do-dia] início",
    "2026-12-14T10:31:00+00:00 [story-do-dia] fim (código 1)",
    "2026-12-14T13:00:00+00:00 [contatos-zaia] início",          # ainda rodando
    "2026-12-14T06:10:00+00:00 [copia-zaia] início",
    "2026-12-14T06:30:00+00:00 [copia-zaia] fim (código 0)",
])
with open(robo, "w") as f:
    json.dump({"ponto": (AGORA - timedelta(minutes=5)).astimezone(timezone.utc).isoformat(), "tela": "bloqueada"}, f)
with open(os.path.join(estado, "agenda_dia.json"), "w") as f:
    json.dump({"dia": "2026-12-14"}, f)

st = se.montar(AGORA, pasta_logs=logs, pasta_estado=estado, robo_status=robo, secretario_vivo=True)
por = {c["id"]: c for c in st["componentes"]}

assert por["cris"]["estado"] == "erro" and "2 falha" in por["cris"]["frase"], por["cris"]
assert por["teodoro"]["estado"] == "trabalhando" and "09:10" in por["teodoro"]["frase"], por["teodoro"]
assert por["dante"]["estado"] == "trabalhando", por["dante"]
assert por["fatima"]["estado"] == "ok"
assert por["sec_ia"]["estado"] == "trabalhando"
assert por["estela"]["estado"] == "erro" and "código 1" in por["estela"]["frase"], por["estela"]
assert por["contatos_2h"]["estado"] == "trabalhando", por["contatos_2h"]
assert por["sancho"]["estado"] == "ok"
assert por["paco"]["estado"] == "ok", por["paco"]                  # 6h40 rodou; 19h ainda não chegou
assert por["jurandir"]["estado"] == "trabalhando" and "barrada" in por["jurandir"]["frase"]
assert por["reinaldo"]["estado"] == "atrasado"                     # sem revalidar_dia de hoje depois de 7h05
assert por["r_agenda"]["estado"] == "ok"
assert por["funil_semanal"]["estado"] == "ok"                      # só sexta
texto = json.dumps(st, ensure_ascii=False)
assert "Fulano" not in texto and "99123" not in texto and se.seguro(texto)
assert st["contagem"]["erro"] == 2, st["contagem"]

# Horário passou sem execução = atrasado (contatos das 10h às 10h20, sem início registrado).
escrever("rotinas-2026-12-14.log", ["2026-12-14T11:00:00+00:00 [contatos-zaia] início",
                                    "2026-12-14T11:00:30+00:00 [contatos-zaia] fim (código 0)"])
st2 = se.montar(AGORA + timedelta(minutes=20), pasta_logs=logs, pasta_estado=estado, robo_status=robo,
                secretario_vivo=True)
c = {x["id"]: x for x in st2["componentes"]}["contatos_2h"]
assert c["estado"] == "atrasado" and "10:00" in c["frase"], c

# Robô sem ponto há 1 h = parado; trava em pausa = Dante atrasado.
with open(robo, "w") as f:
    json.dump({"ponto": (AGORA - timedelta(hours=1)).astimezone(timezone.utc).isoformat()}, f)
escrever("plantao-2026-12-14.log", ["[14/12 10:00:00] trava: sem ponto há 7 min, rodadas em pausa para o GitHub assumir"])
st3 = se.montar(AGORA, pasta_logs=logs, pasta_estado=estado, robo_status=robo, secretario_vivo=False)
p3 = {x["id"]: x for x in st3["componentes"]}
assert p3["jurandir"]["estado"] == "parado" and p3["dante"]["estado"] == "atrasado" and p3["sec_ia"]["estado"] == "parado"

# rodada(): no máximo a cada 5 min, grava pela função dada e barra conteúdo suspeito.
gravados = []
r1 = se.rodada(AGORA, log=lambda m: None, gravar=lambda c: gravados.append(c) or True, pasta_logs=logs,
               pasta_estado=estado, robo_status=robo, secretario_vivo=True)
r2 = se.rodada(AGORA + timedelta(minutes=2), log=lambda m: None, gravar=lambda c: gravados.append(c) or True)
assert r1 and r2 is None and len(gravados) == 1 and json.loads(gravados[0])["versao"] == 1
assert not se.seguro('{"frase": "ligar para (94) 99123-4567"}') and not se.seguro('{"x": "trig_abc123"}')
os.environ["STATUS_ESCRITORIO"] = "0"
se._mem["ultimo"] = None
assert se.rodada(AGORA, gravar=lambda c: True) is None
print("OK status_escritorio")
