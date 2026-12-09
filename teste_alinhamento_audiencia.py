"""Teste da reunião de alinhamento + aviso automático ao cliente (D110, 08/12/2026).
Dados inventados; não acessa nenhum sistema. Rodar: python teste_alinhamento_audiencia.py"""
import os
from datetime import date, datetime, timedelta, timezone

os.environ.setdefault("TELEFONES_EQUIPE", "5594992048054,5594991742534,5524992432455")
for k in ("SUPABASE_URL", "PLANTAO_LOCAL", "ESTADO_DIR", "ALINHAMENTO_AUDIENCIA", "ALINHAMENTO_ADVOGADAS"):
    os.environ.pop(k, None)
import despachante as d
import estado_robo
import guarda_envio
import secretaria
import alinhamento_audiencia as al

CLIENTE_TEL = "5594900000001"
BRT = timezone(timedelta(hours=-3))
SEG_9H = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)      # seg 07/12, 9h em Belém


def aud(i, data="2026-12-17", hora="09:30:00", proc=77, **kw):
    return dict({"id": i, "tipo": "AUDIENCIA", "status": "A", "data": data, "hora_inicio": hora, "processo": proc,
                 "local": "Link da sala: conferir na publicação", "descricao": "Audiência UNA",
                 "nome_cliente": "Fulana Teste da Silva"}, **kw)


class EJ:
    def __init__(s, auds, ocupado=(), reunioes=(), feriados=(), proc=None, pessoa=None):
        s.env, s.auds, s.ocupado, s.reunioes, s.feriados = [], list(auds), list(ocupado), list(reunioes), set(feriados)
        s.proc = proc or {"id_processo": 77, "numero": "0000123-45.2026.5.08.0130", "id_cliente": 5, "area": 6,
                          "segredo_justica": 0, "nome_cliente": "Fulana Teste da Silva"}
        s.pessoa = pessoa or {"id": 5, "nome": "FULANA TESTE DA SILVA", "fisica_juridica": "F",
                              "celular": "(94) 90000-0001"}

    def chamar(s, f, **k):
        s.env.append((f, k))
        if f == "list_agenda":
            if k.get("tipo") == "AUDIENCIA":
                return {"data": s.auds, "meta": {"total_pages": 1}}
            if k.get("tipo") == "REUNIAO":
                return {"data": s.reunioes}
            return {"data": s.ocupado}
        if f == "get_processo":
            return {"data": s.proc}
        if f == "get_pessoa":
            return {"data": s.pessoa}
        if f == "e_feriado":
            return {"data": {"e_feriado": k["data"] in s.feriados}}
        if f == "create_agenda":
            return {"data": {"id": 9001}}
        return {}

    def feitos(s, f):
        return [k for x, k in s.env if x == f]


class Z:
    def __init__(s):
        s.env, s.n = [], 0

    def chamar(s, f, **k):
        k.pop("_guarda", None)
        s.env.append((f, k))
        if f == "buscar_conversa_por_telefone":
            return {"conversa": {"id": "claude-conversa-1", "contact": {"id": "claude-contato-1"}}}
        if f == "agendar_mensagem":
            s.n += 1
            return {"agendamento": {"id": f"claude-agendamento-{s.n}"}}
        return {}

    def para(s, tel):
        return [k for f, k in s.env if f == "enviar_mensagem" and k["numero"] == tel]

    def agendados(s):
        return [k for f, k in s.env if f == "agendar_mensagem"]

    def chamados(s, f):
        return [k for x, k in s.env if x == f]


def limpar():
    al._mem["ultima"] = None
    estado_robo._mem.clear()
    secretaria._feriados.clear()
    guarda_envio._mem["slots"] = []


def rodar(ej, agora, z=None):
    al._mem["ultima"] = None
    z = z or Z()
    al.rodada(z, lambda: ej, agora, {}, d)
    return z


