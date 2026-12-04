"""Resgate de reunião que não aconteceu — sem IA (pedidos da usuária em 23/10/2026).

Roda dentro do plantão do despachante. Uma vez por hora lista no EasyJur os ATENDIMENTOS de lead
(os que têm o telefone do cliente na descrição e, desde 27/10, os gravados à mão pela equipe, cujo telefone
vem do cadastro do cliente) e, para cada cliente, olha a reunião mais recente.
Dois casos recebem novos horários do mesmo advogado:

1. FALTOU SEM RESPONDER: no dia da reunião o cliente recebeu o lembrete/pedido de confirmação e não
   respondeu nada até 2 horas depois do horário. O primeiro convite (R1) vai 2 horas depois do horário.
2. AVISOU QUE NÃO PODE: no dia da reunião o cliente escreveu que não vai poder (imprevisto, remarcar,
   outro dia...). O R1 ("Sem problema... para remarcar") vai logo depois do aviso dele.

Nos dois casos, se o cliente não marcar a nova reunião, a Annie volta a chamar 3, 5 e 10 dias úteis
depois da data da reunião (R2, R3 e R4, o último avisa que é a última mensagem) — e nunca antes de
2 dias úteis depois da última mensagem do cliente. Se o cliente responder, a conversa segue o fluxo
normal (escolha do horário, outros horários, gravação no EasyJur).

Não entra (regra da usuária: reunião cancelada pelo próprio advogado não é resgatada): reunião sem
lembrete no dia (cancelada antes), cliente que respondeu no dia sem dizer que não pode (confirmou),
escritório avisando cancelamento ou remarcação antes do cliente, alguém da equipe falando com o
cliente, contrato/ZapSign, cliente que diz que não quer mais, atendimento concluído ou reunião nova.
No R1 o advogado é avisado no privado (📵); 5 dias úteis depois do R4 sem resposta, recebe o aviso final.

3. VOLTOU DEPOIS DE CANCELADA (03/12): a reunião foi cancelada (pelo escritório, por falta de retorno, ou pelo
   cliente antes do dia, quando o vigia já tirou os lembretes) e depois o próprio cliente escreve querendo
   remarcar ou retomar ("desculpa não ter retornado", "dá para remarcar?"). Antes ninguém mandava horário:
   o lead já tinha passado das 48 h da oferta e o resgate parava em "o escritório avisou cancelamento"
   (caso de 23/11, reunião de 09/11). Agora vai UMA oferta, com o texto já aprovado do R1 "avisou", 15 min
   depois da mensagem dele (a Annie responde antes), se ninguém da equipe respondeu e se ele não tem
   reunião nova. Não há R2 a R4 nesse caso: quem cancelou a reunião não é perseguido; só respondemos a ele.

Gasto no EasyJur: 1 ou 2 listagens por hora (todas as reuniões de lead, sem filtrar advogado) + a agenda
do advogado só quando vai mandar horários. Privacidade: o log não leva nome nem telefone.
"""

import re
from datetime import date, datetime, timedelta, timezone

COMECO = date(2026, 10, 23)          # só reuniões a partir da entrada no ar (as antigas não são chamadas)
A_CADA = timedelta(minutes=60)
HORAS = range(8, 19)                 # manda ao cliente das 8h às 18h59 (Belém), de segunda a sexta
ESPERA_R1 = timedelta(hours=2)       # faltou sem responder: 2 horas depois do início da reunião
ESPERA_AVISO = timedelta(minutes=15)  # avisou que não pode: deixa a Annie responder primeiro
CADENCIA_UTEIS = [3, 5, 10]          # R2, R3 e R4: dias úteis depois da data da reunião
SILENCIO_UTEIS = 2                   # cliente respondeu e sumiu: retoma depois de 2 dias úteis
AVISO_FINAL_UTEIS = 5                # depois do R4 sem resposta: aviso final ao advogado
MAX_RESGATES = 4
JANELA_D = 80
MARCA = "para remarcar a sua conversa"    # está em todas as mensagens de resgate (é o histórico)
AVISO_ADV = "📵 *CLIENTE NÃO VEIO À REUNIÃO"
AVISO_FIM = "📵 *CLIENTE SEM RETORNO"
RE_TEL = re.compile(r"\b55\d{10,11}\b")
MANUAL_ANTES_D, MANUAL_DEPOIS_D = 25, 30   # reunião gravada à mão: só olha o cadastro nessa janela (cota do EasyJur)
_tel_pessoa = {}                           # id do cliente no EasyJur -> telefone (1 get_pessoa por cliente)
# lembretes do dia da reunião (despachante: "Passando para lembrar do seu atendimento de hoje" e
# "Passando para confirmar nosso atendimento de hoje ... Podemos confirmar sua presença?")
RE_LEMBRETE = re.compile(r"(lembrar|confirmar)[^.?!]{0,60}(atendimento|reuniao|conversa)[^.?!]{0,40}\bhoje\b|"
                         r"confirmar sua presenca")
