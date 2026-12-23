"""Testes do app_desvio (fase 4, sem rede). Dados inventados."""
from datetime import datetime, timedelta, timezone
import re
import urllib.parse
import app_avisos
import app_desvio as x
import matinal

AG = datetime(2027, 1, 11, 15, 0, tzinfo=timezone.utc)     # segunda, 12h em Belém
iso = lambda d: d.strftime("%Y-%m-%dT%H:%M:%S.000Z")
TEL = {"5500000000001": "fernanda", "5500000000002": "lucas"}
F, L = "5500000000001", "5500000000002"


class Banco:
    def __init__(self):
        self.us = [{"id": "uf", "advogado": "fernanda", "avisos_em": "whatsapp", "app_desde": None},
                   {"id": "ul", "advogado": "lucas", "avisos_em": "app", "app_desde": None}]
        self.ap, self.av, self.itens, self.fora, self.falha = [{"usuario": "ul"}], [], [], False, False

    def disponivel(self):
        return not self.fora

    def _req(self, metodo, caminho, corpo=None, extra=None):
        if self.falha:
            raise RuntimeError("Supabase: HTTP 500")
        t, _, q = caminho.partition("?")
        q = urllib.parse.parse_qsl(q)
        if t == "app_usuarios":
            if metodo == "PATCH":
                for u in self.us:
                    if u["advogado"] == dict(q)["advogado"][3:] and not u["app_desde"]:
                        u.update(corpo)
                return None
            return [dict(u) for u in self.us]
        if t == "app_aparelhos":
            return self.ap
        if t == "app_itens":
            if metodo == "POST":
                self.itens = corpo
            return self.itens if metodo == "GET" else None
        assert t == "app_avisos"
        if metodo == "POST":
            for c in corpo:
                self.av.append(dict({"lido_em": None, "resolvido_em": None}, id=len(self.av) + 1, **c))
            return None

        def casa(a):
            for k, v in q:
                if k in ("select", "order", "limit"):
                    continue
                op, _, val = v.partition(".")
                campo = a.get(k)
                ok = {"eq": lambda: str(campo) == val, "is": lambda: campo is (True if val == "true" else None),
                      "like": lambda: re.fullmatch(val.replace("*", ".*"), campo),
                      "lt": lambda: x._iso(campo) < x._iso(val), "gt": lambda: x._iso(campo) > x._iso(val)}[op]()
                if not ok:
                    return False
            return True
        achados = [a for a in self.av if casa(a)]
        if metodo == "PATCH":
            for a in achados:
                a.update(corpo)
        return sorted((dict(a) for a in achados), key=lambda a: a["criado_em"], reverse=True)


def novo():
    x._cfg.update(em=0.0, por={})
    x._linhas.clear()
    x._fala.clear()
    return Banco()


manda = lambda b, tel=L, texto="📌 *Prazos de hoje*\n• réplica", ass="ia", ag=AG, f="enviar_mensagem": \
    x.desviar(f, {"numero": tel, "texto": texto, "assinatura": ass}, TEL, b, ag)

# 1. só desvia: chave ligada, assinado como Annie, número do advogado
b = novo()
assert manda(b)["desviado_app"] and len(b.av) == 1 and b.av[0]["chave"].startswith("app:") and b.av[0]["advogado"] == "lucas"
assert b.av[0]["whatsapp_em"] is None and b.av[0]["assunto"] == "prazo" and b.us[1]["app_desde"]
assert manda(b, F) is None and manda(b, "5500000000009") is None, "chave desligada e cliente seguem no WhatsApp"
assert manda(b, ass="nenhuma") is None and manda(b, f="enviar_midia") is None and len(b.av) == 1
with x.direto():
    assert manda(b) is None
assert manda(b)["desviado_app"], "o bloco direto acaba"

