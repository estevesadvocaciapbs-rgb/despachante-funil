"""Reunião online gravada à mão no EasyJur, sem link — caso Janilza, 27/10/2026.

A equipe remarcou a reunião direto no EasyJur (local "Online", sem Meet). Como não passou pelo despachante,
ninguém criou o evento no Google Agenda nem mandou o link ao cliente. Esta rodada, a cada 30 minutos, olha os
ATENDIMENTOS dos próximos 3 dias com local sem link (e que não são presenciais) e:

  1. cria o evento com Meet na agenda do escritório (pela ponte do Google Agenda);
  2. grava o link no campo local do EasyJur (é o que marca a reunião como resolvida);
  3. manda o link ao cliente (das 7h às 21h) e agenda os lembretes de sempre (8h do dia e 1 hora antes);
  4. avisa o advogado no privado.

Se o link já foi mandado na conversa, só copia esse link para o EasyJur.

Remarcação à mão com o link antigo (26/11/2026): a equipe mudou a data no EasyJur e o campo local
ficou com o link do atendimento anterior, então a reunião "tinha link" mas o cliente nunca recebeu link nem lembrete
para a data nova. Agora, quando todas as mensagens da conversa com aquele link falam de OUTRO dia (pela data dd/mm ou
por "hoje"/"amanhã" no dia do envio), o link conta como vencido e a reunião é tratada como sem link. Se alguma
mensagem com o link não diz o dia (link mandado à mão, solto), na dúvida não mexe. Sem telefone do cliente (nem na
descrição, nem no cadastro do EasyJur, nem um contato único com o nome na Za.Ia): avisa a equipe no grupo uma vez.
Gasto no EasyJur: 1 listagem a cada 30 minutos + 1–2 chamadas por reunião corrigida.

Presencial confundida com online (caso Heldda Kennya, 04/12/2026): a reunião foi gravada pelo Secretário com o local
vazio, a conversa dizia "sua vinda ao escritório", e o robô mandou link de videochamada e agendou lembretes com o
link. Desde então:
  - PREVENÇÃO: link só sai quando o local do EasyJur diz online (ou a conversa diz online para aquele dia). Local
    vazio e conversa muda: pergunta uma vez ao advogado, no privado, se é online ou presencial, e lê a resposta dele
    ("é online" / "presencial") nas rodadas seguintes, sem IA.
  - AUTOCORREÇÃO: se a nossa última mensagem sobre o dia da reunião diz escritório/presencial, o EasyJur passa a
    dizer "Presencial - escritório" e nada vai ao cliente. Se o link já tinha sido mandado por engano, cancela os
    lembretes com link, corrige o EasyJur, pede desculpas ao cliente (uma vez, assinatura da Annie) reforçando que é
    presencial e avisa o advogado.
"""

import re
from datetime import datetime, timedelta, timezone

A_CADA = timedelta(minutes=30)
DIAS = 3
HORAS_CLIENTE = range(7, 21)      # mensagem ao cliente só das 7h às 20h59 (Belém)
FOLGA = timedelta(minutes=20)     # reunião que começa em menos de 20 min: não mexe (a equipe resolve)
RE_TEL = re.compile(r"\((55\d{10,11})\)")
RE_MEET = re.compile(r"https://meet\.google\.com/[a-z0-9-]+")
RE_DATA = re.compile(r"\b(\d{2})/(\d{2})\b")
RE_ONLINE = re.compile(r"\bonline\b|\bon-line\b|videochamada|video chamada|chamada de video|videoconferencia"
                       r"|google meet|\bmeet\b|\bvirtual\b|link (?:da reuniao|de acesso|do (?:seu )?atendimento)")
RE_PRESENCIAL = re.compile(r"presencial|pessoalmente|(?:no|ao|ate o|aqui no|para o|pro) escritorio|sua vinda"
                           r"|comparecer|endereco do escritorio")
LOCAL_PRESENCIAL = "Presencial - escritório"
PERGUNTA = "está no EasyJur sem dizer se é online ou presencial"
TITULO = "🔗 *LINK DA REUNIÃO ENVIADO*"
SEM_TEL = "📵 *REUNIÃO ONLINE SEM LINK E SEM TELEFONE*"
_estado = {"ultima": None, "avisados": set(), "conferidos": set(), "perguntados": set()}


def _log(msg):
    print(f"[{datetime.now(timezone(timedelta(hours=-3))):%d/%m %H:%M:%S}] sem link: {msg}", flush=True)


