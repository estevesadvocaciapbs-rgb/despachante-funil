"""Aviso ao cliente na véspera da audiência (05/12/2026, plano da distribuição, passo 4; D100, opção B) — sem IA.

DESDE 08/12/2026 (D110, Dr. Lucas): AUTOMÁTICO. O lembrete sai sozinho às 8h20 da véspera, sem o OK da advogada; ela
vê a lista às 8h15 e pode barrar com "NÃO V1" até lá. Chave VESPERA_AUTOMATICO = 1 (padrão) | 0 (volta à opção B).
Audiência que já tem reunião de alinhamento marcada pelo robô (alinhamento_audiencia.py) fica de fora: o lembrete do
dia da reunião, no mesmo dia, já fala da audiência.

Como era (opção B, VESPERA_AUTOMATICO=0), nos dias úteis:
1. MANHÃ (a partir das 7h). Lista as AUDIENCIA abertas da advogada no próximo dia útil (na sexta: sábado, domingo
   e segunda). Para cada uma monta o rascunho com o TEXTO FIXO de conhecimento/lembrete_vespera_audiencia.txt e põe a
   seção "Audiências de amanhã" (V1, V2...) na mensagem única das 8h15 (matinal.entregar).
   Não monta rascunho (só avisa o motivo à advogada na mesma seção): sem hora, sem processo ligado, sem cliente, cliente
   empresa, sem celular no cadastro, segredo de justiça ou família, "Documento sigiloso" no Push, aviso de cancelamento
   ou redesignação desde o cadastro (Push ou descrição da agenda).
2. OK. "CLIENTE V1" (ou "CLIENTE V1 V2", "CLIENTE V TODAS") manda o lembrete ao cliente; "NÃO V1" dispensa.
   O OK também pode vir antes, no aviso de audiência cadastrada: "VÉSPERA <nº da agenda>". Com ele, o lembrete sai
   sozinho às 8h20 da véspera (até lá, "NÃO V1" barra). Antes de mandar, o robô confere de novo a agenda (aberta, mesmo
   dia e hora). O envio passa pela guarda (guarda_envio, tipo "ativo"): teto de 40/dia, 🔕 Não contatar, 8h–19h59.
3. 15h. Quem ainda não respondeu recebe UM lembrete só para ela ("V1 ainda sem OK"). Nada vai ao cliente sem ela.

Chaves: VESPERA_AUDIENCIA = simulacao (padrão) | 1 (ligado) | 0 (desligado); arquivo
~/despachante/estado/vespera_audiencia_desligada também desliga. VESPERA_ADVOGADAS = danielle (padrão).
No VPS, ligado (= 1) desde 08/12/2026 pelo segredos.json: o bloco vai à Dra. Danielle, a pedido do Dr. Lucas.
SIMULAÇÃO: monta tudo e manda o que faria só ao Dr. Lucas (🧪, na mensagem dele das 8h15); nada à advogada nem ao
cliente; os comandos não são executados. Perícia fica de fora nesta fase.
Privacidade: o log só leva contagens; o estado guarda só ids do EasyJur, datas e horas.
"""

import os
import re
from datetime import datetime, time, timedelta, timezone

import estado_robo

BRT = timezone(timedelta(hours=-3))
CHAVE = "vespera_audiencia"
SECAO = "Audiências de amanhã"
SECAO_SIM = "Simulação: véspera de audiência"
ARQ_TEXTO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "conhecimento", "lembrete_vespera_audiencia.txt")
IDS = {344269: "danielle", 378457: "fernanda"}
HORA_MONTA = time(7, 0)
HORA_AUTO = time(8, 20)
HORA_LEMBRETE = time(15, 0)
INTERVALO = timedelta(minutes=2)
DIAS_CURTOS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
RE_LINK = re.compile(r"https?://[^\s<>\"')]+", re.I)
RE_VIDEO = re.compile(r"videoconfer|telepresencial|tele presencial|virtual|zoom|teams|link da sala", re.I)
RE_MUDANCA = re.compile(r"redesign|cancelad|adiad|retirad\w* de pauta|desmarcad", re.I)
# comandos (texto já sem acento e em minúsculas)
RE_CLIENTE = re.compile(r"^\*?cliente\s+((?:v\s?\d{1,2}[\s,e]*)+|v\s+tod[ao]s)\*?\.?$")
RE_NAO = re.compile(r"^\*?nao\s+((?:v\s?\d{1,2}[\s,e]*)+)\*?\.?$")
RE_PRE = re.compile(r"^\*?(?:sim[,.]?\s+)?(?:avise na\s+)?vespera\s+(\d{3,12})\*?\.?$")
_estado = {"ultima": None}