# 2. na dúvida, WhatsApp: sem aparelho, banco fora, erro ao gravar, texto vazio
b = novo(); b.ap = []
assert manda(b) is None
b = novo(); b.fora = True
assert manda(b) is None
b = novo(); assert manda(b); b.falha = True
assert manda(b) is None
b = novo(); assert manda(b, texto="  ") is None
b = novo(); assert manda(b); b.us[1]["avisos_em"] = "whatsapp"; x._cfg["em"] = 0
assert manda(b) is None, "religar vale na leitura seguinte da chave"

# 3. quem conversa pelo WhatsApp recebe a resposta lá
b = novo()
assert manda(b, texto="🧭 Feito") is None and manda(b, texto="✅ Item 2 resolvido") is None
x._fala["lucas"] = AG - timedelta(minutes=2)
assert manda(b) is None
x._fala["lucas"] = AG - timedelta(minutes=20)
assert manda(b)

# 4. a mensagem única da manhã vira uma linha por seção, e a leitura devolve tudo
b = novo()
unica = matinal.montar([{"titulo": "Prazos", "parte": 1, "quando": "1", "texto": "📌 *Prazos de hoje*\n• réplica, vence hoje"},
                        {"titulo": "Agenda e e-mails", "parte": 1, "quando": "2", "texto": "🗓️ *Agenda*\n• nenhum prazo vence hoje"}], AG.date())[0]
manda(b, texto=unica)
assert [a["urgente"] for a in b.av] == [True, False], b.av
conv = {"id": "c", "contact": {"phone": "+55 00 00000-0001".replace("0001", "0002").replace(" ", "")},
        "messages": [{"id": "m1", "sender": "AGENT", "content": "*Annie*:\noi", "createdAt": iso(AG - timedelta(hours=1))},
                     {"id": "m2", "sender": "CONTACT", "content": "ok", "createdAt": iso(AG + timedelta(minutes=1))}]}
conv["contact"]["phone"] = L
r = x.juntar("ler_conversa", conv, TEL, lambda: "controladoria", b)
assert len(r["messages"]) == 4 and r["messages"][0]["id"] == "m1" and r["messages"][-1]["id"] == "m2" and len(conv["messages"]) == 2
assert r["messages"][1]["content"].startswith("*Annie*:\n") and r["messages"][1]["sender"] == "AGENT"
assert any("Prazos de hoje" in m["content"] for m in matinal.expandir(r["messages"]))
assert x._fala["lucas"] == AG + timedelta(minutes=1)
assert x.juntar("ler_conversa", conv, TEL, lambda: "copia_zaia", b) is conv
assert x.juntar("ler_conversa", dict(conv, contact={"phone": F}), TEL, None, b)["messages"] == conv["messages"]
# desviado depois da leitura já aparece na próxima, sem esperar o banco; banco fora usa a última leitura
manda(b, texto="📌 *Outro prazo*", ag=AG + timedelta(minutes=30))
b.fora = True
assert len(x.juntar("ler_conversa", conv, TEL, None, b)["messages"]) == 5
# a cópia do WhatsApp não regrava o que já veio do aplicativo (observa antes de juntar) nem a segunda via da rede
assert app_avisos.linhas("lucas", [{"id": "z", "sender": "AGENT", "createdAt": iso(AG), "content": f"*Annie*:\n{x.MARCA_REDE}\n\nabc"}], AG) == []


class Zaia:
    def __init__(self, ags=(), falha=False):
        self.ags, self.feito, self.falha = list(ags), [], falha

    def chamar(self, f, **a):
        self.feito.append((f, a))
        if f == "listar_agendamentos":
            return {"agendamentos": self.ags}
        if f == "enviar_mensagem":
            assert getattr(x._local, "direto", False), "a rede não pode ser desviada de novo"
            if self.falha:
                raise RuntimeError("HTTP 502")
        if f == "buscar_conversa_por_telefone":
            return {"conversa": {"id": "c" + a["telefone"][-1]}}
        if f == "ler_conversa":
            return conv if a["conversaId"] == "c2" else {}
        return {}


