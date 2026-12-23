"""Testes da aba "Casos para decidir", com cliente inventado e sem rede: fechador de verdade, Za.Ia e banco falsos."""
import contextlib
import io
import re
import urllib.parse
from datetime import timedelta

import types

tf = types.ModuleType("tf")        # o mundo falso do teste do fechador, sem a linha final que encerra o programa
with contextlib.redirect_stdout(io.StringIO()):
    exec(open("teste_fechador.py", encoding="utf-8").read().rsplit("print(", 1)[0], tf.__dict__)

import app_casos as ac
import app_ordens
import app_push
import banco
import fechador as f

ok, TEL = tf.ok, tf.TEL
tf.erros.clear()


class Banco:
    def __init__(self):
        self.t = {"app_itens": [], "app_decisoes": [], "app_usuarios": [], "app_aparelhos": []}
        self.e, self.fora, self.falha_patch = {}, False, False

    def req(self, met, cam, corpo=None, extra=None, abrir=None):
        if self.fora:
            raise RuntimeError("banco fora")
        tab, _, q = cam.partition("?")
        if tab not in self.t:
            return []                  # trilhas de outras partes do sistema
        cond = []
        for par in q.split("&") if q else []:
            k, v = par.split("=", 1)
            v = urllib.parse.unquote(v)
            if v.startswith("eq."):
                cond.append(lambda l, k=k, v=v[3:]: str(l.get(k)) == v)
            elif v.startswith("in."):
                cond.append(lambda l, k=k, v=v[4:-1].split(","): str(l.get(k)) in v)
        acha = [l for l in self.t[tab] if all(c(l) for c in cond)]
        if met == "GET":
            return [dict(l) for l in acha]
        if met == "PATCH":
            if self.falha_patch and corpo.get("situacao") == "feito":
                raise RuntimeError("caiu")
            for l in acha:
                l.update(corpo)
        elif met == "DELETE":
            self.t[tab] = [l for l in self.t[tab] if l not in acha]
        elif met == "POST":
            ch = lambda l: (l["advogado"], l["tipo"], l["chave"])
            self.t[tab] = [l for l in self.t[tab] if ch(l) != ch(corpo)] + [dict(corpo)]

    def caso(self):
        return self.t["app_itens"][0] if self.t["app_itens"] else None

    def decide(self, acao, motivo="", quem="danielle", base=None):
        c = self.caso()
        self.t["app_decisoes"].append({"id": f"d{len(self.t['app_decisoes'])}", "advogado": quem, "chave": TEL, "acao": acao,
                                       "base": base or c["dados"]["base"], "motivo": motivo, "situacao": "pendente"})

    def ultima(self):
        return self.t["app_decisoes"][-1]["situacao"]


b = Banco()
banco._req, banco.disponivel = b.req, lambda: True
banco.ler_estado, banco.gravar_estado = lambda k, p=None: b.e.get(k, p), b.e.__setitem__
rod = lambda m=1: tf.rodada(m, privados={})


def quieto(fn, *a):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a)


def no_parecer():
    quieto(tf.ate_o_resumo_confirmado, 6)
    quieto(rod)


def assinado():
    quieto(tf.ate_o_resumo_confirmado, 8)
    quieto(tf.fecha_os_dados)
    quieto(tf.assina)
    quieto(rod)


# 1. parecer esperando: o caso entra na lista com o que o advogado precisa ler
no_parecer()
c = b.caso()
x, p = c["dados"], c["dados"]["partes"]
ok(c["advogado"] == "danielle" and x["etapa"] == "parecer" and x["area"] == "Trabalhista", f"dono ou etapa: {c}")
ok(p["nota"] == 6 and p["parecer"] and "FGTS" in p["sustenta"] and p["tem"] == "extrato do FGTS" and p["falta"] == "contracheques"
   and p["fragil"] == "sem testemunha" and "FGTS" in p["resumo"] and "•" in p["ficha"] and p["recomendacao"], f"partes: {p}")