def _log(msg):
    print(f"[{datetime.now(BRT):%d/%m %H:%M:%S}] véspera de audiência: {msg}", flush=True)


def norm(t):
    import unicodedata
    t = unicodedata.normalize("NFD", t or "")
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower().strip()


def e_comando(linha):
    """Para o porteiro: linha que este módulo resolve sozinho (não acorda o Secretário com IA)."""
    n = norm(linha)
    return bool(RE_CLIENTE.match(n) or RE_NAO.match(n) or RE_PRE.match(n))


def modo():
    if estado_robo.desligado_por_arquivo("vespera_audiencia_desligada"):
        return "0"
    v = (os.environ.get("VESPERA_AUDIENCIA") or "simulacao").strip().lower()
    return "0" if v in ("0", "nao", "não", "desligado") else "1" if v in ("1", "sim", "ligado") else "simulacao"


def advogadas():
    return [x.strip().lower() for x in (os.environ.get("VESPERA_ADVOGADAS") or "danielle,fernanda").split(",") if x.strip()]


def chave_por_id(ident):
    try:
        return IDS.get(int(ident or 0))
    except (TypeError, ValueError):
        return None


def automatico():
    return (os.environ.get("VESPERA_AUTOMATICO") or "1").strip().lower() not in ("0", "nao", "não", "desligado")


def linha_pre_ok(agenda_id, chave):
    """Linha final do aviso de audiência cadastrada: o OK antecipado. Vazia se a véspera não está ligada ou é automática."""
    if not agenda_id or modo() != "1" or chave not in advogadas() or automatico():
        return ""
    return f"\n📲 Para eu avisar o cliente na véspera (texto fixo), responda: *VÉSPERA {agenda_id}*"


# ------------------------------------------------------------------ texto fixo
def modelo():
    with open(ARQ_TEXTO, encoding="utf-8") as f:
        return "\n".join(l for l in f.read().splitlines() if not l.startswith("#")).strip()


def dias_alvo(hoje):
    """Próximo dia útil; na sexta, sábado, domingo e segunda."""
    d, saida = hoje + timedelta(days=1), []
    saida.append(d)
    while d.weekday() >= 5:
        d += timedelta(days=1)
        saida.append(d)
    return saida


def quando_txt(dia, hoje, dias_semana):
    ds = dias_semana[dia.weekday()]
    if dia == hoje + timedelta(days=1):
        return f"amanhã, {ds}, {dia:%d/%m}"
    return f"{'no' if dia.weekday() >= 5 else 'na'} {ds}, {dia:%d/%m}"


def texto_cliente(nome, dia, hora, hoje, onde, link, area, dias_semana):
    return modelo().format(
        nome=nome, processo=" no processo trabalhista" if int(area or 0) == 6 else " no seu processo",
        quando=quando_txt(dia, hoje, dias_semana), hora=hora.replace(":", "h"),
        onde=", por videoconferência" if onde == "video" else "",
        link=f"\nLink da sala: {link}" if link else "")


def _lista(r):
    return (r or {}).get("data") or [] if isinstance(r, dict) else []


def _um(r):
    r = (r or {}).get("data") if isinstance(r, dict) else None
    return (r[0] if r else {}) if isinstance(r, list) else (r or {})


def _sala(item):
    """Link do tribunal: só o que veio da publicação (local ou descrição); nunca Meet do escritório."""
    for campo in ("local", "descricao"):
        for u in RE_LINK.findall(str(item.get(campo) or "")):
            if "meet.google" not in u.lower():
                return u.rstrip(".,;")
    return ""