def precisa_link(item, d, agora, com_link=False):
    """Início da reunião (datetime em Belém) se for atendimento online futuro sem link; senão None.

    com_link=True: o mesmo filtro, mas para a reunião que JÁ tem link do Meet no campo local (para conferir se o
    link é de um atendimento anterior)."""
    if item.get("tipo") != "ATENDIMENTO" or item.get("status") not in ("A", "N"):
        return None
    local = d.sem_acento(item.get("local") or "")
    desc = d.sem_acento(item.get("descricao") or "")
    if "presencial" in local + desc or "escritorio" in local:
        return None
    if com_link != bool(RE_MEET.search(item.get("local") or "")):
        return None
    if not com_link and ("http" in local or "meet.google" in desc):
        return None
    if (item.get("hora_inicio") or "00:00") == "00:00":
        return None
    inicio = datetime.strptime(f"{item['data']} {item['hora_inicio']}", "%Y-%m-%d %H:%M").replace(tzinfo=d.BRT)
    if inicio - agora < FOLGA or inicio - agora > timedelta(days=DIAS):
        return None
    return inicio


def dias_citados(m, d):
    """Dias (date) de que a mensagem fala: datas dd/mm e "hoje"/"amanhã" contados do dia do envio (Belém)."""
    texto = d.sem_acento(m.get("content") or "")
    enviado = d.ler_iso(m["createdAt"]).astimezone(d.BRT).date()
    dias = set()
    for dia, mes in RE_DATA.findall(texto):
        try:
            dias.add(enviado.replace(month=int(mes), day=int(dia)))
        except ValueError:
            pass
    if re.search(r"\bhoje\b", texto):
        dias.add(enviado)
    if re.search(r"\bamanha\b", texto):
        dias.add(enviado + timedelta(days=1))
    return dias


def link_vencido(link, msgs, inicio):
    """True se o link só aparece em mensagens nossas sobre OUTRO dia (remarcação à mão que manteve o link antigo)."""
    import despachante as d
    com_link = [m for m in msgs if m.get("sender") != "CONTACT" and link in (m.get("content") or "")]
    if not com_link:
        return False  # o link nunca foi mandado na conversa: não dá para saber de que dia é
    for m in com_link:
        dias = dias_citados(m, d)
        if not dias or inicio.date() in dias:
            return False  # link solto (sem dia) ou já mandado para este dia: vale
    return True


def modo_do_texto(texto):
    """'presencial', 'online' ou None (as duas coisas, ou nenhuma, não decidem)."""
    t = texto if texto == texto.lower() else texto.lower()
    on, pres = bool(RE_ONLINE.search(t)), bool(RE_PRESENCIAL.search(t))
    return "online" if on and not pres else "presencial" if pres and not on else None


def modalidade_na_conversa(msgs, inicio, d):
    """Modalidade pela mensagem NOSSA mais recente que fala do dia da reunião e não traz link do Meet
    (o link mandado pelo robô não decide nada: é justamente ele que pode estar errado)."""
    for m in sorted(msgs, key=lambda m: m.get("createdAt") or "", reverse=True):
        conteudo = m.get("content") or ""
        if m.get("sender") == "CONTACT" or RE_MEET.search(conteudo):
            continue
        if inicio.date() not in dias_citados(m, d):
            continue
        modo = modo_do_texto(d.sem_acento(conteudo))
        if modo:
            return modo
    return None


def marcado_online(item, d):
    """Só o campo local conta (a descrição traz o relato do cliente, que pode falar de 'compra online')."""
    return modo_do_texto(d.sem_acento(item.get("local") or "")) == "online"


def resposta_do_advogado(zaia, d, item, adv):
    """Lê no privado do advogado a pergunta feita sobre esta reunião e a resposta dele: 'online', 'presencial' ou
    None (ainda sem pergunta ou sem resposta). Devolve também se a pergunta já foi feita."""
    try:
        conv = zaia.chamar("buscar_conversa_por_telefone", telefone=adv["tel"]).get("conversa")
        msgs = sorted(zaia.chamar("ler_conversa", conversaId=conv["id"]).get("messages", []),
                      key=lambda m: m["createdAt"]) if conv else []
    except Exception:
        return None, True  # na dúvida não pergunta de novo
    marca = f"(EasyJur nº {item['id']})"
    perguntas = [m for m in msgs if m.get("sender") != "CONTACT" and marca in (m.get("content") or "")]
    if not perguntas:
        return None, False
    depois = [m for m in msgs if m.get("sender") == "CONTACT" and m["createdAt"] > perguntas[-1]["createdAt"]]
    for m in depois[:3]:  # as primeiras respostas depois da pergunta
        modo = modo_do_texto(d.sem_acento(m.get("content") or ""))
        if modo:
            return modo, True
    return None, True