RE_CANCELADA = re.compile(r"\b(cancelad|cancelamos|cancelar|remarcad|remarcar|desmarcad)")
# cliente avisando que não vai poder (texto já sem acento)
RE_NAO_PODE = re.compile(
    r"nao (vou|vai|irei|iria|vamos) (poder|conseguir|dar|comparecer|participar|entrar)|"
    r"nao (posso|consigo|poderei|conseguirei)\b|nao (da|deu|dara) (pra|para|hoje)|nao vai dar|"
    r"imprevisto|remarc|desmarc|cancel|adiar|outro dia|outra data|outro horario|nao estarei|"
    r"(estou|to|fiquei|estarei) (doente|passando mal|no hospital|viajando|trabalhando)|surgiu (um|uma)")
RE_DESISTE = re.compile(
    r"nao (tenho|tem|quero) mais|nao quero (mais|seguir|continuar)|desist|ja resolvi|ja contratei|"
    r"outro advogado|outra advogada|nao preciso mais|nao me (chame|mande|procure)|"
    r"para de (mandar|me chamar)|pare de (mandar|me chamar)|sem interesse|"
    # "Eu ja consegui, obrigada!" (Ezequias, 04/11): resolveu sozinho, não remarca mais (13/11)
    r"ja consegui\s*(resolver|negociar|limpar|tirar|quitar|pagar)?\s*([,.!]|obrigad|$)|consegui resolver|"
    r"ja (esta|ta|foi|estao|foram) resolvid|ja (negociei|quitei|paguei|limpei)|ja deu certo|nao precisa mais")
# cliente que volta depois da reunião cancelada pedindo para remarcar ou retomar (texto já sem acento)
RE_VOLTA = re.compile(
    r"remarc|reagend|marcar (de novo|novamente|outr[oa]|um novo|uma nova)|novo horario|outro horario|outro dia|"
    r"outra data|nova data|ainda (quero|tenho interesse|preciso|posso)|desculp\w* (por )?(n|nao) (ter |poder |podido )*"
    r"(te )?(retorn|respond)|retomar|continuar (o|com o|meu)|(tem|teria|ha) (horario|vaga|agenda)|"
    r"quando (posso|pode|da|seria)|(posso|podemos|da pra|da para) (marcar|agendar|fazer a reuniao)")
VOLTA_MAX = timedelta(days=3)        # pedido mais antigo que isso não recebe oferta automática
MOTIVO_VOLTOU = "voltou depois de cancelada"
_estado = {"ultima": None, "ativos": {}, "avisados": set()}


def _log(msg):
    print(f"[{datetime.now(timezone(timedelta(hours=-3))):%d/%m %H:%M:%S}] resgate: {msg}", flush=True)


def dias_uteis_depois(d, inicio, n):
    """inicio + n dias úteis (segunda a sexta), mantendo a hora."""
    x, contados = inicio, 0
    while contados < n:
        x += timedelta(days=1)
        if x.weekday() < 5:
            contados += 1
    return x


def inicio_da_reuniao(d, item):
    h = (item.get("hora_inicio") or "00:00")[:5]
    return datetime.fromisoformat(f"{item['data']}T{h}").replace(tzinfo=d.BRT)


