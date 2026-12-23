"""Testes da fase 3 do aplicativo (envio, Secretário e rascunhos), sem rede. Dados inventados."""
import json
import os
import re
import tempfile
import urllib.parse
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as N

for k in ("ZAIA_TOKEN", "EASYJUR_TOKEN", "ANTHROPIC_API_KEY"):
    os.environ[k] = "x"
os.environ["ESTADO_DIR"] = tempfile.mkdtemp()
import app_ordens as o  # noqa: E402
import app_rascunhos as ar  # noqa: E402
import app_secretario as aps  # noqa: E402
import despachante as d  # noqa: E402
import secretario_ia as sec  # noqa: E402

AG = datetime.now(timezone.utc).replace(microsecond=0)
z = lambda t: t.isoformat().replace("+00:00", "Z")
CLI = "5500900000001"
BASE = z(AG - timedelta(hours=2))


class Banco:
    """PostgREST de mentira: filtros eq, lt, in; select e ordem por id."""
    def __init__(self):
        self.t = {"app_envios": [], "app_conversa": [], "app_itens": [], "app_avisos": []}
        self.e = {}

    def disponivel(self): return True
    def ler_estado(self, k): return self.e.get(k)
    def gravar_estado(self, k, v): self.e[k] = v

    def _req(self, met, cam, corpo=None, extra=None):
        tab, _, q = cam.partition("?")
        ls, cond = self.t[tab], []
        for par in q.split("&") if q else []:
            k, v = par.split("=", 1)
            v = urllib.parse.unquote(v)
            if v.startswith("eq."): cond.append(lambda l, k=k, v=v[3:]: str(l.get(k)) == v)
            elif v.startswith("lt."): cond.append(lambda l, k=k, v=v[3:]: (int(l[k]) < int(v)) if k == "id" else sec.ler_iso(l[k]) < sec.ler_iso(v))
            elif v.startswith("in."): cond.append(lambda l, k=k, v=v[4:-1].split(","): str(l.get(k)) in v)
        acha = [l for l in ls if all(c(l) for c in cond)]
        if met == "GET": return [dict(l) for l in acha]
        if met == "PATCH":
            for l in acha: l.update(corpo)
            return [dict(l) for l in acha]
        if met == "DELETE":
            self.t[tab] = [l for l in ls if l not in acha]
        if met == "POST":
            c = dict(corpo)
            if tab == "app_conversa": c = dict({"id": len(ls) + 1, "criado_em": z(AG)}, **c)
            if tab == "app_itens": self.t[tab] = ls = [l for l in ls if (l["advogado"], l["tipo"], l["chave"]) != (c["advogado"], c["tipo"], c["chave"])]
            ls.append(c)


class Zaia:
    quebrado = False
    def __init__(self, ultima=BASE, falha=None):
        self.ultima, self.falha, self.feito, self.msgs = ultima, falha, [], [{"sender": "CONTACT", "content": "Saiu novidade?", "createdAt": BASE}]
    def chamar(self, f, **a):
        self.feito.append((f, a))
        if f == "buscar_conversa_por_telefone": return {"conversa": {"id": "c", "lastMessageAt": self.ultima}}
        if f == "ler_conversa": return {"messages": self.msgs}
        if f == "buscar_contatos": return {"contatos": [{"id": "k", "phone": CLI, "labels": [{"id": "e", "name": "PENDÊNCIA LUCAS"}]}]}
        if f == "enviar_mensagem" and self.falha: raise self.falha
        return {}
    def envios(self): return [a for f, a in self.feito if f == "enviar_mensagem"]


def cena(**k):
    b = Banco()
    b.t["app_itens"] = [{"advogado": "lucas", "tipo": t, "chave": CLI, "dados": {"nome": "Beltrana", "texto": "x", "mexeu": BASE}} for t in ("resposta", "rascunho")]
    b.t["app_envios"] = [dict({"id": "u1", "advogado": "lucas", "acao": "enviar", "contato": CLI, "texto": "Bom dia, vou verificar.", "base": BASE,
                               "situacao": "pendente", "motivo": None, "criado_em": z(AG), "atualizado_em": z(AG)}, **k)]
    return b


