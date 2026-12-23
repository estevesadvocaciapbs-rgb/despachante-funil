"""Testes das telas do aplicativo pelo Secretário e do "atualizar" (app_tela.py), sem rede. Dados inventados."""
import os
import sys
import tempfile
import urllib.parse
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as N

os.environ.update(ZAIA_TOKEN="x", EASYJUR_TOKEN="x", ANTHROPIC_API_KEY="x", ESTADO_DIR=tempfile.mkdtemp())
sys.modules["anthropic"] = N(Anthropic=lambda **k: None)
import app_itens  # noqa: E402
import app_rascunhos as ar  # noqa: E402
import app_tela as t  # noqa: E402
import secretario_ia as sec  # noqa: E402

AG = datetime.now(timezone.utc).replace(microsecond=0)
z = lambda q: q.isoformat()
CLI, CID, BASE = "5500900000001", "contato-1", z(AG - timedelta(hours=2))


class Banco:
    def __init__(self, **tab):
        self.t = dict({k: [] for k in ("app_itens", "app_avisos", "app_pedidos", "app_envios", "app_decisoes", "app_painel")}, **tab)
        self.e = {"app_rascunhos": {"ligado": True}}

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
            elif v == "is.null": cond.append(lambda l, k=k: l.get(k) is None)
            elif v.startswith("not.in."): cond.append(lambda l, k=k, v=v[8:-1].split(","): str(l.get(k)) not in v)
            elif v.startswith("in."): cond.append(lambda l, k=k, v=v[4:-1].split(","): str(l.get(k)) in v)
            elif v.startswith("lt."): cond.append(lambda l, k=k, v=v[3:]: sec.ler_iso(l[k]) < sec.ler_iso(v))
            elif v.startswith("gt."): cond.append(lambda l, k=k, v=v[3:]: sec.ler_iso(l[k]) > sec.ler_iso(v))
        acha = [l for l in ls if all(c(l) for c in cond)]
        if met == "GET": return [dict(l) for l in acha]
        if met == "PATCH":
            for l in acha: l.update(corpo)
            return [dict(l) for l in acha]
        if met == "DELETE": self.t[tab] = [l for l in ls if l not in acha]
        if met == "POST":
            for c in corpo if isinstance(corpo, list) else [corpo]:
                c = dict({"situacao": "pendente", "criado_em": z(AG), "atualizado_em": z(AG)} if tab != "app_itens" else {}, **c)
                if tab == "app_itens":
                    self.t[tab] = [l for l in self.t[tab] if (l["advogado"], l["tipo"], l["chave"]) != (c["advogado"], c["tipo"], c["chave"])]
                if tab == "app_decisoes" and any(l["chave"] == c["chave"] and l["situacao"] == "pendente" for l in ls):
                    raise RuntimeError("Supabase: HTTP 409 em app_decisoes")
                self.t[tab].append(c)


class Zaia:
    quebrado = False
    def __init__(self): self.feito, self.etq = [], []
    def chamar(self, f, **a):
        self.feito.append((f, a))
        if f == "buscar_conversa_por_telefone": return {"conversa": {"id": "c", "lastMessageAt": BASE}}
        if f == "ler_conversa": return {"messages": [{"sender": "CONTACT", "content": "Saiu novidade?", "createdAt": BASE}]}
        if f == "adicionar_etiqueta_contato": self.etq.append(a["etiquetaNome"])
        if f in ("buscar_contatos", "listar_contatos"):
            if f == "listar_contatos" and a["etiqueta"] not in self.etq: return {"contatos": []}
            return {"contatos": [{"id": CID, "name": "Beltrana", "phone": CLI, "labels": [{"id": "e", "name": n} for n in self.etq]}]}
        return {}
    def fez(self, f): return [a for g, a in self.feito if g == f]


def usar(b): t._banco = lambda: b
def plano(s, adv="lucas", **a):
    acao = dict({"tipo": "aplicativo"}, **a)
    sec.validar_acao(s, acao, adv)
    return acao
def recusa(f, trecho):
    try: f()
    except (ValueError, RuntimeError) as e: assert trecho in str(e), e
    else: raise AssertionError("passou: " + trecho)


