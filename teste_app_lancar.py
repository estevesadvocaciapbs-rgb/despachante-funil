"""Testes do app_lancar.py (sem rede). Dados inventados. O financeiro_ia é o de verdade; Za.Ia, EasyJur e banco são falsos."""
import os
import re
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import unquote

os.environ.setdefault("ZAIA_TOKEN", "x")
os.environ.setdefault("EASYJUR_TOKEN", "x")
import app_lancar as al
import financeiro_ia as fin
from despachante import OrcamentoEasyJur

fin.time = SimpleNamespace(sleep=lambda s: None, time=lambda: 0)
fin.disparar_robo = lambda *a: False
AG = datetime(2027, 1, 4, 14, 0, tzinfo=timezone.utc)
al._agora = lambda: AG
ITENS = [{"advogado": "danielle", "tipo": "financeiro", "chave": "resumo", "dados": {"parcelas": [], "receber": [{"id": "50", "valor": 1}], "fazer": []}},
         {"advogado": "fernanda", "tipo": "financeiro", "chave": "resumo", "dados": {
             "parcelas": [{"id": "10", "valor": 200, "cliente": "Fulano"}], "receber": [{"id": "20", "valor": 70, "cliente": "Fulano"}], "fazer": [{"id": "21", "valor": 30, "cliente": "Fulano", "para": "Danielle Martins"}]}},
         {"advogado": "lucas", "tipo": "despesa", "chave": "30", "dados": {"id": "30", "valor": 90, "favorecido": "Energia", "descricao": "Conta de luz"}}]


class Banco:
    def __init__(self, *pedidos):
        self.l = [dict({"id": str(n), "advogado": "fernanda", "situacao": "pendente", "motivo": None, "ficha": None, "tentar_em": None, "alvo": None, "nome": None, "valor": None, "vencimento": None,
                        "parcelas": 1, "plano": None, "descricao": "", "rateio": "", "pago_em": None, "forma": None, "criado_em": AG.isoformat(), "atualizado_em": AG.isoformat()}, **p) for n, p in enumerate(pedidos)]

    def disponivel(self):
        return True

    def _req(self, m, c, corpo=None, extra=None):
        c = unquote(c)
        if c.startswith("app_itens"):
            t, k = re.search(r"tipo=eq\.(\w+)", c)[1], re.search(r"chave=eq\.(\w+)", c)
            return [i for i in ITENS if i["tipo"] == t and (not k or i["chave"] == k[1])]
        if m == "PATCH":
            i, s = re.search(r"id=eq\.(\w+)&situacao=eq\.(\w+)", c).groups()
            ach = [l for l in self.l if l["id"] == i and l["situacao"] == s]
            [l.update(corpo) for l in ach]
            return ach
        if "or=(" in c:
            q = datetime.fromisoformat(re.search(r"tentar_em\.lt\.([^)]+)\)", c)[1])
            return [dict(l) for l in self.l if l["situacao"] == "pendente" or l["situacao"] == "esperando" and datetime.fromisoformat(l["tentar_em"]) < q]
        s = re.search(r"situacao=eq\.(\w+)", c)[1]
        return [dict(l) for l in self.l if l["situacao"] == s and ("lt." not in c or datetime.fromisoformat(l["atualizado_em"]) < datetime.fromisoformat(c.split("lt.")[1]))]


class Zaia:
    def __init__(self):
        self.m = []

    def chamar(self, f, **k):
        if f == "ler_grupo":
            return {"mensagens": list(self.m)}
        assert f == "enviar_mensagem_grupo" and k["assinatura"] == "ia" and k["grupoId"] == fin.GRUPO, (f, k)
        self.m.append({"id": len(self.m), "sender": "AGENT", "content": k["texto"], "createdAt": AG.isoformat()})


class S:
    def __init__(self, **k):
        self.zaia, self.d, self.gravou, self.log = Zaia(), SimpleNamespace(ESTADO_EJ={"pausado_ate": None}, OrcamentoEasyJur=OrcamentoEasyJur), False, []
        self.r = {"10": dict(id=10, status="A", valores={"valor": 200}, tipo_receita={"id": 363}, descricao="Honorários", observacao="")}
        self.d_ = {i: dict(id=int(i), status="A", valores={"valor": v}) for i, v in (("20", 70), ("21", 30), ("30", 90))}
        self.p, self.erro = [], {}
        self.__dict__.update(k)

    def ej(self, f, **a):
        self.log.append(f)
        if f in self.erro:
            raise self.erro[f]
        if f == "get_receita":
            return {"data": self.r.get(str(a["receita_id"]))}
        if f == "get_despesa":
            return {"data": self.d_.get(str(a["despesa_id"]))}
        if f == "update_receita":
            self.r[str(a["receita_id"])].update({k: v for k, v in a.items() if k == "status"})
        if f == "list_pessoas":
            return {"data": self.p}
        if f == "create_pessoa":
            return {"data": {"id": 77}}
        if f == "create_receita":
            self.gravou = True
            self.r["99"] = dict(id=99, status=a["status"], valores={"valor": a["valor"]}, observacao=a["observacao"], args=a)
        if f == "list_receitas":
            return {"data": [r for r in self.r.values() if r["id"] == 99]}
        return {}


def roda(pedido, s=None, quando=AG, **estado):
    al._estado.update(robo=None, e={})
    b, s = Banco(pedido), s or S()
    al.rodada(b, s, quando)
    return b.l[0], s, b


