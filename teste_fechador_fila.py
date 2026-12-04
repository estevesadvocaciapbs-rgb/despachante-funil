"""Fechador com 2º caso do mesmo cliente e fila de casos (04/12). Só dados inventados. Rodar: python teste_fechador_fila.py"""
import json, os, sys, tempfile
from datetime import datetime, timedelta, timezone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fechador as F

class D:
    @staticmethod
    def ler_iso(s):
        return datetime.fromisoformat(s.replace("Z", "+00:00"))

def m(quando, sender, txt):
    return {"createdAt": quando.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "sender": sender, "content": txt}

T0 = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
ESC = "AGENT"
caso1 = [m(T0, "CONTACT", "oi"), m(T0 + timedelta(minutes=5), ESC, "*Annie*: " + F.INTRO_BASICAS + " ok"),
         m(T0 + timedelta(hours=1), ESC, "*Annie*: " + F.SEGUE + ".")]
assert F.etapa(caso1) == "fim"
# lead novo (2º caso) depois do 1º: a etapa conta só a partir do briefing novo
lead2 = {"tel": "5500900000011", "quando": T0 + timedelta(days=2)}
tudo = caso1 + [m(T0 + timedelta(days=2, minutes=1), "CONTACT", "e o outro caso?")]
assert F.etapa(F.do_caso(tudo, lead2, D)) is None
# cliente sem caso anterior no fechador: nada muda
lead1 = {"tel": "5500900000011", "quando": T0}
assert F.do_caso(caso1, lead1, D) == caso1
assert F.chave_caso(lead1) != F.chave_caso(lead2)

# fila: o próximo caso só sai quando o atual termina e passam 24 h sem mensagem nova do escritório
class Conversas:
    def __init__(self, msgs): self.msgs = msgs
    def de(self, tel): return ({"id": "c"}, self.msgs)
class Z:
    def __init__(self): self.criadas = []
    def chamar(self, f, **a): self.criadas.append((f, a)); return {}
pasta = tempfile.mkdtemp()
os.environ["ESTADO_DIR"] = pasta
arq = os.path.join(pasta, F.FILA_ARQ)
json.dump([{"tel": "5500900000011", "contatoId": "claude-contato-1", "titulo": "🆕 NOVO LEAD · Previdenciário",
            "descricao": "LEAD: Fulano (5500900000011)", "apos": T0.isoformat()}], open(arq, "w"))
z = Z()
F.proximos_casos(z, Conversas(caso1[:2]), {}, T0 + timedelta(days=3), D)   # ainda nas básicas
assert not z.criadas
F.proximos_casos(z, Conversas(caso1), {}, T0 + timedelta(hours=5), D)      # terminou há pouco
assert not z.criadas
F.proximos_casos(z, Conversas(caso1), {}, T0 + timedelta(hours=26), D)     # terminou há mais de 24 h
assert z.criadas and z.criadas[0][0] == "criar_tarefa" and z.criadas[0][1]["contatoId"] == "claude-contato-1"
assert json.load(open(arq)) == []
F.proximos_casos(z, Conversas(caso1), {}, T0 + timedelta(hours=30), D)
assert len(z.criadas) == 1                                                  # uma vez só
print("OK — 2º caso do mesmo cliente recomeça do zero e a fila entrega um caso de cada vez")
