"""Audiência designada → reunião de alinhamento + aviso ao cliente + lembretes (D110, 08/12/2026) — sem IA.

Base: a skill `cadastro-processo-easyjur` da Dra. Danielle (etapas 4, 5, 6 e 8), passada para regra fixa em código,
com os mesmos textos. O Dr. Lucas aprovou em 08/12/2026 que o aviso ao cliente sai AUTOMÁTICO, sem o OK da advogada
(D110; muda a regra 1 só para este aviso, com poder delegado pela D50).

A cada 30 min (7h–19h), para as advogadas ligadas (ALINHAMENTO_ADVOGADAS, padrão danielle):
1. Lê as AUDIENCIA abertas da agenda dela nos próximos 120 dias, venham do robô (publicação, PJe Push) ou de pessoa.
   Na 1ª volta só anota as que já existem (linha de base): nada vai a ninguém sobre audiência antiga.
2. Audiência nova é tratada 60 min depois de vista (dá tempo de quem cadastrou à mão marcar a reunião).
3. Reunião: último dia útil antes da audiência (sem fim de semana e feriado), às 14h30, 40 min. Se 14h30 estiver
   ocupado, o próximo início livre da grade da advogada (15h30, 16h30, 10h30). Sem horário livre, ou se esse dia já
   passou ou é hoje, não marca: só avisa a advogada. Já existe REUNIAO do processo até a audiência → não marca nem
   avisa o cliente (foi feita por pessoa ou pela skill).
4. Aviso ao cliente (texto da skill), pela guarda de envios (tipo "ativo": 🔕, teto, 8h–19h59). Fora do horário, tenta
   de novo na volta seguinte. Lembretes agendados na Za.Ia: véspera da reunião e dia da reunião, às 8h.
5. A advogada recebe um aviso curto do que foi feito.
6. Audiência cancelada, remarcada ou sumida da agenda antes da reunião → cancela os lembretes e avisa a advogada.
Não monta nada (só avisa a advogada): sem hora, redesignação na descrição ou no Push, segredo de justiça ou família,
cliente empresa, sem celular, sem processo (mesmas regras de vespera_audiencia.avaliar).
O lembrete de véspera da audiência (vespera_audiencia.py) não sai para quem já tem esta reunião: o lembrete do dia
da reunião cai no mesmo dia e fala da audiência.

Chaves: ALINHAMENTO_AUDIENCIA = 1 (padrão) | 0; ALINHAMENTO_ADVOGADAS = danielle (padrão).
Privacidade: repositório público. Log só com contagens; estado (privado, VPS/banco) com ids, datas e horas; o aviso
ainda não enviado guarda telefone e texto só até sair (minutos ou a manhã seguinte).
"""

import os
from datetime import datetime, time, timedelta, timezone

import estado_robo

BRT = timezone(timedelta(hours=-3))
CHAVE = "alinhamento_audiencia"
INTERVALO = timedelta(minutes=30)
HORAS = range(7, 20)
JANELA_D = 120
ESPERA = timedelta(minutes=60)
DURACAO = timedelta(minutes=40)
GRADE_PADRAO = ["14:30", "15:30", "16:30", "10:30"]
LEMBRETE_H = 8
MARCA = "[robô: alinhamento]"
TITULO = "🗓️ *ALINHAMENTO DE AUDIÊNCIA"
_mem = {"ultima": None}


def _log(msg):
    print(f"[{datetime.now(BRT):%d/%m %H:%M:%S}] alinhamento de audiência: {msg}", flush=True)


def modo():
    if estado_robo.desligado_por_arquivo("alinhamento_audiencia_desligado"):
        return "0"
    v = (os.environ.get("ALINHAMENTO_AUDIENCIA") or "1").strip().lower()
    return "0" if v in ("0", "nao", "não", "desligado") else "1"


def advogadas():
    return [x.strip().lower() for x in (os.environ.get("ALINHAMENTO_ADVOGADAS") or "danielle").split(",") if x.strip()]


def _advs(d):
    return {"danielle": d.DANIELLE, "fernanda": d.FERNANDA}


def _lista(r):
    return (r or {}).get("data") or [] if isinstance(r, dict) else []


def _hm(t):
    return str(t or "00:00")[:5]


def _min(hm):
    h, m = map(int, hm.split(":"))
    return h * 60 + m