def resumo_do_atendimento(texto):
    """Tira da descrição o cabeçalho que o despachante grava ("Reunião com lead — ... Link ... . ")."""
    t = re.sub(r"^ATENDIMENTO PRESENCIAL no escritório\.\s*", "", texto or "")
    t = re.sub(r"^Reunião com lead — .*?\(\d+\)\.\s*", "", t)
    t = re.sub(r"^Agendada automaticamente \(.*?\)\.\s*", "", t)
    t = re.sub(r"^Link da videochamada: \S+ \.\s*", "", t)
    return t.strip()


def e_humano(m):
    """Mensagem de alguém da equipe (advogado pelo painel ou pelo comando CLIENTE), não da Annie/automação."""
    return m.get("sender") == "USER" and not (m.get("content") or "").lstrip().startswith("*Annie*")


def texto_resgate(d, n, nome, adv, inicio, dois, motivo="faltou"):
    quem = f"{adv['nome'][0].lower()}{adv['nome'][1:]}"
    pn = d.primeiro_nome(nome)
    lista = "\n".join(d.item_da_oferta(s) for s in dois)
    # a data antiga vai como "23/10 (14h00)": no formato "23/10, às 14h00" ela seria lida como horário ofertado
    quando = f"{inicio:%d/%m} ({inicio:%H}h{inicio:%M})"
    if n == 1 and motivo == "avisou":
        abre = (f"Oi, {pn}! Sem problema, imprevistos acontecem. Já te mando novos horários {MARCA} com {quem}, "
                "para o seu caso não ficar parado.")
    else:
        abre = {
            1: f"Oi, {pn}! Senti sua falta na conversa com {quem}, marcada para {quando}. Imprevistos acontecem! "
               f"Se ainda quiser ajuda com o seu caso, estou aqui {MARCA}.",
            2: f"Oi, {pn}! Tudo bem? Passando de novo {MARCA} com {quem}, para o seu caso não ficar parado.",
            3: f"Oi, {pn}! Ainda quer ajuda com o seu caso? Estou à disposição {MARCA} com {quem}.",
            4: f"Oi, {pn}! Esta é a minha última mensagem {MARCA} com {quem}.",
        }[n]
    # toda mensagem tem pergunta: sem "?" a retomada automática acharia que a conversa travou
    fecha = {1: "Qual fica melhor pra você? Se preferir outro dia ou horário, é só me dizer.",
             2: "Qual fica melhor pra você? Se preferir outro dia, é só me dizer.",
             3: "Qual fica melhor pra você? Se não quiser mais, é só me avisar que eu não te chamo de novo.",
             4: "Qual fica melhor pra você? Se precisar depois, é só me chamar aqui. 😊"}[n]
    return f"{abre} {d.MARCA_OFERTA}:\n\n{lista}\n\n{fecha}"


def telefone_do_cadastro(ej, cliente):
    """Celular/telefone do cliente no EasyJur (reunião gravada à mão, sem telefone na descrição — caso Janilza)."""
    if cliente not in _tel_pessoa:
        import telefones
        _tel_pessoa[cliente] = telefones.do_cadastro((ej.chamar("get_pessoa", pessoa_id=cliente) or {}).get("data"))
    return _tel_pessoa[cliente]


def reunioes_por_cliente(d, ej, agora):
    """{telefone: [itens]} dos ATENDIMENTOS dos últimos JANELA_D dias e futuros: telefone da descrição ou, na
    reunião gravada à mão (perto de hoje, não cancelada, com cliente vinculado), do cadastro do cliente."""
    hoje = agora.astimezone(d.BRT).date()
    de, ate = (hoje - timedelta(days=MANUAL_ANTES_D)).isoformat(), (hoje + timedelta(days=MANUAL_DEPOIS_D)).isoformat()
    por_tel, pag = {}, 1
    while True:
        r = ej.chamar("list_agenda", tipo="ATENDIMENTO", data_interna_inicio=(hoje - timedelta(days=JANELA_D)).isoformat(),
                      data_interna_fim=(hoje + timedelta(days=90)).isoformat(), page=pag, page_size=100) or {}
        for it in r.get("data", []):
            achado = RE_TEL.search(it.get("descricao") or "")
            if achado:
                por_tel.setdefault(achado.group(0), []).append(it)
            elif (it.get("cliente") and it.get("status") != "S" and (it.get("hora_inicio") or "00:00") != "00:00"
                  and de <= (it.get("data") or "") <= ate):
                tel = telefone_do_cadastro(ej, it["cliente"])
                if tel:
                    por_tel.setdefault(tel, []).append(it)
        if pag >= (r.get("meta") or {}).get("total_pages", 1) or pag >= 5:
            return por_tel
        pag += 1


