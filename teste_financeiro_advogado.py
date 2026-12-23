"""Testes do financeiro_advogado.py (sem rede). Dados inventados."""
from datetime import date, datetime, timezone

import app_itens as ai
import financeiro_advogado as fa

HOJE = date(2026, 12, 23)
assert fa.quem_recebe("DANIELLE MARTINS") == "danielle" and fa.quem_recebe("Lucas Martins") == "lucas" and fa.quem_recebe("DIVA BRITO") == "diva"
assert fa.quem_recebe("Lucas Homônimo") is None and fa.quem_recebe("Lucas") is None and fa.quem_recebe("") is None
assert fa._meses(date(2027, 1, 31))[0] == "2026-02" and fa._meses(date(2027, 1, 31))[-1] == "2027-01"

FIN = {"em": "2026-12-18 19:55",
       "receitas": [["2026-12-05", "10", 1000, "1.1.01 - Êxito", "1"], ["2026-12-06", "10", 9000, "2.1.12 Alvará", "2"],
                    ["2026-11-05", "20", 500, "1.2.01 Partido", "3"], ["2026-12-07", "30", 70, "1.1", "4"], ["2024-01-01", "10", 5, "1.1", "5"]],
       "repasses": [["2026-12-06", 700, "associados", "Fernanda Mesquita", "Pago", "", "1"],      # cliente vem da receita
                    ["2027-01-10", 300, "socios", "DANIELLE MARTINS", "Aberto", "10", "1", "700"],
                    ["2026-12-01", 50, "associados", "Aline Outra", "Aberto", "20", "3"],
                    ["2024-01-01", 999, "associados", "Fernanda Mesquita", "Pago", "10", "5"],
                    ["2026-12-02", 40, "associados", "Diva Brito", "Pago"]]}                       # planilha antiga: sem cliente
PN = {"financeiro": FIN, "rentab": [["Fulano", "10"], ["Beltrano", "20"]]}
d = fa.montar(PN, {"10": 378457, "20": 344269}, None, HOJE)
f, dn, lu = d["fernanda"], d["danielle"], d["lucas"]
assert f["provisorio"] and f["meses"][-1] == ["2026-12", 1000, 700], f["meses"][-1]     # alvará não é honorário
assert f["recebidos"] == [{"dia": "2026-12-06", "valor": 700, "cliente": "Fulano"}] and not f["receber"], "o de 2024 fica fora"
assert f["fazer"] == [{"dia": "2027-01-10", "valor": 300, "cliente": "Fulano", "id": "700", "para": "Danielle Martins"}]
assert dn["receber"][0]["id"] == "700" and dn["receber"][0]["valor"] == 300 and f["clientes"] == [["10", "Fulano"]] and "id" not in f["recebidos"][0] and dn["fazer"][0]["para"] == "Aline Outra" and dn["meses"][-2] == ["2026-11", 500, 0]
assert d["diva"]["recebidos"][0]["cliente"] == "" and lu["sem_dono"] == 1 and f["sem_dono"] == 0
assert not lu["receber"] and not lu["fazer"] and not lu["parcelas"], "nada dos outros cai para o Dr. Lucas"

# com a lista oficial do EasyJur, ela manda; o palpite pela agenda deixa de valer
AB = {"em": "2027-01-04 21:20", "donos": {"1": "lucas", "90": "fernanda", "91": "diva"}, "nomes": {"40": "Novo"}, "abertas": [
    {"id": 90, "cliente": "Novo", "valor": 200, "dia": "2026-12-20", "parcela": "2/5", "descricao": "Pró-labore"},
    {"id": 91, "cliente": "Outro", "valor": 10, "dia": "2027-02-01", "parcela": "", "descricao": "x"},
    {"id": 92, "cliente": "Sem dono", "valor": 10, "dia": "2026-12-01", "parcela": "", "descricao": "x"}]}
d = fa.montar(PN, {"10": 378457, "20": 344269}, AB, HOJE)
assert not d["fernanda"]["provisorio"] and d["lucas"]["meses"][-1][1] == 1000 and d["fernanda"]["meses"][-1] == ["2026-12", 0, 700]
assert [p["cliente"] for p in d["fernanda"]["parcelas"]] == ["Novo"] and len(d["diva"]["parcelas"]) == 1 and not d["danielle"]["parcelas"]
assert d["lucas"]["sem_dono"] == 3 and {i["para"] for i in d["lucas"]["fazer"]} == {"Danielle Martins"}


class EJ:
    n, vazio = 0, False

    def chamar(self, f, **k):
        EJ.n += 1
        if f == "get_pessoa":
            return {"data": {"nome": "NOME BUSCADO"}}
        if f == "list_despesas":
            d = {"id": 70, "id_fornecedor": 8, "valores": {"valor": 90}, "datas": {"vencimento": "2027-01-10"}, "status": "A", "tipo_despesa": {"id": 9, "descricao": "3.2.03 - Energia"}}
            return {"data": [d, dict(d, id=71, id_plano_contas=74), dict(d, id=72, tipo_despesa={"descricao": "3.4.02 - Repasses"})], "meta": {"total_pages": 1}}
        r = {"id": 90, "id_cliente": 40, "valores": {"valor": 200}, "datas": {"vencimento": "2026-12-20"}, "parcela": 2, "parcelas": 5,
             "descricao": "HONORARIOS", "tipo_receita": {"descricao": "1.1.03 - Pró-Labore"}}
        if "id_advogado" in k:
            return {"data": [] if self.vazio or k["id_advogado"] != 378457 or k["status"] != "A" else [r], "meta": {"total_pages": 1}}
        return {"data": [r, dict(r, id=93, tipo_receita={"descricao": "2.1.12 - Alvará"})] if k["status"] == "A" else [], "meta": {"total_pages": 1}}


v = fa.coletar(EJ(), {}, None, "2027-01-04 21:20")
assert v["donos"] == {"90": "fernanda"} and [a["id"] for a in v["abertas"]] == [90] and v["abertas"][0]["cliente"] == "NOME BUSCADO", v
assert EJ.n == 13, EJ.n
assert v["despesas"] == [{"id": "70", "favorecido": "NOME BUSCADO", "valor": 90.0, "dia": "2027-01-10", "plano": "3.2.03 - Energia", "descricao": ""}], "repasse não entra nas contas do escritório"
EJ.vazio = True
try:
    fa.coletar(EJ(), {"40": "x"})
    raise SystemExit("lista sem advogado devia ser recusada")
except RuntimeError:
    pass


class Banco:
    def __init__(self):
        self.p = []

    def ler_estado(self, _):
        return AB

    def _req(self, m, c, corpo=None, extra=None):
        self.p.append((m, c, corpo))


b = Banco()
assert ai.do_financeiro(b, PN, {}, datetime(2026, 12, 23, 15, tzinfo=timezone.utc)) == 4
g = {(l["tipo"], l["advogado"], l["chave"]): l for m, _, c in b.p if m == "POST" for l in c}
assert {k[1] for k in g if k[0] == "financeiro"} == {"danielle", "fernanda", "diva", "lucas"}
assert g[("parcela", "lucas", "90")]["dados"]["atraso"] == 3 and ("parcela", "lucas", "91") not in g and {k[1] for k in g if k[0] == "parcela"} == {"lucas"}
print("ok — financeiro por advogado")
