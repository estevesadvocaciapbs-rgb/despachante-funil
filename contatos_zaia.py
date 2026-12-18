"""Contatos da Za.Ia ao grupo, 2 vezes por dia (pedido do Dr. Lucas em 30/11/2026; reduzido em 18/12/2026).

"A cada duas horas faça uma rodada de verificação na Za.Ia para verificar quais clientes/leads entraram em contato e o
que cada um deseja, fazendo um envio ao grupo para que a equipe fique ciente e possa dar andamento."

Dias úteis, às 8h e às 14h (cron do VPS; até 17/12 eram 7 rodadas, de 2 em 2 horas, e o Dr. Lucas pediu só 2
para não arriscar bloqueio do número). A rodada das 8h de segunda pega o
fim de semana inteiro. Sem contato novo, não manda nada.

Uma linha por pessoa que ESCREVEU desde a rodada anterior: nome, cliente ou lead, área, final do telefone (4 dígitos),
o que deseja e como está o atendimento. Tudo por regras e palavras-chave, sem IA:
  - o que deseja: o resumo que a Annie já faz ("o pedido é ..."); se não houver, palavras-chave (andamento, reunião,
    pagamento, documentos...); se nada bater, um trecho curto da mensagem, com números longos, e-mails e links tirados;
  - trecho com dado sensível (saúde, CPF, senha, conta...) não vai: fica "detalhes na Za.Ia";
  - cliente: etiqueta Cliente na Za.Ia ou telefone de cliente com processo ativo (cache da planilha "Conversas do
    dia", sem chamar o EasyJur); lead: conversa aberta há até 60 dias; parte contrária: etiqueta Reclamada.
  - quem já teve o briefing publicado no grupo pela Za.Ia aparece com "briefing já no grupo", sem repetir o caso.

Freio: este processo lê no máximo 12 vezes por minuto, para somar com o plantão (40) abaixo das 60 da Za.Ia.
Estado: só o horário da última rodada, em ~/despachante/estado/contatos_rodada.json (fora do clone, no VPS).
Repositório PÚBLICO: o log mostra só contagens. A prévia do --simular vai para a pasta de estado, nunca para o log.

Rodar: python vps/com_segredos.py contatos_zaia.py [--simular] [--forcar] [--desde 2026-11-30T08:00]
"""
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

import despachante
import telefones
from conversas_dia import BRT, conversas_do_periodo, iso, ler_iso
from funil_semanal import _z

GRUPO = despachante.GRUPO               # Firma 2026
TETO_LEITURAS = 12
JANELA_PADRAO = timedelta(hours=2)
JANELA_MAX = timedelta(hours=90)         # segunda 8h pega desde sexta 14h
DIAS_LEAD = 60
MAX_LINHAS = 30
HORA_INI, HORA_FIM = 8, 20               # rodadas das 8h às 20h
DIAS_UTEIS = range(0, 5)
TEL_DIVA = "5594992095958"               # associada externa: não entra como contato
MIDIA = ("IMAGE", "DOCUMENT", "VIDEO", "STICKER")
AUDIO = ("PTT", "AUDIO")


def _log(msg):
    despachante.log(f"[contatos-zaia] {msg}")


def sa(txt):
    return despachante.sem_acento(txt or "").lower()


# ---------------------------------------------------------------- o que a pessoa deseja

RE_PEDIDO = re.compile(r"\bo (?:seu )?pedido (?:e|é)\s+(?:(?:para|de|sobre)\s+)?(.+)", re.I | re.S)
RE_SENSIVEL = re.compile(
    r"\b(cpf|rg|senha|cartao|conta (?:bancaria|corrente|poupanca)|agencia|pix|cid|hiv|aids|cancer|tumor|"
    r"depress\w*|ansiedade|psiqui\w*|gravid\w*|gestante|aborto|estupro|abuso|religi\w*|sexual\w*|"
    r"laudo|diagnostic\w*|doenca|cirurgia|internad\w*|remedio|medicament\w*)\b")
