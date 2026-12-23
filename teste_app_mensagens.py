"""Testes da mensagem a qualquer cliente (app_mensagens.py), sem rede. Dados inventados."""
import json
from types import SimpleNamespace as N

import teste_app_tela as base   # reaproveita o banco de mentira
import app_mensagens as m
import app_ordens as o
import app_tela as t
from teste_app_tela import AG, BASE, Banco, Zaia, z

A, B2 = "5500900000021", "5500900000022"


class Z(Zaia):
    def __init__(self, contatos=(), conversa=BASE): super().__init__(); self.c, self.ult = contatos, conversa
    def chamar(self, f, **a):
        self.feito.append((f, a))
        if f == "buscar_contatos": return {"contatos": [c for c in self.c if a["query"].lower() in (c["name"] + c["phone"]).lower()]}
        if f == "buscar_conversa_por_telefone": return {"conversa": {"id": "c", "lastMessageAt": self.ult} if self.ult else None}
        if f == "ler_conversa": return {"messages": [{"sender": "CONTACT", "content": "Alguma novidade? cpf 123.456.789-09", "createdAt": BASE}]}
        return {}


class IA:
    def __init__(self): self.messages, self.p = self, []
    def create(self, **k):
        self.p.append(k["messages"][0]["content"])
        return N(stop_reason="end_turn", usage=N(input_tokens=1000, output_tokens=200), content=[N(type="text", text=json.dumps({"sugestoes": [{"rotulo": "Responder", "texto": "Oi."}, {"rotulo": "x", "texto": " "}]}))])


def banco(nomes, **mais):
    b = Banco()
    b.t.update(app_conversa=[], zaia_etiquetas=[{"zaia_id": "e9", "nome": "🔕 Não contatar"}], zaia_contatos=[{"zaia_id": str(i), "nome": n, "telefone": f, "etiquetas": e, "sumiu_em": None} for i, (n, f, e) in enumerate(nomes)])
    b.t["app_itens"] = [{"advogado": "danielle", "tipo": "parado", "chave": "777", "dados": {"cliente": "MARIA QUIETA DE SOUZA", "area": "Cível", "dias": 90, "proximo": ""}, "atualizado_em": z(AG)}]
    real = b._req   # paginação e filtro de limite não existem no banco de mentira
    b._req = lambda met, cam, corpo=None, extra=None: [] if "offset=" in cam and "offset=0" not in cam else real(met, "&".join(p for p in cam.split("&") if not p.startswith("offset=")), corpo, extra)
    return b


ped = lambda adv="lucas", alvo="777", **k: dict({"id": "p", "advogado": adv, "tipo": "preparar", "alvo": alvo, "contato": None, "busca": None, "situacao": "pendente", "criado_em": z(AG), "atualizado_em": z(AG)}, **k)
ficha = lambda b, alvo="777": next((i["dados"] for i in b.t["app_itens"] if i["tipo"] == "mensagem" and i["chave"] == alvo), None)
ia = IA()

# ---- parecido nunca entra direto: a pessoa escolhe
for nomes in ([("Maria Quieta", A, [])], [("maria", A, []), ("Maria Souza", B2, [])], [("Maria Quieta Souza", A, []), ("maria quieta de souza", B2, [])]):
    b = banco(nomes); assert m.preparar(b, Z(), ped(), None, ia, AG)
    f = ficha(b); assert f["etapa"] == "escolher" and len(f["opcoes"]) == len(nomes), (nomes, f)