def avaliar(ej, item, est, hoje, dias_semana):
    """{'ok': True, 'texto', 'tel', 'nome', 'aviso'} ou {'ok': False, 'motivo'} para uma AUDIENCIA."""
    hora = str(item.get("hora_inicio") or "00:00")[:5]
    if hora in ("", "00:00"):
        return {"ok": False, "motivo": "sem hora na agenda"}
    if RE_MUDANCA.search(str(item.get("descricao") or "")):
        return {"ok": False, "motivo": "a agenda fala em redesignação ou cancelamento"}
    pid = int(item.get("processo") or 0)
    if not pid:
        return {"ok": False, "motivo": "agenda sem processo ligado"}
    import audiencias_push
    push = estado_robo.ler(audiencias_push.CHAVE, {})
    if str(pid) in (push.get("bloqueio") or {}):
        return {"ok": False, "motivo": "o PJe Push avisou cancelamento ou redesignação"}
    if str(pid) in (push.get("sigilo") or {}):
        return {"ok": False, "motivo": "documento sigiloso no Push"}
    proc = _um(ej.chamar("get_processo", processo_id=pid))
    if not proc:
        return {"ok": False, "motivo": "processo não encontrado no EasyJur"}
    if int(proc.get("segredo_justica") or 0) == 1 or int(proc.get("area") or 0) == 10:
        return {"ok": False, "motivo": "segredo de justiça ou família"}
    cid = int(proc.get("id_cliente") or (proc.get("cliente_info") or {}).get("id") or 0)
    if not cid:
        return {"ok": False, "motivo": "processo sem cliente"}
    pessoa = _um(ej.chamar("get_pessoa", pessoa_id=cid))
    if str(pessoa.get("fisica_juridica") or "").upper() == "J":
        return {"ok": False, "motivo": "cliente é empresa"}
    import telefones
    tel = telefones.do_cadastro(pessoa)
    if not tel:
        return {"ok": False, "motivo": "sem celular no cadastro"}
    nome = (str(pessoa.get("nome") or proc.get("nome_cliente") or "").split() or [""])[0].capitalize()
    if not nome:
        return {"ok": False, "motivo": "cliente sem nome no cadastro"}
    link = _sala(item)
    video = bool(link) or bool(RE_VIDEO.search(f"{item.get('local') or ''} {item.get('descricao') or ''}"))
    dia = datetime.fromisoformat(str(item["data"])[:10]).date()
    aviso = "" if link else (" ⚠️ sem link da sala (vai sem link)" if video else " ⚠️ local não informado (vai sem local)")
    return {"ok": True, "tel": tel, "nome": str(proc.get("nome_cliente") or nome), "aviso": aviso,
            "texto": texto_cliente(nome, dia, hora, hoje, "video" if video else "", link, proc.get("area"), dias_semana),
            "num": proc.get("numero") or "", "pid": pid, "cliente": cid}


# ------------------------------------------------------------------ rodada
def rodada(zaia, easyjur_fn, agora, contagem, d):
    md = modo()
    if md == "0":
        return
    if _estado["ultima"] and agora - _estado["ultima"] < INTERVALO:
        return
    local = agora.astimezone(BRT)
    if local.weekday() >= 5 or local.time() < HORA_MONTA:
        return
    _estado["ultima"] = agora
    hoje = local.date()
    est = estado_robo.ler(CHAVE, {})
    for k in ("dias", "pre_ok", "enviados", "barrados", "cmds"):
        est.setdefault(k, {})
    mudou = False
    ligado = md == "1" and not d.DRY_RUN
    if ligado:  # antes de montar: um "VÉSPERA <agenda>" da noite já vale para a lista de hoje
        mudou |= comandos(zaia, easyjur_fn, d, est, agora, contagem)
    if hoje.isoformat() not in est["dias"] and local.hour < 12:
        montar(zaia, easyjur_fn(), d, est, agora, md, contagem)
        mudou = True
    if ligado:
        mudou |= lembrete_15h(zaia, d, est, agora)
    if mudou:
        corte = (hoje - timedelta(days=120)).isoformat()
        est["dias"] = {k: v for k, v in est["dias"].items() if k >= (hoje - timedelta(days=7)).isoformat()}
        for k in ("pre_ok", "enviados", "barrados", "cmds"):
            est[k] = {a: v for a, v in est[k].items() if v >= corte}
        estado_robo.gravar(CHAVE, est)


