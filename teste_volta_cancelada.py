"""Lead com reunião cancelada que volta pedindo horário (erro aberto até 03/12/2026): recebe uma oferta.

Dados inventados; não acessa nenhum sistema.
"""
import os
from datetime import datetime, timedelta, timezone

os.environ.setdefault("TELEFONES_EQUIPE", "5594992048054,5594991742534,5524992432455")
import despachante as d
import resgate as r

UTC = timezone.utc
TEL = "5594900000777"
CONV = {"id": "claude-conversa-9", "status": "OPEN", "contact": {"id": "claude-contato-9", "name": "Bia Teste"}}
REUNIAO = datetime(2026, 10, 26, 14, 0, tzinfo=d.BRT)   # segunda
VOLTA = datetime(2026, 10, 28, 10, 0, tzinfo=d.BRT)     # quarta, a cliente reaparece


def m(sender, texto, quando, i=[0]):
    i[0] += 1
    return {"id": f"claude-mensagem-{7000 + i[0]}", "sender": sender, "content": texto,
            "createdAt": quando.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"), "contentType": "CHAT"}


class Z:
    def __init__(s, msgs):
        s.env, s.msgs = [], msgs

    def chamar(s, f, **a):
        s.env.append((f, a))
        return {}


class EJ:
    def __init__(s, itens):
        s.itens = itens

    def chamar(s, f, **a):
        return {"data": s.itens, "meta": {"total_pages": 1}} if f == "list_agenda" else {}


class Ag:
    def livres(s, adv, reservados):
        return [datetime(2026, 10, 29, 10, 30, tzinfo=d.BRT), datetime(2026, 10, 29, 14, 30, tzinfo=d.BRT)]


class Conv:
    def __init__(s, msgs):
        s.msgs = msgs

    def de(s, tel):
        return (CONV, s.msgs) if tel == TEL else (None, [])


def item(data="2026-10-26", status="S"):
    return {"id": 5, "data": data, "hora_inicio": "14:00", "hora_fim": "14:30", "status": status,
            "id_advogado": d.DANIELLE["id"],
            "descricao": f"Reunião com lead — Bia Teste ({TEL}). Agendada automaticamente. Trabalhista: horas extras."}


def rodar(msgs, agora, it=None):
    r._estado.update(ultima=None, ativos={}, avisados=set())
    z = Z(msgs)
    leads = r.rodada(z, lambda: EJ([it or item()]), lambda: Ag(), Conv(msgs), agora, {}, d)
    return [a for f, a in z.env if f == "agendar_mensagem"], [a for f, a in z.env if f == "enviar_mensagem"], leads


cancelou = m("AGENT", "*Thalyta:* Por falta de retorno o atendimento com a Dra. Danielle será cancelado.",
             REUNIAO - timedelta(minutes=20))
volta = [m("CONTACT", "Bom dia", VOLTA), m("CONTACT", "Desculpa n poder ter te retornado", VOLTA + timedelta(minutes=1)),
         m("AGENT", "*Annie*:\nVou pedir para a equipe verificar a agenda e te passar novos horários por aqui.",
           VOLTA + timedelta(minutes=2))]

# a Annie responde primeiro: nos primeiros 15 min nada sai
env, _, _ = rodar([cancelou] + volta, VOLTA + timedelta(minutes=10))
assert not env, env

# depois: uma oferta da mesma advogada, com o texto aprovado do R1 "avisou", sem aviso de "não veio"
env, priv, leads = rodar([cancelou] + volta, VOLTA + timedelta(minutes=20))
assert len(env) == 1, env
txt = env[0]["mensagem"]
assert "imprevistos acontecem" in txt and r.MARCA in txt and d.MARCA_OFERTA in txt and "Danielle" in txt, txt
assert "29/10 às 10:30" in txt and txt.rstrip().endswith("é só me dizer.")
assert not priv, "voltou não é 'cliente não veio': o advogado não recebe 📵"
assert leads and leads[0]["tel"] == TEL, "a resposta dela precisa passar pela confirmação do despachante"
print("OK — cliente que volta depois da reunião cancelada recebe novos horários")

# oferta já mandada: não repete, mas segue ativa para a confirmação
enviada = m("AGENT", "*Annie*:\n" + txt, VOLTA + timedelta(minutes=21))
env, _, leads = rodar([cancelou] + volta + [enviada], VOLTA + timedelta(hours=2))
assert not env and leads and leads[0]["tel"] == TEL
print("OK — não repete a oferta e a escolha dela continua sendo lida")

# só "ok" depois do cancelamento: não é pedido de horário
env, _, _ = rodar([cancelou, m("CONTACT", "Ok", VOLTA)], VOLTA + timedelta(hours=1))
assert not env

# alguém da equipe já respondeu depois do pedido: não mexe
humano = m("USER", "*Thalyta*:\nOi! Tenho quinta às 10h30, pode ser?", VOLTA + timedelta(minutes=5))
env, _, _ = rodar([cancelou] + volta + [humano], VOLTA + timedelta(hours=1))
assert not env

# pedido de mais de 3 dias: não manda
env, _, _ = rodar([cancelou] + volta, VOLTA + timedelta(days=4))
assert not env

# desistiu
env, _, _ = rodar([cancelou] + volta + [m("CONTACT", "Na verdade já contratei outro advogado", VOLTA + timedelta(minutes=3))],
                  VOLTA + timedelta(hours=1))
assert not env
print("OK — 'ok', equipe atendendo, pedido antigo e desistência não recebem oferta")

# reunião futura que a cliente desmarcou antes do dia (o vigia tirou os lembretes) e foi cancelada no EasyJur
futura = item("2026-10-30")
desmarcou = m("CONTACT", "Não vou poder na sexta, tive um imprevisto", VOLTA - timedelta(days=1))
pediu = m("CONTACT", "Tem horário outro dia?", VOLTA)
env, _, _ = rodar([desmarcou, pediu], VOLTA + timedelta(minutes=20), futura)
assert len(env) == 1 and r.MARCA in env[0]["mensagem"]
# a mesma reunião futura ainda viva (A): é remarcação normal, o resgate não mexe
env, _, _ = rodar([desmarcou, pediu], VOLTA + timedelta(minutes=20), item("2026-10-30", "A"))
assert not env
print("OK — reunião futura cancelada antes do dia também recebe a oferta quando a cliente pede")

# reunião que aconteceu (não cancelada, sem aviso de cancelamento): pedido de "outro dia" não vira resgate
env, _, _ = rodar([m("CONTACT", "Pode ser outro dia a próxima conversa?", VOLTA)], VOLTA + timedelta(minutes=20),
                  item(status="A"))
assert not env
print("OK — sem cancelamento não há oferta nova")