# ---- o caso de 23/12: dispensou sem querer e pediu ao Secretário para devolver
sec._estado["contatos"][CID] = {"tel": CLI, "nome": "Beltrana"}
b, za = Banco(), Zaia(); usar(b); s = N(zaia=za)
a = plano(s, tela_o_que="voltar_cliente", contato_id=CID)
assert "Devolver *Beltrana*" in sec.descrever(a, "lucas") and not za.etq, "nada antes do sim"
assert "voltou" in sec.executar_acao(s, a, "lucas", 1, 1)
i = b.t["app_itens"][0]
assert za.etq == ["PENDÊNCIA LUCAS"] and i["advogado"] == "lucas" and i["dados"]["texto"] == "Saiu novidade?" and i["dados"]["voltou"] and i["dados"]["mexeu"] == BASE
assert [p["tipo"] for p in b.t["app_pedidos"]] == ["atualizar"], "pede a proposta em seguida"
# a leitura seguinte mantém o cliente e a marca de que voltou
app_itens.rodada(b, None, za, AG + timedelta(minutes=30)); assert b.t["app_itens"][0]["dados"]["voltou"]
a = plano(s, tela_o_que="tirar_cliente", contato_id=CID); sec.executar_acao(s, a, "lucas", 1, 1)
assert not b.t["app_itens"] and za.fez("remover_etiqueta_contato") and not za.fez("enviar_mensagem")
recusa(lambda: plano(s, tela_o_que="tirar_cliente", contato_id=CID), "não está na lista")
recusa(lambda: plano(s, tela_o_que="inventada"), "tela_o_que")

# ---- avisos: só os da pessoa, e só os que existiam quando o plano foi mostrado
av = lambda i, adv="lucas", ass="prazo", **k: dict({"id": i, "advogado": adv, "titulo": f"Aviso {i}", "assunto": ass, "lido_em": None, "resolvido_em": None, "urgente": False, "criado_em": BASE}, **k)
b = Banco(app_avisos=[av(1), av(2), av(3, "fernanda"), av(4, ass="sistema")]); usar(b)
a = plano(s, tela_o_que="avisos_lidos"); assert "Marcar 2 avisos como lidos" in sec.descrever(a, "lucas"), sec.descrever(a, "lucas")
b.t["app_avisos"].append(av(5)); sec.executar_acao(s, a, "lucas", 1, 1)
assert [l["id"] for l in b.t["app_avisos"] if l["lido_em"]] == [1, 2]
recusa(lambda: plano(s, tela_o_que="avisos_resolvidos", aviso_ids=[3]), "não achei")
recusa(lambda: plano(s, tela_o_que="avisos_reabrir"), "quais")
a = plano(s, tela_o_que="avisos_reabrir", aviso_ids=[1]); sec.executar_acao(s, a, "lucas", 1, 1); assert b.t["app_avisos"][0]["lido_em"] is None

# ---- casos: gestor decide de todos; a advogada, só os dela
caso = lambda adv, c, et, **k: {"advogado": adv, "tipo": "caso", "chave": c, "dados": dict({"nome": "Joana", "etapa": et, "base": et + "|1", "area": "x"}, **k)}
b = Banco(app_itens=[caso("danielle", "5500900000011", "analise"), caso("lucas", "5500900000012", "parecer"), caso("lucas", "5500900000013", "analise", vencido=True)]); usar(b)
assert len(t.ver(s, "lucas", {})["casos_para_decidir"]) == 3 and len(t.ver(s, "fernanda", {})["casos_para_decidir"]) == 0
assert CLI not in str(t.ver(s, "lucas", {})) and "5500900000011" not in str(t.ver(s, "lucas", {})), "telefone inteiro não vai ao modelo"
recusa(lambda: plano(s, "fernanda", tela_o_que="decidir_caso", caso_final="0011", decisao="seguir"), "caso não encontrado")
recusa(lambda: plano(s, tela_o_que="decidir_caso", caso_final="0011", decisao="reuniao"), "já foi assinado")
recusa(lambda: plano(s, tela_o_que="decidir_caso", caso_final="0012", decisao="nao"), "motivo")
recusa(lambda: plano(s, tela_o_que="decidir_caso", caso_final="0013", decisao="seguir"), "7 dias")
recusa(lambda: plano(s, tela_o_que="decidir_caso", caso_final="0012", decisao="arquivar"), "arquivar")
a = plano(s, tela_o_que="decidir_caso", caso_final="0012", decisao="nao", motivo="sem prova"); assert "sem prova" in sec.descrever(a, "lucas") and not b.t["app_decisoes"]
sec.executar_acao(s, a, "lucas", 1, 1); d = b.t["app_decisoes"][0]; assert (d["acao"], d["base"], d["advogado"], d["motivo"]) == ("nao", "parecer|1", "lucas", "sem prova")
recusa(lambda: sec.executar_acao(s, a, "lucas", 1, 1), "já existe uma decisão")
b.t["app_itens"] = []; recusa(lambda: sec.executar_acao(s, a, "lucas", 1, 1), "mudou")