INTENCOES = [  # (palavras na mensagem da pessoa, o que ela deseja); a primeira que bate vale
    (r"\b(acessar|entrar|abrir|abre|entra)\b.{0,30}\b(sala|link|reuniao|chamada|meet|video)|"
     r"\b(link|sala) (nao|da reuniao)", "não consegue entrar na reunião online"),
    # "cancel" só com reunião por perto (07/12: "a festa vai ser cancelada" virou "quer cancelar a reunião")
    (r"\b(desmarc|remarc)\w*|\bcancel\w*\b.{0,40}\b(reuniao|horario|atendimento|consulta|agendamento|encontro|"
     r"videochamada|meet)\b|\b(reuniao|horario|atendimento|consulta|agendamento)\b.{0,40}\bcancel\w*",
     "quer remarcar ou cancelar a reunião"),
    (r"\b(reuniao|agendar|agendamento|marcar (um )?(horario|atendimento)|consulta)\b", "quer marcar atendimento"),
    (r"\b(boleto|parcela|pagamento|pagar|honorario|mensalidade|comprovante)\w*", "assunto de pagamento"),
    (r"\b(quando (vou|vai) receber|valor (da|do) (acao|processo|acordo)|alvara judicial|levantamento|"
     r"dinheiro (da|do) (acao|processo))\b", "pergunta sobre valor a receber"),
    (r"\b(audiencia|pericia)\b", "pergunta sobre audiência ou perícia"),
    (r"\b(andamento|novidade|noticia|como (esta|ta|anda)|alguma (novidade|resposta)|meu processo|minha acao|o processo)\b",
     "pergunta pelo andamento do processo"),
    (r"\b(contrato|assinatura|assinar|zapsign)\b", "assunto do contrato"),
    (r"\b(document\w*|enviei|mandei|segue|anexo|arquivo)\b", "mandou ou perguntou sobre documentos"),
]
CUMPRIMENTOS = {"oi", "oii", "oiii", "ola", "bom", "boa", "dia", "tarde", "noite", "tudo", "bem", "bom", "dr", "dra",
                "doutor", "doutora", "annie", "ok", "obrigado", "obrigada", "blz", "beleza", "sim", "nao", "e", "ai",
                "voce", "td", "tranquilo", "certo", "entendi", "ta", "esta", "combinado", "perfeito", "otimo",
                "agradeco", "muito", "obg", "vlw", "valeu", "aguardo", "fico", "no", "aguardando", "show", "joia"}


def so_cumprimento(txt):
    return all(p in CUMPRIMENTOS for p in re.findall(r"\w+", sa(txt)))


RE_ANALISE = r"\b(olhada|analis\w*|ver se|esta certo|esta correto|ta certo|ta correto|confer\w*)\b"


def sem_cumprimento(txt):
    """Tira o "Oi, boa tarde, Dra." do começo, para o trecho ir direto ao assunto."""
    palavras = txt.strip().split()
    while palavras and all(p in CUMPRIMENTOS for p in re.findall(r"\w+", sa(palavras[0]))):
        palavras.pop(0)
    return " ".join(palavras)


def limpar(txt, maximo=110):
    """Trecho para o grupo: sem números longos (telefone, CPF, processo), e-mails nem links; corta na palavra."""
    t = re.sub(r"https?://\S+", "", txt or "")
    t = despachante.RE_EMAIL_LOG.sub("[e-mail]", t)
    t = re.sub(r"\d[\d.\-/ ]{6,}\d", "…", t)
    t = re.sub(r"\s+", " ", t).strip().strip("\"'").rstrip(".")
    t = re.sub(r"\s*[—–]\s*", ", ", t)  # sem travessão
    if len(t) > maximo:
        t = t[:maximo].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return t


def pedido_da_annie(msgs_janela):
    """'o pedido é para a renovação do alvará...' na recapitulação da Annie (a mais recente)."""
    for m in reversed(msgs_janela):
        if m.get("sender") == "CONTACT":
            continue
        achado = RE_PEDIDO.search(m.get("content") or "")
        if achado:
            frase = re.split(r"(?<=[.!?])\s", achado.group(1).strip(), maxsplit=1)[0]
            return frase
    return None


