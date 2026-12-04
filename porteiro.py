"""Porteiro — só acorda o Claude quando chega pedido novo de advogado.

Roda dentro do plantão do despachante. A cada 2 minutos olha, sem IA:
- o privado de cada advogado com o escritório (só a hora da última mensagem;
  baixa a conversa apenas se ela mudou);
- os grupos "Firma 2026" e "AUTOMAÇÃO Firma" (só as mensagens mais recentes).

Se houver mensagem nova de advogado que a secretaria sem IA não resolve
(pedido em texto livre, OK S3, EDITAR R2, comprovante...), grava a hora do
pedido no arquivo sinal.json (ramo "sinal"). As rotinas do Claude (Secretário
geral e Respostas pelo grupo) leem esse arquivo no primeiro passo e encerram na
hora quando não há pedido novo, o que faz a rodada vazia quase não gastar.

O aviso não leva nenhum dado de cliente. O log não leva nome nem telefone.
"""

import json
import os
import re
import unicodedata
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

BRT = timezone(timedelta(hours=-3))
INTERVALO = timedelta(minutes=2)
ESPERA_ENTRE_CHAMADAS = timedelta(minutes=5)   # uma rodada do Claude leva 1 a 3 minutos
GRUPOS = ["claude-grupo-1", "claude-grupo-17"]
LUCAS_TEL = "5524992432455"  # falhas e pendências do financeiro vão ao privado dele (12/11)
PRIVADOS = {"5594992048054": "danielle", "5594991742534": "fernanda", "5524992432455": "lucas"}
RAMO_SINAL, ARQUIVO_SINAL = "sinal", "sinal.json"
GRUPO_FINANCEIRO = "claude-grupo-18"     # "Financeiro Escritório" (os 3 advogados): pedidos e aprovações F
ARQUIVO_FINANCEIRO = "financeiro.json"   # sinal só da rotina financeira (conversa ali não acorda Secretário/Respostas)
GRUPOS_DESPESAS = [GRUPO_FINANCEIRO, "claude-grupo-17"]  # o 17 fica enquanto houver F antigo aprovado lá
ARQUIVO_DESPESAS = "despesas.json"          # despesas/repasses aprovados ainda não lançados (só códigos)
INTERVALO_DESPESAS = timedelta(minutes=5)
JANELA_DESPESAS = timedelta(days=7)
# "✅ F7 despesa aprovada por Dr. Lucas" / "✅ F7 repasse aprovado por ..." (rotina financeira)
RE_DESP_APROVADA = re.compile(r"✅\s*\*?F(\d+)\*?\s+(?:despesa|repasse|lan[cç]amento)\b[^\n]{0,40}?aprovad", re.I)
# "🧾 F7 de 19/10 lançada no EasyJur" (lançamento noturno pelo Chrome)
RE_DESP_LANCADA = re.compile(r"🧾\s*\*?F(\d+)\*?\s+de\s+(\d{2})/(\d{2})", re.I)
# "💸 *DESPESA F4*", "💰 *LANÇAMENTO F2*", "💰 *BAIXA F7*", "💸 *REPASSE/DESPESA F8*" (rascunhos da rotina financeira)
RE_RASCUNHO = re.compile(r"(?:💸|💰)\s*\*(?:DESPESA|LANÇAMENTO|LANCAMENTO|BAIXA|REPASSE/DESPESA)\s+F(\d+)\*", re.I)
RE_FAVORECIDO = re.compile(r"\b(?:Favorecido|Cliente):\s*([^\n(·]+)")
RE_FALTA = re.compile(r"⚠️\s*falta\s+([^:(\n]+)")
# Aviso da manhã no grupo do financeiro (dias úteis, a partir das 8h): aprovado e não lançado, rascunho parado.
AVISO_PENDENCIAS = "⏰ *Pendências do financeiro"
HORA_AVISO, HORA_AVISO_FIM = 7, 12   # 7h: entra na mensagem única das 8h15 (matinal.py, 03/12)
ESPERA_RASCUNHO = timedelta(hours=2)    # rascunho mais novo que isto ainda está na conversa
RE_ASSINATURA = re.compile(r"^\s*\*[^*\n]{1,40}\*\s*:[ \t]*\n?")
# As rotinas leem: https://raw.githubusercontent.com/estevesadvocaciapbs-rgb/despachante-funil/sinal/sinal.json

# Em grupo, só vale como pedido o que fala com o sistema (mesma regra do Secretário geral).
RE_PEDIDO_GRUPO = re.compile(
    r"\b(ok|editar|nao)\s*[rsef]\s*\d|\b(assistente|automacao|annie|claude|ia|escritorio)\b|"
    # mensagem programada ao cliente em qualquer ponto da frase ("Quero agendar uma mensagem para a Ana...")
    r"\b(agend|program|envi|mand)\w*\s+(uma\s+|a\s+)?(mensagem|msg)\b|"
    # verbo de ordem no começo da mensagem, de uma linha ou logo depois de um cumprimento ("Bom dia, insira...")
    r"(?:^|[\n.!?,;:]\s*)(agende|agenda|agendar|marque|marca|marcar|remarque|remarca|cancele|cancela|crie|cria|"
    r"criar|anote|anota|bloqueie|desbloqueie|encerre|encerra|lembre|coloque|coloca|ponha|poe|bote|bota|confira|"
    r"responda|responde|gere|faz|faca|lance|lanca|lancar|cadastre|cadastra|cadastrar|registre|registra|"
    r"insira|insere|inserir|inclua|inclui|incluir|adicione|adiciona|mande|manda|envie|envia|avise|avisa|"
    r"informe|informa|confirme|confirma|verifique|verifica|separe|providencie|atualize|atualiza|altere|altera|"
    r"mude|muda|troque|troca|desmarque|desmarca|transfira|encaminhe|encaminha|"
    r"de baixa|dar baixa|da baixa|por favor)\b")

