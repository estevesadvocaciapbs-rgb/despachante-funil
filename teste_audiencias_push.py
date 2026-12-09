"""Teste da audiência pelo e-mail PJe Push (05/12/2026, plano da distribuição, passo 3). Dados inventados; não acessa
nenhum sistema. Rodar: python teste_audiencias_push.py"""
import os
from datetime import date, datetime, timezone

os.environ["SIMULACAO_WHATSAPP"] = "1"  # D108: simulação só vai ao WhatsApp com esta chave; o teste confere o texto
os.environ.setdefault("TELEFONES_EQUIPE", "5594992048054,5594991742534,5524992432455")
for k in ("SUPABASE_URL", "PLANTAO_LOCAL", "ESTADO_DIR", "AUDIENCIAS_PUSH", "AUDIENCIAS_PUSH_ADVOGADAS",
          "VESPERA_AUDIENCIA"):
    os.environ.pop(k, None)
import despachante as d
import audiencias as a
import audiencias_push as ap
import estado_robo

HOJE = date(2026, 12, 5)
AGORA = datetime(2026, 12, 5, 13, 0, tzinfo=timezone.utc)  # 10h em Belém
NUM = "0000123-45.2026.5.08.0130"
PUSH = f"""Prezado(a) FULANA TESTE,
Informamos que o processo a seguir sofreu movimentação:
Número do Processo: {NUM}
Classe Judicial: Ação Trabalhista - Rito Ordinário
Órgão Julgador: 9ª VARA DO TRABALHO FICTÍCIA
Eventos:
Data Evento
04/12/2026 10:15 Audiência inicial por videoconferência designada (15/01/2027 09:30 Sala 1 - 9ª VT Fictícia)
04/12/2026 10:15 Despacho em PDF - Designa audiência UNA - Despacho
"""
CANCELA = PUSH.replace("Audiência inicial por videoconferência designada (15/01/2027 09:30 Sala 1 - 9ª VT Fictícia)",
                       "Audiência inicial por videoconferência cancelada (15/01/2027 09:30 Sala 1 - 9ª VT Fictícia)")
DUAS = PUSH + "04/12/2026 10:16 Audiência de instrução por videoconferência designada (20/02/2027 10:00 Sala 2 - X)\n"
ESTRANHO = PUSH.replace("(15/01/2027 09:30 Sala 1 - 9ª VT Fictícia)", "para data a definir")
PASSADA = PUSH.replace("15/01/2027", "01/12/2026")
SIGILO = PUSH + "04/12/2026 10:15 Documento sigiloso\n"

# leitura
ev = ap.ler_push(PUSH, HOJE)
assert len(ev) == 1 and ev[0]["tipo"] == "designada" and ev[0]["dia"] == date(2027, 1, 15) and ev[0]["hora"] == "09:30"
assert ev[0]["rotulo"] == "Audiência inicial por videoconferência" and "Sala 1" in ev[0]["sala"] and not ev[0]["sigiloso"]
assert [e["tipo"] for e in ap.ler_push(CANCELA, HOJE)] == ["mudanca"]
assert {e["tipo"] for e in ap.ler_push(DUAS, HOJE)} == {"ambigua"}
assert [e["tipo"] for e in ap.ler_push(ESTRANHO, HOJE)] == ["estranho"]
assert ap.ler_push(PASSADA, HOJE) == []
assert ap.ler_push(SIGILO, HOJE)[0]["sigiloso"]
assert ap.ler_push("Prezado, sem número de processo. Audiência designada (15/01/2027 09:30)", HOJE) == []


class EJ:
    def __init__(s, agenda=(), processos=None, adv=344269):
        s.env, s.ag = [], list(agenda)
        s.proc = [{"id_processo": 77, "numero": NUM, "id_advogado": adv}] if processos is None else processos

    def chamar(s, f, **k):
        s.env.append((f, k))
        if f == "list_publicacoes":
            return {"data": []}
        if f == "list_processos":
            return {"data": s.proc if (k.get("numero") or k.get("n_desdobramento")) == NUM else []}
        if f == "list_agenda":
            return {"data": s.ag}
        if f == "create_agenda":
            return {"data": {"id": 8888}}
        return {}

    def feitos(s, f):
        return [k for x, k in s.env if x == f]


class Z:
    def __init__(s): s.env = []

    def chamar(s, f, **k):
        s.env.append((f, k))
        return {}

    def msgs(s):
        return [k for f, k in s.env if f == "enviar_mensagem"]


def rodar(texto, modo=None, **kw):
    a._estado.update(ultima=None, vistos=set())
    ap._mem["emails"] = set()
    estado_robo._mem.clear()
    if modo is None:
        os.environ["AUDIENCIAS_PUSH"] = "simulacao"  # o padrão virou ligado em 08/12 (D110); aqui testa a simulação
    else:
        os.environ["AUDIENCIAS_PUSH"] = modo
    ej, z = EJ(**kw), Z()
    a.rodada(z, lambda: ej, AGORA, {}, d, lambda dias: [{"id": "m1", "texto": texto}])
    return ej, z


