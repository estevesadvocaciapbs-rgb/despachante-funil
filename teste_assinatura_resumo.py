"""Testes de 07/12/2026: nada sai como "*Automação*:" e o fechador não pede a mesma confirmação duas vezes.

Casos reais (sem dado de cliente aqui):
- 8h de 07/12: dez respostas de advogado programadas com assinatura "usuario" chegaram como "*Automação*:".
- Lead do consórcio: a Annie fez o resumo em 3 balões e ele disse "Sim"; a retomada pediu para responder a última
  pergunta e o fechador mandou outro resumo com "Está certo assim?".
"""
import os
import tempfile
from datetime import datetime, timedelta, timezone

os.environ["ESTADO_DIR"] = tempfile.mkdtemp()
import assinatura_envio as A  # noqa: E402
import despachante as D  # noqa: E402
import fechador as F  # noqa: E402

falhas = []


def ok(cond, msg):
    if not cond:
        falhas.append(msg)
        print("FALHOU:", msg)


# 1. enviar_mensagem
a = {"assinatura": "usuario", "numero": "5594900000000", "texto": "Olá, tudo bem?"}
A.ajustar("enviar_mensagem", a)
ok(a["assinatura"] == "ia", "sem assinatura de advogado tem de sair como Annie")
a = {"assinatura": "usuario", "numero": "5594900000000", "texto": "*Dra. Danielle Esteves*:\nOlá!"}
A.ajustar("enviar_mensagem", a)
ok(a["assinatura"] == "nenhuma", "assinada pela advogada sai sem prefixo (nenhuma)")
a = {"assinatura": "ia", "numero": "5594900000000", "texto": "*Dr. Lucas*:\nOlá!"}
A.ajustar("enviar_mensagem", a)
ok(a["assinatura"] == "nenhuma", "ia com assinatura de advogado não pode sair com Annie em cima")
a = {"assinatura": "ia", "numero": "5594900000000", "texto": "*Annie*:\nOlá!"}
A.ajustar("enviar_mensagem", a)
ok(a["assinatura"] == "ia", "texto da Annie continua ia")
a = {"assinatura": "nenhuma", "numero": "5594900000000", "texto": "Oi"}
A.ajustar("enviar_mensagem", a)
ok(a["assinatura"] == "nenhuma", "nenhuma pedida de propósito fica")

# 2. agendar_mensagem
a = {"assinatura": "usuario", "contatoId": "c1", "dataHora": "2026-12-08T11:00:00.000Z", "mensagem": "Bom dia!"}
ok(A.ajustar("agendar_mensagem", a) is None and a["assinatura"] == "ia", "agendada sem assinatura vira Annie")
a = {"assinatura": "usuario", "contatoId": "c1", "dataHora": "2026-12-08T11:00:00.000Z",
     "mensagem": "*Dra. Danielle Esteves*:\nOlá, bom dia!", "_numero": "5594900000001"}
d = A.ajustar("agendar_mensagem", a)
ok(d and d[0] == "fila" and d[1]["numero"] == "5594900000001" and "_numero" not in a, "agendada assinada vai à fila")
a = {"assinatura": "usuario", "contatoId": "c1", "dataHora": "2026-12-08T11:00:00.000Z",
     "mensagem": "*Dr. Lucas*:\nOi"}
ok(A.ajustar("agendar_mensagem", a) is None and a["assinatura"] == "ia", "sem telefone não tem fila: Annie")
a = {"contatoId": "c1", "dataHora": "2026-12-08T11:00:00.000Z", "gatilhoId": "g1"}
ok(A.ajustar("agendar_mensagem", a) is None and "assinatura" not in a, "gatilho de IA não mexe")

# 3. enviar_midia
a = {"assinatura": "usuario", "numero": "5594900000000", "legenda": "*Dr. Lucas*:\nSegue o contrato"}
d = A.ajustar("enviar_midia", a)
ok(d == ("legenda", "*Dr. Lucas*:\nSegue o contrato") and "legenda" not in a, "legenda assinada sai como texto antes")
a = {"assinatura": "usuario", "numero": "5594900000000", "legenda": "Segue o contrato"}
ok(A.ajustar("enviar_midia", a) is None and a["assinatura"] == "ia", "legenda sem assinatura vai com Annie")


# 4. MCP.chamar_cru de ponta a ponta (fila local e envio na hora marcada)
class Falso(D.MCP):
    def __init__(self):
        self.nome, self.feito = "Za.Ia", []

    def _chamar_uma_vez(self, ferramenta, args):
        self.feito.append((ferramenta, dict(args)))
        return {"ok": True}

    def chamar(self, ferramenta, **args):
        args.pop("_guarda", None)
        return self.chamar_cru(ferramenta, **args)


