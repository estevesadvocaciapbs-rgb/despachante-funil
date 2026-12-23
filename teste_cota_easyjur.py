"""Teste da economia da API do EasyJur (fase 1, 18/12): cache, invalidação, erro sem repetição e contador do dia."""
import os
import sys
import tempfile

os.environ["ESTADO_DIR"] = tempfile.mkdtemp()
import cota_easyjur as ce  # noqa: E402
import despachante as d  # noqa: E402

falhas = []


def confere(nome, cond):
    print(("ok   " if cond else "FALHOU ") + nome)
    if not cond:
        falhas.append(nome)


chamadas = []


class Falso(d.MCP):
    def __init__(self):
        self.nome, self.quebrado = "EasyJur", False
        self.erro = False

    def _chamar_uma_vez(self, ferramenta, args):
        chamadas.append(ferramenta)
        if self.erro:
            raise RuntimeError("EasyJur: HTTP 500 — teste")
        return {"data": {"ferramenta": ferramenta, "n": len(chamadas)}}


ej = Falso()
ej.chamar("get_pessoa", pessoa_id=1)
ej.chamar("get_pessoa", pessoa_id=1)
confere("get_pessoa repetido sai do cache", chamadas.count("get_pessoa") == 1)
ej.chamar("update_pessoa", pessoa_id=1, celular="(94) 99999-0000")
ej.chamar("get_pessoa", pessoa_id=1)
confere("gravação apaga o cache da pessoa", chamadas.count("get_pessoa") == 2)
ej.chamar("list_pessoas", nome="Fulano")
ej.chamar("list_pessoas", nome="Fulano")
confere("busca por nome não entra no cache", chamadas.count("list_pessoas") == 2)
ej.chamar("list_agenda", tipo="ATENDIMENTO", data_interna_inicio="2026-12-18")
ej.chamar("list_agenda", tipo="ATENDIMENTO", data_interna_inicio="2026-12-18")
confere("agenda repetida sai do cache", chamadas.count("list_agenda") == 1)
ej.chamar("update_agenda", agenda_id=5, local="x")
ej.chamar("list_agenda", tipo="ATENDIMENTO", data_interna_inicio="2026-12-18")
confere("gravação na agenda apaga o cache da agenda", chamadas.count("list_agenda") == 2)
ej.chamar("get_agenda", agenda_id=5)
ej.chamar("get_agenda", agenda_id=5)
confere("get_agenda nunca vem do cache (confere gravação)", chamadas.count("get_agenda") == 2)

ej.erro = True
for _ in range(2):
    try:
        ej.chamar("list_processos", status="1", page=9)
    except RuntimeError:
        pass
confere("leitura que falhou não se repete na mesma hora", chamadas.count("list_processos") == 1)
ej.erro = False

d._registrar_chamada_easyjur()
uso = ce.uso_do_dia()
confere("contador do dia grava por módulo", uso.get("_total", 0) >= 1 and uso.get("teste_cota_easyjur", 0) >= 1)

os.environ["EASYJUR_CACHE"] = "0"
antes = chamadas.count("get_pessoa")
ej.chamar("get_pessoa", pessoa_id=1)
confere("EASYJUR_CACHE=0 desliga o cache", chamadas.count("get_pessoa") == antes + 1)

# 22/12: cota esgotada dentro da resposta da ferramenta vira pausa (OrcamentoEasyJur), não erro comum
import despachante as _d
_m = _d.MCP.__new__(_d.MCP)
_m.nome, _m.quebrado, _m._id = "EasyJur", False, lambda: 1
_txt = "Error calling tool 'e_feriado': HTTP error 429: Too Many Requests - {'errors': [{'message': 'Quota mensal esgotada (20001/20000).', 'code': 'QUOTA_MENSAL_ESGOTADA'}]}"
_m._post = lambda corpo: {"result": {"isError": True, "content": [{"type": "text", "text": _txt}]}}
_d.ESTADO_EJ["pausado_ate"] = None
try:
    _m._chamar_uma_vez("e_feriado", {})
    raise AssertionError("devia parar")
except _d.OrcamentoEasyJur:
    pass
assert _d.ESTADO_EJ["pausado_ate"], "sem pausa"
_d.ESTADO_EJ["pausado_ate"] = None
_txt = "processo não encontrado"
try:
    _m._chamar_uma_vez("get_processo", {})
    raise AssertionError("devia dar erro")
except RuntimeError:
    pass
assert _d.ESTADO_EJ["pausado_ate"] is None, "erro comum não pausa"
print("ok — cota esgotada na resposta")

print("\n" + ("TUDO OK" if not falhas else f"{len(falhas)} FALHA(S)"))
sys.exit(1 if falhas else 0)