# ---- envio: uma vez, assinado, sai da lista
b, za = cena(), Zaia()
assert o.rodada(b, lambda: za, AG) == ["enviado"]
assert za.envios() == [{"_guarda": "humano", "assinatura": "nenhuma", "numero": CLI, "texto": "*Dr. Lucas*:\nBom dia, vou verificar."}], za.envios()
assert not b.t["app_itens"] and any(f == "remover_etiqueta_contato" for f, _ in za.feito)
assert o.rodada(b, lambda: za, AG) == [] and len(za.envios()) == 1, "não pode mandar de novo"
b = cena(situacao="enviando"); assert not o._mudar(b, b.t["app_envios"][0], "pendente", "enviando"), "outro plantão já pegou"
assert o.limpar_texto("*Dr. Lucas*: Oi", "*Dr. Lucas*:") == "Oi" and o.limpar_texto("Dr. Lucas:\nOi", "*Dr. Lucas*:") == "Oi"
# ---- nada sai quando não deve
for muda, sit in (({"base": z(AG - timedelta(hours=3))}, "mudou"), ({"criado_em": z(AG - timedelta(minutes=11))}, "recusado"),
                  ({"texto": "Será em ⟨data⟩"}, "recusado"), ({"texto": "*Dr. Lucas*:"}, "recusado"), ({"advogado": "diva"}, "recusado"),
                  ({"contato": "5524992432455"}, "recusado"), ({"acao": "dispensar", "texto": ""}, "dispensado")):
    b, za = cena(**muda), Zaia()
    assert o.rodada(b, lambda: za, AG) == [sit], (muda, b.t["app_envios"])
    assert not za.envios(), muda
    if sit == "mudou": assert [i["tipo"] for i in b.t["app_itens"]] == ["resposta"] and b.t["app_itens"][0]["dados"]["texto"] == "Saiu novidade?"
# ---- dúvida: nunca reenvia, confere
for erro in (RuntimeError("Za.Ia: sem conexão — timed out"), RuntimeError("Za.Ia: HTTP 502 — x"), RuntimeError("outro")):
    b, za = cena(), Zaia(falha=erro)
    assert o.rodada(b, lambda: za, AG) == ["conferindo"] and len(za.envios()) == 1
    b.t["app_envios"][0].update(atualizado_em=z(AG), criado_em=z(AG))
    o.rodada(b, lambda: za, AG + timedelta(minutes=5)); assert b.t["app_envios"][0]["situacao"] == "conferindo"
    o.rodada(b, lambda: za, AG + timedelta(minutes=16)); assert b.t["app_envios"][0]["situacao"] == "nao_confirmado" and len(za.envios()) == 1
b, za = cena(situacao="enviando"), Zaia()   # plantão caiu logo depois de mandar
za.msgs.append({"sender": "USER", "content": "*Dr. Lucas*:\nBom dia, vou verificar.", "createdAt": z(AG)})
o.rodada(b, lambda: za, AG + timedelta(minutes=4)); assert b.t["app_envios"][0]["situacao"] == "enviado" and not za.envios()

# ---- a Za.Ia instável não repete mensagem de advogado, mas ainda repete a interna
m = object.__new__(d.MCP); m.nome, m.quebrado, vezes = "Za.Ia", False, []
def cai(f, a): vezes.append(a); raise RuntimeError("Za.Ia: sem conexão — timed out")
m._chamar_uma_vez = cai; d.freio_zaia = lambda f: 0
import time; time.sleep = lambda s: None
for ass, n in (("nenhuma", 1), ("ia", 3)):
    vezes.clear()
    try: m.chamar_cru("enviar_mensagem", assinatura=ass, numero=CLI, texto="oi")
    except RuntimeError: pass
    assert len(vezes) == n, (ass, len(vezes))

# ---- Secretário no aplicativo
class Sis:
    def conversa(self, tel): return None, []
feito = []
sec.executar_plano = lambda s, adv, plano, *a, **k: feito.append(plano["id"]) or "🧭 *Feito:*\n1. ✅ ok"
def conversar(s, c, adv, msgs, novas, e, ag, canal, **k):
    assert canal == "app" and sec.chave_plano(canal, adv) == "app:lucas"
    e["planos"]["app:lucas"] = {"id": 7, "criado": sec.iso(ag), "acoes": []}
    return "🧭 Deixa eu ver se entendi:\n\n1. tarefa\n\n👉 *Posso fazer?* Responda *sim*, ou diga o que mudar."
sec.conversar = conversar
e = sec.ler_estado(); e["planos"]["lucas"] = {"id": 3, "criado": sec.iso(AG), "acoes": []}
b = Banco(); seg = [10]
def fala(t, plano=None):
    seg[0] += 1
    b.t["app_conversa"].append({"id": len(b.t["app_conversa"]) + 1, "advogado": "lucas", "de": "advogado", "texto": t, "plano": plano, "situacao": "nova", "criado_em": z(AG)})
    aps.rodada(Sis(), None, e, AG + timedelta(seconds=seg[0]), b); return b.t["app_conversa"][-1]
r = fala("cria uma tarefa"); assert r["texto"] == "Deixa eu ver se entendi:\n\n1. tarefa" and r["plano"] == 7, r
assert fala("sim")["texto"] == aps.SEM_PEDIDO and fala("sim", 3)["texto"] == aps.MUDOU and not feito, "sim sem ter visto o plano não executa"
r = fala("sim", 7); assert feito == [7] and r["plano"] is None and r["texto"].startswith("*Feito:*")
assert fala("sim", 7)["texto"] == aps.MUDOU and feito == [7], "o mesmo sim não executa duas vezes"
assert e["planos"]["lucas"]["id"] == 3, "o plano do WhatsApp fica intacto"
fala("outra"); assert fala("não", 7)["texto"] == "Combinado, não fiz nada." and feito == [7]
b.t["app_conversa"].append({"id": 99, "advogado": "lucas", "de": "advogado", "texto": "x", "plano": None, "situacao": "lendo", "criado_em": z(AG - timedelta(minutes=11))})
aps.rodada(Sis(), None, e, AG, b); assert b.t["app_conversa"][-1]["texto"] == aps.CAIU
assert all(l["situacao"] == "lida" for l in b.t["app_conversa"])