d.DRY_RUN = False
os.environ["AUDIENCIAS_PUSH_ADVOGADAS"] = "danielle"  # o padrão inclui a Dra. Fernanda desde 08/12 (D110)
os.environ.pop("AUDIENCIAS_PUSH", None)
assert ap.modo() == "1"  # padrão ligado desde 08/12/2026 (D110)
# simulação: nada cadastrado, nada à advogada; o que faria vai só ao Dr. Lucas, marcado 🧪
ej, z = rodar(PUSH)
assert not ej.feitos("create_agenda")
assert len(z.msgs()) == 1 and z.msgs()[0]["numero"] == d.LUCAS["tel"] and ap.SIMULACAO in z.msgs()[0]["texto"]
assert "Cadastraria" in z.msgs()[0]["texto"] and "15/01/2027 às 09h30" in z.msgs()[0]["texto"]
# ligado: cria AUDIENCIA na agenda da advogada do processo, com a marca do robô, e avisa a advogada
ej, z = rodar(PUSH, "1")
cria = ej.feitos("create_agenda")
assert len(cria) == 1 and cria[0]["tipo"] == "AUDIENCIA" and cria[0]["data"] == "2027-01-15"
assert cria[0]["hora_inicio"] == "09:30" and cria[0]["id_advogado"] == d.DANIELLE["id"] and cria[0]["processo"] == 77
assert cria[0]["local"] == ap.LOCAL and ap.MARCA_ROBO in cria[0]["descricao"]
assert z.msgs()[0]["numero"] == d.DANIELLE["tel"] and "nº 8888" in z.msgs()[0]["texto"]
assert "VÉSPERA" not in z.msgs()[0]["texto"]  # véspera em simulação: sem OK antecipado
# não espelha no Google Agenda
assert not [f for f, k in z.env if "google" in f.lower()]
# rodada repetida (mesmo e-mail): não cria de novo
z2 = Z()
a._estado.update(ultima=None)
a.rodada(z2, lambda: ej, AGORA, {}, d, lambda dias: [{"id": "m1", "texto": PUSH}])
assert len(ej.feitos("create_agenda")) == 1 and not z2.msgs()
# já existe audiência do processo no dia (feita por pessoa) com hora: não cria nem avisa
ej, z = rodar(PUSH, "1", agenda=[{"id": 5, "status": "A", "hora_inicio": "09:30:00", "local": "Sala"}])
assert not ej.feitos("create_agenda") and not z.msgs()
# existente sem hora: só avisa a advogada, não muda nada
ej, z = rodar(PUSH, "1", agenda=[{"id": 5, "status": "A", "hora_inicio": "00:00:00", "local": ""}])
assert not ej.feitos("create_agenda") and not ej.feitos("update_agenda")
assert "agenda nº 5" in z.msgs()[0]["texto"] and "sem hora e sem local" in z.msgs()[0]["texto"]
# cancelada no Push: não mexe na agenda, avisa e bloqueia a véspera do processo
ej, z = rodar(CANCELA, "1")
assert not ej.feitos("create_agenda") and not ej.feitos("update_agenda") and "mudança" in z.msgs()[0]["texto"]
assert "77" in estado_robo.ler(ap.CHAVE)["bloqueio"]
# dúvida (duas datas, formato estranho) ou processo fora do EasyJur: só aviso
for t, kw in ((DUAS, {}), (ESTRANHO, {}), (PUSH, {"processos": []})):
    ej, z = rodar(t, "1", **kw)
    assert not ej.feitos("create_agenda") and "confira" in z.msgs()[0]["texto"]
# sigiloso: grava para a véspera não montar o lembrete
ej, z = rodar(SIGILO, "1")
assert "77" in estado_robo.ler(ap.CHAVE)["sigilo"]
# processo da Dra. Fernanda: fora enquanto só a Dra. Danielle está ligada
ej, z = rodar(PUSH, "1", adv=378457)
assert not ej.feitos("create_agenda") and not z.msgs()
os.environ["AUDIENCIAS_PUSH_ADVOGADAS"] = "danielle,fernanda"
ej, z = rodar(PUSH, "1", adv=378457)
assert ej.feitos("create_agenda")[0]["id_advogado"] == d.FERNANDA["id"]
os.environ["AUDIENCIAS_PUSH_ADVOGADAS"] = "danielle"
# desligado: nem lê a ponte
ej, z = rodar(PUSH, "0")
assert not ej.feitos("list_processos") and not z.msgs()
# ponte antiga sem a ação: não quebra a rodada das publicações
os.environ["AUDIENCIAS_PUSH"] = "1"
a._estado.update(ultima=None)


def ponte_antiga(dias):
    raise RuntimeError("Google Agenda recusou: ação desconhecida")


a.rodada(Z(), lambda: EJ(), AGORA, {}, d, ponte_antiga)
os.environ.pop("AUDIENCIAS_PUSH")

# publicação chega depois: completa o link da sala só na agenda criada pelo robô pelo Push
LINK = "https://trt8-jus-br.zoom.us/j/80000000000?pwd=abc"
mesmas_robo = [{"id": 9, "status": "A", "local": ap.LOCAL, "descricao": "x " + ap.MARCA_ROBO}]
mesmas_pessoa = [{"id": 10, "status": "A", "local": "", "descricao": "cadastro manual"}]
for mesmas, espera in ((mesmas_robo, 1), (mesmas_pessoa, 0)):
    ej = EJ()
    a.completar_link(ej, d, mesmas, LINK, "05/12", {})
    up = ej.feitos("update_agenda")
    assert len(up) == espera and (not up or (up[0]["agenda_id"] == 9 and up[0]["local"] == LINK))
print("OK — audiência pelo Push: simulação, cadastro, duplicidade, sem hora, mudança, dúvida e link pela publicação")
