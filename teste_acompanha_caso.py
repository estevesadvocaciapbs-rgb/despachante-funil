"""Teste do acompanhamento de casos (avisos ao Dr. Lucas), sem rede: Za.Ia falsa e estado em pasta temporária."""
import json
import os
import tempfile
from datetime import datetime, timedelta, timezone

tmp = tempfile.mkdtemp()
os.environ["ESTADO_DIR"] = tmp
import despachante as d  # noqa: E402
import fechador as f  # noqa: E402
import acompanha_caso as ac  # noqa: E402

d.DRY_RUN = False
TEL = "5500900000077"
T0 = datetime(2026, 12, 4, 11, 30, tzinfo=timezone.utc)


def iso(t):
    return t.isoformat().replace("+00:00", "Z")


class Z:
    def __init__(self):
        self.msgs, self.grupo, self.enviadas = [], [], []

    def chamar(self, nome, **a):
        if nome == "ler_grupo":
            return {"mensagens": self.grupo}
        if nome == "buscar_conversa_por_telefone":
            return {"conversa": {"id": "c1"}}
        if nome == "ler_conversa":
            return {"messages": self.msgs}
        if nome == "enviar_mensagem":
            self.enviadas.append(a)
            return {}
        raise AssertionError(nome)


def msg(t, sender, txt):
    return {"createdAt": iso(t), "sender": sender, "content": txt, "contentType": "CHAT"}


json.dump({"itens": [{"tel": TEL, "nome": "Fulano", "casos": [
    {"rotulo": "Consórcio (cível)", "desde": iso(T0)}, {"rotulo": "BPC (previdenciário)", "desde": None}]}]},
    open(os.path.join(tmp, "acompanhar.json"), "w", encoding="utf-8"))
json.dump([{"tel": TEL}], open(os.path.join(tmp, "fechador_fila.json"), "w", encoding="utf-8"))
z = Z()

assert ac.rodada(z, agora=T0 - timedelta(hours=2)) == []          # antes da hora da tarefa: nada
a = ac.rodada(z, agora=T0 + timedelta(minutes=1))
assert len(a) == 1 and "ainda não falou" in a[0] and z.enviadas[-1]["numero"] == d.LUCAS["tel"]
assert ac.rodada(z, agora=T0 + timedelta(minutes=20)) == []       # nada mudou: não repete
z.msgs = [msg(T0 - timedelta(days=9), "AGENT", f.INTRO_BASICAS + " caso velho"),
          msg(T0 + timedelta(minutes=3), "AGENT", "*Annie*: " + f.INTRO_BASICAS)]
a = ac.rodada(z, agora=T0 + timedelta(minutes=40))
assert "perguntas básicas" in a[0]
a = ac.rodada(z, agora=T0 + timedelta(hours=26))
assert "sem responder há mais de 24 h" in a[0]
assert ac.rodada(z, agora=T0 + timedelta(hours=30)) == []         # o aviso de parado sai uma vez só
z.grupo = [msg(T0 + timedelta(hours=31), "AGENT", f.MARCA_MOTIVO + f"* — Fulano ({TEL})")]
a = ac.rodada(z, agora=T0 + timedelta(hours=32))
assert "contrato assinado" in a[0] and "Próximo caso: BPC" in a[0]
assert ac.rodada(z, agora=T0 + timedelta(hours=33)) == []         # BPC ainda na fila
json.dump([], open(os.path.join(tmp, "fechador_fila.json"), "w", encoding="utf-8"))
a = ac.rodada(z, agora=T0 + timedelta(hours=34))
assert "BPC (previdenciário): tarefa de briefing criada" in a[0], a
z.grupo.append(msg(T0 + timedelta(hours=35), "AGENT", f.MARCA_DEVOLVIDO + f" — Fulano ({TEL})*\nMotivo: pediu reunião."))
a = ac.rodada(z, agora=T0 + timedelta(hours=36))
assert "devolveu" in a[0] and "pediu reunião" in a[0] and "último caso" in a[0]
assert json.load(open(os.path.join(tmp, "acompanhar.json"), encoding="utf-8"))["itens"] == []
print("ok — acompanhamento: avisa cada etapa uma vez, parado 24 h, fila de casos e fim")
