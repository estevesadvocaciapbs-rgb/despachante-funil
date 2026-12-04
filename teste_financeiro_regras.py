"""Regras de 04/12 (Dr. Lucas): financeiro no Sonnet 5.5, repasse não se cancela para recriar, custo por modelo.
Rodar: python teste_financeiro_regras.py"""
from types import SimpleNamespace

import financeiro_ia as fin
import secretario_ia as s


def msg(t):
    return {"content": t, "type": "CHAT"}


# quem vai ao modelo do financeiro
assert s.conversa_financeira("grupo", [msg("bom dia")])
assert s.conversa_financeira("privado", [msg("o repasse do Lucas na parcela do Valterson é 137")])
assert s.conversa_financeira("privado", [msg("O da Silvia foi feito no Pix")])
assert not s.conversa_financeira("privado", [msg("marca reunião com a Maria amanhã às 10")])
assert not s.conversa_financeira("automacao", [msg("manda a 2")])

# cancelar o repasse e recriar no mesmo plano: recusado com a instrução certa
fin._estado["ids"].update({3545458, 4511501})
cancelar = {"operacao": "cancelar_despesa", "despesa_id": 3545458}
repasse = {"operacao": "repasse", "receita_id": 4511501, "advogado": "lucas", "valor": 137, "rateio": "100% Dr. Lucas"}
try:
    fin.validar(cancelar, [cancelar, repasse])
    raise AssertionError("deveria recusar")
except ValueError as erro:
    assert "valor novo" in str(erro), erro
fin.validar(repasse, [repasse])  # só o repasse com o valor novo passa
fin.validar(cancelar, [cancelar])  # cancelar sozinho continua valendo
assert "só o valor é corrigido" in fin.descrever(repasse)

# custo soma Haiku e Sonnet
e = {"uso": {}}
u = SimpleNamespace(input_tokens=1_000_000, output_tokens=0, cache_read_input_tokens=0, cache_creation_input_tokens=0)
s._registrar_uso(e, u)
s._registrar_uso(e, u, fin=True)
x = next(iter(e["uso"].values()))
assert abs(s.custo(x) - 2.10) < 1e-9, s.custo(x)
print("OK — financeiro no Sonnet 5.5, repasse ajustado sem cancelar, custo por modelo")
