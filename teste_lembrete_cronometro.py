"""Teste offline do lembrete do cronômetro (dados inventados). Rodar: python teste_lembrete_cronometro.py"""
import os
os.environ["MATINAL"] = "0"   # sem mensagem única: o teste confere o envio direto
from datetime import date

import lembrete_cronometro as lc


class FakeEJ:
    def chamar(self, ferr, **x):
        if ferr == "list_agenda":
            assert x["status"] == "C" and x["data_conclusao_inicio"] == "2026-11-27"
            return {"data": [
                {"id": 1, "tipo": "PRAZO", "id_advogado": 344268, "nome_cliente": "Cliente Inventado", "descricao": "Réplica",
                 "data_conclusao": "2026-11-27 10:00"},
                {"id": 2, "tipo": "TAREFA", "id_advogado": 344268, "data_conclusao": "2026-11-27"},
                {"id": 3, "tipo": "PARTICULAR", "id_advogado": 344268, "data_conclusao": "2026-11-27"},
                {"id": 4, "tipo": "PRAZO", "id_advogado": 999, "data_conclusao": "2026-11-27"},
                {"id": 5, "tipo": "PRAZO", "id_advogado": 378457, "data_conclusao": "2026-11-27"}], "meta": {"total_pages": 1}}
        if ferr == "list_timesheets":
            return {"data": [{"id_agenda": 2, "status": "C", "tempo_timesheet": "00:40:00"}], "meta": {"total_pages": 1}}
        raise AssertionError(ferr)


class FakeZaia:
    def __init__(self):
        self.msgs = []

    def chamar(self, ferr, **x):
        self.msgs.append(x)


z = FakeZaia()
falta = lc.rodada(FakeEJ(), z, date(2026, 11, 27), enviar=True)
assert sorted(falta) == [999, 344268, 378457]  # Fernanda tem item sem tempo, mas não recebe mais and [a["id"] for a in falta[344268]] == [1]
assert len(z.msgs) == 1 and z.msgs[0]["numero"] == "5524992432455"
assert "Dr. Lucas, este item já foi concluído hoje" in z.msgs[0]["texto"] and "Réplica" in z.msgs[0]["texto"]
assert "não são pendências" in z.msgs[0]["texto"]
# Trava: mesmo que a Dra. Fernanda volte para EQUIPE por engano, ela não recebe a pergunta de tempo
lc.EQUIPE[378457] = ("Dra. Fernanda", "5500000000000")
z3 = FakeZaia()
lc.rodada(FakeEJ(), z3, date(2026, 11, 27), enviar=True)
assert [m["numero"] for m in z3.msgs] == ["5524992432455"], z3.msgs
del lc.EQUIPE[378457]
z2 = FakeZaia()
lc.rodada(FakeEJ(), z2, date(2026, 11, 27), enviar=False)
assert not z2.msgs
print("ok — lembrete do cronômetro")
