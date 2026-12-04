"""Testes da leitura de cobrança paga do Asaas e da trava de duplicidade (03/12). Dados fictícios."""
from datetime import datetime, timedelta, timezone
import types
import asaas_pagos as a

AGORA = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)

# 1. leitura do e-mail
d = a.ler_email("Cobrança recebida de Fulano Teste da Silva", "Olá! Recebemos o pagamento de R$ 137,00 em 04/12/2026.")
assert d == {"nome": "Fulano Teste da Silva", "valor": "137,00", "data": "04/12/2026"}, d
assert a.ler_email("Pagamento confirmado", "Cliente: Beltrana Exemplo\nValor R$ 1.250,50\nPago em 04/12/2026")["valor"] == "1.250,50"
assert a.ler_email("Cobrança visualizada de Fulano em 03/12/2026", "R$ 10,00") is None
assert a.ler_email("Transferência realizada com sucesso!", "Valor R$ 320,00 transferência concluída") is None
assert a.ler_email("Há clientes que ainda não visualizaram a fatura vencendo hoje", "R$ 5,00") is None

# 2. duplicidade: comprovante do WhatsApp já avisado → e-mail do Asaas não repete (e vice-versa)
grupo = [{"createdAt": "2026-12-04T11:00:00Z",
          "content": "🧾 *COMPROVANTE DE CLIENTE — Fulano (5594900000000)*\nO que a Za.Ia leu: _Pix no valor de R$ 137,00, realizado por FULANO TESTE_ #123"}]
assert a.mesmo_pagamento(grupo, "Fulano Teste da Silva", "137,00", AGORA)
assert not a.mesmo_pagamento(grupo, "Fulano Teste da Silva", "138,00", AGORA)
assert not a.mesmo_pagamento(grupo, "Ciclano Outro", "137,00", AGORA)
velho = [dict(grupo[0], createdAt="2026-11-28T11:00:00Z")]
assert not a.mesmo_pagamento(velho, "Fulano", "137,00", AGORA), "fora das 72 h não conta"

# 3. rodada: um aviso novo, o duplicado não sai, e-mail antigo e de outro tipo ignorados
class Z:
    def __init__(s, msgs): s.msgs, s.enviados = msgs, []
    def chamar(s, nome, **k):
        if nome == "ler_grupo": return {"mensagens": list(s.msgs)}
        if nome == "enviar_mensagem_grupo": s.enviados.append(k["texto"]); return {}
D = types.SimpleNamespace(BRT=timezone(timedelta(hours=-3)), DRY_RUN=False)
ms = lambda dt: str(int(dt.timestamp() * 1000))
emails = [
    {"id": "aaa111", "quando": ms(AGORA), "assunto": "Cobrança recebida de Fulano Teste", "texto": "R$ 137,00 em 04/12/2026"},
    {"id": "bbb222", "quando": ms(AGORA), "assunto": "Cobrança recebida de Ciclano Outro", "texto": "R$ 500,00 em 04/12/2026"},
    {"id": "ccc333", "quando": ms(datetime(2026, 12, 1, tzinfo=timezone.utc)), "assunto": "Cobrança recebida de Velho", "texto": "R$ 9,00"},
    {"id": "ddd444", "quando": ms(AGORA), "assunto": "Cobrança visualizada de Fulano", "texto": "R$ 137,00"},
]
z, acordou, cont = Z(grupo), [], {}
a._estado.update(ultima=None, avisados=set(), falhou=False)
a.rodada(z, lambda dias: emails, AGORA, cont, D, lambda: acordou.append(1))
assert len(z.enviados) == 1 and "Ciclano Outro" in z.enviados[0] and "R$ 500,00" in z.enviados[0], z.enviados
assert z.enviados[0].startswith(a.TITULO) and "#asaas-bbb222" in z.enviados[0]
assert cont == {"asaas_duplicado": 1, "asaas_pagos": 1} and acordou == [1], cont

# 4. rodada seguinte (10 min depois): nada repete
z.msgs += [{"content": z.enviados[0], "createdAt": "2026-12-04T12:00:00Z"}]
a.rodada(z, lambda dias: emails, AGORA + timedelta(minutes=11), cont, D)
assert len(z.enviados) == 1

# 5. ponte antiga sem a ação: não quebra
def antiga(dias): raise RuntimeError("Google Agenda recusou: ação desconhecida")
a._estado.update(ultima=None)
a.rodada(z, antiga, AGORA + timedelta(hours=1), cont, D)

# 6. aviso do e-mail do Asaas primeiro → comprovante do WhatsApp do mesmo pagamento não repete (comprovantes.py)
aviso_asaas = [{"createdAt": "2026-12-04T11:00:00Z",
                "content": "🧾 *COMPROVANTE DE CLIENTE — Valteste Alves (Asaas)*\nO Asaas avisou: cobrança paga de *R$ 137,00*. #asaas-x"}]
assert a.mesmo_pagamento(aviso_asaas, "Valteste", "137,00", AGORA)
print("OK — e-mail do Asaas vira aviso 🧾, e o mesmo pagamento (Asaas + WhatsApp) não sai duas vezes")