# Pedido de financeiro no PRIVADO (caso Kevin, 12/11): o Secretário geral deixa para a rotina financeira, e
# nada acordava a rotina financeira pelo privado. Agora o pedido no privado acorda SÓ a rotina financeira (que lê
# os privados e o grupo "Financeiro Escritório"); dúvida ou falha dela vai para o privado do Dr. Lucas.
RE_FIN_TERMO = re.compile(r"\b(aba financeir\w*|financeiro|receitas?|despesas?|repasses?|honorarios?|alvaras?|rpv|"
                          r"lancamentos? financeir\w*)\b")
RE_FIN_VERBO = re.compile(r"\b(lanc\w*|cadastr\w*|registr\w*|inclu\w*|insir\w*|insere|coloqu\w*|coloca\w*|faca|"
                          r"baix\w*|repass\w*)\b")


def pedido_financeiro(texto):
    t = norm(texto)
    if not t or re.match(r"^\s*\*?v\d", t) or re.search(r"\btarefa\b|\bagenda\b|\breuniao\b", t):
        return False  # resposta V do revalidador, ou pedido de agenda/tarefa (do Secretário geral)
    if re.match(r"^\s*\*?(ok|editar|nao)\s*f\s*\d", t):
        return True  # resposta a rascunho F mandada no privado: é da rotina financeira
    return bool(RE_FIN_TERMO.search(t) and RE_FIN_VERBO.search(t))


_estado = {"ultima": None, "desde": None, "visto": {}, "chamado_em": None, "pendente": False,
           "fin_chamado_em": None, "fin_pendente": False, "despesas_em": None, "despesas": None,
           "aviso_fin": None, "lembrados": set()}


def _log(msg):
    print(f"[{datetime.now(BRT):%d/%m %H:%M:%S}] porteiro: {msg}", flush=True)


def norm(t):
    t = unicodedata.normalize("NFD", t or "")
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower().strip()


def ler_iso(t):
    return datetime.fromisoformat(t.replace("Z", "+00:00"))


def e_advogado_em_grupo(m):
    if m.get("sender") == "CONTACT":
        return any(n in norm(m.get("senderName")) for n in ("danielle", "fernanda", "lucas"))
    if m.get("sender") == "USER":
        return bool(re.match(r"^\*dra?\.?\s*(danielle|fernanda|lucas)", norm(m.get("content"))))
    return False


def resolvido_pelo_codigo(texto, quem):
    """True se a mensagem inteira é comando que a secretaria sem IA executa."""
    import secretaria
    linhas = [l for l in (texto or "").splitlines() if l.strip()]
    if not linhas:
        return True
    import pauta
    if pauta.ler_resposta(texto) is not None:
        return True  # "PAUTA ..." / "HORÁRIO 9h30": resposta ao pedido de pauta de quinta, o código anota (29/10)
    import pasta_cliente
    if all(pasta_cliente.RE_RESPOSTA.match(norm(l)) for l in linhas):
        return True  # "PASTA D3" / "NÃO PASTA D3": arquivos do cliente no Drive, o código faz sozinho (12/11)
    if all(re.match(r"^\s*\*?(ok|reuniao|nao)\s*v?\s*\d{4}\*?\.?\s*$", norm(l)) for l in linhas):
        return True  # "OK 1234": decisão do parecer do fechador, o código faz sozinho (28/11)
    import alma
    if all(alma.RE_APRENDE.match(norm(l)) for l in linhas):
        return True  # "APRENDE 2": sugestão da alma vira FAQ da Annie, o código faz sozinho (28/11)
    if re.match(r"^\s*\*?teste\s+fechador\b", norm(linhas[0])):
        return True  # "TESTE FECHADOR": o fechador começa o teste com o Dr. Lucas (28/11)
    cmds = secretaria.linhas_de_comando(texto)
    if sum(l.count("\n") + 1 for l, _ in cmds) == len(linhas):  # toda linha é comando (ou texto de CLIENTE 2:)
        # no privado do Dr. Lucas a secretaria só executa CLIENTE; o resto (AGENDAR...) é do Secretário com IA
        if quem != "lucas" or all(c[0].startswith("CLIENTE") or c[0] == "NAO_DOC" for _, c in cmds):  # NÃO D7 (03/12)
            return True
    if all(re.match(r"^\s*\*?(gravar|oferecer)\b", l, re.I) for l in linhas):
        return True  # "GRAVAR Fulano 19/10 13h" / "OFERECER Fulano 28/10 19h": o despachante faz sozinho
    if quem == "lucas" and secretaria.ordens_lucas(texto):
        return True
    return False


def em_teste_do_fechador(m, quem):
    if quem != "lucas":
        return False
    import sys
    fechador = sys.modules.get("fechador")
    d = sys.modules.get("despachante") or sys.modules.get("__main__")
    return bool(fechador and d and hasattr(d, "ler_iso") and fechador.no_teste(m.get("createdAt"), d))