def perguntar_modalidade(zaia, d, item, adv, inicio, nome):
    chave = item["id"]
    if chave in _estado["perguntados"]:
        return
    _estado["perguntados"].add(chave)
    if d.DRY_RUN:
        _log("[simulação] reunião sem dizer se é online: perguntaria ao advogado")
        return
    zaia.chamar("enviar_mensagem", assinatura="ia", numero=adv["tel"], texto=(
        f"A reunião com {nome or 'o cliente'}, {d.texto_slot(inicio)}, {PERGUNTA}, então não mandei link a ninguém. "
        "Se for online, é só me responder \"é online\" que eu crio a videochamada e mando o link ao cliente. "
        f"Se for presencial, me responda \"presencial\" que eu deixo anotado. (EasyJur nº {item['id']})"))
    _log("reunião sem modalidade: perguntei ao advogado")


def corrigir_para_presencial(ej, d, item):
    if d.DRY_RUN:
        _log("[simulação] reunião presencial sem local: gravaria 'Presencial - escritório' no EasyJur")
        return
    ej.chamar("update_agenda", agenda_id=item["id"], local=LOCAL_PRESENCIAL)
    _log("reunião presencial sem local: EasyJur corrigido")


def ja_corrigido(msgs, link, d):
    """Depois da última mensagem com o link, já saiu nossa mensagem dizendo que é presencial?"""
    com_link = [m["createdAt"] for m in msgs if m.get("sender") != "CONTACT" and link in (m.get("content") or "")]
    if not com_link:
        return True  # o link nunca chegou ao cliente: não há o que desculpar
    ultimo = max(com_link)
    return any(m.get("sender") != "CONTACT" and m["createdAt"] > ultimo and not RE_MEET.search(m.get("content") or "")
               and RE_PRESENCIAL.search(d.sem_acento(m.get("content") or "")) for m in msgs)  # a desculpa cita os dois