d.DRY_RUN = False
guarda_envio._lista.update(quando=1e18, ids=set(), tels=set())   # lista Não contatar vazia, sem ir à Za.Ia

# funções puras
assert al.horario_livre([], ["10:30", "14:30", "15:30", "16:30"]) == "14:30"
assert al.horario_livre([(14 * 60, 15 * 60)], ["10:30", "14:30", "15:30", "16:30"]) == "15:30"
assert al.horario_livre([(10 * 60, 18 * 60)], ["10:30", "14:30", "15:30", "16:30"]) is None
t = al.texto_aviso("Fulana", "a Dra. Danielle", date(2026, 12, 17), "09:30", "por videoconferência",
                   date(2026, 12, 16), "14:30", d.DIAS_SEMANA)
assert t.startswith("Olá, Fulana! Aqui é a Annie, do escritório da Dra. Danielle Esteves.")
assert "17/12/2026 (quinta-feira), às 09h30, por videoconferência." in t
assert "reunião com a Dra. Danielle no dia 16/12 (quarta-feira), às 14h30, aqui no escritório" in t
assert "testemunha que indicou" in t and "on-line" in t
assert al._quem(d.DANIELLE) == "a Dra. Danielle"

# 1) 1ª volta: linha de base, nada a ninguém
limpar()
ej = EJ([aud(1)])
z = rodar(ej, SEG_9H)
assert not z.env and not ej.feitos("create_agenda")
assert "1" in estado_robo.ler(al.CHAVE)["feitos"]

# 2) audiência nova: espera 60 min; depois marca a reunião (dia útil anterior, 14h30) e avisa o cliente
ej.auds.append(aud(2))
z = rodar(ej, SEG_9H + timedelta(minutes=30))
assert not z.env and not ej.feitos("create_agenda")
z = rodar(ej, SEG_9H + timedelta(minutes=95))
cr = ej.feitos("create_agenda")
assert len(cr) == 1 and cr[0]["tipo"] == "REUNIAO" and cr[0]["data"] == "2026-12-16" and cr[0]["hora_inicio"] == "14:30"
assert cr[0]["hora_fim"] == "15:10" and cr[0]["id_advogado"] == d.DANIELLE["id"] and al.MARCA in cr[0]["descricao"]
cli = z.para(CLIENTE_TEL)
assert len(cli) == 1 and "foi designada a audiência" in cli[0]["texto"] and "16/12 (quarta-feira), às 14h30" in cli[0]["texto"]
ags = z.agendados()
assert [a["dataHora"] for a in ags] == ["2026-12-15T11:00:00.000Z", "2026-12-16T11:00:00.000Z"]  # 8h Belém
assert "amanhã, 16/12, às 14h30" in ags[0]["mensagem"] and "Hoje às 14h30" in ags[1]["mensagem"]
adv = z.para(d.DANIELLE["tel"])
assert len(adv) == 1 and "agenda nº 9001" in adv[0]["texto"] and "avisado" in adv[0]["texto"]
# não repete
z = rodar(ej, SEG_9H + timedelta(minutes=200))
assert not z.para(CLIENTE_TEL) and len(ej.feitos("create_agenda")) == 1
assert al.tem_reuniao_marcada(2)

# 3) audiência remarcada: cancela os lembretes e avisa a advogada
ej.auds[-1] = aud(2, data="2026-12-18")
z = rodar(ej, SEG_9H + timedelta(minutes=300))
assert [c["agendamentoId"] for c in z.chamados("cancelar_agendamento")] == ["claude-agendamento-1",
                                                                            "claude-agendamento-2"]
assert "mudança" in z.para(d.DANIELLE["tel"])[0]["texto"] and not z.para(CLIENTE_TEL)