def pedido_no_privado(m, quem):
    if m.get("sender") != "CONTACT":
        return False
    if em_teste_do_fechador(m, quem):
        return False  # resposta do Dr. Lucas no teste do fechador, não pedido ao Secretário
    tipo = m.get("contentType")
    if tipo in ("IMAGE", "DOCUMENT", "PTT", "AUDIO"):
        return True  # comprovante, documento ou áudio transcrito: precisa de IA
    if pedido_financeiro(m.get("content")):
        return False  # acorda só a rotina financeira (rodada)
    if quem == "lucas" and comando_em_alta(m.get("content")):
        return False  # resposta ao Em alta da sexta: vai para em_alta.json (rodada), não acorda o Secretário
    return not resolvido_pelo_codigo(m.get("content"), quem)


def _resposta_revisao(m, msgs, quem, agora):
    """Resposta da Dra. Danielle a um "📚 Bloco" do montador: vai para revisao_blocos.json, não acorda IA (D60)."""
    if quem != "danielle":
        return False
    try:
        import revisao_blocos
        return revisao_blocos.e_resposta(m, msgs, agora)
    except Exception:
        return False


def pedido_no_grupo(m):
    if not e_advogado_em_grupo(m):
        return False
    t = norm(m.get("content"))
    return bool(RE_PEDIDO_GRUPO.search(t)) and not resolvido_pelo_codigo(m.get("content"), "")


def novos(msgs, desde, chave):
    """Mensagens depois do último instante já visto nesta chave (ou do início do plantão)."""
    corte = _estado["visto"].get(chave) or desde
    saida = [m for m in msgs if ler_iso(m["createdAt"]) > corte]
    if msgs:
        _estado["visto"][chave] = max(ler_iso(m["createdAt"]) for m in msgs)
    return saida


def _github(metodo, caminho, corpo=None):
    token, repo = os.environ.get("GH_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/{caminho}", method=metodo,
        data=json.dumps(corpo).encode() if corpo is not None else None,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "despachante-funil"})
    with urllib.request.urlopen(req, timeout=30) as r:
        bruto = r.read().decode()
        return json.loads(bruto) if bruto.strip() else {}


def chamar_claude():
    """Grava o sinal (só a hora do último pedido, sem nenhum dado) no ramo "sinal" do repositório.

    As rotinas do Claude leem esse arquivo no primeiro passo e encerram na hora se não
    houver pedido novo — assim uma rodada sem pedido quase não gasta nada.
    """
    agora = datetime.now(timezone.utc).replace(microsecond=0)
    conteudo = json.dumps({"ultimo_pedido": agora.isoformat().replace("+00:00", "Z")}) + "\n"
    return gravar_no_ramo(ARQUIVO_SINAL, conteudo, "sinal: pedido novo")


def avisar_financeiro():
    """Sinal só para a rotina financeira: mensagem nova de advogado no grupo do financeiro.
    Com o secretário com IA no ar (D54), o financeiro é dele: não acorda a rotina da nuvem."""
    try:
        import secretario_ia
        if secretario_ia.cuida_dos_privados():
            return True
    except Exception:
        pass
    agora = datetime.now(timezone.utc).replace(microsecond=0)
    conteudo = json.dumps({"ultimo_pedido": agora.isoformat().replace("+00:00", "Z")}) + "\n"
    return gravar_no_ramo(ARQUIVO_FINANCEIRO, conteudo, "sinal: pedido no grupo do financeiro")


ARQUIVO_POSREUNIAO = "posreuniao.json"   # sinal só da rotina pós-reunião (ela só roda inteira quando há novidade)
ESPERA_POSREUNIAO = timedelta(minutes=10)
_pos = {"gravado_em": None, "motivos": set()}


def avisar_posreuniao(motivo, agora=None):
    """Novidade para a pós-reunião (contrato enviado, arquivo de cliente, reunião concluída, lista de documentos,
    tarefa de revisão concluída). Grava só a hora e o tipo — nenhum dado de cliente. No máximo a cada 10 min."""
    agora = (agora or datetime.now(timezone.utc)).replace(microsecond=0)
    _pos["motivos"].add(motivo)
    if _pos["gravado_em"] and agora - _pos["gravado_em"] < ESPERA_POSREUNIAO:
        return False
    conteudo = json.dumps({"ultimo_evento": agora.isoformat().replace("+00:00", "Z"),
                           "motivos": sorted(_pos["motivos"])}) + "\n"
    if gravar_no_ramo(ARQUIVO_POSREUNIAO, conteudo, "sinal: novidade para a pós-reunião"):
        _pos.update(gravado_em=agora, motivos=set())
        _log(f"pós-reunião avisada ({motivo})")
        return True
    return False


# ---------------------------------------------------------------- autocorreção (pedido da usuária, 17/11/2026)
# O auditor manda "🛠️ *ERROS DA AUTOMAÇÃO" ao privado do Dr. Lucas. Em vez de a usuária repassar os erros, o
# porteiro grava a hora do relatório em autocorrecao.json (ramo "sinal") e a rotina "Autocorreção da automação"
# só trabalha quando esse arquivo muda. Ela responde com "🔧 *AUTOCORREÇÃO"; as linhas de "📌 Regras novas para o
# auditor" vão para regras-auditor.md (o auditor lê esse arquivo). O repositório é público: só regra genérica,
# sem nome, telefone ou caso de cliente.
ARQUIVO_AUTOCORRECAO, ARQUIVO_REGRAS = "autocorrecao.json", "regras-auditor.md"
MARCA_ERROS, MARCA_AUTOCORRECAO, MARCA_REGRAS = "ERROS DA AUTOMAÇÃO", "AUTOCORREÇÃO", "📌"
RAW_REGRAS = "https://raw.githubusercontent.com/{repo}/sinal/" + ARQUIVO_REGRAS