def _advs(d):
    return {"danielle": d.DANIELLE, "fernanda": d.FERNANDA}


def _quando_curto(item):
    dia = datetime.fromisoformat(str(item["data"])[:10]).date()
    h = str(item.get("hora_inicio") or "00:00")[:5]
    return f"{DIAS_CURTOS[dia.weekday()]}, {dia:%d/%m}" + (f" às {h.replace(':', 'h')}" if h != "00:00" else " (sem hora)")


def montar(zaia, ej, d, est, agora, md, contagem):
    hoje = agora.astimezone(BRT).date()
    alvo = dias_alvo(hoje)
    dia_est = est["dias"].setdefault(hoje.isoformat(), {"em": agora.isoformat(), "adv": {}, "lembrete15": []})
    for chave in advogadas():
        adv = _advs(d).get(chave)
        if not adv:
            continue
        itens = []
        pag = 1
        while True:
            r = ej.chamar("list_agenda", id_advogado=adv["id"], tipo="AUDIENCIA", data_interna_inicio=alvo[0].isoformat(),
                          data_interna_fim=alvo[-1].isoformat(), page=pag, page_size=100) or {}
            itens += _lista(r)
            if pag >= ((r.get("meta") or {}).get("total_pages") or 1):
                break
            pag += 1
        itens = sorted((i for i in itens if i.get("status") not in ("S", "C") and i.get("id")),
                       key=lambda i: (str(i.get("data")), str(i.get("hora_inicio"))))
        if not itens:
            continue
        auto_todos = automatico()
        titulo = ("lembrete ao cliente (texto fixo, sai sozinho às 8h20)" if auto_todos
                  else "lembrete ao cliente (texto fixo, só com o seu OK)")
        linhas, sem, mapa, n = [f"🗓️ *Audiências de amanhã* — {titulo}"], [], {}, 0
        import alinhamento_audiencia
        for item in itens:
            aid = str(item["id"])
            if alinhamento_audiencia.tem_reuniao_marcada(aid):
                sem.append(f"• *{item.get('nome_cliente') or 'agenda nº ' + aid}*\n   - Audiência: {_quando_curto(item)}"
                           "\n   - Motivo: já tem reunião de alinhamento (o cliente recebe o lembrete da reunião)")
                continue
            try:
                av = avaliar(ej, item, est, hoje, d.DIAS_SEMANA)
            except Exception as erro:
                if type(erro).__name__ == "OrcamentoEasyJur":
                    raise
                av = {"ok": False, "motivo": f"não consegui ler o cadastro ({type(erro).__name__})"}
            if not av["ok"]:
                sem.append(f"• *{item.get('nome_cliente') or 'agenda nº ' + aid}*\n   - Audiência: {_quando_curto(item)}"
                           f"\n   - Motivo: {av['motivo']}")
                continue
            n += 1
            v = f"V{n}"
            auto = auto_todos or aid in est["pre_ok"]
            mapa[v] = {"agenda": aid, "data": str(item["data"])[:10], "hora": str(item.get("hora_inicio"))[:5],
                       "auto": auto}
            # em tópicos, um dado por linha (pedido do Dr. Lucas em 08/12: "tudo muito embolado")
            linhas.append(f"\n*{v}* {av['nome']}")
            linhas.append(f"   - Audiência: {_quando_curto(item)}")
            if av["num"]:
                linhas.append(f"   - Processo: {av['num']}")
            if av["aviso"]:
                linhas.append(f"   - Atenção:{av['aviso'].replace(' ⚠️', '')}")
            linhas.append(f"   - Mensagem ao cliente:\n✉️ \"{av['texto']}\"")
            if auto_todos:
                linhas.append(f"✅ Sai sozinho às 8h20. *NÃO {v}* até lá para barrar.")
            elif auto:
                linhas.append(f"✅ Você já autorizou no cadastro: sai às 8h20. *NÃO {v}* até lá para barrar.")
            else:
                linhas.append(f"👉 *CLIENTE {v}* manda ao cliente\n👉 *NÃO {v}* dispensa")
        if sem:
            linhas.append("\nSem lembrete (só para você saber):\n" + "\n".join(sem))
        dia_est["adv"][chave] = mapa
        texto = "\n".join(linhas)
        contagem["vespera_rascunhos"] = contagem.get("vespera_rascunhos", 0) + len(mapa)
        contagem["vespera_sem_lembrete"] = contagem.get("vespera_sem_lembrete", 0) + len(sem)
        if d.DRY_RUN:
            continue
        import matinal
        if md == "1":
            matinal.entregar(zaia, adv["tel"], SECAO, texto, agora)
        elif os.environ.get("SIMULACAO_WHATSAPP") == "1":  # D108: simulação só no log, salvo se ligar de novo
            matinal.entregar(zaia, d.LUCAS["tel"], SECAO_SIM,
                             f"🧪 *SIMULAÇÃO* — seção que iria à {adv['curto']} às 8h15 (nada foi ao cliente):\n" + texto,
                             agora)
    _log(f"seção montada ({md}): {sum(len(m) for m in dia_est['adv'].values())} rascunho(s)")