# 5. lembrete agendado: grava e cancela; parte da manhã e arquivo ficam; à noite não mexe
b = novo()
txt = lambda t: [{"tipo": "texto", "texto": t}]
ags = [{"id": "a1", "contact": {"phone": L}, "mensagens": txt("⏰ Ligar para o perito")},
       {"id": "a2", "contact": {"phone": L}, "mensagens": txt("🌅 MANHÃ · Prazos\nabc")},
       {"id": "a3", "contact": {"phone": L}, "mensagens": [{"tipo": "midia"}]},
       {"id": "a4", "contact": {"phone": F}, "mensagens": txt("da Fernanda")}]
z = Zaia(ags)
assert x.recolher(z, TEL, b, AG) == 1 and [a["agendamentoId"] for f, a in z.feito if f == "cancelar_agendamento"] == ["a1"]
assert z.feito[0][1]["telefones"] == [L] and b.av[0]["assunto"] == "agenda"
z = Zaia(ags)
assert x.recolher(z, TEL, b, AG + timedelta(hours=10)) == 0 and not z.feito
b.falha = True
assert x.recolher(z, TEL, b, AG) == 0 and not any(f == "cancelar_agendamento" for f, _ in z.feito), "não gravou, não cancela"

# 6. rede de segurança: só urgente, sem abrir, com mais de 1 h; uma vez; falhou tenta de novo
b = novo()
manda(b, texto="⚠️ *Audiência designada*\nCliente Teste")
manda(b, texto="📂 *Documento*")
z = Zaia()
assert x.rede(z, TEL, b, AG + timedelta(minutes=50)) == 0
assert x.rede(z, TEL, b, AG + timedelta(hours=10)) == 0, "à noite espera"
assert x.rede(Zaia(falha=True), TEL, b, AG + timedelta(minutes=61)) == 0 and b.av[0]["whatsapp_em"] is None
assert x.rede(z, TEL, b, AG + timedelta(minutes=66)) == 1 and x.rede(z, TEL, b, AG + timedelta(minutes=71)) == 0
assert z.feito[0][1]["numero"] == L and z.feito[0][1]["assinatura"] == "ia" and z.feito[0][1]["texto"].startswith(x.MARCA_REDE)
b = novo(); manda(b, texto="⚠️ *Audiência designada*"); b.av[0]["lido_em"] = iso(AG)
assert x.rede(z, TEL, b, AG + timedelta(hours=2)) == 0, "aberto no aplicativo não vai ao WhatsApp"

# 7. comparação diária: conta o que faltou antes da própria leitura
b = novo()
assert x.conferir(Zaia(), {L: "lucas"}, b, AG)[0]["dados"]["dias"] == [{"dia": "2027-01-11", "total": 1, "falta": 1}]
b.av.append({"id": 1, "chave": "zaia:m1:0", "advogado": "lucas", "criado_em": iso(AG)})
assert x.conferir(Zaia(), {L: "lucas"}, b, AG)[0]["dados"]["dias"] == [{"dia": "2027-01-11", "total": 1, "falta": 0}]
assert len(x.conferir(Zaia(), {L: "lucas"}, b, AG + timedelta(days=1))[0]["dados"]["dias"]) == 2

# 8. ligado no ponto único do despachante
import despachante as d
import banco
foi = []
m = d.MCP.__new__(d.MCP)
m.nome = "Za.Ia"
m._chamar_uma_vez = lambda f, args: foi.append(f) or {"success": True}
d.freio_zaia = lambda f: None
real, x.gravar = x.gravar, lambda *a, **k: "id"
x._cfg.update(em=__import__("time").time() + 999, por={"lucas": {"app": True, "desde": True, "id": "ul"}})
x._fala.clear()
assert m.chamar_cru("enviar_mensagem", assinatura="ia", numero=d.LUCAS["tel"], texto="📌 aviso").get("desviado_app") and not foi
m.chamar_cru("enviar_mensagem", assinatura="ia", numero=d.DANIELLE["tel"], texto="📌 aviso")
m.chamar_cru("enviar_mensagem", assinatura="ia", numero="5500000000009", texto="cliente")
assert foi == ["enviar_mensagem"] * 2
print("ok — desvio dos avisos para o aplicativo")