def avisar_autocorrecao(agora=None):
    agora = (agora or datetime.now(timezone.utc)).replace(microsecond=0)
    conteudo = json.dumps({"ultimo_erro": agora.isoformat().replace("+00:00", "Z")}) + "\n"
    return gravar_no_ramo(ARQUIVO_AUTOCORRECAO, conteudo, "sinal: relatório de erros novo")


def regras_da_mensagem(texto):
    """Linhas de regra depois de "📌 Regras novas para o auditor", limpas de qualquer dado de cliente."""
    linhas, dentro = [], False
    for l in (texto or "").splitlines():
        if MARCA_REGRAS in l:
            dentro = True
            continue
        if not dentro:
            continue
        if not l.strip() or re.match(r"^\s*(🔧|✅|🚫|🧑|⚠️|❌|👉)", l):
            break
        l = re.sub(r"\((caso|ex\.?:)[^)]*\)", "", l)          # "(caso Fulano)" sai
        if re.search(r"\d{8,}", l):                             # telefone: a linha inteira sai
            continue
        l = re.sub(r"^\s*[-•*]\s*", "", l).strip()
        if len(l) >= 15:
            linhas.append("- " + l)
    return linhas


def guardar_regras(linhas, agora=None):
    """Acrescenta as regras novas em regras-auditor.md (sem repetir)."""
    if not linhas:
        return False
    import base64
    try:
        atual = base64.b64decode(_github("GET", f"contents/{ARQUIVO_REGRAS}?ref={RAMO_SINAL}")["content"]).decode()
    except Exception:
        atual = ("# Regras do auditor aprendidas pela autocorreção\n"
                 "Valem como parte do prompt do auditor. Só regras genéricas, sem dado de cliente.\n")
    novas = [l for l in linhas if l not in atual]
    if not novas:
        return False
    dia = (agora or datetime.now(timezone.utc)).astimezone(BRT).strftime("%d/%m/%Y")
    conteudo = atual.rstrip("\n") + f"\n\n## {dia}\n" + "\n".join(novas) + "\n"
    return gravar_no_ramo(ARQUIVO_REGRAS, conteudo, "regras do auditor: autocorreção")


def olhar_autocorrecao(msgs, agora):
    """msgs: mensagens novas do privado do Dr. Lucas."""
    textos = [m.get("content") or "" for m in msgs]
    if any(MARCA_ERROS in t for t in textos):
        if avisar_autocorrecao(agora):
            _log("relatório de erros novo: autocorreção avisada")
    for t in textos:
        if MARCA_AUTOCORRECAO in t and MARCA_REGRAS in t and guardar_regras(regras_da_mensagem(t), agora):
            _log("regras novas do auditor gravadas")


# ---------------------------------------------------------------- Em alta da sexta (pedido do Dr. Lucas, 27/11/2026)
# Desde 03/12/2026 a rotina na nuvem "Em alta da sexta, pergunta" (segunda 8h20) pesquisa o tema e pergunta no
# privado dele se pode produzir (antes era a tarefa local "em-alta-da-sexta"). Ele responde começando por "EA"
# (EA SIM, EA SIM AGENDA, EA RESERVA, EA GRAVO, EA AJUSTE ..., EA NÃO). O porteiro grava só o código da resposta e a hora em em_alta.json (ramo "sinal"); a rotina na nuvem
# "Em alta da sexta, produção" (de hora em hora) lê esse arquivo e o texto inteiro pela Za.Ia. Nenhum texto dele
# vai ao repositório.
ARQUIVO_EM_ALTA = "em_alta.json"
RE_EM_ALTA = re.compile(r"^\s*\*?ea\b[\s:.,;!*-]*(.*)$", re.S)
DESCRICAO_EM_ALTA = {
    "AGENDA": "produzir o post (o agendamento no Instagram fica com você)", "SIM": "produzir e mandar a prévia aqui",
    "RESERVA": "trocar pelo tema reserva", "GRAVO": "mandar o roteiro para você gravar",
    "AJUSTE": "ajustar o post", "NAO": "sem post nesta sexta", "PEDIDO": "ler o seu pedido",
}


def comando_em_alta(texto):
    """Código da resposta do Dr. Lucas ao Em alta, ou None se a mensagem não começa com EA."""
    m = RE_EM_ALTA.match(norm(_sem_assinatura(texto)))
    if not m:
        return None
    resto = m.group(1)
    if re.match(r"(nao|n)\b", resto):
        return "NAO"
    for padrao, cmd in ((r"\bagend|\bprogram", "AGENDA"), (r"\breserva|\boutro tema", "RESERVA"),
                        (r"\bgrav", "GRAVO"), (r"\bajust|\bmud|\btroc|\bcorrig", "AJUSTE"),
                        (r"\bsim\b|\bok\b|\bpode\b|\bautoriz|\baprov", "SIM")):
        if re.search(padrao, resto):
            return cmd
    return "PEDIDO"


JANELA_EM_ALTA = timedelta(hours=3)  # resposta mandada na troca de plantão (ou pouco antes) não se perde