PG = {"pago_em": "2027-01-04", "forma": "pix"}
# baixa de parcela do cliente: grava na hora e registra no grupo
o, s, _ = roda(dict(PG, operacao="baixa_receita", alvo="10"))
assert o["situacao"] == "feito" and s.r["10"]["status"] == "P" and len(s.zaia.m) == 1 and "Dra. Fernanda" in s.zaia.m[0]["content"], o
# já paga, valor diferente, cancelada, fora da lista: nada é gravado
for muda, sit in (({"status": "P"}, "feito"), ({"valores": {"valor": 201}}, "recusado"), ({"status": "C"}, "recusado")):
    s = S(); s.r["10"].update(muda)
    o, s, _ = roda(dict(PG, operacao="baixa_receita", alvo="10"), s)
    assert o["situacao"] == sit and "update_receita" not in s.log and not s.zaia.m, (muda, o)
o, s, _ = roda(dict(PG, operacao="baixa_receita", alvo="555"))
assert o["situacao"] == "recusado" and not s.log
# repasse (recebido e feito) e despesa: ficha do robô, e a tela acompanha a confirmação
for op, alvo, adv in (("baixa_repasse", "20", "fernanda"), ("baixa_repasse", "21", "fernanda"), ("baixa_despesa", "30", "lucas")):
    o, s, b = roda(dict(PG, operacao=op, alvo=alvo, advogado=adv))
    t = s.zaia.m[0]["content"]
    assert o["situacao"] == "robo" and o["ficha"] == "F1 de 04/01" and re.search(rf"🤖 F1 · BAIXA · despesa {alvo} · R\$ \d+,00 · pago 04/01/2027 · Pix", t), (o, t)
    assert not al._estado["e"]["fin_abertos"], "o WhatsApp não acompanha este"
    s.zaia.m.append({"sender": "AGENT", "content": "🤖 *Robô do EasyJur*\n🧾 F1 de 04/01 lançada no EasyJur pelo robô — ok", "createdAt": AG.isoformat()})
    al.rodada(b, s, AG + timedelta(minutes=1)); assert b.l[0]["situacao"] == "robo", "olha o grupo de 2 em 2 minutos"
    al.rodada(b, s, AG + timedelta(minutes=3)); assert b.l[0]["situacao"] == "feito"
# receita nova: cliente achado pelo nome, cliente novo, homônimo
R = dict(operacao="receita", nome="maria  exemplo", valor="150.50", vencimento="2027-02-01", plano="pro_labore", rateio="70/30", parcelas=1)
o, s, _ = roda(R, S(p=[{"id": 55, "nome": "MARIA EXEMPLO"}, {"id": 66, "nome": "Maria Exemplo Silva"}]))
assert o["situacao"] == "feito" and s.r["99"]["args"]["id_cliente"] == 55 and s.r["99"]["args"]["id_advogado"] == 378457 and "create_pessoa" not in s.log, o
o, s, _ = roda(R)
assert o["situacao"] == "feito" and s.r["99"]["args"]["id_cliente"] == 77 and s.log.count("create_receita") == 1
o, s, _ = roda(R, S(p=[{"id": 55, "nome": "MARIA EXEMPLO"}, {"id": 66, "nome": "Maria Exemplo"}]))
assert o["situacao"] == "recusado" and "2 cadastros" in o["motivo"] and "create_receita" not in s.log
# êxito passa pelo robô; despesa nova com favorecido novo também
o, s, _ = roda(dict(R, plano="exito"))
assert o["situacao"] == "robo" and "create_receita" not in s.log and "🤖 F1 · RECEITA" in s.zaia.m[0]["content"]
o, s, _ = roda(dict(operacao="despesa", advogado="lucas", nome="Papelaria", valor=20, vencimento="2027-01-10", plano="3.0.01"))
assert o["situacao"] == "robo" and "FORNECEDOR" in s.zaia.m[0]["content"] and "plano 3.0.01" in s.zaia.m[0]["content"]
# sem cota: espera sem publicar nada no grupo, e entra sozinho depois
SC = OrcamentoEasyJur("cota")
for f in ("get_receita", "update_receita"):
    s = S(erro={f: SC})
    o, s, b = roda(dict(PG, operacao="baixa_receita", alvo="10"), s)
    assert o["situacao"] == "esperando" and "cota" in o["motivo"] and not s.zaia.m, (f, o)
    s.erro = {}
    al.rodada(b, s, AG + timedelta(minutes=10)); assert b.l[0]["situacao"] == "esperando"
    al.rodada(b, s, AG + timedelta(minutes=31)); assert b.l[0]["situacao"] == "feito", b.l[0]
s = S(); s.d.ESTADO_EJ["pausado_ate"] = AG + timedelta(minutes=5)
o, s, _ = roda(R, s); assert o["situacao"] == "esperando" and not s.log
# receita criada e a cota acaba na conferência: não repete
s = S(); velho = s.ej
def acaba(f, **a):
    r = velho(f, **a)
    if f == "create_receita": s.erro = {"list_receitas": SC, "get_receita": SC}
    return r
s.ej = acaba
o, s, _ = roda(R, s); assert o["situacao"] == "nao_confirmado", o
# servidor caiu no meio
b = Banco(dict(PG, operacao="baixa_receita", alvo="10", situacao="fazendo", atualizado_em=(AG - timedelta(minutes=11)).isoformat()))
al.rodada(b, S(), AG); assert b.l[0]["situacao"] == "nao_confirmado"
print("app_lancar: ok")
