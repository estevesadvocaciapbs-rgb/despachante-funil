"""Testes do app_avisos (sem rede). Dados inventados."""
from datetime import datetime, timedelta, timezone
import os
import app_avisos as a
import matinal

agora = datetime.now(timezone.utc)
iso = lambda d: d.strftime("%Y-%m-%dT%H:%M:%S.000Z")
TEL = {"5500000000001": "fernanda"}


class Banco:
    def __init__(self, falha=False, fora=False):
        self.lotes, self.falha, self.fora = [], falha, fora

    def disponivel(self):
        return not self.fora

    def _req(self, metodo, caminho, corpo, extra):
        if self.falha:
            raise RuntimeError("Supabase: HTTP 500")
        assert metodo == "POST" and caminho == "app_avisos?on_conflict=chave" and "ignore-duplicates" in extra["Prefer"]
        self.lotes.append(corpo)


unica = matinal.montar([{"titulo": "Prazos", "parte": 1, "quando": "1", "texto": "📌 *Prazos de hoje*\n• réplica"},
                        {"titulo": "Agenda e e-mails", "parte": 1, "quando": "2", "texto": "🗓️ *Agenda*\n• 10h reunião"}],
                       agora.date())[0]
MSGS = [
    {"id": "m1", "sender": "AGENT", "createdAt": iso(agora), "content": "*Annie*:\n" + unica},
    {"id": "m2", "sender": "CONTACT", "createdAt": iso(agora), "content": "pode mandar"},
    {"id": "m3", "sender": "USER", "createdAt": iso(agora), "content": "*Annie*:\n⚠️ *Audiência designada*\nCPF 529.982.247-25"},
    {"id": "m4", "sender": "AGENT", "createdAt": iso(agora - timedelta(days=30)), "content": "*Annie*:\nantiga"},
    {"id": "m5", "sender": "AGENT", "createdAt": iso(agora), "content": None},
    {"id": "m6", "sender": "AGENT", "createdAt": iso(agora), "content": "Oi, Dra., o cliente do prazo ligou"},
    {"id": "m7", "sender": "USER", "createdAt": iso(agora), "content": "*Thalyta*:\nTem uma audiência"},
]
log = []
b = Banco()
obs = lambda f, args, r, bb=b: a.observar(f, args, r, TEL, log.append, bb)

# conversa de cliente nunca entra: só a que veio da busca pelo telefone do advogado
assert obs("ler_conversa", {"conversaId": "c9"}, {"messages": MSGS}) == 0 and not b.lotes
assert obs("buscar_conversa_por_telefone", {"telefone": "5500000000009"}, {"conversa": {"id": "c9"}}) == 0
assert obs("ler_conversa", {"conversaId": "c9"}, {"messages": MSGS}) == 0 and not b.lotes

obs("buscar_conversa_por_telefone", {"telefone": "5500000000001"}, {"conversa": {"id": "c1"}})
# banco com erro: não grava, não derruba e tenta de novo
assert obs("ler_conversa", {"conversaId": "c1"}, {"messages": MSGS}, Banco(falha=True)) == 0
assert obs("ler_conversa", {"conversaId": "c1"}, {"messages": MSGS}, Banco(fora=True)) == 0
assert obs("ler_conversa", {"conversaId": "c1"}, {"messages": MSGS}) == 3, b.lotes
ls = {l["chave"]: l for l in b.lotes[0]}
assert set(ls) == {"zaia:m1:0", "zaia:m1:1", "zaia:m3:0"}, ls
assert ls["zaia:m1:0"]["assunto"] == "prazo" and ls["zaia:m1:0"]["titulo"] == "📌 Prazos de hoje"
assert ls["zaia:m1:1"]["assunto"] == "agenda"
m3 = ls["zaia:m3:0"]
assert m3["urgente"] and m3["assunto"] == "audiencia" and "529" not in m3["texto"] and "[CPF]" in m3["texto"]
assert all(l["advogado"] == "fernanda" for l in ls.values())
assert [a.assunto_de(t) for t in ("🧭 Deixa eu ver o prazo", "Bom dia, Dra. Fernanda", "📱 Stories de hoje", "🤖 FECHADOR — lead",
                                   "📎 Documento de cliente", "Olá")] == ["secretario", "resumo", "marketing", "sistema", "documento", "outros"]
# segunda leitura igual: nada de novo
assert obs("ler_conversa", {"conversaId": "c1"}, {"messages": MSGS}) == 0 and len(b.lotes) == 1
# resposta estranha da Za.Ia e chave desligada
assert obs("ler_conversa", {"conversaId": "c1"}, "texto solto") == 0
os.environ["APP_AVISOS"] = "0"
assert obs("ler_conversa", {"conversaId": "c1"}, {"messages": [dict(MSGS[2], id="m9")]}) == 0
assert not any("réplica" in x or "CPF" in x for x in log), log

# ligado no ponto único do despachante
import despachante as d
os.environ["APP_AVISOS"] = "1"
vistos = []
a.observar = lambda f, args, r, tels, log: vistos.append((f, r, set(tels.values())))
m = d.MCP.__new__(d.MCP)
m.nome = "Za.Ia"
m._chamar_uma_vez = lambda f, args: {"conversa": {"id": "x"}}
d.freio_zaia = lambda f: None
assert m.chamar_cru("buscar_conversa_por_telefone", telefone="1") == {"conversa": {"id": "x"}}
assert vistos == [("buscar_conversa_por_telefone", {"conversa": {"id": "x"}}, {"danielle", "fernanda", "lucas"})], vistos
print("ok — avisos do aplicativo")