def _ultima_em_alta():
    """Hora da última resposta EA já gravada (lida uma vez por plantão do em_alta.json)."""
    if _estado.get("ea_ultima") is None:
        import base64
        try:
            r = json.loads(base64.b64decode(_github("GET", f"contents/{ARQUIVO_EM_ALTA}?ref={RAMO_SINAL}")["content"]))
            _estado["ea_ultima"] = ler_iso(r["resposta_em"])
        except urllib.error.HTTPError as e:
            if e.code != 404:
                return None  # não deu para ler: não grava nada nesta volta (evita repetir resposta antiga)
            _estado["ea_ultima"] = datetime(2000, 1, 1, tzinfo=timezone.utc)
        except Exception:
            return None
    return _estado["ea_ultima"]


def olhar_em_alta(zaia, msgs, agora):
    """msgs: mensagens do privado do Dr. Lucas (das últimas 3 h). Grava o sinal e confirma o recebimento a ele."""
    for m in sorted(msgs, key=lambda m: m["createdAt"]):
        if m.get("sender") != "CONTACT":
            continue
        ultima = _ultima_em_alta()
        if ultima is None or ler_iso(m["createdAt"]) <= ultima:
            continue
        cmd = comando_em_alta(m.get("content"))
        if not cmd:
            continue
        conteudo = json.dumps({"resposta_em": m["createdAt"], "comando": cmd, "msg_id": m.get("id")}) + "\n"
        if not gravar_no_ramo(ARQUIVO_EM_ALTA, conteudo, f"em alta: resposta {cmd}"):
            continue
        _estado["ea_ultima"] = ler_iso(m["createdAt"])
        _log(f"em alta: resposta {cmd} gravada")
        try:
            zaia.chamar("enviar_mensagem", assinatura="ia", numero=LUCAS_TEL,
                        texto=f"🤖 Recebido: {DESCRICAO_EM_ALTA[cmd]}. A rotina na nuvem assume em até 1 hora "
                              "(dias úteis, das 8h às 20h).")
        except Exception as erro:
            _log(f"em alta: confirmação não enviada: {type(erro).__name__}")


RE_DOCUMENTOS_GRUPO = re.compile(r"^\s*\*?documentos\b|documentacao (encerrada|fechada|completa)|documentos completos")


def gravar_no_ramo(arquivo, conteudo, mensagem):
    """Grava um arquivo pequeno (sem dados de cliente) no ramo "sinal" do repositório."""
    import base64
    if not os.environ.get("GH_TOKEN") or not os.environ.get("GITHUB_REPOSITORY"):
        _log("sem GH_TOKEN/GITHUB_REPOSITORY: não dá para gravar o sinal daqui")
        return False
    try:
        try:
            atual = _github("GET", f"contents/{arquivo}?ref={RAMO_SINAL}")
            sha = atual.get("sha")
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            sha = None
            try:  # primeiro uso: cria o ramo "sinal" a partir do main
                base = _github("GET", "git/ref/heads/main")["object"]["sha"]
                _github("POST", "git/refs", {"ref": f"refs/heads/{RAMO_SINAL}", "sha": base})
            except urllib.error.HTTPError as e2:
                if e2.code != 422:  # 422 = o ramo já existe
                    raise
        corpo = {"message": mensagem, "branch": RAMO_SINAL,
                 "content": base64.b64encode(conteudo.encode()).decode()}
        if sha:
            corpo["sha"] = sha
        _github("PUT", f"contents/{arquivo}", corpo)
        return True
    except urllib.error.HTTPError as e:
        _log(f"GitHub recusou o sinal: HTTP {e.code}")
        return False
    except Exception as erro:
        _log(f"sinal não gravado: {type(erro).__name__}")
        return False


def despesas_pendentes(msgs, agora):
    """Códigos "F7 de 19/10" com despesa/repasse aprovado e ainda sem "🧾 ... lançada"."""
    aprovadas, lancadas = {}, set()
    for m in msgs:
        texto = m.get("content") or ""
        quando = ler_iso(m["createdAt"])
        if agora - quando > JANELA_DESPESAS:
            continue
        dia = quando.astimezone(BRT).strftime("%d/%m")
        for n in RE_DESP_APROVADA.findall(texto):
            aprovadas[f"F{int(n)} de {dia}"] = True
        for n, d, mes in RE_DESP_LANCADA.findall(texto):
            lancadas.add(f"F{int(n)} de {d}/{mes}")
    return sorted(k for k in aprovadas if k not in lancadas)


def _sem_assinatura(texto):
    return RE_ASSINATURA.sub("", texto or "", count=1)


def _quem(texto):
    m = RE_FAVORECIDO.search(texto)
    return m.group(1).strip(" *") if m else ""


ROBO_SEM_SINAL = timedelta(hours=24)


RE_PEDIDO_DE = re.compile(r"Pedido de:\s*\*?([^\n(·*]+)")
LEMBRETE = "⏰ *Falta sua resposta no financeiro"
HORA_LEMBRETE, HORA_LEMBRETE_FIM = 8, 20
# Quem pediu -> privado (13/11): o lembrete do rascunho parado vai a quem pediu, não ao Dr. Lucas.
TEL_ADVOGADO = {"danielle": "5594992048054", "dani": "5594992048054", "fernanda": "5594991742534",
                "lucas": LUCAS_TEL}


def tel_de_quem_pediu(texto):
    m = RE_PEDIDO_DE.search(texto or "")
    nome = norm(m.group(1)) if m else ""
    for chave, tel in TEL_ADVOGADO.items():
        if re.search(rf"\b{chave}\b", nome):
            return tel
    return LUCAS_TEL  # comprovante de cliente ou pedido sem advogado identificado: o financeiro é do Dr. Lucas