# ---- tratativa de aviso: contexto só do aviso, saídas viram botões, um assunto por vez
assert aps.separar("a\n[[x | y | x | z | w]]") == ("a", ["x", "y", "z"]) and aps.separar("a") == ("a", [])
visto = []
def conversar(s, c, adv, msgs, novas, e, ag, canal, extra="", **k):
    visto.append((extra, [m["content"] for m in msgs]))
    return saida[0]
sec.conversar = conversar
class SisZap:
    def conversa(self, tel): visto.append("zap"); return None, []
b, e = Banco(), sec.ler_estado()
b.t["app_avisos"] = [{"id": 5, "advogado": "lucas", "assunto": "financeiro", "titulo": "t", "texto": "Repasse. CPF 123.456.789-09 {x}", "criado_em": z(AG)},
                     {"id": 6, "advogado": "fernanda", "assunto": "prazo", "titulo": "t", "texto": "segredo", "criado_em": z(AG)}]
def linha(i, t, av): b.t["app_conversa"].append({"id": i, "advogado": "lucas", "de": "advogado", "texto": t, "plano": None, "aviso": av, "situacao": "nova", "criado_em": z(AG)})
saida = ["🧭 Falta lançar.\n\n[[Lançar o repasse | Criar tarefa]]"]
linha(1, "conversa geral antiga", None); b.t["app_conversa"][0]["situacao"] = "lida"
linha(2, "Ver solução", 5); linha(3, "outro assunto", None)
assert aps.ha_novas(b)
aps.rodada(SisZap(), None, e, AG + timedelta(seconds=9), b)
r = b.t["app_conversa"][-1]; assert (r["texto"], r["opcoes"], r["aviso"], r["plano"]) == ("Falta lançar.", ["Lançar o repasse", "Criar tarefa"], 5, None), r
ex, ms = visto[0]; assert "Repasse." in ex and "{x}" in ex and "123.456" not in ex and len(ms) == 1 and "receita" in ms[0] and "zap" not in visto, visto
assert b.t["app_conversa"][2]["situacao"] == "nova"
aps.rodada(SisZap(), None, e, AG + timedelta(seconds=9), b); assert visto[1] == "zap" and visto[2][0] == "" and b.t["app_conversa"][-1]["aviso"] is None and not aps.ha_novas(b)
e["planos"]["app:lucas"] = {"id": 9, "criado": sec.iso(AG), "acoes": [], "do_aviso": 5}   # plano do aviso 5 não vira botão em outro assunto
linha(19, "mais um", None); aps.rodada(SisZap(), None, e, AG + timedelta(seconds=9), b); assert b.t["app_conversa"][-1]["plano"] is None and "app:lucas" not in e["planos"]
linha(20, "Ver solução", 6); visto.clear(); aps.rodada(SisZap(), None, e, AG + timedelta(seconds=9), b); assert "segredo" not in str(visto), "aviso de outra pessoa não entra"

# ---- rascunhos
class IA:
    pedidos = []
    def __init__(self): self.messages = self
    def create(self, **k):
        self.pedidos.append(k)
        return N(stop_reason="end_turn", usage=N(input_tokens=1000, output_tokens=200), content=[N(type="text", text=json.dumps({"precisa_resposta": True, "rascunho": "Oi, Beltrana."}))])
b, za, ia = cena(), Zaia(), IA(); b.t["app_itens"] = b.t["app_itens"][:1]
za.msgs[0]["content"] = "meu cpf 123.456.789-09 e fone 94 99999-8888"
assert ar.rodada(b, za, ia, AG) == (0, 0.0) and not ia.pedidos, "desligado não gasta"
b.e["app_rascunhos"] = {"ligado": True}
n, c = ar.rodada(b, za, ia, AG); assert n == 1 and abs(c - 0.0002) < 1e-9
txt = ia.pedidos[0]["messages"][0]["content"]; assert "123.456" not in txt and "99999" not in txt and CLI not in txt, txt
assert b.t["app_itens"][1]["dados"] == {"texto": "Oi, Beltrana.", "base": BASE}
assert ar.rodada(b, za, ia, AG)[0] == 0 and len(ia.pedidos) == 1, "conversa parada não gasta de novo"
b.t["app_itens"] = b.t["app_itens"][1:]; ar.rodada(b, za, ia, AG); assert not b.t["app_itens"], "sem cliente na lista, sem rascunho"
b = cena(); b.e.update(app_rascunhos={"ligado": True}, app_rascunhos_uso={AG.astimezone(ar.BRT).strftime("%Y-%m"): 3.0})
b.t["app_itens"] = b.t["app_itens"][:1]; assert ar.rodada(b, za, ia, AG)[0] == 0 and len(ia.pedidos) == 1, "teto"
print("fase 3: ok")