def o_que_deseja(do_contato, msgs_janela):
    """(texto, veio_da_annie). Nunca devolve dado sensível."""
    pedido = pedido_da_annie(msgs_janela)
    if pedido:
        return ("caso com dado sensível, detalhes na Za.Ia" if RE_SENSIVEL.search(sa(pedido))
                else "quer " + limpar(pedido, 130)), True
    # áudio chega com a transcrição no texto (até 30/11 era ignorado e quem só falou por áudio virava "cumprimento")
    falas = [m.get("content") or "" for m in do_contato if m.get("contentType") not in MIDIA]
    junto = sa(" ".join(falas))
    midias = sum(1 for m in do_contato if m.get("contentType") in MIDIA)
    audios_mudos = sum(1 for m in do_contato if m.get("contentType") in AUDIO and not (m.get("content") or "").strip())
    intencao = "mandou documento para a advogada analisar" if midias and re.search(RE_ANALISE, junto) else None
    for padrao, frase in ([] if intencao else INTENCOES):
        if re.search(padrao, junto):
            intencao = frase
            break
    uteis = [sem_cumprimento(t) for t in falas if t.strip() and not so_cumprimento(t)]
    uteis = [t for t in uteis if len(limpar(t)) >= 8]  # só número ou link vira "" no limpar (07/12: Escreveu "")
    if not uteis:
        if intencao:
            return intencao, False
        if audios_mudos:
            return f"mandou {audios_mudos} áudio(s)", False
        if midias:
            return f"mandou {midias} arquivo(s)", False
        return "mandou só um cumprimento, ainda não disse o assunto", False
    maior = max(uteis, key=len)
    if RE_SENSIVEL.search(sa(maior)):
        trecho = "relato com dado sensível, detalhes na Za.Ia"
        return (f"{intencao}, {trecho}" if intencao else trecho), False
    trecho = f"\"{limpar(maior, 100)}\""
    return (f"{intencao}, disse {trecho}" if intencao else f"escreveu {trecho}"), False


# ---------------------------------------------------------------- área

AREAS = [  # nome do contato, etiquetas e mensagens; a primeira que bate vale
    ("Família", r"\b(divorci\w*|pensao|alimentos|guarda (do|da|dos|das)|uniao estavel|inventario|partilha|"
                r"violencia domestica|maria da penha|medida protetiva|familia)\b"),
    ("Criminal", r"\b(criminal|penal|delegacia|boletim de ocorrencia|inquerito|flagrante|pres[oa]|crime)\b"),
    ("Previdenciário", r"\b(inss|aposentad\w*|beneficio|auxilio|bpc|loas|pericia do inss|previdenci\w*|"
                       r"salario.maternidade|pensao por morte)\b"),
    ("Trabalhista", r"\b(trabalhist\w*|demiti\w*|demissao|rescisao|rescisoria|carteira assinada|fgts|horas? extras?|"
                    r"patrao|empregador|ex.?empregador|justa causa|reclamatoria|assedio|insalubr\w*)\b"),
    ("Tributário", r"\b(tributari\w*|imposto|alvara de funcionamento|alvara \d{4}|icms|iss|iptu|ipva|"
                   r"receita federal|simples nacional|\bmei\b|cnpj|divida ativa|execucao fiscal|irpf)\b"),
    ("Cível e Consumidor", r"\b(consignado|emprestimo|juros|banco|negativ\w*|serasa|spc|cobranca indevida|formatura|"
                           r"plano de saude|consumidor|indenizacao|danos morais|contrato|civel|busca e apreensao)\b"),
]


def area(*fontes):
    """A primeira fonte que indicar uma área vale (nome do contato, depois etiquetas, depois as mensagens)."""
    for fonte in fontes:
        texto = sa(fonte)
        for nome, padrao in AREAS:
            if texto and re.search(padrao, texto):
                return nome
    return None


# ---------------------------------------------------------------- quem é e como está

def tipo(tel, etiquetas, clientes, conversa, agora):
    nomes = {sa(e) for e in etiquetas}
    if "reclamada" in nomes:
        return "parte contrária"
    if tel in clientes or "cliente" in nomes:
        return "cliente"
    criada = conversa.get("createdAt")
    if criada and agora - ler_iso(criada) <= timedelta(days=DIAS_LEAD):
        return "lead"
    return "contato antigo"