ok("pode fechar" not in str(p) and "👉" not in str(p), "instrução do grupo foi para o aplicativo")
ok("contracheques" in x["pedido"] and x["pedido"].startswith("Olá, Maria"), "pedido de documento: " + x["pedido"])
n = len(tf.w.env)
quieto(rod)
ok(len(tf.w.env) == n, "manter o caso mandou mensagem")

# 2. seguir pelo aplicativo = "pode fechar" do grupo; decisão sai da lista e o grupo fica sabendo
b.decide("seguir")
quieto(rod)
ok(f.PROPOSTA in tf.ultima() and tf.ultima().startswith(f.ASSINA_DANI), "proposta não saiu: " + tf.ultima())
ok("Dra. Danielle decidiu pelo aplicativo" in tf.w.grupo[-1]["content"], "grupo não soube")
ok(b.ultima() == "feito" and not b.caso(), "decisão não fechou")
n = len(tf.w.env)
quieto(rod, 2)
ok(len(tf.w.env) == n, "decisão executada duas vezes")

# 3. reunião e não seguir antes da assinatura; motivo só para dentro
no_parecer()
b.decide("reuniao")
quieto(rod)
ok(f.REUNIAO in tf.ultima() or f.TERMOS_REUNIAO in tf.ultima(), "reunião: " + tf.ultima())
no_parecer()
b.decide("nao", "prescrito desde 2020")
quieto(rod)
ok(f.DESCARTE in tf.ultima() and "prescrito" not in "".join(m["content"] for m in tf.w.conv[TEL]), "motivo foi ao cliente")
ok("prescrito desde 2020" in tf.w.grupo[-1]["content"], "motivo não foi ao grupo")

# 4. decidido no grupo: some do aplicativo
no_parecer()
ok(b.caso(), "sem caso")
tf.w.grupo.append({"sender": "CONTACT", "senderName": "Dra Fernanda", "content": "Maria, pode fechar", "createdAt": tf.iso(tf.w.agora + timedelta(seconds=5))})
quieto(rod)
ok(f.PROPOSTA in tf.ultima() and not b.caso(), "decisão do grupo não tirou do aplicativo")

# 5. contrato assinado: seguir e não seguir
assinado()
x = b.caso()["dados"]
ok(x["etapa"] == "analise" and x["partes"].get("nota") == 8 and "FGTS" in x["partes"]["briefing"], f"assinado: {x}")
b.decide("reuniao")
n = len(tf.w.env)
quieto(rod)
ok(b.ultima() == "recusado" and len(tf.w.env) == n and b.caso(), "reunião depois da assinatura foi aceita")
b.decide("seguir", quem="lucas")
quieto(rod)
ok(f.SEGUE in tf.ultima() and "Dr. Lucas decidiu pelo aplicativo" in tf.w.grupo[-1]["content"] and not b.caso(), "seguir assinado: " + tf.ultima())
assinado()
b.decide("nao", "sem prova do vínculo")
b.falha_patch = True                # a anotação falha depois de o cliente ser avisado
quieto(rod)
ok(f.CANCELADO in tf.ultima() and "sem prova" not in "".join(m["content"] for m in tf.w.conv[TEL]), "não seguir assinado: " + tf.ultima())
priv = tf.w.conv[tf.d.LUCAS["tel"]][-1]["content"]
ok("CANCELAR CONTRATO" in priv and "sem prova do vínculo" in priv, "sem o pedido de cancelamento: " + priv)
b.falha_patch, n = False, len(tf.w.env)
quieto(rod)
ok(b.ultima() == "feito" and len(tf.w.env) == n and not b.caso(), "falha na anotação repetiu ou mentiu: " + b.ultima())

# 6. decisão de uma etapa não vale na seguinte
no_parecer()
velha = b.caso()["dados"]["base"]
assinado()
b.decide("seguir", base=velha)
n = len(tf.w.env)
quieto(rod)
ok(b.ultima() == "passou" and len(tf.w.env) == n and b.caso(), "decisão velha confirmou o contrato")