z = Falso()
amanha = (datetime.now(timezone.utc) + timedelta(hours=10)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
r = z.chamar_cru("agendar_mensagem", contatoId="c1", dataHora=amanha, assinatura="usuario",
                 mensagem="*Dra. Danielle Esteves*:\nOlá, bom dia!", _numero="5594900000002")
ok(r == {"agendado_local": True} and not z.feito, "agendamento assinado não pode ir à Za.Ia com usuario")
ok(len(A.pendentes()) == 1, "fila guardou o item")
z.chamar_cru("agendar_mensagem", contatoId="c1", dataHora=amanha, assinatura="usuario",
             mensagem="*Dra. Danielle Esteves*:\nOlá, bom dia!", _numero="5594900000002")
ok(len(A.pendentes()) == 1, "mesmo pedido duas vezes não duplica")
ok(A.rodada(z, datetime.now(timezone.utc)) == 0 and not z.feito, "antes da hora não sai")
ok(A.rodada(z, datetime.now(timezone.utc) + timedelta(hours=10, minutes=1)) == 1, "na hora sai")
ok(z.feito and z.feito[-1][0] == "enviar_mensagem" and z.feito[-1][1]["assinatura"] == "nenhuma"
   and z.feito[-1][1]["texto"].startswith("*Dra. Danielle Esteves*:"), "sai com a assinatura só da advogada")
ok(A.pendentes() == [], "fila esvaziou")
# horário já em cima: manda já, sem fila
z.feito.clear()
ja = (datetime.now(timezone.utc) + timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
z.chamar_cru("agendar_mensagem", contatoId="c1", dataHora=ja, assinatura="usuario",
             mensagem="*Dr. Lucas*:\nOi", _numero="5594900000003")
ok(z.feito and z.feito[0][0] == "enviar_mensagem" and z.feito[0][1]["assinatura"] == "nenhuma", "em cima da hora sai já")
# plantão parado muito tempo: não manda atrasado, avisa o Dr. Lucas
z.feito.clear()
z.chamar_cru("agendar_mensagem", contatoId="c1", dataHora=amanha, assinatura="usuario",
             mensagem="*Dr. Lucas*:\nOi de novo", _numero="5594900000004")
A.rodada(z, datetime.now(timezone.utc) + timedelta(days=2))
ok(len(z.feito) == 1 and z.feito[0][1]["numero"] == "5524992432455" and A.pendentes() == [],
   "vencido avisa o Dr. Lucas e não vai ao cliente")
# agendamento comum com usuario chega à Za.Ia como ia
z.feito.clear()
z.chamar_cru("agendar_mensagem", contatoId="c1", dataHora=amanha, assinatura="usuario", mensagem="Bom dia!")
ok(z.feito and z.feito[0][1]["assinatura"] == "ia", "agendamento comum sai como Annie")
# mídia com legenda assinada: texto antes, arquivo sem legenda
z.feito.clear()
z.chamar_cru("enviar_midia", numero="5594900000005", assinatura="usuario", mediaUrl="https://x.test/a.pdf",
             legenda="*Dr. Lucas*:\nSegue")
ok([f for f, _ in z.feito] == ["enviar_mensagem", "enviar_midia"] and z.feito[0][1]["assinatura"] == "nenhuma"
   and "legenda" not in z.feito[1][1], "mídia com legenda assinada")


# 5. retomada: "Já sigo com você por aqui." não é conversa travada
def msg(sender, txt, minutos, nome=None):
    m = {"sender": sender, "content": txt, "createdAt": (agora - timedelta(minutes=minutos)).isoformat()}
    if nome:
        m["senderName"] = nome
    return m


agora = datetime.now(timezone.utc)
base = [msg("CONTACT", "Oi bom dia", 120),
        msg("AGENT", "*Annie*:\nDeixa eu organizar o que você me contou: consórcio de 9 meses.", 30),
        msg("AGENT", "*Annie*:\nVocê quer cancelar e saber se recebe parte do valor.", 30),
        msg("AGENT", "*Annie*:\nEstá certo assim?", 30),
        msg("CONTACT", "Sim", 5)]
conv = base + [msg("AGENT", "*Annie*:\nJá sigo com você por aqui.", 3)]
ok(D.precisa_retomar(conv, agora) is None, "retomada não pode cobrar resposta depois de 'Já sigo com você'")
travada = base + [msg("AGENT", "*Annie*:\nEntendi, obrigada pelas informações.", 3)]
ok(D.precisa_retomar(travada, agora) is not None, "conversa travada de verdade ainda recebe retomada")
com_fechador = travada[:1] + [msg("AGENT", f"*Annie*:\nPara eu entender melhor o seu caso, {F.INTRO_BASICAS}. "
                                           "Quando começou?", 20), msg("CONTACT", "Faz um ano", 10),
                              msg("AGENT", "*Annie*:\nAnotei aqui.", 3)]
ok(D.precisa_retomar(com_fechador, agora) is None, "nas perguntas básicas do fechador a retomada não entra")


# 6. fechador: resumo já confirmado não é perguntado de novo
class Dd:
    sem_acento = staticmethod(D.sem_acento)


ok(F.resumo_confirmado(base, Dd), "resumo da Annie em 3 balões + 'Sim' conta como confirmado")
nao = base[:-1] + [msg("CONTACT", "Não, na verdade são 10 meses", 5)]
ok(not F.resumo_confirmado(nao, Dd), "correção da pessoa não conta como confirmação")
sem = base[:1] + [msg("AGENT", "*Annie*:\nQual o nome da administradora?", 30), msg("CONTACT", "Sim", 5)]
ok(not F.resumo_confirmado(sem, Dd), "sim a outra pergunta não conta")
proprio = [msg("AGENT", f"*Annie*:\nAgora {F.RECAP}. Resumo. Está certo assim? Se estiver, o Dr. Lucas "
                        "analisa e te responde por aqui mesmo.", 20), msg("CONTACT", "isso mesmo", 5)]
ok(F.resumo_confirmado(proprio, Dd), "resumo do próprio fechador confirmado também vale")


class L:
    msgs, d, eventos = base, Dd, []

    def evento(self, t):
        self.eventos.append(t)


chamou = []
orig = F.parecer
F.parecer = lambda l, p: chamou.append("parecer")
try:
    lead = L()
    F.recapitular(lead, {"resumo_para_cliente": "x"})
finally:
    F.parecer = orig
ok(chamou == ["parecer"] and "resumo já confirmado" in lead.eventos[0], "recapitular pula direto para o parecer")

print("OK — nada sai como Automação; resumo confirmado não é perguntado de novo" if not falhas
      else f"{len(falhas)} falha(s)")
raise SystemExit(1 if falhas else 0)