def advogado_combinado(d, msgs, inicio):
    """Advogado que o cliente ouviu na confirmação/lembrete desta reunião. O EasyJur pode ter outro como 1º
    responsável (reunião da Dra. Danielle passada para o Dr. Lucas, com ela como 2ª): o resgate dizia "conversa com
    o Dr. Lucas" a quem tinha marcado com a Dra. Danielle (23/11)."""
    hora = f"{inicio:%H}h{inicio:%M}"
    for m in reversed(msgs):
        txt = m.get("content") or ""
        if m.get("sender") != "CONTACT" and hora in txt and any(n in txt for n in ("Danielle", "Fernanda", "Lucas"))                 and (RE_LEMBRETE.search(d.sem_acento(txt)) or "confirmad" in d.sem_acento(txt)
                     or d.MARCA_CONFIRMACAO in txt):
            return d.advogado_do_texto(txt)
    return None


def caso_do_dia(d, inicio, msgs):
    """("faltou" | "avisou", hora do aviso ou None) ou (None, motivo) para o dia da reunião."""
    dia = inicio.replace(hour=0, minute=0)
    do_dia = [m for m in msgs if dia <= d.ler_iso(m["createdAt"]) < inicio + ESPERA_R1]
    texto = lambda m: d.sem_acento(m.get("content") or "")  # noqa: E731
    avisos = [m for m in do_dia if m.get("sender") == "CONTACT" and RE_NAO_PODE.search(texto(m))]
    corte = d.ler_iso(avisos[0]["createdAt"]) if avisos else inicio + ESPERA_R1
    # o escritório avisou cancelamento/remarcação ANTES de o cliente dizer qualquer coisa: foi o advogado
    if any(m.get("sender") != "CONTACT" and MARCA not in (m.get("content") or "") and not RE_LEMBRETE.search(texto(m))
           and RE_CANCELADA.search(texto(m)) and d.ler_iso(m["createdAt"]) < corte for m in do_dia):
        return None, "o escritório avisou cancelamento ou remarcação"
    if avisos:
        return "avisou", corte
    lembretes = [m for m in do_dia if m.get("sender") != "CONTACT" and d.ler_iso(m["createdAt"]) <= inicio
                 and RE_LEMBRETE.search(texto(m))]
    if not lembretes:
        return None, "sem lembrete no dia (reunião cancelada antes ou sem pedido de confirmação)"
    if any(m.get("sender") == "CONTACT" for m in do_dia):
        return None, "cliente respondeu no dia da reunião (confirmou)"
    return "faltou", None