# ---- pedidos da tela
ped = lambda tipo="atualizar", **k: dict({"id": "p1", "advogado": "lucas", "tipo": tipo, "contato": None, "situacao": "pendente", "criado_em": z(AG), "atualizado_em": z(AG)}, **k)
outra = {"advogado": "danielle", "tipo": "resposta", "chave": "5500900000099", "dados": {"mexeu": BASE}, "atualizado_em": z(AG - timedelta(hours=1))}
visto = []
ar.escrever = lambda cli, nome, adv, msgs, agora: (visto.append(nome) or "Oi, Beltrana.", 0.0001)
b, za = Banco(app_pedidos=[ped()], app_itens=[dict(outra)]), Zaia(); za.etq = ["PENDÊNCIA LUCAS"]
assert t.rodada(b, lambda: za, None, AG) == [("atualizar", True)]
assert {(l["advogado"], l["tipo"]) for l in b.t["app_itens"]} == {("danielle", "resposta"), ("lucas", "resposta"), ("lucas", "rascunho")}, "não mexe na lista de outra pessoa"
assert [a["etiqueta"] for a in za.fez("listar_contatos")] == ["PENDÊNCIA LUCAS"] and b.t["app_pedidos"][0]["situacao"] == "feito"
b.t["app_pedidos"].append(ped(id="p2")); n = len(za.feito); t.rodada(b, lambda: za, None, AG + timedelta(seconds=20)); assert len(za.feito) == n and b.t["app_pedidos"][-1]["situacao"] == "feito", "dois seguidos leem uma vez"
b = Banco(app_pedidos=[ped(situacao="fazendo", atualizado_em=z(AG - timedelta(minutes=9)))]); t.rodada(b, lambda: za, None, AG); assert b.t["app_pedidos"][0]["situacao"] == "falhou"
# desfazer: só o que a própria pessoa dispensou
env = {"id": "e", "advogado": "lucas", "contato": CLI, "situacao": "dispensado", "criado_em": z(AG - timedelta(minutes=1))}
for e, certo in (([env], True), ([dict(env, advogado="fernanda")], False), ([dict(env, situacao="enviado")], False), ([dict(env, criado_em=z(AG - timedelta(days=2)))], False)):
    b, za = Banco(app_pedidos=[ped("voltar", contato=CLI)], app_envios=e), Zaia()
    assert t.rodada(b, lambda: za, None, AG) == [("voltar", certo)] and bool(b.t["app_itens"]) == certo and bool(za.etq) == certo

# ---- cliente "já respondido" também recebe proposta (era o que faltava em 23/12)
visto.clear(); b = Banco(app_itens=[{"advogado": "lucas", "tipo": "resposta", "chave": CLI, "dados": {"nome": "Beltrana", "texto": "oi", "mexeu": BASE, "respondido": True}}])
ar.rodada(b, Zaia(), object(), AG); assert visto == ["Beltrana"]
assert "tela_do_aplicativo" in [f["name"] for f in sec.FERRAMENTAS] and "voltar_cliente" in sec.INSTRUCOES
print("teste_app_tela OK")