assert not ia.p, "sem contato certo não gasta IA"
b = banco([("José Outro", A, [])]); m.preparar(b, Z(), ped(), None, ia, AG); assert ficha(b)["opcoes"] == []
# ---- nome completo idêntico e único entra; telefone do cadastro vale mais que nome
b = banco([("Maria Quieta de Souza", A, ["e9"]), ("Maria", B2, [])]); m.preparar(b, Z(), ped(), None, ia, AG)
f = ficha(b); assert f["etapa"] == "pronto" and f["telefone"] == A and f["nao_contatar"] and f["mexeu"] == BASE and f["sugestoes"] == [{"rotulo": "Responder", "texto": "Oi."}]
assert "123.456" not in str(f) and "123.456" not in ia.p[-1] and A not in ia.p[-1] and "90" not in ia.p[-1], "CPF, telefone e dias parados não vão à IA"
ej = lambda fn, **a: {"data": {"celular": "(00) 90000-0022"}} if fn == "get_pessoa" else {"processos": [{"fase": "sentença"}]}
b = banco([("Maria Quieta de Souza", A, []), ("mari", B2, [])]); m.preparar(b, Z(), ped(), ej, ia, AG); f = ficha(b); assert f["telefone"] == B2 and "cadastro" in f["nota"] and f["com_andamento"] and "sentença" in ia.p[-1]
def cai(fn, **a): raise RuntimeError("cota")
b = banco([("Maria", A, [])]); assert m.preparar(b, Z(), ped(), cai, ia, AG) and ficha(b)["etapa"] == "escolher", "sem cota segue"
# ---- a escolha fica guardada
m.preparar(b, Z(), ped(contato=A), None, ia, AG); assert ficha(b)["etapa"] == "pronto" and b.e[m.VINCULOS] == {"777": A}
m.preparar(b, Z(), ped(), None, ia, AG); assert ficha(b)["telefone"] == A and "escolhido" in ficha(b)["nota"]
# ---- quem pode
b = banco([("Maria Quieta de Souza", A, [])]); assert not m.preparar(b, Z(), ped("fernanda"), None, ia, AG) and not m.preparar(b, Z(), ped("diva"), None, ia, AG) and not ficha(b)
assert m.preparar(b, Z(), ped("danielle"), None, ia, AG)
assert not m.preparar(b, Z(), ped(alvo="nova", contato="5524992432455"), None, ia, AG), "equipe fora"
# ---- nova mensagem: busca por nome, número e contato que ainda não está na cópia
b = banco([("Maria Quieta", A, [])]); vivo = [{"name": "Mariana Nova", "phone": B2, "labels": []}]
for q, tels in (("maria", [A, B2]), ("0021", [A]), ("zzz", [])):
    m.preparar(b, Z(vivo), ped(alvo="nova", busca=q), None, ia, AG); assert [c["telefone"] for c in ficha(b, "nova")["opcoes"]] == tels, (q, ficha(b, "nova"))
# ---- IA fora, desligada ou no teto: escreve do zero
class Ruim: messages = N(create=lambda **k: 1 / 0)
b = banco([("Maria Quieta de Souza", A, [])]); m.preparar(b, Z(), ped(), None, Ruim(), AG); assert ficha(b)["etapa"] == "pronto" and ficha(b)["sugestoes"] == []
n = len(ia.p); b.e["app_rascunhos_uso"] = {AG.astimezone(m.ar.BRT).strftime("%Y-%m"): 3.0}; m.preparar(b, Z(), ped(), None, ia, AG); assert len(ia.p) == n

# ---- envio: assinado, uma vez, sem mexer em etiqueta; some a ficha; conversa que mudou não sai
def ordem(**k): return dict({"id": "u", "advogado": "lucas", "acao": "mensagem", "alvo": "777", "contato": A, "texto": "Oi, Maria.", "base": BASE, "situacao": "pendente", "motivo": None, "criado_em": z(AG), "atualizado_em": z(AG)}, **k)
for muda, conversa, sit in (({}, BASE, "enviado"), ({}, z(AG), "mudou"), ({"base": "sem conversa"}, None, "enviado"), ({"base": "sem conversa"}, BASE, "mudou"), ({}, None, "recusado"), ({"texto": "Está ⟨fase⟩"}, BASE, "recusado"), ({"advogado": "diva"}, BASE, "recusado")):
    b, za = banco([]), Z(conversa=conversa); b.t["app_envios"] = [ordem(**muda)]
    b.t["app_itens"].append({"advogado": "lucas", "tipo": "mensagem", "chave": "777", "dados": {}, "atualizado_em": z(AG)})
    assert o.rodada(b, lambda: za, AG) == [sit], (muda, conversa, b.t["app_envios"])
    env = za.fez("enviar_mensagem"); assert len(env) == (sit == "enviado") and not za.fez("remover_etiqueta_contato") and bool(ficha(b) is None) == (sit == "enviado")
    if env: assert env[0]["texto"] == "*Dr. Lucas*:\nOi, Maria." and env[0]["assinatura"] == "nenhuma" and env[0]["numero"] == A
# ---- pela fila, e cada linha do plantão cuida só do seu
b = banco([("Maria", A, [])]); b.t["app_pedidos"] = [ped()]
assert t.rodada(b, Z, None, AG, tipos="atualizar,voltar") == [] and t.rodada(b, Z, None, AG, tipos="preparar") == [("preparar", True)]
print("teste_app_mensagens OK")