def voltou(d, item, msgs, agora):
    """(1, quando, "voltou") se o cliente voltou pedindo horário depois da reunião cancelada; (None, motivo, None)
    se não há pedido, ou ("já", motivo, None) se a oferta já foi mandada."""
    inicio = inicio_da_reuniao(d, item)
    texto = lambda m: d.sem_acento(m.get("content") or "")  # noqa: E731
    # corte: o último cancelamento visível na conversa (escritório avisando ou cliente desmarcando); sem nenhum,
    # o começo do dia da reunião (cancelada no EasyJur sem aviso na conversa)
    cancelamentos = [d.ler_iso(m["createdAt"]) for m in msgs
                     if (m.get("sender") != "CONTACT" and MARCA not in (m.get("content") or "")
                         and not RE_LEMBRETE.search(texto(m)) and RE_CANCELADA.search(texto(m)))
                     or (m.get("sender") == "CONTACT" and RE_NAO_PODE.search(texto(m)))]
    corte = max(cancelamentos) if cancelamentos else inicio.replace(hour=0, minute=0)
    escritorio = [m for m in msgs if m.get("sender") != "CONTACT" and MARCA not in (m.get("content") or "")
                  and not RE_LEMBRETE.search(texto(m)) and RE_CANCELADA.search(texto(m))]
    if item.get("status") != "S" and not escritorio:
        return None, "reunião não cancelada", None  # só o cliente dizendo "outro dia" numa reunião viva não basta
    # ">=": "não vou poder, tem outro dia?" desmarca e já pede horário na mesma mensagem
    pedidos = [m for m in msgs if m.get("sender") == "CONTACT" and d.ler_iso(m["createdAt"]) >= corte
               and len(m.get("content") or "") <= 400 and RE_VOLTA.search(texto(m))]
    if not pedidos:
        return None, "cliente não voltou a pedir horário", None
    pedido = d.ler_iso(pedidos[-1]["createdAt"])
    depois = [m for m in msgs if d.ler_iso(m["createdAt"]) > pedido]
    if any(MARCA in (m.get("content") or "") or d.MARCA_OFERTA in (m.get("content") or "")
           or d.MARCA_CONFIRMACAO in (m.get("content") or "").lower() for m in depois):
        return "já", "voltou: horários enviados", None
    if any(e_humano(m) for m in depois):
        return None, "equipe falou com o cliente", None
    if any("zapsign" in texto(m) for m in msgs if d.ler_iso(m["createdAt"]) > corte):
        return None, "contrato", None
    if any(RE_DESISTE.search(texto(m)) for m in msgs if m.get("sender") == "CONTACT"
           and d.ler_iso(m["createdAt"]) > corte):
        return None, "cliente desistiu", None
    import nao_contatar
    if nao_contatar.pediu_nas(msgs, d):
        return None, "pediu para não receber mais mensagens", None
    if agora - pedido > VOLTA_MAX:
        return None, "pedido antigo", None
    return 1, pedido + ESPERA_AVISO, "voltou"


def proximo_passo(d, item, msgs, agora):
    """(n, quando, motivo) do próximo resgate a mandar, ou (None, motivo_de_parar, None)."""
    inicio = inicio_da_reuniao(d, item)
    if item.get("status") == "S" and inicio.date() > agora.astimezone(d.BRT).date():
        caso, aviso = None, "cancelada antes do dia"
    else:
        caso, aviso = caso_do_dia(d, inicio, msgs)
    if caso is None:
        n, quando, motivo = voltou(d, item, msgs, agora)
        if n == "já":
            return None, quando, MOTIVO_VOLTOU
        if n:
            return n, quando, motivo
        return None, aviso, None
    dia = inicio.replace(hour=0, minute=0)
    depois = [m for m in msgs if d.ler_iso(m["createdAt"]) >= dia]
    if any(e_humano(m) for m in depois):
        return None, "equipe falou com o cliente", caso
    if any("zapsign" in d.sem_acento(m.get("content") or "") for m in depois):
        return None, "contrato", caso
    janela = aviso if caso == "avisou" else inicio + ESPERA_R1
    cliente = [m for m in depois if m.get("sender") == "CONTACT" and d.ler_iso(m["createdAt"]) >= janela]
    if any(RE_DESISTE.search(d.sem_acento(m.get("content") or "")) for m in cliente):
        return None, "cliente desistiu", caso
    import nao_contatar
    if nao_contatar.pediu_nas(msgs, d):
        return None, "pediu para não receber mais mensagens", caso
    feitos = [m for m in depois if MARCA in (m.get("content") or "")]
    n = len(feitos)
    if n >= MAX_RESGATES:
        return None, "fim", caso
    if msgs and msgs[-1].get("sender") == "CONTACT" and not (caso == "avisou" and n == 0):
        return None, "cliente esperando resposta", caso
    # depois do aviso de "não vou poder" (que já abre o caso), só o que ele escreveu depois conta como resposta
    depois_do_aviso = [m for m in cliente if caso != "avisou" or d.ler_iso(m["createdAt"]) > aviso]
    ult_cliente = max((d.ler_iso(m["createdAt"]) for m in depois_do_aviso), default=None)
    silencio = dias_uteis_depois(d, ult_cliente, SILENCIO_UTEIS) if ult_cliente else None
    if n == 0:
        base = aviso + ESPERA_AVISO if caso == "avisou" else inicio + ESPERA_R1
    else:
        base = dias_uteis_depois(d, dia, CADENCIA_UTEIS[n - 1]).replace(hour=inicio.hour, minute=inicio.minute)
        base = max(base, d.ler_iso(feitos[-1]["createdAt"]) + timedelta(days=1))
    quando = max(base, silencio) if silencio else base
    return n + 1, quando, caso


