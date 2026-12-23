"""Testes offline do painel_easyjur.py. Só dados inventados. Rodar: python teste_painel_easyjur.py"""
import contextlib
import io
from datetime import datetime, timezone

import painel_easyjur as pe

AGORA = datetime(2026, 11, 27, 22, 55, tzinfo=timezone.utc)
SEGREDO = "Cliente Inventado da Silva"


class FakeEJ:
    def __init__(self):
        self.filtros = []

    def chamar(self, ferr, **x):
        self.filtros.append((ferr, x))
        if ferr == "list_agenda" and x.get("status") == "C":
            return {"data": [{"id": 7, "tipo": "PRAZO", "id_advogado": 11, "advogado": "Adv Teste", "cliente": 900,
                              "nome_cliente": SEGREDO, "data_cadastro": "2026-11-01", "data_fim": "2026-11-10",
                              "data_conclusao": "2026-11-12", "descricao": "Réplica"},
                             {"id": 8, "tipo": "PARTICULAR", "descricao": "médico"}], "meta": {"total_pages": 1}}
        if ferr == "list_agenda" and x.get("status") == "A":   # agenda em aberto (16/12): diz quem não está parado
            return {"data": [{"id": 9, "tipo": "AUDIENCIA", "cliente": 900, "data": "2026-12-20"},
                             {"id": 10, "tipo": "TAREFA", "cliente": None, "data": "2026-12-21"},
                             {"id": 11, "tipo": "PARTICULAR", "cliente": 900}], "meta": {"total_pages": 1}}
        if ferr == "list_users":
            return {"data": [{"id": 11, "nome": "Adv Teste", "email": " Adv@Exemplo.com ", "tipo": "advogado"}]}
        if ferr == "list_receitas":
            return {"data": [{"id": 50, "id_cliente": 900, "id_processo": 5, "valores": {"valor": 3000, "valor_liquido": 2900},
                              "datas": {"pagamento": "2026-11-20"}, "tipo_receita": {"descricao": "1.1.01 - Êxito"}}]}
        if ferr == "list_despesas":
            if x["id_plano_contas"] == 74:
                return {"data": [{"id": 60, "id_fornecedor": 77, "id_receita_comissao": 50, "status": "Pago",
                                  "datas": {"pagamento": "2026-11-21"}, "valores": {"valor": 870}},
                                 {"id": 61, "id_fornecedor": 77, "status": "Cancelado", "valores": {"valor": 1}}]}
            return {"data": []}
        if ferr == "list_andamentos":
            return {"data": [], "meta": {"total": 7 if "data_cadastro_inicio" in x else 40}}
        if ferr == "list_timesheets":
            assert x["status_timesheet"] == "C"
            return {"data": [{"id_agenda": 7, "nome_responsavel": "Adv Teste", "tempo_timesheet": "01:30:00",
                              "data_timesheet": "2026-11-12"},
                             {"id_agenda": 7, "nome_responsavel": "Adv Teste", "tempo_timesheet": "00:00:00"}]}
        if ferr == "get_pessoa":
            return {"data": {"nome": "Adv Teste"}}
        if ferr == "list_agenda":
            assert x["tipo"] == "PRAZO" and x["data_interna_inicio"] == "2026-11-20" and x["data_interna_fim"] == "2026-12-04"
            if x["page"] == 1:
                return {"data": [{"id": 1, "data": "2026-11-28", "data_cadastro": "2026-11-20", "status": "A",
                                  "advogado": "Adv Teste", "cliente": 900, "nome_cliente": SEGREDO, "processo": 5,
                                  "descricao": "Prazo para  réplica\n"}], "meta": {"total_pages": 2}}
            return {"data": [{"id": 2, "data": "2026-11-25", "status": "C", "cliente": 0, "nome_cliente": "",
                              "descricao": "ManifestaÃ§Ã£o sobre contestação " + "x" * 400}], "meta": {"total_pages": 2}}
        if ferr == "list_processos":
            return {"data": [{"id_cliente": 900, "nome_cliente": SEGREDO}, {"id_cliente": 900, "nome_cliente": SEGREDO},
                             {"id_cliente": 901, "nome_cliente": "Outro Inventado"}, {"id_cliente": None}],
                    "meta": {"total_pages": 1}}
        raise AssertionError(ferr)


gravado = {}


def ponte(acao, **x):
    gravado[acao] = x
    return {"ok": True, "prazos": len(x["prazos"]), "clientes": len(x["clientes"]), "extras": 4}


saida = io.StringIO()
with contextlib.redirect_stdout(saida):
    pz, cl = pe.rodada(FakeEJ(), ponte=ponte, agora=AGORA)
assert [p["id"] for p in pz] == [1, 2]
assert pz[0]["descricao"] == "Prazo para réplica" and len(pz[1]["descricao"]) == 300
assert pz[1]["descricao"].startswith("Manifestação sobre contestação x"), pz[1]["descricao"][:20]
assert sorted((c["id_pessoa"], c["processos"]) for c in cl) == [("900", 2), ("901", 1)]
assert gravado["painel_easyjur"]["prazos"] == pz
ex = gravado["painel_easyjur"]["extras"]
assert [a["id"] for a in ex["agenda"]] == [7] and ex["agenda"][0]["fatal"] == "2026-11-10", ex["agenda"]
assert [a["id"] for a in ex["abertos"]] == [9, 10] and ex["abertos"][1]["id_cliente"] == "" and ex["abertos"][0]["fatal"] == "2026-12-20", ex["abertos"]
assert ex["equipe"] == [{"id": 11, "nome": "Adv Teste", "email": "adv@exemplo.com", "tipo": "advogado"}]
assert ex["receitas"][0]["valor"] == 2900 and ex["receitas"][0]["plano"].startswith("1.1.01")
assert [(r["id"], r["grupo"], r["recebedor"], r["id_receita"]) for r in ex["repasses"]] == [(60, "associados", "Adv Teste", 50)]
log = saida.getvalue()
assert SEGREDO not in log and "réplica" not in log and "Outro Inventado" not in log, log
assert "2 prazo(s) entre 20/11 e 04/12 (1 em aberto); 2 cliente(s)" in log, log
assert "timesheet: 1 equipe, 1 agenda, 1 receitas, 1 repasses" in log, log

gravado.clear()
with contextlib.redirect_stdout(io.StringIO()):
    pe.rodada(FakeEJ(), ponte=ponte, agora=AGORA, gravar=False)
assert not gravado
print("ok — painel EasyJur")

# movimentações por fatia: só os clientes da fatia, 2 chamadas cada
ej2 = FakeEJ()
lista = pe.andamentos(ej2, [{"id_pessoa": "12"}, {"id_pessoa": "13"}], datetime(2026, 11, 28).date(), fatia=0)
assert lista == [{"id_pessoa": "12", "andamentos": 40, "andamentos_12m": 7}], lista
print("ok — movimentações por fatia")