def desfazer_link(zaia, ej, d, item, adv, inicio, conv, msgs, link, nome, local, pendentes):
    """Link de videochamada mandado para reunião presencial: cancela lembretes com link, corrige o EasyJur,
    pede desculpas ao cliente (uma vez) e avisa o advogado."""
    if d.DRY_RUN:
        _log("[simulação] link mandado para reunião presencial: desfaria")
        return
    contato_id = conv["contact"]["id"]
    if not pendentes:
        pendentes = (zaia.chamar("listar_agendamentos", contatoIds=contato_id, status="PENDING", limit=50)
                     or {}).get("agendamentos", [])
    cancelados = 0
    for p in pendentes:
        if p.get("contactId") != contato_id:
            continue
        texto = (p.get("content") or "") + " ".join(x.get("texto") or "" for x in p.get("mensagens") or [])
        if RE_MEET.search(texto):
            zaia.chamar("cancelar_agendamento", agendamentoId=p["id"])
            cancelados += 1
    ej.chamar("update_agenda", agenda_id=item["id"], local=LOCAL_PRESENCIAL)
    desculpas = not ja_corrigido(msgs, link, d)
    if desculpas:
        if local.hour in HORAS_CLIENTE:
            quando = (datetime.now(timezone.utc) + timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:00.000Z")
        else:
            sete = local.replace(hour=7, minute=0, second=0, microsecond=0)
            sete = sete if sete > local else sete + timedelta(days=1)
            quando = sete.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:00.000Z")
        quem = f"{adv['nome'][0].lower()}{adv['nome'][1:]}"
        zaia.chamar("agendar_mensagem", _guarda="reuniao", contatoId=contato_id, conversaId=conv["id"], dataHora=quando,
                    assinatura="ia", ativarIaAoResponder=True, mensagem=(
                        f"Olá, {d.primeiro_nome(nome)}! Pedimos desculpas pela mensagem com o link de videochamada, "
                        f"houve uma confusão aqui no nosso sistema. O seu atendimento com {quem} continua presencial, "
                        f"aqui no escritório, {d.texto_slot(inicio)}. Pode desconsiderar o link."))
    try:
        zaia.chamar("enviar_mensagem", assinatura="ia", numero=adv["tel"], texto=(
            f"Corrigi um engano meu na reunião com {nome}, {d.texto_slot(inicio)}: eu tinha mandado link de "
            "videochamada, mas a conversa mostra que o atendimento é presencial. "
            + (f"Cancelei {cancelados} lembrete(s) com o link, " if cancelados else "")
            + "anotei presencial no EasyJur"
            + (" e pedi desculpas ao cliente, reforçando que é no escritório." if desculpas else ".")))
    except Exception as erro:
        _log(f"aviso ao advogado falhou: {type(erro).__name__}")
    _log(f"link mandado para reunião presencial: {cancelados} lembrete(s) cancelado(s), EasyJur corrigido, "
         f"desculpas {'agendadas' if desculpas else 'já dadas'}")


def advogado_do_item(item, d):
    por_id = {a["id"]: a for a in d.ADVOGADOS}
    return por_id.get(item.get("id_advogado")) or por_id.get(item.get("id_advogado2"))


def telefone(item, zaia, ej, d):
    achado = RE_TEL.search(item.get("descricao") or "")
    if achado:
        return achado.group(1)
    if item.get("cliente"):
        import telefones
        tel = telefones.do_cadastro((ej.chamar("get_pessoa", pessoa_id=item["cliente"]) or {}).get("data"))
        if tel:
            return tel
    nome = (item.get("nome_cliente") or "").strip()
    if len(nome) >= 3:
        cs = (zaia.chamar("buscar_contatos", query=nome, limit=10) or {}).get("contatos", [])
        cs = [c for c in cs if c.get("phone") and d.sem_acento(c.get("name") or "").strip() == d.sem_acento(nome)]
        if len(cs) == 1:
            return cs[0]["phone"]
    return None


def rodada(zaia, easyjur_fn, conversas, agora, contagem, d, pendentes=()):
    if _estado["ultima"] and agora - _estado["ultima"] < A_CADA:
        return
    _estado["ultima"] = agora
    local = agora.astimezone(d.BRT)
    hoje = local.date()
    ej = easyjur_fn()
    itens = (ej.chamar("list_agenda", tipo="ATENDIMENTO", data_interna_inicio=hoje.isoformat(),
                       data_interna_fim=(hoje + timedelta(days=DIAS)).isoformat(), page_size=100) or {}).get("data", [])
    for item in itens:
        inicio = precisa_link(item, d, local)
        vencido = None
        if not inicio:  # tem link: confere uma vez por plantão se não é o link de um atendimento anterior
            inicio = precisa_link(item, d, local, com_link=True)
            chave = (item["id"], item.get("data"), item.get("hora_inicio"))
            if not inicio or chave in _estado["conferidos"]:
                continue
            _estado["conferidos"].add(chave)
            vencido = RE_MEET.search(item["local"]).group(0)
        adv = advogado_do_item(item, d)
        if not inicio or not adv:
            continue
        nome = (item.get("nome_cliente") or "").strip()
        tel = telefone(item, zaia, ej, d)
        if not tel:
            avisar_sem_telefone(zaia, d, item, adv, inicio)
            continue
        conv, msgs = conversas.de(tel)
        if not conv:
            avisar_sem_telefone(zaia, d, item, adv, inicio)
            continue
        modo = modalidade_na_conversa(msgs, inicio, d)
        if vencido:  # já tem link no EasyJur
            if modo == "presencial":
                desfazer_link(zaia, ej, d, item, adv, inicio, conv, msgs, vencido,
                              nome or (conv.get("contact") or {}).get("name") or "", local, list(pendentes))
                continue
            if not link_vencido(vencido, msgs, inicio):
                continue
        elif modo == "presencial":
            corrigir_para_presencial(ej, d, item)
            continue
        link_da_equipe = any(m.get("sender") != "CONTACT" and RE_MEET.search(m.get("content") or "") for m in msgs)
        if not vencido and not marcado_online(item, d) and modo != "online" and not link_da_equipe:
            resposta, perguntado = resposta_do_advogado(zaia, d, item, adv)
            if resposta == "presencial":
                corrigir_para_presencial(ej, d, item)
                continue
            if resposta != "online":
                if not perguntado:
                    perguntar_modalidade(zaia, d, item, adv, inicio,
                                         nome or (conv.get("contact") or {}).get("name") or "")
                continue
        nome = nome or (conv.get("contact") or {}).get("name") or ""
        cadastro = datetime.strptime(item.get("data_cadastro") or item["data"], "%Y-%m-%d").replace(tzinfo=d.BRT)
        ja_mandado = [l for m in msgs if m.get("sender") != "CONTACT" and d.ler_iso(m["createdAt"]) >= cadastro
                      for l in RE_MEET.findall(m.get("content") or "") if l != vencido]
        contagem["sem_link"] = contagem.get("sem_link", 0) + 1
        if d.DRY_RUN:
            _log("[simulação] reunião online sem link (ou com link vencido) — criaria o Meet e mandaria ao cliente")
            continue
        if ja_mandado:  # a equipe já mandou um link: só registra no EasyJur
            ej.chamar("update_agenda", agenda_id=item["id"], local=ja_mandado[-1])
            _log("link já enviado na conversa — copiado para o EasyJur")
            continue
        import agenda_google
        fim = inicio + timedelta(minutes=d.DURACAO_MIN)
        google = agenda_google.criar_reuniao(
            f"Reunião {adv['curto'].replace(' Esteves', '').replace(' Mesquita', '')} — {nome}", nome, inicio, fim,
            f"Lead: {nome} ({tel}). Reunião {'remarcada' if vencido else 'gravada'} à mão no EasyJur (nº {item['id']}); "
            "link criado pelo despachante.",
            d.email_do_advogado(zaia, adv))
        link = (google or {}).get("link") or ""
        if not link:
            _log("Google Agenda não devolveu link — tenta na próxima rodada")
            continue
        ej.chamar("update_agenda", agenda_id=item["id"], local=link)
        contato_id, conv_id = conv["contact"]["id"], conv["id"]
        quem = f"{adv['nome'][0].lower()}{adv['nome'][1:]}"
        if local.hour in HORAS_CLIENTE:
            quando = (datetime.now(timezone.utc) + timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:00.000Z")
        else:  # de noite: o link vai às 7h (ou 30 min antes, se a reunião for cedo)
            sete = local.replace(hour=7, minute=0, second=0, microsecond=0)
            sete = sete if sete > local else sete + timedelta(days=1)
            quando = min(sete, inicio - timedelta(minutes=30)).astimezone(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:00.000Z")
        zaia.chamar("agendar_mensagem", _guarda="reuniao", contatoId=contato_id, conversaId=conv_id, dataHora=quando,
                    assinatura="ia", ativarIaAoResponder=True, mensagem=(
                        f"Olá, {d.primeiro_nome(nome)}! Este é o link do seu atendimento com {quem}, "
                        f"{d.texto_slot(inicio)}, por videochamada: {link} — é só clicar nele na hora marcada. "
                        "Eu te mando lembrete antes. Até lá!"))
        import vigia_reuniao
        tem_pendente = vigia_reuniao.trocar_lembretes(zaia, list(pendentes), contato_id, inicio, d)
        agendados = [] if tem_pendente else d.lembretes(zaia, contato_id, conv_id, nome, adv, inicio, local, link)
        try:
            zaia.chamar("enviar_mensagem", assinatura="ia", numero=adv["tel"], texto=(
                f"{TITULO} — {nome} ({tel})\n"
                f"{d.texto_slot(inicio)} · Online · a reunião foi "
                + ("remarcada à mão no EasyJur com o link do atendimento anterior" if vencido
                   else "gravada à mão no EasyJur sem link")
                + f"; criei o evento no Google Agenda e mandei o link ao cliente.\n🔗 Link: {link}\n"
                f"Lembretes: {', '.join(agendados) if agendados else 'já havia mensagem agendada'}"))
        except Exception as erro:
            _log(f"aviso ao advogado falhou: {type(erro).__name__}")
        _log(f"reunião {'com link vencido' if vencido else 'sem link'}: Meet criado, EasyJur atualizado e link "
             "agendado ao cliente")


def avisar_sem_telefone(zaia, d, item, adv, inicio):
    marca = f"#A{item['id']}"
    if marca in _estado["avisados"]:
        return
    _estado["avisados"].add(marca)
    grupo = (zaia.chamar("ler_grupo", grupoId=d.GRUPO, limit=80) or {}).get("mensagens", [])
    if any(marca in (m.get("content") or "") for m in grupo):
        return  # já avisado (os plantões recomeçam a cada 6 horas)
    if d.DRY_RUN:
        return
    zaia.chamar("enviar_mensagem_grupo", assinatura="ia", grupoId=d.GRUPO, texto=(
        f"{SEM_TEL}\n{(item.get('nome_cliente') or (item.get('descricao') or '')[:60]).strip()} · {adv['curto']} · "
        f"{d.texto_slot(inicio)}\nNão achei o WhatsApp do cliente para mandar o link. 👉 Vincule o cliente (com "
        f"celular) a esse atendimento no EasyJur, ou ponha o telefone na descrição, que eu crio o Meet e mando o "
        f"link. _(EasyJur nº {item['id']})_ {marca}"))