def rodada(zaia, easyjur_fn, agenda_fn, conversas, agora, contagem, d, pendentes=(), reservados_fn=None):
    """Devolve os leads em resgate (entram na confirmação do despachante para gravar a nova reunião)."""
    local = agora.astimezone(d.BRT)
    if (_estado["ultima"] and agora - _estado["ultima"] < A_CADA) or (local.hour not in HORAS and _estado["ultima"]):
        return list(_estado["ativos"].values())  # fora do horário só confere uma vez (no começo do plantão)
    _estado["ultima"] = agora
    por_tel = reunioes_por_cliente(d, easyjur_fn(), agora)
    _estado["tels"] = set(por_tel)  # clientes com reunião recente: arquivo novo deles acorda a pós-reunião
    try:
        revisoes_concluidas(d, easyjur_fn(), agora)
    except Exception as erro:
        if type(erro).__name__ == "OrcamentoEasyJur":
            raise
        _log(f"conferência das tarefas de revisão falhou: {type(erro).__name__}")
    ids_adv = {a["id"]: a for a in d.ADVOGADOS}
    pend = {p.get("contactId") for p in pendentes}
    ativos = {}
    for tel, itens in por_tel.items():
        if tel in d.EQUIPE:
            continue
        item = max(itens, key=lambda i: (i.get("data") or "", i.get("hora_inicio") or ""))
        inicio = inicio_da_reuniao(d, item)
        adv = ids_adv.get(item.get("id_advogado"))
        # reunião de outro dia no futuro = já remarcada; a de hoje entra (o cliente pode ter avisado que não vem)
        # a cancelada (S) no futuro entra: o cliente pode voltar pedindo outra data antes dela
        if (inicio.date() < COMECO or (inicio.date() > local.date() and item.get("status") != "S")
                or item.get("status") == "C" or not adv):
            continue
        conv, msgs = conversas.de(tel)
        if not conv:
            continue
        nome = (conv.get("contact") or {}).get("name") or item.get("nome_cliente") or ""
        adv = advogado_combinado(d, msgs, inicio) or adv
        n, quando, motivo = proximo_passo(d, item, msgs, agora)
        resumo = resumo_do_atendimento(item.get("descricao"))
        lead = {"nome": nome, "tel": tel, "texto": resumo, "quando": inicio, "origem": "resgate"}
        dia = inicio.replace(hour=0, minute=0)
        ja_recebeu = any(MARCA in (m.get("content") or "") and d.ler_iso(m["createdAt"]) >= dia for m in msgs)
        if (ja_recebeu or motivo == MOTIVO_VOLTOU) and (n is not None or quando in (
                "fim", "cliente esperando resposta", "voltou: horários enviados")):
            ativos[tel] = lead  # já recebeu horários: a resposta dele passa pela confirmação do despachante
        if n is None:
            if quando == "fim":
                avisar_fim(zaia, d, conversas, adv, nome, tel, msgs, agora)
            continue
        if quando > agora or local.weekday() >= 5 or local.hour not in HORAS:
            continue
        if conv.get("contact", {}).get("id") in pend:
            continue  # já tem mensagem agendada para ele (lembrete, oferta...)
        reservados = reservados_fn() if reservados_fn else set()
        livres = agenda_fn().livres(adv, reservados)
        if not livres:
            _log("sem horário livre do advogado — resgate fica para a próxima hora")
            continue
        dois = d.manha_e_tarde(livres)
        # quem voltou depois da reunião cancelada recebe o texto já aprovado do R1 "avisou" (imprevistos acontecem)
        texto = texto_resgate(d, n, nome, adv, inicio, dois, "avisou" if motivo == "voltou" else motivo)
        contagem["resgates"] = contagem.get("resgates", 0) + 1
        if d.DRY_RUN:
            _log(f"[simulação] mandaria o resgate R{n} ({motivo})")
            continue
        hora = (datetime.now(timezone.utc) + timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:00.000Z")
        zaia.chamar("agendar_mensagem", contatoId=conv["contact"]["id"], conversaId=conv["id"], mensagem=texto,
                    dataHora=hora, assinatura="ia", ativarIaAoResponder=True)
        ativos[tel] = lead
        _log(f"resgate R{n} agendado ({adv['curto']}, {motivo})")
        if n == 1 and motivo != "voltou":
            avisar_advogado(zaia, d, adv, nome, tel, inicio, item, motivo, msgs)
    _estado["ativos"] = ativos
    return list(ativos.values())


def revisoes_concluidas(d, ej, agora):
    """Tarefa "Revisão da documentação" concluída no EasyJur → acorda a pós-reunião (ela cria o card no Trello)."""
    hoje = agora.astimezone(d.BRT).date()
    r = ej.chamar("list_agenda", tipo="TAREFA", status="C", data_conclusao_inicio=(hoje - timedelta(days=1)).isoformat(),
                  page_size=100) or {}
    primeira = "revisoes" not in _estado  # no começo do plantão só anota (as antigas ficam para a rodada das 9h)
    vistos = _estado.setdefault("revisoes", set())
    novas = [i for i in r.get("data", []) if "revisao da documentacao" in d.sem_acento(i.get("descricao") or "")
             and i.get("id") not in vistos]
    vistos.update(i.get("id") for i in novas)
    if novas and not primeira and not d.DRY_RUN:
        import porteiro
        porteiro.avisar_posreuniao("tarefa de revisão concluída", agora)


def avisar_advogado(zaia, d, adv, nome, tel, inicio, item, motivo="faltou", msgs=()):
    situacao = "cancelado no EasyJur" if item.get("status") == "S" else "ainda em aberto no EasyJur"
    if motivo == "avisou":
        frase = next((m.get("content") or "" for m in msgs if m.get("sender") == "CONTACT"
                      and RE_NAO_PODE.search(d.sem_acento(m.get("content") or ""))
                      and d.ler_iso(m["createdAt"]) >= inicio.replace(hour=0, minute=0)), "")
        abertura = (f"No dia da reunião de {inicio:%d/%m} às {inicio:%H}h{inicio:%M}, o cliente avisou que não vai "
                    f"poder: \"{frase.strip()[:160]}\" (atendimento {situacao}).")
    else:
        abertura = (f"O cliente não respondeu à confirmação da reunião de {inicio:%d/%m} às {inicio:%H}h{inicio:%M} "
                    f"(atendimento {situacao}) e não vi sinal dela (contrato ou mensagem da equipe).")
    try:
        zaia.chamar("enviar_mensagem", assinatura="ia", numero=adv["tel"], texto=(
            f"{AVISO_ADV} — {nome} ({tel})*\n{abertura} "
            "Mandei ao cliente novos horários seus para remarcar e, se ele não marcar, volto a chamar 3, 5 e 10 "
            "dias úteis depois da data da reunião.\n"
            "👉 Se a reunião aconteceu, marque Concluído no EasyJur que eu paro. Se for falar você mesmo com o "
            "cliente, é só escrever a ele pelo painel: eu paro também."))
    except Exception as erro:
        _log(f"aviso ao advogado falhou: {type(erro).__name__}")


def avisar_fim(zaia, d, conversas, adv, nome, tel, msgs, agora):
    feitos = [m for m in msgs if MARCA in (m.get("content") or "")]
    if not feitos or tel in _estado["avisados"]:
        return
    ultimo = d.ler_iso(feitos[-1]["createdAt"])
    if agora < dias_uteis_depois(d, ultimo, AVISO_FINAL_UTEIS):
        return
    _, privado = conversas.de(adv["tel"])
    if any(AVISO_FIM in (m.get("content") or "") and tel in (m.get("content") or "") for m in privado):
        _estado["avisados"].add(tel)
        return
    if d.DRY_RUN:
        return
    try:
        zaia.chamar("enviar_mensagem", assinatura="ia", numero=adv["tel"], texto=(
            f"{AVISO_FIM} — {nome} ({tel})*\n"
            f"Mandei {len(feitos)} convites para remarcar a reunião (o último em {ultimo.astimezone(d.BRT):%d/%m}) "
            "e o cliente não marcou. Parei de chamar. 👉 Se quiser tentar outra vez, fale com ele pelo painel."))
        _estado["avisados"].add(tel)
    except Exception as erro:
        _log(f"aviso final falhou: {type(erro).__name__}")