def pendencias_financeiro(msgs, agora):
    """[(chave, linha)] — ver pendencias_detalhadas."""
    return [(c, l) for c, l, _, _ in pendencias_detalhadas(msgs, agora)]


def pendencias_detalhadas(msgs, agora):
    """[(chave, linha, tipo, telefone de quem pediu)] do que está parado no financeiro: despesa aprovada que
    nenhum lançamento confirmou (sem "🧾") e rascunho F sem resposta de advogado nem decisão (✅/⏭️/🧾) há mais
    de 2 h. tipo: "falha" (robô sem sinal), "fila" (aprovada, entra no próximo lançamento), "dado" (rascunho
    com ⟨ ⟩: não dá para aprovar sem o dado) e "confirmacao" (rascunho completo esperando OK/EDITAR/NÃO)."""
    msgs = sorted((m for m in msgs if agora - ler_iso(m["createdAt"]) <= JANELA_DESPESAS),
                  key=lambda m: m["createdAt"])
    itens = []
    aprov = {}
    for m in msgs:
        for n in RE_DESP_APROVADA.findall(m.get("content") or ""):
            aprov[f"F{int(n)} de {ler_iso(m['createdAt']).astimezone(BRT):%d/%m}"] = m
    local = agora.astimezone(BRT)
    ultimas_22h = local.replace(hour=22, minute=0, second=0, microsecond=0)
    if ultimas_22h > local:
        ultimas_22h -= timedelta(days=1)
    for chave in despesas_pendentes(msgs, agora):
        m = aprov.get(chave)
        if not m:
            continue
        quem = _quem(m.get("content") or "")
        if ler_iso(m["createdAt"]) < ultimas_22h:
            # Autocorreção (05/11): o robô do EasyJur tenta de hora em hora e, se não conseguir em 3 rodadas,
            # avisa aqui o motivo. Repetir na lista só seria ruído; o porteiro só fala se o robô sumiu
            # (sem sinal há 1 dia: PC do escritório desligado ou sem internet).
            if any(f"⚠️ {chave} NÃO lançada" in (x.get("content") or "") for x in msgs):
                continue
            if agora - ler_iso(m["createdAt"]) < ROBO_SEM_SINAL:
                continue
            if any("Robô do EasyJur" in (x.get("content") or "") and agora - ler_iso(x["createdAt"]) < ROBO_SEM_SINAL
                   for x in msgs):
                continue
            estado, tipo = ("⚠️ aprovada e *ainda não lançada* (já devia ter entrado) e o robô do EasyJur não deu "
                            "sinal há 1 dia → 👉 confira se o computador do escritório está ligado e com internet"), "falha"
        else:
            estado, tipo = "aprovada, *ainda não lançada*: entra no próximo lançamento automático (8h30)", "fila"
        itens.append((chave, f"• *{chave}*{' — ' + quem if quem else ''}: {estado}", tipo,
                      tel_de_quem_pediu(m.get("content"))))
    ultimo = {}
    for i, m in enumerate(msgs):  # o rascunho mais recente de cada F (o "✏️ atualizado" substitui o anterior)
        if m.get("sender") == "CONTACT":
            continue
        for n in RE_RASCUNHO.findall(m.get("content") or ""):
            ultimo[(int(n), f"{ler_iso(m['createdAt']).astimezone(BRT):%d/%m}")] = i
    for (n, dia), i in sorted(ultimo.items(), key=lambda kv: kv[1]):
        m, chave = msgs[i], f"F{n} de {dia}"
        if agora - ler_iso(m["createdAt"]) < ESPERA_RASCUNHO or any(it[0] == chave for it in itens):
            continue
        fechou = re.compile(rf"(?:✅|⏭️|🧾)\s*\*?F{n}\b", re.I)
        respondeu = re.compile(rf"\b(?:ok|editar|nao|não)\s*f\s*{n}\b", re.I)
        if any(fechou.search(x.get("content") or "") if x.get("sender") != "CONTACT"
               else respondeu.search(norm(x.get("content")) or "") for x in msgs[i + 1:]):
            continue
        texto = m.get("content") or ""
        quem = _quem(texto)
        if "⟨ ⟩" in texto:
            falta = RE_FALTA.search(texto)
            estado, tipo = (f"falta um dado ({falta.group(1).strip() if falta else 'campo em branco'}): me diga qual é"
                            ), "dado"
        else:
            estado, tipo = "esperando o seu ok: posso lançar?", "confirmacao"
        itens.append((chave, f"• *{chave}*{' — ' + quem if quem else ''}: {estado}", tipo, tel_de_quem_pediu(texto)))
    return itens


def _privado(zaia, tel):
    conv = (zaia.chamar("buscar_conversa_por_telefone", telefone=tel) or {}).get("conversa")
    return (zaia.chamar("ler_conversa", conversaId=conv["id"]) or {}).get("messages", []) if conv else []