def _conversa(zaia, tel):
    conv = (zaia.chamar("buscar_conversa_por_telefone", telefone=tel) or {}).get("conversa") or {}
    if not conv.get("id"):
        return []
    return sorted((zaia.chamar("ler_conversa", conversaId=conv["id"]) or {}).get("messages", []) or [],
                  key=lambda m: m.get("createdAt") or "")


def _ler_iso(t):
    return datetime.fromisoformat(str(t).replace("Z", "+00:00"))


def comandos(zaia, easyjur_fn, d, est, agora, contagem):
    """CLIENTE Vn / NÃO Vn / VÉSPERA <agenda> no privado da advogada; e o envio automático das 8h20 (OK antecipado)."""
    hoje = agora.astimezone(BRT).date()
    dia_est = est["dias"].get(hoje.isoformat()) or {"adv": {}}
    mudou = False
    for chave in advogadas():
        adv = _advs(d).get(chave)
        if not adv:
            continue
        mapa = dia_est["adv"].get(chave) or {}
        try:
            msgs = _conversa(zaia, adv["tel"])
        except Exception as erro:
            _log(f"conversa não lida ({type(erro).__name__})")
            continue
        respostas = []
        for m in msgs:
            if m.get("sender") != "CONTACT" or not m.get("id") or m["id"] in est["cmds"]:
                continue
            try:
                quando = _ler_iso(m["createdAt"])
            except (KeyError, ValueError):
                continue
            if agora - quando > timedelta(hours=24):
                continue
            linhas = [norm(l) for l in (m.get("content") or "").splitlines() if l.strip()]
            if not linhas or not all(e_comando(l) for l in linhas):
                continue
            est["cmds"][m["id"]] = hoje.isoformat()
            mudou = True
            for n in linhas:
                p = RE_PRE.match(n)
                if p:
                    est["pre_ok"][p.group(1)] = hoje.isoformat()
                    respostas.append(f"✅ Combinado: aviso o cliente na véspera da audiência nº {p.group(1)} "
                                     "(sai às 8h20 do dia anterior; até lá, NÃO Vn barra).")
                    continue
                if quando.astimezone(BRT).date() != hoje or not mapa:
                    respostas.append("❓ Não há lista de audiências de amanhã hoje para esse comando.")
                    continue
                c = RE_CLIENTE.match(n)
                alvo = (list(mapa) if c and "tod" in c.group(1) else
                        [f"V{x}" for x in re.findall(r"v\s?(\d{1,2})", (c or RE_NAO.match(n)).group(1))])
                for v in alvo:
                    if v not in mapa:
                        respostas.append(f"❓ Não achei {v} na lista de hoje.")
                    elif c:
                        respostas.append(enviar(zaia, easyjur_fn(), d, est, mapa[v], v, hoje, contagem))
                    else:
                        est["barrados"][mapa[v]["agenda"]] = hoje.isoformat()
                        respostas.append(f"🚫 {v}: o cliente não vai receber o lembrete.")
        if agora.astimezone(BRT).time() >= HORA_AUTO:
            for v, info in mapa.items():
                if info.get("auto") and info["agenda"] not in est["enviados"] and info["agenda"] not in est["barrados"]:
                    r = enviar(zaia, easyjur_fn(), d, est, info, v, hoje, contagem)
                    if not r.startswith("⏳"):
                        info["auto"] = False  # uma tentativa só; o resultado vai à advogada
                        respostas.append(r)
                    mudou = True
        if respostas:
            zaia.chamar("enviar_mensagem", assinatura="ia", numero=adv["tel"], texto="\n".join(r for r in respostas if r))
    return mudou