# 4) 14h30 ocupado → 15h30; dia anterior feriado → volta mais um dia útil
limpar()
ej = EJ([], ocupado=[{"status": "A", "hora_inicio": "14:00:00", "hora_fim": "15:00:00"}], feriados={"2026-12-16"})
rodar(ej, SEG_9H)
ej.auds.append(aud(3))
rodar(ej, SEG_9H + timedelta(minutes=5))
z = rodar(ej, SEG_9H + timedelta(minutes=70))
cr = ej.feitos("create_agenda")[0]
assert cr["data"] == "2026-12-15" and cr["hora_inicio"] == "15:30", cr

# 5) já existe REUNIAO do processo (skill ou pessoa): nada se repete
limpar()
ej = EJ([], reunioes=[{"id": 5, "status": "A"}])
rodar(ej, SEG_9H)
ej.auds.append(aud(4))
rodar(ej, SEG_9H + timedelta(minutes=5))
z = rodar(ej, SEG_9H + timedelta(minutes=70))
assert not ej.feitos("create_agenda") and not z.env

# 6) audiência amanhã: sem reunião, mas o cliente é avisado; a advogada sabe o motivo
limpar()
ej = EJ([])
rodar(ej, SEG_9H)
ej.auds.append(aud(5, data="2026-12-08"))
rodar(ej, SEG_9H + timedelta(minutes=5))
z = rodar(ej, SEG_9H + timedelta(minutes=70))
assert not ej.feitos("create_agenda") and not z.agendados()
assert "Em breve entramos em contato" in z.para(CLIENTE_TEL)[0]["texto"]
assert "perto demais" in z.para(d.DANIELLE["tel"])[0]["texto"]

# 7) família / segredo: nada ao cliente, só o motivo à advogada
limpar()
ej = EJ([], proc={"id_processo": 77, "numero": "x", "id_cliente": 5, "area": 10, "segredo_justica": 0})
rodar(ej, SEG_9H)
ej.auds.append(aud(6))
rodar(ej, SEG_9H + timedelta(minutes=5))
z = rodar(ej, SEG_9H + timedelta(minutes=70))
assert not z.para(CLIENTE_TEL) and not ej.feitos("create_agenda")
assert "segredo de justiça ou família" in z.para(d.DANIELLE["tel"])[0]["texto"]

# 8) sem hora: avisa uma vez e espera a hora aparecer
limpar()
ej = EJ([])
rodar(ej, SEG_9H)
ej.auds.append(aud(7, hora="00:00:00"))
rodar(ej, SEG_9H + timedelta(minutes=5))
z = rodar(ej, SEG_9H + timedelta(minutes=70))
assert "sem hora" in z.para(d.DANIELLE["tel"])[0]["texto"] and not z.para(CLIENTE_TEL)
z = rodar(ej, SEG_9H + timedelta(minutes=110))
assert not z.env
ej.auds[-1] = aud(7)
z = rodar(ej, SEG_9H + timedelta(minutes=150))
assert len(z.para(CLIENTE_TEL)) == 1

# 9) fora do horário (20h): fica pendente e sai na manhã seguinte
limpar()
ej = EJ([])
rodar(ej, SEG_9H)
ej.auds.append(aud(8))
rodar(ej, SEG_9H + timedelta(minutes=5))
noite = datetime(2026, 12, 7, 22, 50, tzinfo=timezone.utc)    # 19h50 Belém: roda, mas a guarda segura?
z = rodar(ej, noite)
manha = datetime(2026, 12, 8, 11, 10, tzinfo=timezone.utc)    # 8h10
z2 = rodar(ej, manha)
assert len(z.para(CLIENTE_TEL)) + len(z2.para(CLIENTE_TEL)) == 1

# 10) desligado
limpar()
os.environ["ALINHAMENTO_AUDIENCIA"] = "0"
z = rodar(EJ([aud(9)]), SEG_9H)
assert not z.env
os.environ.pop("ALINHAMENTO_AUDIENCIA")
print("OK — alinhamento de audiência: base, espera, reunião 14h30/grade/feriado, aviso e lembretes, remarcação, "
      "reunião manual, perto demais, família, sem hora, desligado")
