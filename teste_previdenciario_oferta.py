"""Lead previdenciário depois das 17h de 03/12/2026 vai ao fechador (com IA), não à oferta de texto fixo.

Erro aberto até 03/12: o lead previdenciário recebia direto a oferta antiga do despachante ("analisou o seu caso e
pode te atender"), sem análise nem perguntas. Com o fechador do previdenciário no ar (NO_AR), a oferta só sai no
REUNIAO do advogado ou se o fechador devolver o lead. Dados inventados; não acessa nenhum sistema.
"""
import os
from datetime import timedelta

os.environ.setdefault("TELEFONES_EQUIPE", "5594992048054,5594991742534,5524992432455")
os.environ.update(ANTHROPIC_API_KEY="x", CRITERIOS_TRIAGEM="x", CRITERIOS_PREVIDENCIARIO="x")
os.environ.pop("FECHADOR_AREAS", None)
import despachante as d
import fechador as f
import fechador_areas as FA

TEL = "5594900000888"
# formato real da tarefa da Za.Ia: título do roteiro triagem-previdenciario + briefing da ENTREGA 1
TEXTO = ("🆕 NOVO LEAD · Previdenciário — Caio Teste\n‼️NOVA OPORTUNIDADE‼️\nLEAD: Caio Teste (" + TEL + ")\n"
         "ÁREA: Previdenciário — BPC/LOAS\nRESPONSÁVEL: Equipe (agendamento com quem tiver horário)\n"
         "Pedido negado em 03/2026, tem a carta do INSS.")
DEPOIS = FA.NO_AR["previdenciario"] + timedelta(minutes=30)
ANTES = FA.NO_AR["previdenciario"] - timedelta(hours=1)


class Z:
    def __init__(s):
        s.env = []

    def chamar(s, fn, **a):
        s.env.append(fn)
        return {}


class Conv:
    def de(s, tel):
        return {"id": "claude-conversa-8", "contact": {"id": "claude-contato-8", "name": "Caio"}}, []


def agenda():
    raise AssertionError("a oferta não devia nem olhar a agenda")


assert d.classificar(TEXTO) == ("previdenciario", None), d.classificar(TEXTO)
lead = {"nome": "Caio Teste", "tel": TEL, "texto": TEXTO, "quando": DEPOIS, "origem": "tarefa"}
assert f.cuida(lead, d), "briefing previdenciário depois das 17h de 03/12 tem de ir ao fechador"
z, cont = Z(), {"ofertas": 0, "pulados": 0, "sem_horario": 0}
d.ofertar(z, Conv(), agenda, [lead], DEPOIS, cont, {"mensagens": []})
assert "agendar_mensagem" not in z.env and cont["ofertas"] == 0, z.env
print("OK — lead previdenciário novo fica com o fechador; a oferta de texto fixo não sai")

# briefing de antes da entrada no ar segue no fluxo antigo (fila que já existia não muda de dono)
assert not f.cuida(dict(lead, quando=ANTES), d)
print("OK — briefing anterior às 17h de 03/12 segue no fluxo antigo")