# 7. banco fora: o grupo segue decidindo
b.fora = True
tf.w.grupo.append({"sender": "CONTACT", "senderName": "Dra Danielle", "content": "Maria, pode seguir", "createdAt": tf.iso(tf.w.agora + timedelta(seconds=5))})
quieto(rod)
ok(f.SEGUE in tf.ultima(), "banco fora travou o fechador")
b.fora = False
quieto(rod)
ok(not b.caso(), "caso decidido com o banco fora continuou na lista")

# 8. ninguém decidiu em 7 dias: fica marcado, não some; "já resolvi" tira
assinado()
quieto(rod, 60 * 24 * 8)
ok(b.caso() and b.caso()["dados"].get("vencido"), "caso sem decisão sumiu calado")
b.decide("arquivar")
quieto(rod)
ok(not b.caso() and b.ultima() == "feito", "arquivar não tirou")

# 9. tributário: só o Dr. Lucas
L = type("L", (), {"tel": TEL, "d": tf.d, "c": {"so_decide": "LUCAS"}})
for quem_, espera in (("fernanda", None), ("lucas", "OK")):
    b.t["app_decisoes"] = [{"id": "t", "advogado": quem_, "chave": TEL, "acao": "seguir", "base": "parecer|z", "situacao": "pendente"}]
    ac.comecar()
    r = quieto(ac.decisao, L, "parecer", "z")
    ok((r or {}).get("ordem") == espera, f"tributário com {quem_}: {r}")

# 10. notificação: só a quantidade; advogado da área e gestor; uma vez; à noite espera
b.t["app_itens"] = [{"advogado": "danielle", "tipo": "caso", "chave": TEL, "dados": {"base": "analise|1", "nome": "Maria"}}]
b.t["app_usuarios"] = [{"id": i, "advogado": a, "gestor": a == "lucas", "ativo": "true"} for i, a in (("1", "lucas"), ("2", "danielle"), ("3", "fernanda"))]
banco._req = lambda m, c, *a: b.req(m, c.replace("&ativo=is.true", ""), *a)
b.t["app_aparelhos"] = [{"id": i, "usuario": i, "endereco": "", "chaves": {}} for i in "123"]
foi = []
manda = lambda ap, msg, *a: foi.append((ap["usuario"], msg)) or 201
hora = lambda h: tf.w.agora.replace(hour=(h + 3) % 24)
quieto(app_push.rodada_casos, banco, None, hora(22), manda)
ok(not foi, "notificou à noite")
quieto(app_push.rodada_casos, banco, None, hora(9), manda)
quieto(app_push.rodada_casos, banco, None, hora(10), manda)
ok(sorted(u for u, _ in foi) == ["1", "2"] and foi[0][1]["corpo"] == "1 caso para decidir" and "Maria" not in str(foi), f"notificação: {foi}")

# 11. pedir documento: sai assinado e não mexe em etiqueta
import secretaria
mexeu, situ = [], []
secretaria.enviar_ao_cliente = lambda z, t, a, x: mexeu.append(("envio", a, x)) or True
secretaria.tirar_etiqueta = lambda *a: mexeu.append(("etiqueta",))
app_ordens._mudar = lambda bb, o, de, para, m=None: situ.append(para) or True
z = type("Z", (), {"chamar": lambda s, fn, **k: {"conversa": {"id": "c", "lastMessageAt": tf.iso(tf.w.agora)}}})()
o = {"id": "e", "advogado": "lucas", "acao": "documento", "contato": TEL, "texto": "Preciso do RG.", "base": tf.iso(tf.w.agora), "criado_em": tf.iso(tf.w.agora)}
ok(app_ordens.executar(banco, z, o, tf.w.agora) == "enviado" and mexeu == [("envio", "*Dr. Lucas*:", "Preciso do RG.")], f"documento: {mexeu}")
ok(app_ordens.executar(banco, z, dict(o, texto="Preciso de ⟨documento⟩."), tf.w.agora) == "recusado" and len(mexeu) == 1, "saiu com trecho por completar")

print("OK" if not tf.erros else f"{len(tf.erros)} FALHA(S)")
raise SystemExit(bool(tf.erros))