def enviar(zaia, ej, d, est, info, v, hoje, contagem):
    aid = info["agenda"]
    if aid in est["enviados"]:
        return f"✅ {v}: o cliente já tinha sido avisado."
    if aid in est["barrados"]:
        return f"🚫 {v}: estava dispensado (NÃO {v}); não mandei."
    item = _um(ej.chamar("list_agenda", id_agendamento=int(aid), page_size=1))
    if (not item or item.get("status") in ("S", "C") or str(item.get("data"))[:10] != info["data"]
            or str(item.get("hora_inicio"))[:5] != info["hora"]):
        return f"⚠️ {v}: a audiência mudou ou foi cancelada na agenda desde cedo. Não mandei; confira."
    av = avaliar(ej, item, est, hoje, d.DIAS_SEMANA)
    if not av["ok"]:
        return f"⚠️ {v}: não mandei ({av['motivo']})."
    import guarda_envio
    with guarda_envio.como("ativo"):
        r = zaia.chamar("enviar_mensagem", assinatura="ia", numero=av["tel"], texto=av["texto"]) or {}
    if isinstance(r, dict) and r.get("bloqueado"):
        est["barrados"][aid] = hoje.isoformat()
        return f"🔕 {v}: o cliente está na lista Não contatar. Não mandei."
    if isinstance(r, dict) and r.get("adiado"):
        return f"⏳ {v}: fora do horário ou teto do dia; sai sozinho quando abrir."  # tenta de novo na próxima volta
    est["enviados"][aid] = hoje.isoformat()
    contagem["vespera_enviados"] = contagem.get("vespera_enviados", 0) + 1
    _log("lembrete de véspera enviado ao cliente")
    return f"✅ Cliente avisado (véspera): {v}"


def lembrete_15h(zaia, d, est, agora):
    local = agora.astimezone(BRT)
    if automatico() or local.time() < HORA_LEMBRETE or local.hour >= 20:
        return False
    dia_est = est["dias"].get(local.date().isoformat())
    if not dia_est:
        return False
    mudou = False
    for chave, mapa in (dia_est.get("adv") or {}).items():
        if chave in dia_est.setdefault("lembrete15", []):
            continue
        faltam = [v for v, i in mapa.items() if i["agenda"] not in est["enviados"] and i["agenda"] not in est["barrados"]]
        dia_est["lembrete15"].append(chave)
        mudou = True
        adv = _advs(d).get(chave)
        if faltam and adv:
            zaia.chamar("enviar_mensagem", assinatura="ia", numero=adv["tel"], texto=(
                f"🗓️ Véspera de audiência: {', '.join(faltam)} ainda sem OK. Responda *CLIENTE {faltam[0]}* para eu "
                f"mandar o lembrete ao cliente (ou *NÃO {faltam[0]}*). Sem resposta, o cliente não recebe."))
    return mudou