def lembrar_pedintes(zaia, msgs, agora):
    """Rascunho F parado há mais de 2 h no grupo: lembra QUEM PEDIU, no privado dele, uma vez por F (13/11).

    Regra da usuária (13/11): a confirmação continua no grupo Financeiro; quem pediu recebe no privado o que
    falta para finalizar. O Dr. Lucas só recebe cópia do que não dá para aprovar (falta dado) — falhas vão a ele
    pela lista da manhã e pelo robô."""
    local = agora.astimezone(BRT)
    if not HORA_LEMBRETE <= local.hour < HORA_LEMBRETE_FIM:
        return
    por_tel = {}
    for chave, linha, tipo, tel in pendencias_detalhadas(msgs, agora):
        if tipo not in ("dado", "confirmacao") or chave in _estado["lembrados"]:
            continue
        por_tel.setdefault(tel, []).append((chave, linha))
        if tipo == "dado" and tel != LUCAS_TEL:
            por_tel.setdefault(LUCAS_TEL, []).append((chave, linha + " _(cópia: não dá para aprovar sem o dado)_"))
    for tel, itens in por_tel.items():
        try:
            priv = _privado(zaia, tel)
        except Exception as erro:
            _log(f"lembrete do financeiro: privado não lido ({type(erro).__name__})")
            continue
        ja = [c for c, _ in itens if any(m.get("sender") != "CONTACT" and LEMBRETE in (m.get("content") or "")
                                         and f"*{c}*" in (m.get("content") or "") for m in priv)]
        novos_itens = [(c, l) for c, l in itens if c not in ja]
        _estado["lembrados"].update(ja)
        if not novos_itens:
            continue
        texto = (f"{LEMBRETE}*\n" + "\n".join(l for _, l in novos_itens)
                 + "\n_O resumo está no grupo Financeiro Escritório. Responda aqui mesmo, do seu jeito: \"pode lançar\", "
                 "\"não precisa\" ou o que mudar._")
        try:
            zaia.chamar("enviar_mensagem", assinatura="ia", numero=tel, texto=texto)
            _estado["lembrados"].update(c for c, _ in novos_itens)
            _log(f"lembrete do financeiro: {len(novos_itens)} item(ns) a quem pediu")
        except Exception as erro:
            _log(f"lembrete do financeiro não enviado: {type(erro).__name__}")


def avisar_pendencias(zaia, msgs, agora):
    """Uma vez por dia útil, a partir das 8h, lista no PRIVADO do Dr. Lucas as FALHAS do financeiro.

    Regra da usuária (12/11, ajustada em 13/11): só falha e o que não dá para lançar vão ao Dr. Lucas; rascunho
    esperando confirmação fica no grupo e quem pediu é lembrado no privado (lembrar_pedintes)."""
    local = agora.astimezone(BRT)
    hoje = local.date()
    if local.weekday() >= 5 or not HORA_AVISO <= local.hour < HORA_AVISO_FIM or _estado["aviso_fin"] == hoje:
        return
    cab = f"{AVISO_PENDENCIAS} — {local:%d/%m}*"
    try:
        conv = (zaia.chamar("buscar_conversa_por_telefone", telefone=LUCAS_TEL) or {}).get("conversa")
        priv = (zaia.chamar("ler_conversa", conversaId=conv["id"]) or {}).get("messages", []) if conv else []
    except Exception as erro:
        _log(f"privado do Dr. Lucas não lido para as pendências: {type(erro).__name__}")
        return  # tenta de novo na próxima volta
    import matinal
    if any(m.get("sender") != "CONTACT" and _sem_assinatura(m.get("content")).startswith(cab)
           for m in matinal.expandir(priv) + msgs):
        _estado["aviso_fin"] = hoje
        return
    itens = [(c, l) for c, l, tipo, _ in pendencias_detalhadas(msgs, agora) if tipo == "falha"]
    _estado["aviso_fin"] = hoje
    if not itens:
        return
    texto = (cab + "\n" + "\n".join(linha for _, linha in itens)
             + "\n_O robô do EasyJur lança o que foi aprovado e confirma no grupo Financeiro com 🧾. Para resolver, "
             "me diga aqui o que fazer (ex.: \"esse pode cancelar\" ou \"o valor certo é 300\") ou ignore se já foi "
             "resolvido._")
    try:
        matinal.entregar(zaia, LUCAS_TEL, "Pendências do financeiro", texto, agora)
        _log(f"aviso de pendências do financeiro: {len(itens)} item(ns)")
    except Exception as erro:
        _estado["aviso_fin"] = None  # tenta de novo na próxima volta
        _log(f"aviso de pendências não enviado: {type(erro).__name__}")


def atualizar_despesas(zaia, agora):
    """A cada 5 min confere os grupos do financeiro e grava despesas.json só quando a lista muda."""
    if _estado["despesas_em"] and agora - _estado["despesas_em"] < INTERVALO_DESPESAS:
        return
    _estado["despesas_em"] = agora
    msgs = []
    try:
        for g in GRUPOS_DESPESAS:
            msgs += (zaia.chamar("ler_grupo", grupoId=g, limit=100) or {}).get("mensagens", [])
    except Exception as erro:
        _log(f"despesas: grupo não lido: {type(erro).__name__}")
        return
    avisar_pendencias(zaia, msgs, agora)
    lembrar_pedintes(zaia, msgs, agora)
    gravar_despesas(msgs, agora)


def gravar_despesas(msgs, agora):
    """Grava despesas.json (o robô só roda se houver pendência nele). O secretário chama na hora do "sim"."""
    pend = despesas_pendentes(msgs, agora)
    if pend == _estado["despesas"]:
        return True
    conteudo = json.dumps({"pendentes": pend, "atualizado": agora.replace(microsecond=0)
                           .isoformat().replace("+00:00", "Z")}, ensure_ascii=False) + "\n"
    if gravar_no_ramo(ARQUIVO_DESPESAS, conteudo, "despesas aprovadas a lançar"):
        _estado["despesas"] = pend
        _log(f"despesas a lançar: {len(pend)}")
        return True
    return False