def tem_reuniao_marcada(d_id):
    """Para vespera_audiencia: esta audiência já tem reunião de alinhamento marcada pelo robô?"""
    est = estado_robo.ler(CHAVE, {})
    return bool(((est.get("feitos") or {}).get(str(d_id)) or {}).get("reuniao"))


# ------------------------------------------------------------------ datas
def dia_reuniao(ej, dia_aud, e_feriado):
    """Último dia útil antes da audiência."""
    r = dia_aud - timedelta(days=1)
    for _ in range(10):
        if r.weekday() < 5 and not e_feriado(ej, r):
            return r
        r -= timedelta(days=1)
    return None


def horario_livre(ocupados, grade):
    """Primeiro início da grade (14h30 primeiro) que não bate com nada da agenda do dia. ocupados = [(ini, fim)] em min."""
    ordem = sorted(set(grade) | {"14:30"}, key=lambda h: (abs(_min(h) - _min("14:30")), -_min(h)))  # o mais perto
    for h in ordem:
        ini = _min(h)
        fim = ini + int(DURACAO.total_seconds() // 60)
        if all(fim <= a or ini >= b for a, b in ocupados):
            return h
    return None


def _fim(hm):
    return (datetime(2000, 1, 1, *map(int, hm.split(":"))) + DURACAO).strftime("%H:%M")


# ------------------------------------------------------------------ textos (os da skill da Dra. Danielle)
def texto_aviso(pn, quem, dia_aud, hora_aud, modalidade, dia_reu, hora_reu, dias_semana):
    t = (f"Olá, {pn}! Aqui é a Annie, do escritório da Dra. Danielle Esteves. Passando para informar que foi designada "
         f"a audiência do seu processo para o dia {dia_aud:%d/%m/%Y} ({dias_semana[dia_aud.weekday()]}), às "
         f"{hora_aud.replace(':', 'h')}" + (f", {modalidade}" if modalidade else "") + ".")
    if dia_reu:
        t += (f"\n\nPara prepararmos tudo com calma, marcamos uma reunião com {quem} no dia {dia_reu:%d/%m} "
              f"({dias_semana[dia_reu.weekday()]}), às {hora_reu.replace(':', 'h')}, aqui no escritório. É importante "
              "que você venha acompanhado(a) da testemunha que indicou.\n\nSe preferir fazer a reunião on-line, é só "
              "nos avisar por aqui que enviamos o link da chamada, no formato que for melhor para você.")
    else:
        t += "\n\nEm breve entramos em contato para combinarmos a preparação. Qualquer dúvida, é só falar por aqui."
    return t


def texto_vespera_reuniao(pn, quem, dia_reu, hora_reu, dia_aud):
    return (f"Olá, {pn}! Passando para lembrar da sua reunião com {quem} amanhã, {dia_reu:%d/%m}, às "
            f"{hora_reu.replace(':', 'h')}, para alinharmos a audiência do dia {dia_aud:%d/%m}. Não esqueça de trazer "
            "a sua testemunha. Até lá!")


def texto_dia_reuniao(pn, quem, hora_reu, dia_aud):
    return (f"Bom dia, {pn}! Hoje às {hora_reu.replace(':', 'h')} temos a sua reunião com {quem} para preparar a "
            f"audiência do dia {dia_aud:%d/%m}. Esperamos você e sua testemunha aqui no escritório. Qualquer "
            "imprevisto, é só avisar por aqui.")


def _quem(adv):
    """'Dra. Danielle Esteves' -> 'a Dra. Danielle' (como no texto da skill)."""
    curto = adv.get("curto", "Dra.").split(" Esteves")[0].split(" Mesquita")[0]
    return ("o " if curto.startswith("Dr. ") else "a ") + curto


def _modalidade(item):
    import vespera_audiencia as v
    if v._sala(item) or v.RE_VIDEO.search(f"{item.get('local') or ''} {item.get('descricao') or ''}"):
        return "por videoconferência"
    local = str(item.get("local") or "").strip()
    return f"presencial ({local})" if local else ""


# ------------------------------------------------------------------ rodada
def rodada(zaia, easyjur_fn, agora, contagem, d):
    if modo() == "0" or d.DRY_RUN:
        return
    local = agora.astimezone(BRT)
    if local.hour not in HORAS:
        return
    if _mem["ultima"] and agora - _mem["ultima"] < INTERVALO:
        return
    _mem["ultima"] = agora
    ej = easyjur_fn()
    hoje = local.date()
    est = estado_robo.ler(CHAVE, {})
    for k in ("feitos", "vistos", "pend", "avisos"):
        est.setdefault(k, {})
    for chave in advogadas():
        adv = _advs(d).get(chave)
        if not adv:
            continue
        itens, pag = [], 1
        while True:
            r = ej.chamar("list_agenda", id_advogado=adv["id"], tipo="AUDIENCIA",
                          data_interna_inicio=(hoje + timedelta(days=1)).isoformat(),
                          data_interna_fim=(hoje + timedelta(days=JANELA_D)).isoformat(), page=pag, page_size=100) or {}
            itens += _lista(r)
            if pag >= ((r.get("meta") or {}).get("total_pages") or 1) or pag >= 5:
                break
            pag += 1
        abertos = {str(i["id"]): i for i in itens if i.get("id") and i.get("status") not in ("S", "C")}
        base = est.setdefault("base", {})
        if chave not in base:  # 1ª volta: linha de base, nada vai a ninguém
            for aid in abertos:
                est["feitos"][aid] = {"base": hoje.isoformat()}
            base[chave] = hoje.isoformat()
            _log(f"linha de base: {len(abertos)} audiência(s) já existentes ficam de fora")
            continue
        conferir_mudancas(zaia, d, adv, est, abertos, hoje, contagem)
        for aid, item in abertos.items():
            if aid in est["feitos"]:
                continue
            visto = est["vistos"].setdefault(aid, agora.isoformat())
            if agora - datetime.fromisoformat(visto) < ESPERA:
                continue
            try:
                tratar(zaia, ej, d, chave, adv, item, est, agora, contagem)
            except Exception as erro:
                if type(erro).__name__ == "OrcamentoEasyJur":
                    estado_robo.gravar(CHAVE, est)
                    raise
                _log(f"audiência não tratada: {type(erro).__name__}")
        for aid in list(est["pend"]):
            if aid in abertos:
                tentar_aviso(zaia, d, adv, est, aid, agora, contagem)
            elif est["pend"][aid].get("adv") == chave:
                est["pend"].pop(aid)
    corte = (hoje - timedelta(days=30)).isoformat()
    est["feitos"] = {k: v for k, v in est["feitos"].items() if str(v.get("aud") or v.get("base") or "9") >= corte}
    est["avisos"] = {k: v for k, v in est["avisos"].items() if v >= corte}
    est["vistos"] = {k: v for k, v in est["vistos"].items() if k not in est["feitos"]}
    estado_robo.gravar(CHAVE, est)


def _avisar(zaia, adv, texto):
    try:
        zaia.chamar("enviar_mensagem", assinatura="ia", numero=adv["tel"], texto=texto)
    except Exception as erro:
        _log(f"aviso à advogada falhou: {type(erro).__name__}")


def tratar(zaia, ej, d, chave, adv, item, est, agora, contagem):
    import secretaria
    import vespera_audiencia
    aid = str(item["id"])
    hoje = agora.astimezone(BRT).date()
    dia_aud = datetime.fromisoformat(str(item["data"])[:10]).date()
    hora_aud = _hm(item.get("hora_inicio"))
    quando = f"{d.DIAS_SEMANA[dia_aud.weekday()]}, {dia_aud:%d/%m/%Y}"
    if hora_aud == "00:00":
        if aid not in est["avisos"]:
            est["avisos"][aid] = hoje.isoformat()
            _avisar(zaia, adv, f"{TITULO} — falta a hora*\nA audiência nº {aid} ({item.get('nome_cliente') or 'sem nome'},"
                               f" {quando}) está sem hora na agenda. Quando a hora for preenchida, eu marco a reunião de "
                               "alinhamento e aviso o cliente.")
        return  # tenta de novo quando a hora aparecer
    av = vespera_audiencia.avaliar(ej, item, est, hoje, d.DIAS_SEMANA)
    if not av["ok"]:
        est["feitos"][aid] = {"aud": dia_aud.isoformat(), "motivo": av["motivo"][:60]}
        _avisar(zaia, adv, f"{TITULO} — {item.get('nome_cliente') or 'agenda nº ' + aid}*\n- Audiência: {quando} às "
                           f"{hora_aud.replace(':', 'h')}\n- Não marquei reunião nem avisei o cliente: {av['motivo']}.")
        contagem["alinhamento_sem"] = contagem.get("alinhamento_sem", 0) + 1
        return
    pid = av.get("pid")
    # reunião feita por pessoa (ou pela skill) para este processo até a audiência → não repete nada
    feitas = [i for i in _lista(ej.chamar("list_agenda", processo=pid, tipo="REUNIAO",
                                          data_interna_inicio=hoje.isoformat(),
                                          data_interna_fim=dia_aud.isoformat(), page_size=10))
              if i.get("status") not in ("S", "C")]
    if feitas:
        est["feitos"][aid] = {"aud": dia_aud.isoformat(), "motivo": "reuniao_manual"}
        return
    dia_reu = dia_reuniao(ej, dia_aud, secretaria.e_feriado)
    hora_reu, rid, motivo = None, None, ""
    if not dia_reu or dia_reu <= hoje:
        dia_reu, motivo = None, "a audiência está perto demais para marcar a reunião antes"
    else:
        ocup = []
        for i in _lista(ej.chamar("list_agenda", id_advogado=adv["id"], data_interna_inicio=dia_reu.isoformat(),
                                  data_interna_fim=dia_reu.isoformat(), page_size=100)):
            if i.get("status") in ("S", "C"):
                continue
            ini, fim = _hm(i.get("hora_inicio")), _hm(i.get("hora_fim"))
            if ini == "00:00":
                continue
            a = _min(ini)
            ocup.append((a, max(_min(fim) if fim != "00:00" else a + 60, a + 1)))
        hora_reu = horario_livre(ocup, adv.get("inicios") or GRADE_PADRAO)
        if not hora_reu:
            dia_reu, motivo = None, "não achei horário livre na sua agenda no dia útil anterior"
    if dia_reu:
        novo = (ej.chamar("create_agenda", tipo="REUNIAO", id_advogado=adv["id"], processo=pid,
                          cliente=av.get("cliente"), data=dia_reu.isoformat(), data_fim=dia_reu.isoformat(),
                          hora_inicio=hora_reu, hora_fim=_fim(hora_reu), local="Escritório", enviar_google=True,
                          descricao=(f"Reunião de alinhamento da audiência de {dia_aud:%d/%m} — cliente e testemunha(s) "
                                     f"indicada(s). {MARCA}")) or {}).get("data") or {}
        rid = novo.get("id") or "?"
        contagem["alinhamento_reunioes"] = contagem.get("alinhamento_reunioes", 0) + 1
    pn = (str(av["nome"]).split() or [""])[0].capitalize()
    quem = _quem(adv)
    est["feitos"][aid] = {"aud": dia_aud.isoformat(), "hora": hora_aud, "reuniao": str(rid) if rid else "",
                          "dia_reu": dia_reu.isoformat() if dia_reu else "", "hora_reu": hora_reu or "",
                          "lemb": [], "cliente": "pendente"}
    est["pend"][aid] = {"adv": chave, "tel": av["tel"], "pn": pn, "num": av.get("num") or "",
                        "nome": str(av["nome"])[:60], "quem": quem,
                        "texto": texto_aviso(pn, quem, dia_aud, hora_aud, _modalidade(item), dia_reu, hora_reu,
                                             d.DIAS_SEMANA),
                        "motivo_sem_reuniao": motivo}
    tentar_aviso(zaia, d, adv, est, aid, agora, contagem)


def tentar_aviso(zaia, d, adv, est, aid, agora, contagem):
    import guarda_envio
    p, f = est["pend"][aid], est["feitos"][aid]
    with guarda_envio.como("ativo"):
        r = zaia.chamar("enviar_mensagem", assinatura="ia", numero=p["tel"], texto=p["texto"]) or {}
    if isinstance(r, dict) and r.get("adiado"):
        return  # fora do horário ou teto do dia: tenta na próxima volta
    est["pend"].pop(aid, None)
    dia_aud = datetime.fromisoformat(f["aud"]).date()
    quando = f"{d.DIAS_SEMANA[dia_aud.weekday()]}, {dia_aud:%d/%m/%Y} às {f['hora'].replace(':', 'h')}"
    linhas = [f"{TITULO} — {p['nome']}*", f"- Audiência: {quando}"]
    if p["num"]:
        linhas.append(f"- Processo: {p['num']}")
    if f["reuniao"]:
        dr = datetime.fromisoformat(f["dia_reu"]).date()
        linhas.append(f"- Reunião de alinhamento marcada: {d.DIAS_SEMANA[dr.weekday()]}, {dr:%d/%m}, "
                      f"{f['hora_reu'].replace(':', 'h')} às {_fim(f['hora_reu']).replace(':', 'h')} "
                      f"(agenda nº {f['reuniao']})")
    else:
        linhas.append(f"- Reunião: não marquei ({p['motivo_sem_reuniao']})")
    if isinstance(r, dict) and r.get("bloqueado"):
        f["cliente"] = "nao_contatar"
        linhas.append("- Cliente: está na lista 🔕 Não contatar. Não avisei.")
    else:
        f["cliente"] = "avisado"
        contagem["alinhamento_avisos"] = contagem.get("alinhamento_avisos", 0) + 1
        linhas.append("- Cliente: avisado da audiência" + (" e da reunião" if f["reuniao"] else "") + " ✅")
        if f["reuniao"]:
            f["lemb"] = agendar_lembretes(zaia, p, f, agora)
            if f["lemb"]:
                linhas.append(f"- Lembretes ao cliente: {len(f['lemb'])} agendado(s), às 8h da véspera e do dia "
                              "da reunião")
        linhas.append("_Se o cliente pedir reunião on-line, é só me pedir aqui o link._")
    _avisar(zaia, adv, "\n".join(linhas))
    _log("audiência tratada: " + ("reunião marcada e " if f["reuniao"] else "") + f"cliente {f['cliente']}")


def _id_agendamento(r):
    if isinstance(r, dict):
        for k, v in r.items():
            if k == "id" and str(v).startswith("claude-agendamento"):
                return str(v)
            achou = _id_agendamento(v)
            if achou:
                return achou
    if isinstance(r, list):
        for x in r:
            achou = _id_agendamento(x)
            if achou:
                return achou
    return None


def agendar_lembretes(zaia, p, f, agora):
    conv = (zaia.chamar("buscar_conversa_por_telefone", telefone=p["tel"]) or {}).get("conversa") or {}
    cid = (conv.get("contact") or {}).get("id")
    if not cid:
        return []
    dr = datetime.fromisoformat(f["dia_reu"]).date()
    da = datetime.fromisoformat(f["aud"]).date()
    quem = p.get("quem") or "a Dra. Danielle"
    feitos = []
    for dia, texto in ((dr - timedelta(days=1), texto_vespera_reuniao(p["pn"], quem, dr, f["hora_reu"], da)),
                       (dr, texto_dia_reuniao(p["pn"], quem, f["hora_reu"], da))):
        quando = datetime(dia.year, dia.month, dia.day, LEMBRETE_H, 0, tzinfo=BRT)
        if quando - agora < timedelta(minutes=10):
            continue
        r = zaia.chamar("agendar_mensagem", _guarda="reuniao", contatoId=cid, conversaId=conv.get("id"),
                        dataHora=quando.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:00.000Z"),
                        assinatura="ia", ativarIaAoResponder=True, mensagem=texto)
        ident = _id_agendamento(r)
        feitos.append(ident or "?")
    return feitos


def conferir_mudancas(zaia, d, adv, est, abertos, hoje, contagem):
    """Audiência com lembretes agendados que sumiu, foi cancelada ou mudou de dia/hora → cancela os lembretes."""
    for aid, f in est["feitos"].items():
        if not f.get("lemb") or not f.get("dia_reu") or f["dia_reu"] < hoje.isoformat():
            continue
        item = abertos.get(aid)
        if item and str(item.get("data"))[:10] == f["aud"] and _hm(item.get("hora_inicio")) == f["hora"]:
            continue
        cancelados = 0
        for ag in f["lemb"]:
            if ag and ag != "?":
                try:
                    zaia.chamar("cancelar_agendamento", agendamentoId=ag)
                    cancelados += 1
                except Exception as erro:
                    _log(f"lembrete não cancelado: {type(erro).__name__}")
        f["lemb"] = []
        contagem["alinhamento_mudancas"] = contagem.get("alinhamento_mudancas", 0) + 1
        _avisar(zaia, adv, f"{TITULO} — mudança*\nA audiência nº {aid} foi cancelada, remarcada ou saiu da sua agenda. "
                           f"Cancelei {cancelados} lembrete(s) da reunião de alinhamento (agenda nº {f.get('reuniao')}) "
                           "que iriam ao cliente. 👉 Confira a reunião no EasyJur e avise o cliente, se for o caso.")