def situacao(msgs_janela, briefing_no_grupo, agora):
    """Como está o atendimento agora, numa frase curta."""
    falas = [m for m in msgs_janela if m.get("contentType") != "SYSTEM"]
    ult_contato = max((ler_iso(m["createdAt"]) for m in falas if m.get("sender") == "CONTACT"), default=None)
    humanos = [m for m in falas if despachante.escrita_por_humano(m)
               and (ult_contato is None or ler_iso(m["createdAt"]) >= ult_contato)]
    if humanos:
        assin = despachante.RE_ASSINATURA_HUMANA.match(humanos[-1].get("content") or "")
        quem = assin.group(1).strip() if assin else (humanos[-1].get("senderName") or "equipe").strip()
        return f"respondido por {quem}"
    textos = " ".join(m.get("content") or "" for m in falas if m.get("sender") != "CONTACT")
    if despachante.MARCA_CONFIRMACAO in textos:
        return "reunião marcada"
    if despachante.MARCA_OFERTA in textos:
        return "Annie já ofereceu horários"
    if briefing_no_grupo:
        return "briefing já no grupo"
    if falas and falas[-1].get("sender") == "CONTACT":
        minutos = int((agora - ult_contato).total_seconds() // 60)
        h, m = divmod(minutos, 60)
        espera = f"{m} min" if not h else f"{h} h" + (f" {m} min" if m else "")
        return f"sem resposta há {espera}"
    return "Annie atendendo"


# ---------------------------------------------------------------- responsável (pedido de 30/11)
# A Za.Ia não informa pela API a quem a conversa está atribuída, então o responsável sai das pistas que existem,
# nesta ordem: nome salvo ("... Cliente Fernanda"), etiqueta PENDÊNCIA, tarefa aberta no kanban, advogado que
# escreveu na conversa nos últimos 30 dias, advogado citado pela Annie nos últimos 2 dias e, por fim, a área.

THALYTA = {"curto": "Thalyta"}
MEMBROS = {"claude-usuario-1": despachante.DANIELLE, "claude-usuario-3": despachante.FERNANDA,
           "claude-usuario-2": despachante.LUCAS, "claude-usuario-4": THALYTA}
PENDENCIAS = {"pendencia dani": despachante.DANIELLE, "pendencia fernanda": despachante.FERNANDA,
              "pendencia lucas": despachante.LUCAS, "pendencia thalyta": THALYTA}
POR_AREA = {"Trabalhista": despachante.DANIELLE, "Previdenciário": despachante.DANIELLE,
            "Família": despachante.FERNANDA, "Criminal": despachante.FERNANDA,
            "Tributário": despachante.LUCAS, "Cível e Consumidor": despachante.LUCAS}
RE_ADV_CITADO = re.compile(r"\bDra?\.?\s+(Danielle|Fernanda|Lucas)\b")
RE_NOME_ESCRITORIO = re.compile(r"Danielle Esteves Firma", re.I)
JANELA_ADV_ESCREVEU = timedelta(days=30)
JANELA_ADV_CITADO = timedelta(days=2)


def responsavel(nome, etiquetas, tipo_, contato_id, tarefas, msgs, area_, agora):
    """(pessoa, veio_só_da_área). pessoa é um dos dicionários de advogado (ou THALYTA), ou None."""
    palavras = sa(nome).split()
    por_nome = {"fernanda": despachante.FERNANDA, "lucas": despachante.LUCAS, "danielle": despachante.DANIELLE,
                "dani": despachante.DANIELLE}
    # Lucas/Danielle no fim do nome só valem para cliente (um lead "Pedro Lucas" não é do Dr. Lucas)
    if (len(palavras) >= 2 and palavras[-1] in por_nome and palavras[0] not in ("dra.", "dra", "dr.", "dr")
            and (tipo_ == "cliente" or palavras[-1] == "fernanda")):
        return por_nome[palavras[-1]], False
    nomes = {sa(e) for e in etiquetas}
    for et, pessoa in PENDENCIAS.items():
        if et in nomes:
            return pessoa, False
    import tarefas_limpas
    for t in tarefas:  # tarefa de briefing de lead não conta (é a do roteiro, não de quem atende)
        if (t.get("contatoId") == contato_id and not t.get("completedAt") and t.get("assigneeId") in MEMBROS
                and not tarefas_limpas.e_briefing(t)):
            return MEMBROS[t["assigneeId"]], False
    for m in reversed(msgs):
        if agora - ler_iso(m["createdAt"]) > JANELA_ADV_ESCREVEU:
            break
        if despachante.escrita_por_humano(m):
            assin = despachante.RE_ASSINATURA_HUMANA.match(m.get("content") or "")
            adv = despachante.advogado_por_nome(assin.group(1) if assin else (m.get("senderName") or ""))
            if adv:
                return adv, False
    for m in reversed(msgs):
        if agora - ler_iso(m["createdAt"]) > JANELA_ADV_CITADO:
            break
        if m.get("sender") != "CONTACT" and not despachante.escrita_por_humano(m):
            achado = RE_ADV_CITADO.search(RE_NOME_ESCRITORIO.sub("", m.get("content") or ""))
            if achado:
                return despachante.advogado_por_nome(achado.group(1)), False
    if area_ in POR_AREA:
        return POR_AREA[area_], True
    return None, False


def briefings_no_grupo(zaia, ini):
    """Telefones com briefing da Za.Ia publicado no grupo desde ini (para não repetir o caso)."""
    msgs = (_z(zaia, "ler_grupo", grupoId=GRUPO, limit=100) or {}).get("mensagens", [])
    tels = set()
    for m in msgs:
        if not m.get("createdAt") or ler_iso(m["createdAt"]) < ini:
            continue
        for rx in (despachante.RE_CONTATO_GRUPO, despachante.RE_LEAD, despachante.RE_CONTATO_TAREFA):
            for achado in rx.finditer(m.get("content") or ""):
                tels.add(telefones.whatsapp(achado.group(2)))
    return tels - {None}


def etiquetas_do_contato(zaia, tel):
    cs = (_z(zaia, "buscar_contatos", query=tel, limit=5) or {}).get("contatos", [])
    c = next((c for c in cs if telefones.whatsapp(c.get("phone")) == tel), None)
    return [e.get("name") or "" for e in (c or {}).get("labels") or []]


def tarefas_abertas(zaia):
    try:
        return (_z(zaia, "listar_tarefas", limit=100) or {}).get("tarefas") or []
    except Exception as e:
        _log(f"tarefas indisponíveis ({type(e).__name__}); responsável sem o kanban")
        return []


def clientes_da_planilha():
    """Telefones de clientes com processo ativo, do cache da planilha 'Conversas do dia' (sem chamar o EasyJur)."""
    try:
        from conversas_dia import ponte_padrao
        cache = ponte_padrao("ler_clientes").get("clientes") or {}
    except Exception as e:
        _log(f"cache de clientes indisponível ({type(e).__name__}); sigo só com a etiqueta Cliente")
        return set()
    return {telefones.whatsapp(t) for t in cache.values()} - {None}


# ---------------------------------------------------------------- rodada

INVISIVEIS = "^[\\W_\u3164\u2800\u200b]+|[\\W_\u3164\u2800\u200b]+$"  # pontas do nome (espaço "invisível" do WhatsApp)


def fora_da_lista():
    return despachante.EQUIPE | {a["tel"] for a in despachante.ADVOGADOS} | {despachante.TEL_ERROS, TEL_DIVA}


def ler_mensagens(zaia, conversa_id):
    """Mensagens da conversa. Conversa muito longa volta do ler_conversa como "resposta vazia" (6 vezes de 01 a 03/12,
    e a pessoa sumia do resumo); aí ela vem pela exportação em JSON, como na cópia ao Supabase."""
    try:
        return (_z(zaia, "ler_conversa", conversaId=conversa_id) or {}).get("messages") or []
    except RuntimeError as erro:
        if "vazia" not in str(erro).lower():
            raise
    return (_z(zaia, "exportar_conversa", conversaId=conversa_id, formato="json") or {}).get("messages") or []


def contatos(zaia, ini, fim, agora, clientes, briefings, tarefas=()):
    itens, conta = [], {"equipe/grupo": 0, "sem mensagem da pessoa": 0, "erro": 0}
    fora = fora_da_lista()
    for a in conversas_do_periodo(zaia, ini, fim):
        conv = a.get("conversa") or {}
        bruto = str(a.get("phone") or (a.get("contact") or {}).get("phone") or "")
        tel = telefones.whatsapp(bruto)
        if not tel or tel in fora or "@g.us" in bruto:
            conta["equipe/grupo"] += 1
            continue
        nome = re.sub(INVISIVEIS, "", (a.get("contact") or {}).get("name") or a.get("name") or "") or "Sem nome"
        try:
            msgs = ler_mensagens(zaia, conv.get("id"))
        except Exception as e:  # nem a exportação leu: a pessoa entra no resumo assim mesmo, para ninguém sumir
            conta["erro"] += 1
            _log(f"conversa não lida: {type(e).__name__}: {str(e)[:80]}")
            itens.append({"nome": nome, "final": tel[-4:], "tipo": "contato", "area": None,
                          "deseja": "o robô não conseguiu ler a conversa", "situacao": "conferir na Za.Ia",
                          "quando": ler_iso(a.get("lastMessageAt") or iso(fim)), "responsavel": None,
                          "pela_area": False})
            continue
        msgs = sorted((m for m in msgs if m.get("createdAt")), key=lambda m: m["createdAt"])
        janela = [m for m in msgs if ini <= ler_iso(m["createdAt"]) < fim]
        do_contato = [m for m in janela if m.get("sender") == "CONTACT" and m.get("contentType") != "SYSTEM"]
        if not do_contato:
            conta["sem mensagem da pessoa"] += 1
            continue
        try:
            etiquetas = etiquetas_do_contato(zaia, tel)
        except Exception:
            etiquetas = []
        deseja, da_annie = o_que_deseja(do_contato, janela)
        # a fala da pessoa vale antes da do escritório: a pergunta do fechador "extrato do banco ou do INSS" fez de
        # uma festa de formatura (07/12) um lead de Previdenciário
        fala = " ".join(m.get("content") or "" for m in do_contato)
        escritorio = " ".join(m.get("content") or "" for m in janela if m.get("sender") != "CONTACT")
        tipo_ = tipo(tel, etiquetas, clientes, conv, agora)
        area_ = area(nome, " ".join(etiquetas), fala, escritorio)
        resp, pela_area = responsavel(nome, etiquetas, tipo_, (a.get("contact") or {}).get("id"), tarefas, msgs,
                                      area_, agora)
        itens.append({
            "nome": nome, "final": tel[-4:], "tipo": tipo_, "area": area_, "deseja": deseja,
            "situacao": situacao(janela, tel in briefings, agora),
            "quando": ler_iso(do_contato[-1]["createdAt"]),
            "responsavel": resp["curto"] if resp else None, "pela_area": pela_area,
        })
    return itens, conta


ORDEM = {"lead": 0, "cliente": 1, "contato antigo": 2, "parte contrária": 3}
ORDEM_RESP = [despachante.DANIELLE["curto"], despachante.FERNANDA["curto"], despachante.LUCAS["curto"], "Thalyta"]


def linha(it):
    quem = it["tipo"] + (f" de {it['area']}" if it["area"] else "")
    deseja = it["deseja"][:1].upper() + it["deseja"][1:]
    pela_area = " Indicado pela área." if it.get("pela_area") else ""
    return (f"• *{it['nome']}*, {quem} (final {it['final']}). {deseja}. "
            f"{it['situacao'][:1].upper()}{it['situacao'][1:]}.{pela_area}")


def hora(t):
    t = t.astimezone(BRT)
    return f"{t.hour}h" if not t.minute else f"{t.hour}h{t.minute:02d}"


def montar(itens, ini, fim):
    itens = sorted(itens, key=lambda i: (ORDEM.get(i["tipo"], 9), i["quando"]))
    ini_b, fim_b = ini.astimezone(BRT), fim.astimezone(BRT)
    periodo = (f"entre {hora(ini)} e {hora(fim)}" if ini_b.date() == fim_b.date()
               else f"de {ini_b:%d/%m} {hora(ini)} até {hora(fim)} de hoje")
    n = len(itens)
    leads = sum(1 for i in itens if i["tipo"] == "lead")
    clientes = sum(1 for i in itens if i["tipo"] == "cliente")
    cab = (f"📋 *Contatos na Za.Ia {periodo}*\n{n} pessoa(s) escreveram, {leads} lead(s) e {clientes} cliente(s). "
           f"Quem ainda não foi atendido precisa de retorno da equipe.\n")
    # um bloco por responsável, para cada um ver na hora o que é seu (pedido de 30/11)
    ordem = {r: k for k, r in enumerate(ORDEM_RESP)}
    itens = sorted(itens[:MAX_LINHAS], key=lambda i: (ordem.get(i["responsavel"], 9) if i["responsavel"] else 10,
                                                     ORDEM.get(i["tipo"], 9), i["quando"]))
    corpo, atual = [], object()
    for i in itens:
        if i["responsavel"] != atual:
            atual = i["responsavel"]
            qtd = sum(1 for j in itens if j["responsavel"] == atual)
            corpo.append(f"\n*Para {atual or 'definir quem responde'}* ({qtd})")
        corpo.append(linha(i))
    if n > MAX_LINHAS:
        corpo.append(f"\nE mais {n - MAX_LINHAS} contato(s), ver na Za.Ia.")
    return cab + "\n".join(corpo)


# ---------------------------------------------------------------- estado (só o horário)

def arquivo_estado():
    pasta = os.environ.get("ESTADO_DIR") or os.path.expanduser("~/despachante/estado")
    os.makedirs(pasta, exist_ok=True)
    return os.path.join(pasta, "contatos_rodada.json")


def ler_estado():
    try:
        with open(arquivo_estado(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def gravar_estado(ate):
    with open(arquivo_estado(), "w", encoding="utf-8") as f:
        json.dump({"ate": iso(ate)}, f)


def inicio_da_janela(estado, agora, desde=None):
    if desde:
        return desde
    ate = estado.get("ate")
    ini = ler_iso(ate) if ate else agora - JANELA_PADRAO
    return max(ini, agora - JANELA_MAX)


def no_horario(agora):
    t = agora.astimezone(BRT)
    return t.weekday() in DIAS_UTEIS and HORA_INI <= t.hour <= HORA_FIM


def rodada(zaia, agora, ini, enviar=True, clientes=None, tarefas=None):
    clientes = clientes_da_planilha() if clientes is None else clientes
    briefings = briefings_no_grupo(zaia, ini)
    tarefas = tarefas_abertas(zaia) if tarefas is None else tarefas
    itens, conta = contatos(zaia, ini, agora, agora, clientes, briefings, tarefas)
    _log(f"janela {iso(ini)} a {iso(agora)}: {len(itens)} contato(s) "
         f"({sum(1 for i in itens if i['tipo'] == 'lead')} lead(s), "
         f"{sum(1 for i in itens if i['tipo'] == 'cliente')} cliente(s)); fora {conta['equipe/grupo']}; "
         f"só Annie/equipe {conta['sem mensagem da pessoa']}; não lidas {conta['erro']}")
    if not itens:
        return None
    texto = montar(itens, ini, agora)
    if enviar:
        _z(zaia, "enviar_mensagem_grupo", assinatura="ia", grupoId=GRUPO, texto=texto)
        _log("resumo enviado ao grupo Firma 2026")
    return texto


def main(argv):
    simular, forcar = "--simular" in argv, "--forcar" in argv
    desde = None
    if "--desde" in argv:
        desde = datetime.fromisoformat(argv[argv.index("--desde") + 1])
        desde = desde if desde.tzinfo else desde.replace(tzinfo=BRT)
    agora = datetime.now(timezone.utc).replace(microsecond=0)
    if not (forcar or simular or no_horario(agora)):
        _log("fora do horário (dias úteis, 8h às 20h); nada a fazer")
        return
    despachante.TETO_ZAIA["leitura"] = TETO_LEITURAS
    zaia = despachante.MCP(despachante.ZAIA_URL, os.environ.get("ZAIA_TOKEN"), "Za.Ia")
    estado = ler_estado()
    ini = inicio_da_janela(estado, agora, desde)
    try:
        texto = rodada(zaia, agora, ini, enviar=not simular)
    except Exception as e:
        _log(f"falhou: {type(e).__name__}: {str(e)[:150]}")
        marca = f"{agora.astimezone(BRT):%d/%m}"
        if not simular and not despachante.ja_avisou_lucas(zaia, ("CONTATOS DA ZA.IA", marca)):
            despachante.avisar_lucas(zaia, f"🛠️ *CONTATOS DA ZA.IA {marca}, rodada não enviada*\n"
                                     f"{type(e).__name__}: {str(e)[:200]}\nA próxima rodada cobre o período.")
        raise
    if simular:
        previa = os.path.join(os.path.dirname(arquivo_estado()), "contatos_previa.txt")
        with open(previa, "w", encoding="utf-8") as f:
            f.write(texto or "(nenhum contato novo, nada seria enviado)")
        _log(f"simulação: prévia gravada na pasta de estado ({'com' if texto else 'sem'} envio)")
        return
    gravar_estado(agora)


if __name__ == "__main__":
    main(sys.argv[1:])