def rodada(zaia, agora=None, contagem=None, conversas_lidas=None):
    """conversas_lidas: {telefone: msgs} já baixadas pela secretaria nesta rodada (evita baixar de novo)."""
    agora = agora or datetime.now(timezone.utc)
    contagem = contagem if contagem is not None else {}
    if _estado["desde"] is None:
        _estado["desde"] = agora  # começa a contar do início do plantão
    if _estado["ultima"] and agora - _estado["ultima"] < INTERVALO:
        return
    _estado["ultima"] = agora
    atualizar_despesas(zaia, agora)
    achou = 0
    import secretario_ia  # 03/12: texto e áudio dos privados ficam com o secretário com IA (tempo real)
    com_ia = secretario_ia.cuida_dos_privados()  # 02/12 (D54): o financeiro também (privados e grupo Financeiro)
    for tel, quem in PRIVADOS.items():
        try:
            msgs = (conversas_lidas or {}).get(tel)
            if msgs is None:
                conv = (zaia.chamar("buscar_conversa_por_telefone", telefone=tel) or {}).get("conversa") or {}
                ultima = conv.get("lastMessageAt")
                base = _estado["visto"].get("p" + tel) or (
                    _estado["desde"] - JANELA_EM_ALTA if tel == LUCAS_TEL else _estado["desde"])
                if not ultima or ler_iso(ultima) <= base:
                    continue
                msgs = (zaia.chamar("ler_conversa", conversaId=conv["id"]) or {}).get("messages", [])
            if quem == "danielle":  # 03/12 (D60): respostas dela à revisão dos blocos do montador → revisao_blocos.json
                try:
                    import revisao_blocos
                    revisao_blocos.olhar(msgs, agora, gravar_no_ramo, _log)
                except Exception as erro:
                    _log(f"revisão de blocos não gravada: {type(erro).__name__}")
            if tel == LUCAS_TEL:  # olha 3 h para trás: resposta EA mandada na troca de plantão não se perde
                olhar_em_alta(zaia, [m for m in msgs if ler_iso(m["createdAt"]) > agora - JANELA_EM_ALTA], agora)
            recentes = novos(msgs, _estado["desde"], "p" + tel)
            if tel == LUCAS_TEL and recentes:
                olhar_autocorrecao(recentes, agora)
            if not com_ia and any(m.get("sender") == "CONTACT" and pedido_financeiro(m.get("content"))
                                  for m in recentes):
                _estado["fin_pendente"] = True  # sem o secretário no ar: acorda a rotina financeira da nuvem
            achou += sum(1 for m in recentes if pedido_no_privado(m, quem)
                         and not (com_ia and secretario_ia.cuida(m)) and not _resposta_revisao(m, msgs, quem, agora))
        except Exception as erro:
            _log(f"privado ({quem}) não lido: {type(erro).__name__}")
    for g in GRUPOS:
        try:
            msgs = (zaia.chamar("ler_grupo", grupoId=g, limit=15) or {}).get("mensagens", [])
            recentes = novos(msgs, _estado["desde"], g)
            acorda = recentes
            if g == "claude-grupo-17" and com_ia:  # 03/12 (D61): texto livre ali é do secretário com IA;
                import automacao_ia                # só os códigos antigos (OK R3, NÃO E2...) acordam a nuvem
                acorda = [m for m in recentes if automacao_ia.RE_CODIGO_ANTIGO.search(norm(m.get("content")))]
            achou += sum(1 for m in acorda if pedido_no_grupo(m))
            if any(e_advogado_em_grupo(m) and RE_DOCUMENTOS_GRUPO.search(norm(_sem_assinatura(m.get("content"))))
                   for m in recentes):
                avisar_posreuniao("lista ou encerramento de documentos no grupo", agora)
        except Exception as erro:
            _log(f"grupo não lido: {type(erro).__name__}")
    try:  # grupo do financeiro: qualquer mensagem de advogado (pedido, comprovante, OK F3) acorda só o financeiro
        msgs = (zaia.chamar("ler_grupo", grupoId=GRUPO_FINANCEIRO, limit=15) or {}).get("mensagens", [])
        if any(e_advogado_em_grupo(m) for m in novos(msgs, _estado["desde"], GRUPO_FINANCEIRO)) and not com_ia:
            _estado["fin_pendente"] = True  # com o secretário no ar, o grupo do financeiro é dele (D54)
    except Exception as erro:
        _log(f"grupo do financeiro não lido: {type(erro).__name__}")
    if _estado["fin_pendente"] and not (_estado["fin_chamado_em"]
                                        and agora - _estado["fin_chamado_em"] < ESPERA_ENTRE_CHAMADAS):
        if avisar_financeiro():
            _estado.update(fin_chamado_em=agora, fin_pendente=False)
            contagem["financeiro_chamado"] = contagem.get("financeiro_chamado", 0) + 1
            _log("pedido no grupo do financeiro: rotina financeira chamada")
    if achou:
        _estado["pendente"] = True
    if not _estado["pendente"]:
        return
    if _estado["chamado_em"] and agora - _estado["chamado_em"] < ESPERA_ENTRE_CHAMADAS:
        return  # o Claude acabou de ser chamado; o pedido novo entra na próxima chamada
    if chamar_claude():
        _estado.update(chamado_em=agora, pendente=False)
        contagem["claude_chamado"] = contagem.get("claude_chamado", 0) + 1
        _log("pedido novo de advogado: Claude chamado")
