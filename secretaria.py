"""Secretaria sem IA — executa os comandos de formato fixo que os advogados mandam no WhatsApp.

Roda dentro do plantão do despachante, a cada 2 minutos. Não usa nenhuma IA.

1. COMANDOS DO RESUMO MATINAL (Dra. Fernanda e Dra. Danielle), em resposta à
   mensagem "*Bom dia, Dra. ...*" que traz os itens numerados com 🔖:
     LIDA 1 3 A2 · LIDA TODAS · MANTER 2 · PRAZO 2 13/10 [texto] ·
     TAREFA 4 05/10 texto · AGENDAR 10/10 14h assunto · MINHA AGENDA · AGENDA Lucas ·
     OK 2 · OK 1 3 · OK 2 161669 (cadastra o prazo pelo workflow sugerido na linha ⚙️ do item;
     o EasyJur calcula as datas a partir da data da publicação; modo oficial desde 28/11/2026)
2. APROVAÇÕES DO RELATÓRIO "📋 PENDÊNCIAS DR. LUCAS" (17h30):
     OK 2 · OK 1 3 · OK TODAS · EDITAR 2: texto · NÃO 2
3. AVISO AO CLIENTE (os três advogados), a partir dos rascunhos "📲 Para o cliente"
   do resumo matinal (itens 1, A1, M1) e do retorno mensal (itens T1, T2...):
     CLIENTE 1 A2 · CLIENTE 3: texto do advogado · CLIENTE TODOS · CLIENTE T TODOS

Qualquer outra mensagem é ignorada (fica para as rotinas com IA). Cada comando
é executado uma vez só: a resposta do escritório leva a marca "#<id da
mensagem do comando>", e o programa procura essa marca antes de agir.

Privacidade: o log nunca leva nome, telefone nem texto de conversa.

Base de decisões (03/12/2026): cada reação a um item do resumo (OK, OK n <workflow>, PRAZO, TAREFA, LIDA,
MANTER) vira uma linha em controladoria_decisoes.py (ramo "sinal", só códigos e datas). As respostas não mudam.
"""

import html
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone

BRT = timezone(timedelta(hours=-3))
# Dr. Lucas (controlador) NÃO entra como 2º responsável nos prazos (decisão dele, 02/12): responsável é só quem
# recebeu a publicação; ele acompanha tudo pelo quadro geral da controladoria (controladoria.py lê todos os prazos)
LUCAS_CONTROLADORIA = 344268

ADVOGADAS_RESUMO = [
    {"chave": "fernanda", "nome": "Dra. Fernanda", "tel": "5594991742534", "id": 378457,
     "assinatura": "*Dra. Fernanda Mesquita*:"},
    {"chave": "danielle", "nome": "Dra. Danielle", "tel": "5594992048054", "id": 344269,
     "assinatura": "*Dra. Danielle Esteves*:"},
]
DR_LUCAS = {"chave": "lucas", "nome": "Dr. Lucas", "tel": "5524992432455", "id": 344268,
            "assinatura": "*Dr. Lucas*:", "etiqueta": "PENDÊNCIA LUCAS"}
AGENDA_POR_NOME = {"danielle": 344269, "dani": 344269, "fernanda": 378457,
                   "lucas": 344268, "diva": 372515}

COMECO = datetime(2026, 10, 18, 0, 0, tzinfo=timezone.utc)  # nada anterior à entrada no ar
INTERVALO = timedelta(minutes=2)
JANELA_COMANDO = timedelta(hours=24)
JANELA_RELATORIO = timedelta(hours=48)
DIAS_SEMANA = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]

_estado = {"ultima": None, "visto": {}}   # visto: telefone -> lastMessageAt já processado
_feitos = set()  # ids das mensagens de comando já executadas neste plantão (segunda trava contra repetição)
_feriados = {}


_RE_TEL_LOG = re.compile(r"\+?\d{10,13}|\(?\d{2}\)?\s?9?\d{4}[-\s]\d{4}")
_RE_EMAIL_LOG = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def _log(msg):
    """O repositório é público: o log nunca mostra telefone nem e-mail."""
    msg = _RE_EMAIL_LOG.sub("[e-mail]", _RE_TEL_LOG.sub("[tel]", str(msg)))[:300]
    print(f"[{datetime.now(BRT):%d/%m %H:%M:%S}] secretaria: {msg}", flush=True)


def norm(t):
    t = unicodedata.normalize("NFD", t or "")
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower().strip()


def ler_iso(t):
    return datetime.fromisoformat(t.replace("Z", "+00:00"))


def marca(msg):
    """Marca curta, única por mensagem de comando, posta na resposta do escritório."""
    return "#" + re.sub(r"\D", "", msg.get("id", ""))[-8:]


# ------------------------------------------------------------------ datas
def data_br(txt, hoje):
    """'14/10' ou '14/10/2026' -> date. Sem ano: este ano, ou o próximo se já passou."""
    m = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", txt)
    if not m:
        return None
    d, mo, a = int(m.group(1)), int(m.group(2)), m.group(3)
    try:
        if a:
            a = int(a) + (2000 if len(a) == 2 else 0)
            return date(a, mo, d)
        dt = date(hoje.year, mo, d)
        return dt if dt >= hoje - timedelta(days=1) else date(hoje.year + 1, mo, d)
    except ValueError:
        return None


RE_HORA = re.compile(r"(?<![\d/])(\d{1,2})(?:[:h](\d{2})|h)(?![\d/])", re.I)


def horas(txt):
    """Hora de início e de fim (se houver 'até') citadas no texto, sem confundir com a data."""
    sem_data = re.sub(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b", " ", txt)
    achadas = []
    for m in RE_HORA.finditer(sem_data):
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        if h < 24 and mi < 60:
            achadas.append(f"{h:02d}:{mi:02d}")
    if not achadas:
        return None, None
    fim = achadas[1] if len(achadas) > 1 and re.search(r"\bate\b|\s-\s", norm(sem_data)) else None
    return achadas[0], fim


def mais_uma_hora(h):
    hh, mm = map(int, h.split(":"))
    return f"{min(hh + 1, 23):02d}:{mm:02d}"


def e_feriado(ej, d):
    if d not in _feriados:
        r = ej.chamar("e_feriado", data=d.isoformat()) or {}
        _feriados[d] = bool((r.get("data") or {}).get("e_feriado"))
    return _feriados[d]


# ---- "Na dúvida, conta a menos" (regra aprovada pelo Dr. Lucas em 04/12/2026)
# Qualquer dúvida na contagem (feriado local incerto, suspensão, início da contagem, dia útil ou corrido) puxa a
# sugestão para a data MAIS CEDO possível; o robô nunca sugere data posterior à correta. O interno de 2 dias úteis
# antes do fatal vale além disso. Onde isto entra no código:
#  1. contando PARA TRÁS (interno a partir do fatal): o feriado duvidoso conta como feriado (interno mais cedo);
#  2. contando PARA FRENTE (fatal a partir da publicação), quem conta é o EasyJur, cujo calendário só tem os feriados
#     que valem para todos os tribunais (28/11): o duvidoso fica como dia útil, o que já deixa o fatal mais cedo;
#  3. início da contagem: a referência dada ao EasyJur é a mais cedo entre a data de publicação e o 1º dia útil
#     depois da disponibilização; sem data de publicação, vale a própria disponibilização (referencia_segura).
# Feriados duvidosos = os que foram tirados do EasyJur em 28/11 por não valerem em todos os tribunais (controladoria.md).
FERIADOS_DUVIDOSOS = {(1, 20), (5, 10), (8, 11), (8, 15), (12, 8)}   # (mês, dia)


def _pascoa(ano):
    a, b, c = ano % 19, ano // 100, ano % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    mes = (h + l_ - 7 * m + 114) // 31
    return date(ano, mes, (h + l_ - 7 * m + 114) % 31 + 1)


def feriado_duvidoso(d):
    """Dia que pode ser feriado em algum foro (Quarta-feira de Cinzas e Corpus Christi entram também)."""
    p = _pascoa(d.year)
    return (d.month, d.day) in FERIADOS_DUVIDOSOS or d in (p - timedelta(days=46), p + timedelta(days=60))


def dias_uteis_antes(ej, d, n, hoje):
    """n dias úteis antes de d. Na dúvida, conta a menos: feriado duvidoso não conta como dia útil (interno mais cedo)."""
    x, contados = d, 0
    while contados < n:
        x -= timedelta(days=1)
        if x.weekday() < 5 and not e_feriado(ej, x) and not feriado_duvidoso(x):
            contados += 1
    return max(x, hoje)


def proximo_dia_util(ej, d):
    x = d + timedelta(days=1)
    while x.weekday() >= 5 or e_feriado(ej, x):   # aqui o duvidoso conta como útil: começo mais cedo
        x += timedelta(days=1)
    return x


def referencia_segura(ej, pub):
    """(data de referência para o workflow, motivo da dúvida ou ''). Na dúvida, a mais cedo."""
    pub = pub or {}
    dp, dd = _data_iso(pub.get("dataPublicacao")), _data_iso(pub.get("dataDisponibilizacao"))
    if dp and dd:
        limite = proximo_dia_util(ej, dd)
        if dp > limite:
            return limite, (f"a data de publicação no EasyJur ({ddmm(dp)}) ficou depois do 1º dia útil após a "
                            f"disponibilização ({ddmm(dd)}); contei a partir de {ddmm(limite)}, a mais cedo")
        return dp, ""
    if dp:
        return dp, ""
    if dd:
        return dd, (f"o EasyJur não trouxe a data de publicação; contei a partir da disponibilização ({ddmm(dd)}), "
                    f"a mais cedo")
    return None, ""


def ddmm(d):
    return f"{d:%d/%m}"


def _data_iso(t):
    try:
        return date.fromisoformat(str(t)[:10])
    except (TypeError, ValueError):
        return None


def _ddmm_iso(t):
    d = t if isinstance(t, date) else _data_iso(t)
    return ddmm(d) if d else "?"


RE_DATA = re.compile(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b")


def datas_do_prazo(txt, hoje):
    """(fatal, interno) do comando PRAZO. O advogado decide as duas datas:
    'PRAZO 2 fatal 29/10 interno 27/10', 'PRAZO 2 29/10 27/10' (a maior é a fatal) ou só 'PRAZO 2 29/10'
    (interno = None: o padrão de 2 dias úteis antes é aplicado por quem chama)."""
    achadas = []
    for m in RE_DATA.finditer(txt):
        d = data_br(m.group(0), hoje)
        if d:
            antes = norm(txt[max(0, m.start() - 14):m.start()])
            rotulo = ("interno" if re.search(r"\bint(erno|erna|\.)?\s*:?\s*$", antes) else
                      "fatal" if re.search(r"\bfatal\s*:?\s*$", antes) else None)
            achadas.append((rotulo, d))
    if not achadas:
        return None, None
    fatal = next((d for r, d in achadas if r == "fatal"), None)
    interno = next((d for r, d in achadas if r == "interno"), None)
    soltas = [d for r, d in achadas if r is None]
    if fatal is None and interno is None and len(soltas) >= 2:
        return max(soltas[:2]), min(soltas[:2])
    if fatal is None:
        fatal = soltas[0] if soltas else None
    elif interno is None and soltas:
        interno = soltas[0]
    if fatal is None:  # só "interno 27/10": sem data fatal não dá para criar o prazo
        return None, None
    return fatal, interno


# ------------------------------------------------------------------ resumo matinal
RE_ITEM = re.compile(r"^\s*\*?((?:[AM])?\d{1,3})\.\s*\*?\s*(.*)$")
RE_REF = re.compile(r"🔖\s*([PAE])-([0-9A-Za-z.,\- ]+)")
RE_PROC = re.compile(r"\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}")
# "⚙️ Workflow sugerido: RECURSO ORDINARIO - 8 dias uteis (161638)" (rotina das 7h30, desde 28/11) ou, desde 04/12
# (mensagens sem código), "⚙️ Prazo sugerido: recurso ordinário trabalhista": o número sai da tabela WORKFLOWS
RE_WF = re.compile(r"⚙️?\s*\*?(?:Workflow|Prazo) sugerido:?\*?\s*(.*)$")
RE_WF_ID = re.compile(r"\((\d{4,7})\)")

# Tabela aprovada pelo Dr. Lucas em 28/11/2026 (ato → workflow do EasyJur). O nome é o que aparece para a advogada;
# o número só o programa usa. ALIASES: nomes antigos da rotina das 7h30 e jeitos comuns de falar.
WORKFLOWS = {
    161638: "Recurso ordinário trabalhista", 161639: "Contrarrazões de recurso ordinário",
    259395: "Contrarrazões a recurso de revista ou agravo de instrumento", 161640: "Embargos de declaração trabalhista",
    161643: "Recurso de revista", 161642: "Agravo de instrumento trabalhista", 161641: "Agravo de petição",
    161668: "Embargos à execução", 259394: "Manifestação sobre cálculos de liquidação",
    161669: "Manifestação sobre documentos ou laudo", 161625: "Contestação cível", 161626: "Réplica",
    39504: "Apelação cível", 161630: "Contrarrazões de apelação", 161627: "Embargos de declaração cível",
    161628: "Agravo de instrumento cível", 161629: "Agravo interno", 161631: "Recurso especial ou extraordinário",
    161634: "Cumprimento voluntário", 161633: "Impugnação ao cumprimento de sentença", 161636: "Alegações finais",
    161635: "Manifestação simples cível", 259396: "Recurso inominado JEC", 259397: "Contrarrazões a recurso inominado",
    161672: "Recurso inominado JEF", 161671: "Cumprimento de exigência do INSS", 161670: "Recurso ao CRPS",
}
ALIASES = {"contrarrazoes de ro": 161639, "contrarrazoes a rr ai": 259395, "contrarrazoes a rr": 259395,
           "manifestacao sobre calculos": 259394, "manifestacao sobre laudo": 161669,
           "manifestacao sobre documentos": 161669, "contestacao": 161625, "apelacao": 39504,
           "resp re": 161631, "recurso especial": 161631, "recurso extraordinario": 161631,
           "impugnacao ao cumprimento": 161633, "manifestacao simples": 161635, "recurso ordinario": 161638,
           "cumprimento de exigencia": 161671, "embargos a execucao": 161668, "memoriais": 161636}


def _chave_wf(nome):
    t = re.split(r"\s+-\s+\d", str(nome or ""))[0]
    t = re.sub(r"[^a-z0-9 ]", " ", norm(t))
    t = re.sub(r"\b(de|da|do|a|ao|ou|e|o|sobre)\b", " ", t)
    return re.sub(r"\s+", " ", t).strip()


_WF_POR_CHAVE = {**{_chave_wf(k): v for k, v in ALIASES.items()}, **{_chave_wf(n): i for i, n in WORKFLOWS.items()}}


def workflow_por_nome(nome):
    """'recurso ordinário trabalhista' (ou o nome antigo 'RECURSO ORDINARIO TRABALHISTA') -> 161638; None se não achar."""
    c = _chave_wf(nome)
    if not c:
        return None
    if c in _WF_POR_CHAVE:
        return _WF_POR_CHAVE[c]
    achados = {v for k, v in _WF_POR_CHAVE.items() if c.startswith(k + " ")}
    return achados.pop() if len(achados) == 1 else None


def ler_workflow(linha):
    """(id, nome) da linha ⚙️, com ou sem o número entre parênteses; None se não for linha de sugestão válida."""
    w = RE_WF.search(linha)
    if not w:
        return None
    resto = w.group(1)
    num = RE_WF_ID.search(resto)
    nome = (resto[:num.start()] if num else resto).strip(" *_")
    wid = int(num.group(1)) if num else workflow_por_nome(nome)
    return (wid, nome or WORKFLOWS.get(wid, "")) if wid else None
# "\u2139\ufe0f s\u00f3 ci\u00eancia" / "\u26a0\ufe0f sem workflow \u2014 lan\u00e7ar com PRAZO manual" (sobre o texto j\u00e1 sem acento e em min\u00fasculas)
# desde 04/12 também "⚠️ prazo de 15 dias fixado no texto, sem prazo sugerido: me diga as datas" (sem código)
RE_SUGESTAO_SEM = re.compile(r"^\W*(?:ℹ\W*)?(?:(so ciencia)|(?:.*\b)?(?:sem workflow|sem prazo sugerido)\b)")


def itens_do_resumo(texto):
    """{'1': {'ref': ('P', '7925421011'), 'processo': '...'}, 'A1': {...}}"""
    itens, atual = {}, None
    for linha in texto.splitlines():
        m = RE_ITEM.match(linha)
        if m:
            atual = m.group(1).upper()
            proc = RE_PROC.search(m.group(2))
            itens[atual] = {"ref": None, "processo": proc.group(0) if proc else "", "workflow": None,
                            "resumo": [m.group(2).replace("*", "").strip()]}
            continue
        if atual and len(itens[atual]["resumo"]) < 4 and linha.strip() and linha.strip()[0] not in "🔖⚙📲\"“ℹ⚠❔":
            itens[atual]["resumo"].append(linha.strip().replace("*", ""))  # partes e o que foi intimado (contexto do Secretário)
        w = ler_workflow(linha)
        if w and atual and itens[atual]["workflow"] is None:
            itens[atual]["workflow"] = w
        sg = RE_SUGESTAO_SEM.search(norm(linha))
        if sg and atual and "sugestao" not in itens[atual]:  # para a base de decisões (controladoria_decisoes.py)
            itens[atual]["sugestao"] = "so_ciencia" if sg.group(1) else "sem_workflow"
        r = RE_REF.search(linha)
        if r and atual and itens[atual]["ref"] is None:
            itens[atual]["ref"] = (r.group(1), r.group(2).strip().rstrip("."))
    return {k: v for k, v in itens.items() if v["ref"]}


RE_ASSINATURA = re.compile(r"^\s*\*[^*\n]{1,40}\*\s*:[ \t]*\n?")


def sem_assinatura(texto):
    """Tira a assinatura que a Za.Ia põe na 1ª linha das mensagens do sistema ("*Annie*:").

    Desde 20/10/2026 o envio exige assinatura e o resumo chega como "*Annie*:\\n*Bom dia, Dra..."; sem
    isto o resumo do dia não era reconhecido e o comando caía no resumo da véspera (caso de 21/10)."""
    corpo = RE_ASSINATURA.sub("", texto or "", count=1)
    if corpo.lstrip().startswith(("🌅 MANHÃ · ", "🌇 TARDE · ")):  # parte da mensagem única que saiu sozinha
        corpo = corpo.lstrip().partition(chr(10))[2]
    return corpo


def resumo_vigente(msgs, antes_de):
    """Junta as partes (1/n) do resumo matinal mais recente enviado antes do comando."""
    resumos = [m for m in msgs if m.get("sender") != "CONTACT"
               and sem_assinatura(m.get("content")).startswith("*Bom dia, Dra.") and "🔖" in (m.get("content") or "")
               and m["createdAt"] < antes_de]
    if not resumos:
        return None, {}
    ultimo = ler_iso(resumos[-1]["createdAt"])
    partes = [m for m in resumos if ultimo - ler_iso(m["createdAt"]) < timedelta(minutes=30)]
    if ler_iso(antes_de) - ultimo > timedelta(days=4):  # 4 dias antes do comando (igual a rascunhos_vigentes)
        return None, {}
    texto = "\n".join(sem_assinatura(m["content"]) for m in partes)
    return ultimo, itens_do_resumo(texto)


# ------------------------------------------------------------------ rascunhos para o cliente
# Cada item do resumo matinal (1, A1, M1) ou do retorno mensal (T1, T2...) pode trazer:
#    📲 Para o cliente *Maria* (📞 5594991234567):
#    "Olá, Maria! ..."
RE_ITEM_CLI = re.compile(r"^\s*\*?([AMTD]?\d{1,3})\.\s")
RE_PARA_CLI = re.compile(r"📲[^\n]*?\*([^*\n]+)\*[^\n]*?📞\s*\+?(\d{12,13})")
RE_TEXTO_CLI = re.compile(r"^\s*[\"“](.+?)[\"”]\s*$")
RE_CLI_ENVIADO = re.compile(r"(?:(?:✅|⏳) Cliente avisado|🗑️ Descartado): item ([AMTD]?\d{1,3})\b")
INICIO_RETORNO = "🗓️ *Retorno mensal"
# Lista de documentos depois da reunião (lista_documentos.py, 02/12): itens D, um por mensagem, valem por 4 dias.
INICIO_DOCS = "📋 *Documentos da reunião"
RE_LISTA_CLI = re.compile(r"\b([amtd]?\d{1,3})\b", re.I)


def rascunhos_cliente(texto):
    """{'1': {'nome': 'Maria', 'tel': '5594...', 'texto': 'Olá, Maria!...'}, 'T2': {...}}"""
    saida, atual, espera, juntando = {}, None, False, None
    for linha in texto.splitlines():
        if juntando is not None:
            fim = linha.rstrip().endswith(("\"", "”"))
            juntando.append(linha.rstrip()[:-1] if fim else linha.rstrip())
            if fim:
                saida[atual]["texto"] = "\n".join(juntando).strip()
                juntando, espera = None, False
            continue
        if espera and atual and linha.strip()[:1] in ("\"", "“") and not RE_TEXTO_CLI.match(linha):
            juntando = [linha.strip()[1:]]
            continue
        m = RE_ITEM_CLI.match(linha)
        if m:
            atual, espera = m.group(1).upper(), False
            continue
        p = RE_PARA_CLI.search(linha)
        if p and atual:
            saida[atual] = {"nome": p.group(1).strip(), "tel": p.group(2), "texto": None}
            espera = True
            continue
        t = RE_TEXTO_CLI.match(linha)
        if t and espera:
            saida[atual]["texto"] = t.group(1).strip()
            espera = False
    return saida


def rascunhos_vigentes(msgs, antes_de):
    """Rascunhos do resumo matinal e do retorno mensal mais recentes (até 4 dias) e os já enviados."""
    rascunhos, enviados = {}, set()
    for inicio, exige in (("*Bom dia, Dra.", "🔖"), (INICIO_RETORNO, "📲"), (INICIO_DOCS, "📲")):
        envs = [m for m in msgs if m.get("sender") != "CONTACT" and sem_assinatura(m.get("content")).startswith(inicio)
                and exige in (m.get("content") or "") and m["createdAt"] < antes_de]
        if not envs:
            continue
        ultimo = ler_iso(envs[-1]["createdAt"])
        if ler_iso(antes_de) - ultimo > timedelta(days=4):
            continue
        if inicio == INICIO_DOCS:  # cada lista é uma mensagem com número próprio: valem todas dos últimos 4 dias
            envs = [m for m in envs if ler_iso(antes_de) - ler_iso(m["createdAt"]) <= timedelta(days=4)]
            ultimo = ler_iso(envs[0]["createdAt"])
        texto = "\n".join(sem_assinatura(m["content"]) for m in envs
                          if inicio == INICIO_DOCS or ultimo - ler_iso(m["createdAt"]) < timedelta(minutes=30))
        novos = rascunhos_cliente(texto)
        rascunhos.update(novos)
        for m in msgs:  # confirmações "✅ Cliente avisado: item 2" depois deste resumo/retorno
            if m.get("sender") != "CONTACT" and ler_iso(m["createdAt"]) > ultimo:
                enviados |= {n for n in RE_CLI_ENVIADO.findall(m.get("content") or "") if n in novos}
    return rascunhos, enviados


RE_LISTA_ITENS = re.compile(r"\b([am]?\d{1,3})\b", re.I)


def classificar_linha(linha):
    """Devolve (comando, resto) se a linha está num dos formatos aceitos; senão None."""
    n = norm(linha).rstrip(".!")
    m = re.match(r"^cliente\s+([amtd]?\d{1,3})\s*[:\-]\s*\S", n)
    if m:
        return ("CLIENTE_TEXTO", linha.strip())
    m = re.match(r"^cliente\s+(.+)$", n)
    if m and re.fullmatch(r"(t\s+)?tod[oa]s|([amtd]?\d{1,3}[\s,e]*)+", m.group(1).strip()):
        return ("CLIENTE", m.group(1).strip())
    # lista de documentos (itens D): "OK D7" envia, "NÃO D7" descarta
    m = re.fullmatch(r"ok\s+((?:d\s?\d{1,3}[\s,e]*)+)", n)
    if m:
        return ("CLIENTE", re.sub(r"d\s+(\d)", r"d\1", m.group(1)).strip())
    m = re.fullmatch(r"nao\s+((?:d\s?\d{1,3}[\s,e]*)+)", n)
    if m:
        return ("NAO_DOC", re.sub(r"d\s+(\d)", r"d\1", m.group(1)).strip())
    if n in ("minha agenda",):
        return ("MINHA AGENDA", "")
    m = re.match(r"^agenda\s+(?:da |do |de )?(?:dra?\.?\s+)?(\w+)$", n)
    if m and m.group(1) in AGENDA_POR_NOME:
        return ("AGENDA", m.group(1))
    m = re.match(r"^(lidas?|lido)\s+(.+)$", n)
    if m and (m.group(2).startswith("todas") or RE_LISTA_ITENS.search(m.group(2))):
        return ("LIDA", m.group(2))
    m = re.match(r"^manter\s+(.+)$", n)
    if m and RE_LISTA_ITENS.search(m.group(1)):
        return ("MANTER", m.group(1))
    # "OK 2", "OK 1 3 e 5", "OK 2 161669": só números de item (e um workflow no fim); "Ok" sozinho é conversa
    m = re.fullmatch(r"ok\s+((?:[am]?\d{1,3})(?:[\s,]+(?:e\s+)?[am]?\d{1,3})*)(?:[\s,]+(\d{5,7}))?", n)
    if m:
        return ("OK", n[2:].strip())
    m = re.match(r"^(prazo|tarefa)\s+([am]?\d{1,3})[\s,]+(.*)$", n)
    if m and re.search(r"\b\d{1,2}/\d{1,2}", m.group(3)):
        return (m.group(1).upper(), linha.strip())
    if re.match(r"^(agendar|agende|agenda)\b", n) and re.search(r"\b\d{1,2}/\d{1,2}", n):
        return ("AGENDAR", linha.strip())
    return None


def num_item(x):
    """'01' -> '1', 'a02' -> 'A2': a advogada às vezes escreve o número do item com zero."""
    return re.sub(r"^([AMTD]?)0+(?=\d)", r"\1", x.strip().upper())


def motivo_erro(erro):
    """Só a frase do sistema ('Publicação descartada não pode...'), sem o 'Error calling tool... HTTP 422'."""
    m = re.search(r"'message':\s*'([^']+)'", str(erro))
    return m.group(1) if m else str(erro)[:160]


def itens_citados(resto):
    resto = re.sub(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b", " ", resto)
    return [num_item(x) for x in RE_LISTA_ITENS.findall(resto)]


def enviar_ao_cliente(zaia, tel, assinatura, texto):
    """Mensagem ao cliente em nome do advogado. Vai com assinatura "usuario": sai só "*Dr. Lucas*:" + texto, como o
    advogado digitando no painel (com "ia" saía "*Annie*:" em cima da assinatura do advogado — reclamação de 22/10).
    Devolve False quando a Za.Ia demora a responder (timeout): ela costuma entregar mesmo assim (caso Júnior, 22/10:
    o reenvio fez a mensagem chegar 3 vezes), então quem chama NUNCA reenvia, só avisa que está em confirmação."""
    try:
        zaia.chamar("enviar_mensagem", _guarda="humano", assinatura="usuario", numero=tel, texto=f"{assinatura}\n{texto}")
        return True
    except RuntimeError as erro:
        if "sem conexão" in str(erro) or "timed out" in str(erro).lower():
            return False
        raise


# Autocorreção (05/11): quando a Za.Ia demora a confirmar o envio ao cliente, o próprio despachante confere na conversa
# do cliente se a mensagem chegou e avisa o advogado com ✅. Nunca reenvia sozinho (regra da usuária: o reenvio após
# timeout fez a mensagem chegar 3 vezes, caso Júnior 22/10); só se não aparecer em 15 min o advogado recebe ⚠️.
CONFERIR_APOS = timedelta(minutes=3)
DESISTIR_APOS = timedelta(minutes=15)


def chegou_ao_cliente(zaia, tel, texto, desde):
    conv = (zaia.chamar("buscar_conversa_por_telefone", telefone=tel) or {}).get("conversa")
    if not conv:
        return False
    trecho = norm(texto)[:60]
    for m in (zaia.chamar("ler_conversa", conversaId=conv["id"]) or {}).get("messages", []):
        if (m.get("sender") != "CONTACT" and trecho and trecho in norm(m.get("content"))
                and ler_iso(m["createdAt"]) >= desde - timedelta(minutes=1)):
            return True
    return False


def conferir_depois(tel, assinatura, texto, adv_tel, rotulo, agora):
    _estado.setdefault("a_conferir", []).append({"tel": tel, "assinatura": assinatura, "texto": texto,
                                                 "adv_tel": adv_tel, "rotulo": rotulo, "desde": agora})


def conferir_envios(zaia, agora):
    """Roda a cada volta: confirma as mensagens a clientes que deram timeout (nunca reenvia)."""
    pend = _estado.get("a_conferir") or []
    resta = []
    for e in pend:
        idade = agora - e["desde"]
        if idade < CONFERIR_APOS:
            resta.append(e)
            continue
        try:
            chegou = chegou_ao_cliente(zaia, e["tel"], e["texto"], e["desde"])
        except Exception as erro:
            _log(f"conferência de envio falhou: {type(erro).__name__}")
            resta.append(e)
            continue
        aviso = None
        if chegou:
            aviso = f"✅ Confirmado: {e['rotulo']} chegou ao cliente."
        elif idade >= DESISTIR_APOS:
            aviso = (f"⚠️ {e['rotulo']}: a mensagem não apareceu na conversa do cliente em 15 minutos. Não reenviei "
                     "para não duplicar. 👉 Confira no painel da Za.Ia e, se não chegou, mande por lá.")
        else:
            resta.append(e)
            continue
        try:
            zaia.chamar("enviar_mensagem", assinatura="ia", numero=e["adv_tel"], texto=aviso)
        except Exception as erro:
            _log(f"aviso da conferência não enviado: {type(erro).__name__}")
            resta.append(e)
    _estado["a_conferir"] = resta



# ---- descrição do prazo no EasyJur (pedido do Dr. Lucas, 02/12: o prazo entrava só com o nome do workflow,
# sem cliente, processo nem o motivo, e ninguém sabia de quem era)
def _id_processo(d):
    """O EasyJur devolve o processo com 'id_processo' (get_publicacao, list_processos); 'id' fica de reserva."""
    d = d or {}
    return d.get("id_processo") or d.get("id")


RE_CORPO = re.compile(r"(?i)\bconte[uú]do\s*:")
RE_GATILHO = re.compile(r"(?i)intim|manifest|julgo|defiro|indefiro|determino|designo|homologo|cite-se|"
                        r"notifique|vista|ci[eê]ncia|prazo de|apresent|contrarraz|recolh|comprove|junte")
RE_INICIO_FRASE = re.compile(r"(?:Nos termos|Fica|Ficam|Intime|Vistos|Considerando|Ante |Diante|Tendo em vista|"
                             r"Defiro|Indefiro|Julgo|Determino|Designo|Notifique|Cite|INTIMA[CÇ][AÃ]O|DESPACHO|"
                             r"DECIS[AÃ]O|SENTEN[CÇ]A)")
RE_PARTE_PUB = re.compile(r"Parte:\s*(.+?)\s+Polo:\s*(ATIVO|PASSIVO)", re.I)


def trecho_da_publicacao(texto, limite=1200):
    """O pedaço da publicação que diz o que o juízo mandou fazer (sem o cabeçalho do diário)."""
    texto = re.sub(r"\|?\s*comunicacao_id:\s*\d+\s*\|?", "", str(texto or ""))
    texto = re.sub(r"\s+", " ", texto).strip()
    m = RE_CORPO.search(texto)
    corpo = texto[m.end():].strip() if m else texto
    g = RE_GATILHO.search(corpo)
    ini = 0
    if g:
        janela = corpo[max(0, g.start() - 300):g.start()]
        base = g.start() - len(janela)
        frases = [x for x in RE_INICIO_FRASE.finditer(janela)]
        ponto = janela.rfind(". ")
        if frases:
            ini = base + frases[-1].start()
        elif ponto >= 0:
            ini = base + ponto + 2
        else:
            ini = g.start()
    trecho = corpo[ini:]
    if len(trecho) > limite:
        corte = trecho.rfind(". ", int(limite * 0.5), limite)
        trecho = trecho[:corte + 1] if corte > 0 else trecho[:limite].rstrip() + "…"
    return ("…" if ini > 0 else "") + trecho.strip()


def _acao_do_workflow(wf_nome):
    """'RECURSO ORDINARIO - 8 dias uteis (CLT 895)' -> 'RECURSO ORDINARIO'."""
    return re.split(r"\s+-\s+\d", wf_nome or "")[0].strip() or (wf_nome or "").strip()


def descricao_prazo(acao, proc, pub, origem, detalhe_acao=""):
    """Texto do prazo no EasyJur: quem é o cliente, qual processo, o que fazer, por quê e de onde veio."""
    proc, pub = proc or {}, pub or {}
    numero = proc.get("numero") or pub.get("numProcesso") or ""
    cliente = (proc.get("nome_cliente") or "").strip()
    contrario = (proc.get("nome_contrario") or "").strip()
    if not cliente:  # processo fora do EasyJur: as partes vêm da própria publicação
        partes = RE_PARTE_PUB.findall(pub.get("conteudoPublicacao") or "")
        ativos = [n.strip() for n, polo in partes if polo.upper() == "ATIVO"]
        passivos = [n.strip() for n, polo in partes if polo.upper() == "PASSIVO"]
        cliente, contrario = " / ".join(ativos[:2]), " / ".join(passivos[:2])
    partes_txt = " x ".join(x for x in (cliente, contrario) if x) or "partes não identificadas"
    linhas = [f"{acao.upper()} | {partes_txt} | Proc. {numero or 'sem número'}"]
    linhas.append(f"O que fazer: {acao}" + (f" ({detalhe_acao})" if detalhe_acao and detalhe_acao != acao else ""))
    dados = [x for x in (proc.get("titulo_acao"), pub.get("varaDescricao") or proc.get("vara"),
                         f"cliente é {proc['vinculo'].lower()}" if proc.get("vinculo") else "",
                         f"pasta {proc['pasta']}" if proc.get("pasta") else "") if x]
    linhas.append(f"Processo: {numero}" + (" | " + " | ".join(dados) if dados else ""))
    if pub:
        quando = _ddmm_iso(pub.get("dataPublicacao"))
        diario = pub.get("siglaDiario") or pub.get("nomeDiario") or ""
        trecho = trecho_da_publicacao(pub.get("conteudoPublicacao"))
        linhas.append(f"Por quê (publicação de {quando}{' no ' + diario if diario else ''}):")
        if trecho:
            linhas.append(f"\"{trecho}\"")
        if pub.get("inteiroTeor"):
            linhas.append(f"Inteiro teor: {pub['inteiroTeor']}")
    linhas.append(origem)
    # a descrição da agenda é HTML na tela do EasyJur: um parágrafo por linha (quebra simples some na tela)
    return "".join(f"<p>{html.escape(l, quote=False)}</p>" for l in linhas)


def texto_da_descricao(d):
    """Descrição da agenda (HTML) em texto, uma linha por parágrafo."""
    d = re.sub(r"(?i)</p>|<br\s*/?>", "\n", str(d or ""))
    return html.unescape(re.sub(r"<[^>]+>", "", d)).strip()


class Execucao:
    """Executa os comandos de uma advogada e junta as linhas de resposta."""

    def __init__(self, ej_fn, adv, hoje, itens, zaia=None, rascunhos=None, enviados=None, resumo_em=None):
        self.ej_fn, self.adv, self.hoje, self.itens, self.linhas = ej_fn, adv, hoje, itens, []
        self.zaia, self.rascunhos, self.enviados = zaia, rascunhos or {}, enviados or set()
        self.resumo_em, self.cmd = resumo_em, "LIDA"
        self.decisoes, self.agora = [], None  # base de decisões da controladoria (03/12): uma linha por reação
        self.natural = False  # 04/12: chamado pelo Secretário com IA (respostas sem código, o advogado fala livre)

    def rotulo(self, num, it):
        """Como o item aparece na resposta: no modo natural, só o processo (o número do item fica de fora)."""
        ref = it["ref"][1] if it.get("ref") else num
        return f"o processo {it['processo']}" if self.natural and it.get("processo") else \
            (f"o item {num}" if self.natural else f"item {num} — {it.get('processo') or ref}")

    def dica_manual(self, num):
        return ("me diga a data fatal e a interna que eu lanço" if self.natural
                else f"lance com: PRAZO {num} fatal DD/MM interno DD/MM")

    @property
    def ej(self):
        return self.ej_fn()

    def decisao(self, num, it, reacao, **extra):
        """Anota a reação da advogada ao item (só códigos e datas). Nunca atrapalha o comando."""
        try:
            import controladoria_decisoes as cd
            self.decisoes.append(cd.registro(self.adv, num, it, reacao, self.agora or datetime.now(timezone.utc),
                                             self.resumo_em, **extra))
        except Exception as erro:
            _log(f"decisão não anotada: {type(erro).__name__}")

    def datas_do_workflow(self, wf_id, data_pub):
        """Datas que o EasyJur daria pelo workflow (sem criar nada), para comparar com o PRAZO manual."""
        if not wf_id or not data_pub:
            return None, None
        try:
            r = (self.ej.chamar("calcular_datas_workflow", workflow_id=int(wf_id), referencia=data_pub) or {})
            d = r.get("data") if isinstance(r.get("data"), dict) else r
            return (_data_iso(d.get("data_fatal") or d.get("data_fim")),
                    _data_iso(d.get("data_interna") or d.get("data")))
        except Exception:
            return None, None

    def exemplo(self, nums):
        """Como responder certo, com os números que existem no resumo (mostrado quando algo dá errado)."""
        n = (nums + ["1"])[0]
        return {"LIDA": f"LIDA {' '.join(nums[:2]) or '1'}", "MANTER": f"MANTER {n}",
                "PRAZO": f"PRAZO {n} fatal {ddmm(self.hoje + timedelta(days=7))} interno "
                         f"{ddmm(self.hoje + timedelta(days=5))} contestar",
                "TAREFA": f"TAREFA {n} {ddmm(self.hoje + timedelta(days=1))} o que fazer",
                "CLIENTE": f"CLIENTE {n}", "OK": f"OK {n}"}.get(self.cmd, f"LIDA {n}")

    def item(self, num):
        num = num_item(num)
        it = self.itens.get(num)
        if not it:
            nums = list(self.itens)
            quando = f" de {self.resumo_em.astimezone(BRT):%d/%m}" if self.resumo_em else ""
            lista = f" Os itens dele são: {', '.join(nums)}." if nums else ""
            if self.natural:
                self.linhas.append(f"❓ Não achei o item {num} no resumo{quando}.{lista}")
            else:
                self.linhas.append(f"❓ Não achei o item {num} no resumo{quando}.{lista} "
                                   f"Responda com o número como aparece no resumo, ex.: *{self.exemplo(nums)}*")
        return it

    def marcar_lida(self, num, it):
        tipo, ref = it["ref"]
        rotulo = self.rotulo(num, it)
        if tipo == "P":
            r = self.ej.chamar("list_publicacoes", codPublicacao=ref, page_size=5) or {}
            pubs = r.get("data") or []
            if not pubs:
                self.linhas.append(f"⚠️ Não achei a publicação do {rotulo} no EasyJur.")
                return
            p = pubs[0]
            if p.get("status") == "D":  # o EasyJur recusa marcar descartada (erro 422, caso de 29/10)
                self.linhas.append(f"✅ {rotulo}: já está *descartada* no EasyJur, então não precisa marcar como lida.")
                return
            self.ej.chamar("atualizar_leitura_publicacao", publicacao_id=int(p["id"]), lida=True,
                           marcar_relacionadas=True)
            if p.get("numProcesso") and p.get("dataPublicacao"):
                dia = str(p["dataPublicacao"])[:10]
                copias = (self.ej.chamar("list_publicacoes", numProcesso=p["numProcesso"], status="A",
                                         data_inicio=dia, data_fim=dia, page_size=20) or {}).get("data") or []
                for c in copias:
                    if c.get("id") != p.get("id"):
                        self.ej.chamar("atualizar_leitura_publicacao", publicacao_id=int(c["id"]), lida=True)
            # confere no EasyJur se ficou marcada (pedido da usuária, 23/10: o LIDA precisa refletir na plataforma)
            depois = ((self.ej.chamar("list_publicacoes", codPublicacao=ref, page_size=5) or {}).get("data") or [{}])[0]
            if depois.get("lida") or depois.get("status") == "C":
                self.linhas.append(f"✅ Lida: {rotulo} (marcada como lida no EasyJur)")
            else:
                self.linhas.append(f"⚠️ {rotulo}: mandei marcar como lida, mas o EasyJur ainda mostra pendente. "
                                   f"Marque pela tela de Publicações.")
        elif tipo == "A":
            ids = [int(i) for i in re.findall(r"\d+", ref)]
            for i in ids:
                self.ej.chamar("update_andamento", andamento_id=i, body={"status": "Lido"})
            a = (self.ej.chamar("get_andamento", andamento_id=ids[0]) or {}).get("data") or {} if ids else {}
            if str(a.get("status") or "").lower() in ("lido", "c") or a.get("data_leitura"):
                self.linhas.append(f"✅ Lida: {rotulo} (marcado como lido no EasyJur)")
            else:
                self.linhas.append(f"⚠️ {rotulo}: mandei marcar como lido, mas o EasyJur ainda mostra pendente. "
                                   f"Marque pela tela de Andamentos.")
        else:
            self.linhas.append(f"✅ Ciente: {rotulo} (aviso só do PJe: não existe no EasyJur para marcar)")

    def processo_do_item(self, it):
        """(id do processo, publicação, capa do processo). O id vem em 'id_processo' (erro achado em 02/12:
        lendo 'id', todo prazo do OK nascia sem processo e sem cliente)."""
        tipo, ref = it["ref"]
        try:
            if tipo == "P":
                p = (self.ej.chamar("get_publicacao", publicacao_id=ref) or {}).get("data") or {}
                proc = p.get("processo") or {}
                return _id_processo(proc), p, proc
            if tipo == "A":
                a = (self.ej.chamar("get_andamento", andamento_id=int(re.findall(r"\d+", ref)[0])) or {}).get("data") or {}
                pid = a.get("id_processo") or _id_processo(a.get("processo"))
                return pid, None, self.capa(pid)
            r = (self.ej.chamar("list_processos", numero=ref, page_size=2) or {}).get("data") or []
            return (_id_processo(r[0]) if len(r) == 1 else None), None, (r[0] if len(r) == 1 else {})
        except Exception:
            return None, None, {}

    def capa(self, pid):
        if not pid:
            return {}
        try:
            return (self.ej.chamar("get_processo", processo_id=int(pid)) or {}).get("data") or {}
        except Exception:
            return {}

    def nome_workflow(self, wf_id):
        try:
            return str(((self.ej.chamar("get_workflow", workflow_id=int(wf_id)) or {}).get("data") or {}).get("nome") or "")
        except Exception:
            return ""

    def vinculos(self, proc_id, proc):
        """Processo, cliente e parte contrária na agenda (o EasyJur mostra o cliente na lista de prazos)."""
        v = {"processo": proc_id}
        if proc_id and (proc or {}).get("id_cliente"):
            v["cliente"] = proc["id_cliente"]
        if proc_id and (proc or {}).get("id_contrario"):
            v["contrario"] = proc["id_contrario"]
        return v

    def lida(self, resto):
        nums = list(self.itens) if norm(resto).startswith("todas") else itens_citados(resto)
        for num in nums:
            it = self.item(num)
            if not it:
                continue
            reacao = "so_ciencia" if it.get("sugestao") == "so_ciencia" else "lida"
            try:  # um item com erro não impede os outros da mesma linha
                self.marcar_lida(num, it)
                self.decisao(num, it, reacao)
            except Exception as erro:
                self.decisao(num, it, reacao, resultado="erro")
                if type(erro).__name__ == "OrcamentoEasyJur":
                    raise
                self.linhas.append(f"⚠️ Não consegui marcar o item {num} como lida: {motivo_erro(erro)}")

    def manter(self, resto):
        for num in itens_citados(resto):
            it = self.item(num)
            if it:
                self.decisao(num, it, "manter")
                tipo, ref = it["ref"]
                self.linhas.append(f"📌 Mantido: item {num} — {it['processo'] or ref} 🔖 {tipo}-{ref}"
                                   + (" (volta no resumo de amanhã)" if self.natural else ""))

    def prazo_aberto_da_publicacao(self, ref):
        r = self.ej.chamar("list_agenda", cod_publicacao=ref, tipo="PRAZO", page_size=20) or {}
        return [a for a in r.get("data") or [] if a.get("status") not in ("C", "S")]

    def ok(self, resto):
        """OK n [workflow]: cadastra o prazo pelo workflow sugerido. As datas quem calcula é o EasyJur."""
        extra = re.search(r"\b(\d{5,7})\s*$", resto)
        nums = itens_citados(resto[:extra.start()] if extra else resto)
        for num in nums:
            self.ok_um(num, int(extra.group(1)) if extra else None)

    def ok_um(self, num, escolhido=None):
        """Um item do OK (o Secretário com IA chama direto, com o workflow escolhido pelo nome)."""
        it = self.item(num)
        if not it:
            return
        sugerido = (it.get("workflow") or (None,))[0]
        troca = {"reacao": "trocou", "escolhido": escolhido} if escolhido and escolhido != sugerido \
            else {"reacao": "aceitou"}
        try:
            info = self.cadastrar_sugerido(num, it, escolhido) or {}
            if info.get("resultado") not in (None, "nao_publicacao", "sem_workflow"):  # sem ação, sem decisão
                self.decisao(num, it, **troca, **info)
        except Exception as erro:
            self.decisao(num, it, **troca, resultado="erro")
            if type(erro).__name__ == "OrcamentoEasyJur":
                raise
            self.linhas.append(f"⚠️ Não consegui cadastrar o prazo do item {num}: {motivo_erro(erro)}. "
                               f"Se precisar, {self.dica_manual(num)}")

    def cadastrar_sugerido(self, num, it, wf_id=None):
        tipo, ref = it["ref"]
        rotulo = self.rotulo(num, it)
        o_rotulo = rotulo[0].upper() + rotulo[1:] if self.natural else f"O {rotulo}"
        sugerido = it.get("workflow") or (None, "")
        wf_nome = sugerido[1] if (not wf_id or wf_id == sugerido[0]) else WORKFLOWS.get(wf_id, "")
        wf_id = wf_id or sugerido[0]
        if tipo != "P":
            self.linhas.append(f"❓ {o_rotulo} não é publicação do EasyJur, então não há data de "
                               f"publicação para o cálculo. " + (f"Para lançar, {self.dica_manual(num)}" if self.natural
                                                                 else f"Lance com: PRAZO {num} fatal DD/MM interno DD/MM"))
            return {"resultado": "nao_publicacao"}
        if not wf_id:
            self.linhas.append(f"❓ {o_rotulo} veio sem " + ("prazo" if self.natural else "workflow") + " sugerido. " + (
                "Me diga qual é o prazo (ex.: contestação, recurso ordinário) ou as datas fatal e interna."
                if self.natural else f"Lance com: PRAZO {num} fatal DD/MM interno DD/MM "
                                     f"(ou OK {num} e o número do workflow, ex.: OK {num} 161638)"))
            return {"resultado": "sem_workflow"}
        ja = self.prazo_aberto_da_publicacao(ref)
        if ja:
            a = ja[0]
            self.linhas.append(f"ℹ️ {o_rotulo} já tem prazo no EasyJur (fatal {_ddmm_iso(a.get('data_fim'))}, "
                               f"interno {_ddmm_iso(a.get('data'))}, id {a.get('id')}). Não cadastrei de novo.")
            return {"resultado": "ja_tinha"}
        proc_id, pub, proc = self.processo_do_item(it)
        ref_data, duvida = referencia_segura(self.ej, pub)   # na dúvida, conta a menos (04/12)
        data_pub = ref_data.isoformat() if ref_data else ""
        if not data_pub:
            self.linhas.append(f"⚠️ Não achei a data de publicação do {rotulo} no EasyJur. " +
                               (f"Para lançar, {self.dica_manual(num)}" if self.natural
                                else f"Lance com: PRAZO {num} fatal DD/MM interno DD/MM"))
            return {"resultado": "sem_data_publicacao", "id_processo": proc_id}
        wf_nome = wf_nome or self.nome_workflow(wf_id)
        acao = _acao_do_workflow(wf_nome) or f"Prazo do workflow {wf_id}"
        descricao = descricao_prazo(acao, proc, pub, f"Origem: OK pelo WhatsApp ({self.adv['nome']}, item {num} "
                                                     f"do resumo), workflow {wf_id}", detalhe_acao=wf_nome)
        r = self.ej.chamar("create_agenda", tipo="PRAZO", id_advogado=self.adv["id"],
                           subtipo=wf_id,
                           data_publicacao=data_pub, codigo_publicacao=ref, descricao=descricao,
                           **self.vinculos(proc_id, proc)) or {}
        novo = (r.get("data") or {}).get("id") if isinstance(r, dict) else None
        # confere no EasyJur as datas que ele calculou (o programa nunca calcula prazo)
        criado = next((a for a in self.prazo_aberto_da_publicacao(ref) if a.get("id") == novo), None) \
            or (r.get("data") if isinstance(r, dict) else None) or {}
        fatal, interno = _data_iso(criado.get("data_fim")), _data_iso(criado.get("data"))
        fatal_ej, interno_ej = fatal, interno
        # na dúvida, conta a menos: o interno fica 2 dias úteis antes do fatal contando o feriado duvidoso como
        # feriado; se der mais cedo que o do EasyJur, o mesmo prazo é puxado para a data mais cedo
        if fatal and interno and novo:
            seguro = dias_uteis_antes(self.ej, fatal, 2, self.hoje)
            if seguro < interno:
                try:
                    self.ej.chamar("update_agenda", agenda_id=novo, data=seguro.isoformat(), data_fim=fatal.isoformat())
                    interno = seguro
                    duvida = "; ".join(x for x in (duvida, "puxei a data interna para antes de um possível feriado "
                                                              "local") if x)
                except Exception as erro:
                    if type(erro).__name__ == "OrcamentoEasyJur":
                        raise
        self.marcar_lida(num, it)
        if self.linhas and self.linhas[-1].startswith("✅"):
            self.linhas.pop()  # a linha "Lida" fica implícita no prazo (o ⚠️ de leitura não marcada fica)
        aviso = "" if proc_id else " ⚠️ sem vínculo com processo (não achei no EasyJur)"
        if duvida:
            aviso += f" ⚠️ Na dúvida, contei a menos: {duvida}. Confira."
        if fatal and fatal < self.hoje:
            aviso += " ⚠️ a data fatal calculada já passou: confira com urgência"
        elif interno and interno < self.hoje:
            aviso += " ⚠️ a data interna calculada já passou"
        nome_wf = WORKFLOWS.get(wf_id) or wf_nome or "workflow " + str(wf_id)
        if self.natural:
            self.linhas.append(f"✅ Prazo cadastrado no EasyJur ({rotulo}): {nome_wf.lower()}, fatal {_ddmm_iso(fatal)}, "
                               f"interno {_ddmm_iso(interno)}.{aviso} Se alguma data estiver errada, me diga a certa "
                               f"que eu corrijo este mesmo prazo.")
        else:
            self.linhas.append(f"✅ Prazo cadastrado: {rotulo} — fatal {_ddmm_iso(fatal)}, interno {_ddmm_iso(interno)} "
                               f"({wf_nome or 'workflow ' + str(wf_id)}){aviso} (id {novo})\n"
                               f"_Data errada? Responda PRAZO {num} fatal DD/MM interno DD/MM e eu corrijo este mesmo prazo._")
        return {"resultado": "cadastrado", "id_processo": proc_id, "fatal_easyjur": fatal_ej,
                "interno_easyjur": interno_ej}

    def prazo_ou_tarefa(self, cmd, linha):
        m = re.match(r"^\s*\w+\s+([AaMm]?\d{1,3})[\s,]+(.*)$", linha)
        num, resto = num_item(m.group(1)), m.group(2)
        it = self.item(num)
        fatal, interno_escolhido = datas_do_prazo(resto, self.hoje) if cmd == "PRAZO" else (data_br(resto, self.hoje), None)
        if not it:
            return
        if not fatal:
            self.linhas.append(f"❓ Não entendi a data: {linha.strip()[:60]}." +
                               ("" if self.natural else f" Exemplo: {self.exemplo([num])}"))
            return
        if interno_escolhido and interno_escolhido > fatal:
            self.linhas.append(f"❓ A data interna ({ddmm(interno_escolhido)}) ficou depois da fatal ({ddmm(fatal)}). "
                               f"Exemplo: PRAZO {num} fatal {ddmm(fatal)} interno {ddmm(fatal - timedelta(days=2))}")
            return
        texto = re.sub(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b", "", resto)
        texto = re.sub(r"(?i)\b(fatal|interno|interna|int\.?)\b\s*:?", "", texto)
        texto = re.sub(r"\s+", " ", texto).strip(" ,.-")
        tipo, ref = it["ref"]
        if cmd == "PRAZO" and tipo == "P":
            # correção de um prazo cadastrado pelo OK: altera o mesmo prazo, sem criar outro
            do_ok = [a for a in self.prazo_aberto_da_publicacao(ref)
                     if "OK pelo WhatsApp" in (a.get("descricao") or "")]
            if do_ok:
                interno = interno_escolhido or dias_uteis_antes(self.ej, fatal, 2, self.hoje)
                fatal_ej, interno_ej = _data_iso(do_ok[0].get("data_fim")), _data_iso(do_ok[0].get("data"))
                self.decisao(num, it, "divergencia", resultado="corrigido", fatal=fatal, interno=interno,
                             fatal_easyjur=fatal_ej, interno_easyjur=interno_ej,
                             dif_fatal_dias=(fatal - fatal_ej).days if fatal_ej else None)
                self.ej.chamar("update_agenda", agenda_id=do_ok[0]["id"], data=interno.isoformat(),
                               data_fim=fatal.isoformat())
                self.linhas.append(f"✅ Prazo corrigido: {self.rotulo(num, it)} — fatal {ddmm(fatal)}, "
                                   f"interno {ddmm(interno)}" + ("" if self.natural else f" (id {do_ok[0]['id']})"))
                return
        proc_id, pub, proc = self.processo_do_item(it)
        args = {"id_advogado": self.adv["id"], "data_fim": fatal.isoformat(), **self.vinculos(proc_id, proc)}
        if cmd == "PRAZO":
            # o advogado escolhe a data interna; sem ela, 2 dias úteis antes da fatal (pedido da usuária, 23/10)
            interno = interno_escolhido or dias_uteis_antes(self.ej, fatal, 2, self.hoje)
            args.update(tipo="PRAZO", data=interno.isoformat(),
                        descricao=descricao_prazo(texto or "Prazo", proc, pub,
                                                  f"Origem: PRAZO pelo WhatsApp ({self.adv['nome']}, item {num} "
                                                  f"do resumo) (criado pelo WhatsApp)"))
            if tipo == "P":
                args.update(codigo_publicacao=ref,
                            data_publicacao=str((pub or {}).get("dataPublicacao") or "")[:10] or None)
        else:
            args.update(tipo="TAREFA", data=fatal.isoformat(),
                        descricao=descricao_prazo(texto or "Tarefa", proc, pub,
                                                  f"Origem: TAREFA pelo WhatsApp ({self.adv['nome']}, item {num} "
                                                  f"do resumo) (criado pelo WhatsApp)"))
        r = self.ej.chamar("create_agenda", **args) or {}
        novo = (r.get("data") or {}).get("id") if isinstance(r, dict) else None
        aviso = "" if proc_id else " ⚠️ sem vínculo com processo (não achei no EasyJur)"
        if cmd == "PRAZO":
            self.marcar_lida(num, it)
            if self.linhas and self.linhas[-1].startswith("✅"):
                self.linhas.pop()  # a linha "Lida" fica implícita no prazo (o ⚠️ de leitura não marcada fica)
            if self.natural:
                dica = "" if interno_escolhido else " A data interna ficou 2 dias úteis antes; se quiser outra, me diga."
                self.linhas.append(f"✅ Prazo criado no EasyJur ({self.rotulo(num, it)}): fatal {ddmm(fatal)}, "
                                   f"interno {ddmm(interno)}.{aviso}{dica}")
            else:
                dica = ("" if interno_escolhido else
                        f"\n_Data interna padrão (2 dias úteis antes). Para escolher outra: PRAZO {num} fatal "
                        f"{ddmm(fatal)} interno DD/MM_")
                self.linhas.append(f"✅ Prazo criado: item {num} — {it['processo'] or ref} — fatal {ddmm(fatal)}, "
                                   f"interno {ddmm(interno)}{aviso} (id {novo}){dica}")
            ref_wf = referencia_segura(self.ej, pub)[0] if tipo == "P" else None
            data_pub = ref_wf.isoformat() if ref_wf else ""
            fatal_ej, interno_ej = self.datas_do_workflow((it.get("workflow") or (None,))[0], data_pub)
            self.decisao(num, it, "prazo_manual", resultado="criado", id_processo=proc_id, fatal=fatal,
                         interno=interno, fatal_easyjur=fatal_ej, interno_easyjur=interno_ej,
                         dif_fatal_dias=(fatal - fatal_ej).days if fatal_ej else None)
        else:
            self.linhas.append(f"✅ Tarefa criada no EasyJur ({self.rotulo(num, it)}) para {ddmm(fatal)}.{aviso}"
                               if self.natural else f"✅ Tarefa criada: item {num} — {ddmm(fatal)}{aviso} (id {novo})")
            self.decisao(num, it, "tarefa", resultado="criado", id_processo=proc_id)

    def agendar(self, linha):
        dia = data_br(linha, self.hoje)
        ini, fim = horas(linha)
        assunto = re.sub(r"^\s*(agendar|agende|agenda)\b(\s+na minha agenda)?", "", linha, flags=re.I)
        assunto = re.sub(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b|\b\d{1,2}(?:[:h]\d{2}|h)\b", " ", assunto)
        assunto = re.sub(r"\b(?:item\s*)?\d{1,3}\s*,|\b(hoje|amanh[ãa]|para o dia|no dia|dia|às|as|das|até|ate|de)\b",
                         " ", assunto, flags=re.I)
        assunto = re.sub(r"(?i)\b(dra?\.?\s*)?(fernanda|danielle|dani)\b\s*,?", " ", assunto)
        assunto = re.sub(r"(?i)assunto\s*:", " ", assunto)
        assunto = re.sub(r"\s+", " ", assunto).strip(" ,.:-") or "Compromisso"
        if not dia:
            self.linhas.append("❓ Não entendi a data. Exemplo: AGENDAR 10/10 14h assunto")
            return
        if not ini:
            self.linhas.append(f"❓ Qual horário para \"{assunto[:50]}\" em {ddmm(dia)}? "
                               f"Exemplo: AGENDAR {ddmm(dia)} 14h {assunto[:30]}")
            return
        a = norm(assunto)
        tipo = ("AUDIENCIA" if "audiencia" in a else "PERICIA" if "pericia" in a else
                "REUNIAO" if "reuniao" in a else "ATENDIMENTO" if ("atendimento" in a or "consulta" in a)
                else "TAREFA")
        r = self.ej.chamar("create_agenda", tipo=tipo, id_advogado=self.adv["id"], data=dia.isoformat(),
                           data_fim=dia.isoformat(), hora_inicio=ini, hora_fim=fim or mais_uma_hora(ini),
                           descricao=assunto + " (criado pelo WhatsApp)") or {}
        novo = (r.get("data") or {}).get("id") if isinstance(r, dict) else None
        import agenda_advogado
        google = agenda_advogado.depois_da_ficha(
            {"op": "AGENDA", "tipo": tipo, "data": dia, "hora": ini, "fim": fim or mais_uma_hora(ini), "desc": assunto},
            f"agenda nº {novo}" if novo else "", self.adv.get("chave"), self.zaia) if novo else ""
        extra = google or (" ℹ️ Gravei só no EasyJur; para o Google Agenda, peça ao assistente em texto livre."
                           if "google" in norm(linha) else "")
        self.linhas.append(f"📅 Agendado: {DIAS_SEMANA[dia.weekday()]} {ddmm(dia)} {ini.replace(':', 'h')} — "
                           f"{assunto} ({tipo.lower()}, id {novo}){extra}")

    def enviar_cliente(self, num, texto_editado=None):
        r = self.rascunhos.get(num)
        if not r:
            com = [k for k in self.rascunhos if k not in self.enviados]
            dica = (f" Itens com rascunho: {', '.join(com)} (ex.: *CLIENTE {com[0]}*)." if com else
                    " Para mandar uma mensagem sua, peça em texto normal: \"mande para o cliente do item "
                    f"{num} que ...\"")
            self.linhas.append(f"❓ O item {num} não tem rascunho para o cliente (sem celular no cadastro?).{dica}")
            return
        if num in self.enviados:
            self.linhas.append(f"⚠️ O item {num} já foi enviado a {r['nome']}. Para outra mensagem, peça ao assistente.")
            return
        texto = texto_editado or r["texto"]
        if not texto or "⟨" in texto:
            self.linhas.append(f"❓ O rascunho do item {num} está incompleto. Responda CLIENTE {num}: seu texto")
            return
        ok = enviar_ao_cliente(self.zaia, r["tel"], self.adv["assinatura"], texto)
        self.enviados.add(num)
        if num.startswith("D"):  # lista de documentos: vira nota no contato (a Annie e a cobrança M1-M6 leem)
            try:
                import lista_documentos
                lista_documentos.registrar_aprovada(self.zaia, r["tel"], texto, self.adv)
            except Exception as erro:
                _log(f"nota da lista de documentos não gravada: {type(erro).__name__}")
        if not ok:
            conferir_depois(r["tel"], self.adv["assinatura"], texto, self.adv["tel"],
                            f"a mensagem do item {num} ({r['nome']})", datetime.now(timezone.utc))
        self.linhas.append(f"✅ Cliente avisado: item {num} — {r['nome']}" if ok else
                           f"⏳ Cliente avisado: item {num} — {r['nome']} (a Za.Ia demorou a confirmar; eu confiro "
                           f"sozinho na conversa do cliente e te aviso — não precisa pedir de novo)")

    def cliente(self, resto):
        r = norm(resto)
        if re.fullmatch(r"t\s+tod[oa]s", r):
            nums = [k for k in self.rascunhos if k.startswith("T")]
        elif re.fullmatch(r"tod[oa]s", r):
            nums = [k for k in self.rascunhos if not k.startswith(("T", "D"))]
        else:
            nums = [num_item(x) for x in RE_LISTA_CLI.findall(resto)]
        if not nums:
            self.linhas.append("❓ Não há rascunhos para clientes no resumo mais recente.")
        for num in nums:
            self.enviar_cliente(num)

    def descartar(self, resto):
        for num in [num_item(x) for x in RE_LISTA_CLI.findall(resto)]:
            if num not in self.rascunhos:
                self.linhas.append(f"❓ Não achei a lista {num} dos últimos 4 dias.")
            elif num in self.enviados:
                self.linhas.append(f"⚠️ A lista {num} já tinha saído ou sido descartada.")
            else:
                self.enviados.add(num)
                self.linhas.append(f"🗑️ Descartado: item {num} — nada vai ao cliente.")

    def cliente_texto(self, linha):
        m = re.match(r"^\s*\*?cliente\s+([amtd]?\d{1,3})\s*[:\-]\s*(.+)$", linha, re.I | re.S)
        self.enviar_cliente(num_item(m.group(1)), m.group(2).strip().rstrip("*").strip())

    def agenda(self, quem_id, titulo):
        fim = self.hoje + timedelta(days=1)
        itens = (self.ej.chamar("list_agenda", id_responsavel_qualquer=quem_id, data_interna_inicio=self.hoje.isoformat(),
                                data_interna_fim=fim.isoformat(), page_size=100, ordenacao="1") or {}).get("data") or []
        itens = [i for i in itens if i.get("status") in ("A", "N", "P")]
        if not itens:
            self.linhas.append(f"📅 {titulo}: nada para hoje e amanhã.")
            return
        linhas = [f"📅 {titulo} (hoje e amanhã):"]
        for i in sorted(itens, key=lambda i: (str(i.get("data")), str(i.get("hora_inicio")))):
            h = str(i.get("hora_inicio") or "")[:5]
            h = "" if h in ("", "00:00") else " " + h.replace(":", "h")
            desc = re.sub(r"\s+", " ", str(i.get("descricao") or ""))[:70]
            cli = (i.get("nome_cliente") or "").strip()
            linhas.append(f"• {str(i.get('data'))[8:10]}/{str(i.get('data'))[5:7]}{h} · {i.get('tipo', '').lower()}"
                          f"{' · ' + cli if cli else ''} · {desc}")
        self.linhas.append("\n".join(linhas))


def linhas_de_comando(texto):
    """[(linha, (comando, resto))]; o texto de "CLIENTE 2: ..." pode continuar nas linhas seguintes."""
    saida = []
    for linha in (texto or "").splitlines():
        if not linha.strip():
            continue
        # "lida 2 manter 1" numa linha só são dois comandos (caso de 29/10: o MANTER sumia dentro do LIDA)
        # só divide linha que já começa com LIDA/MANTER (texto ao cliente com "lida 2 vezes" não vira comando)
        c = classificar_linha(linha)
        partes = re.split(r"[\s,;]+(?=(?:lidas?|lido|manter)\s+[amtAMT]?\d)", linha, flags=re.I) \
            if c and c[0] in ("LIDA", "MANTER") else [linha]
        for l in partes:
            c = classificar_linha(l)
            if c:
                saida.append((l, c))
            elif saida and saida[-1][1][0] == "CLIENTE_TEXTO":
                saida[-1] = (saida[-1][0] + "\n" + l, saida[-1][1])
    return saida


def comandos_do_resumo(zaia, ej_fn, adv, msgs, agora, contagem, so_cliente=False):
    """so_cliente: no privado do Dr. Lucas (sem resumo matinal), só os comandos CLIENTE."""
    ja = "\n".join(m.get("content") or "" for m in msgs if m.get("sender") != "CONTACT")
    hoje = agora.astimezone(BRT).date()
    for m in msgs:
        if m.get("sender") != "CONTACT" or m.get("contentType") not in (None, "CHAT", "TEXT"):
            continue
        quando = ler_iso(m["createdAt"])
        if quando < COMECO or agora - quando > JANELA_COMANDO or marca(m) in ja or m["id"] in _feitos:
            continue
        linhas = linhas_de_comando(m.get("content"))
        if so_cliente:
            linhas = [(l, c) for l, c in linhas if c[0].startswith("CLIENTE") or c[0] == "NAO_DOC"]
        if not linhas:
            continue
        resumo_em, itens = resumo_vigente(msgs, m["createdAt"])
        rascunhos, enviados = rascunhos_vigentes(msgs, m["createdAt"])
        _feitos.add(m["id"])
        exe = Execucao(ej_fn, adv, hoje, itens, zaia, rascunhos, enviados, resumo_em)
        exe.agora = agora
        for linha, (cmd, resto) in linhas:
            exe.cmd = cmd.replace("_TEXTO", "")
            try:
                if cmd == "CLIENTE":
                    exe.cliente(resto)
                elif cmd == "CLIENTE_TEXTO":
                    exe.cliente_texto(linha)
                elif cmd == "NAO_DOC":
                    exe.descartar(resto)
                elif cmd in ("LIDA", "MANTER", "PRAZO", "TAREFA", "OK") and not itens:
                    exe.linhas.append(f"❓ Não achei resumo recente para \"{linha.strip()[:40]}\". Esses comandos "
                                      f"valem para o resumo das 7h30 dos últimos 4 dias. Para outro pedido, "
                                      f"escreva normalmente (ex.: \"agende reunião com Maria dia 22/10 às 14h\").")
                elif cmd == "LIDA":
                    exe.lida(resto)
                elif cmd == "MANTER":
                    exe.manter(resto)
                elif cmd == "OK":
                    exe.ok(resto)
                elif cmd in ("PRAZO", "TAREFA"):
                    exe.prazo_ou_tarefa(cmd, linha)
                elif cmd == "AGENDAR":
                    exe.agendar(linha)
                elif cmd == "MINHA AGENDA":
                    exe.agenda(adv["id"], "Sua agenda")
                elif cmd == "AGENDA":
                    exe.agenda(AGENDA_POR_NOME[resto], f"Agenda de {resto.capitalize()}")
            except Exception as erro:
                if type(erro).__name__ == "OrcamentoEasyJur":
                    raise
                exe.linhas.append(f"⚠️ Não consegui executar \"{linha.strip()[:40]}\": {motivo_erro(erro)}")
        if exe.decisoes:  # base de decisões da controladoria (gravada no ramo sinal pelo controladoria_decisoes)
            try:
                import controladoria_decisoes
                controladoria_decisoes.anotar(exe.decisoes, _log)
                contagem["decisoes"] = contagem.get("decisoes", 0) + len(exe.decisoes)
            except Exception as erro:
                _log(f"decisões não anotadas: {type(erro).__name__}")
        if exe.linhas:
            zaia.chamar("enviar_mensagem", assinatura="ia", numero=adv["tel"], texto="\n".join(exe.linhas) + f"\n_{marca(m)}_")
            contagem["comandos"] = contagem.get("comandos", 0) + len(linhas)
            _log(f"{len(linhas)} comando(s) executado(s) para {adv['chave']}")


# ------------------------------------------------------------------ pendências do Dr. Lucas
# "*2) MARIA* — 📞 5594..." (a rotina às vezes escreve "*[2]) MARIA*")
RE_BLOCO = re.compile(r"\*\[?(\d{1,2})\]?\)\s*([^*]+)\*\s*[—–-]\s*📞\s*\+?(\d{10,13})")
RE_SUGESTAO = re.compile(r"✍️\s*Sugest[aã]o:\s*\"(.*?)\"(.*)$", re.S)


def relatorio_lucas(msgs, antes_de):
    rel = [m for m in msgs if m.get("sender") != "CONTACT" and "PENDÊNCIAS DR. LUCAS" in (m.get("content") or "")[:60]
           and m["createdAt"] < antes_de]
    if not rel:
        return None, {}
    ultimo = ler_iso(rel[-1]["createdAt"])
    texto = "\n".join(m["content"] for m in rel if ultimo - ler_iso(m["createdAt"]) < timedelta(minutes=15))
    itens = {}
    blocos = RE_BLOCO.split(texto)
    # split devolve [antes, num, nome, tel, corpo, num, nome, tel, corpo, ...]
    for i in range(1, len(blocos) - 3, 4):
        num, nome, tel, corpo = blocos[i], blocos[i + 1].strip(), blocos[i + 2], blocos[i + 3]
        s = RE_SUGESTAO.search(corpo.split("━━")[0])
        if s:
            texto_sug = s.group(1).strip()
            itens[num] = {"nome": nome, "tel": tel, "texto": texto_sug,
                          "alerta": "⚠️" in s.group(2).split("\n")[0] or "⟨" in texto_sug}
    # sugestões novas geradas a partir de áudio substituem a do item
    for m in msgs:
        t = m.get("content") or ""
        n = re.search(r"Nova sugest[aã]o (\d{1,2})\*.*?\n\"(.*?)\"", t, re.S)
        if m.get("sender") != "CONTACT" and n and ler_iso(m["createdAt"]) > ultimo and n.group(1) in itens:
            itens[n.group(1)].update(texto=n.group(2).strip(), alerta="⟨" in n.group(2))
    return ultimo, itens


def ordens_lucas(texto):
    """Lista de (acao, numero, texto_editado) na ordem em que aparecem."""
    ordens, edit = [], None
    for linha in texto.splitlines():
        n = norm(linha)
        if re.match(r"^(ok|nao|reuniao)\s+v?\s*\d{4}\.?$", n):
            continue  # "OK 2455": decisão do parecer do fechador, não item do relatório (28/11)
        m_ok = re.match(r"^ok\s+(todas|todos|[\d\s,e]+)\.?$", n)
        m_nao = re.match(r"^nao\s+(todas|todos|[\d\s,e]+)\.?$", n)
        m_ed = re.match(r"^\s*editar\s+(\d{1,2})\s*[:\-]\s*(.*)$", linha, re.I)
        if m_ok or m_nao or m_ed:
            if edit:
                ordens.append(edit)
                edit = None
        if m_ok:
            alvo = m_ok.group(1)
            if alvo.startswith("tod"):
                ordens.append(("OK", "TODAS", None))
            else:
                ordens += [("OK", x, None) for x in re.findall(r"\d{1,2}", alvo)]
        elif m_nao:
            alvo = m_nao.group(1)
            if alvo.startswith("tod"):
                ordens.append(("NAO", "TODAS", None))
            else:
                ordens += [("NAO", x, None) for x in re.findall(r"\d{1,2}", alvo)]
        elif m_ed:
            edit = ("EDITAR", m_ed.group(1), m_ed.group(2))
        elif edit:
            edit = (edit[0], edit[1], (edit[2] + "\n" + linha).strip())
    if edit:
        ordens.append(edit)
    return [(a, n, (t or "").strip() or None) for a, n, t in ordens]


def tirar_etiqueta(zaia, tel, nome_etiqueta):
    contatos = (zaia.chamar("buscar_contatos", query=tel, limit=3) or {}).get("contatos") or []
    for c in contatos:
        if re.sub(r"\D", "", c.get("phone") or "") != tel:
            continue
        for lab in c.get("labels") or []:
            if norm(lab.get("name")) == norm(nome_etiqueta):
                zaia.chamar("remover_etiqueta_contato", contatoId=c["id"], etiquetaId=lab["id"])


def aprovacoes_lucas(zaia, msgs, agora, contagem, enviar=True):
    ja = "\n".join(m.get("content") or "" for m in msgs if m.get("sender") != "CONTACT")
    for m in msgs:
        if m.get("sender") != "CONTACT" or m.get("contentType") not in (None, "CHAT", "TEXT"):
            continue
        quando = ler_iso(m["createdAt"])
        if quando < COMECO or agora - quando > JANELA_COMANDO or marca(m) in ja or m["id"] in _feitos:
            continue
        ordens =ordens_lucas(m.get("content") or "")
        if not ordens:
            continue
        rel_em, itens = relatorio_lucas(msgs, m["createdAt"])
        if not rel_em or quando - rel_em > JANELA_RELATORIO:
            continue  # "OK 2" sem relatório recente não é para cá
        _feitos.add(m["id"])
        linhas = []
        if any(a == "NAO" and n == "TODAS" for a, n, _ in ordens):
            ordens = [o for o in ordens if o[1] != "TODAS"] + [("NAO", k, None) for k in itens]
        if any(a == "OK" and n == "TODAS" for a, n, _ in ordens):
            ordens = [o for o in ordens if o[1] != "TODAS"] + [("OK", k, None) for k, v in itens.items()
                                                                if not v["alerta"]]
        for acao, num, texto in ordens:
            it = itens.get(num)
            if not it:
                linhas.append(f"❓ Não achei o item {num} no relatório de pendências.")
                continue
            if acao == "NAO":
                # NÃO = o Dr. Lucas encerrou o assunto com esse cliente: sai a etiqueta PENDÊNCIA LUCAS e o
                # cliente não volta no relatório das 17h30 até escrever de novo (pedido da usuária, 13/11)
                tirou = True
                if enviar:
                    try:
                        tirar_etiqueta(zaia, it["tel"], DR_LUCAS["etiqueta"])
                    except Exception as erro:
                        tirou = False
                        _log(f"etiqueta não retirada: {type(erro).__name__}")
                linhas.append(f"⏭️ Item {num} ({it['nome']}) não enviado" +
                              (" e tirei a etiqueta PENDÊNCIA LUCAS. Ele só volta ao relatório se escrever de novo"
                               if tirou else f". A etiqueta PENDÊNCIA LUCAS não saiu, mande NÃO {num} de novo"))
                continue
            texto = texto if acao == "EDITAR" else (None if it["alerta"] else it["texto"])
            if not texto:
                linhas.append(f"❓ Item {num} tem um trecho para completar ⟨…⟩. Responda EDITAR {num}: seu texto")
                continue
            if "⟨" in texto:
                linhas.append(f"❓ O texto do item {num} ainda tem ⟨ ⟩. Corrija com EDITAR {num}: texto")
                continue
            if enviar:
                ok = enviar_ao_cliente(zaia, it["tel"], DR_LUCAS["assinatura"], texto)
                if not ok:
                    conferir_depois(it["tel"], DR_LUCAS["assinatura"], texto, DR_LUCAS["tel"],
                                    f"a mensagem do item {num} ({it['nome']})", datetime.now(timezone.utc))
                try:
                    tirar_etiqueta(zaia, it["tel"], DR_LUCAS["etiqueta"])
                except Exception as erro:  # etiqueta não pode impedir a confirmação
                    _log(f"etiqueta não retirada: {type(erro).__name__}")
            linhas.append(f"✅ Enviado para {it['nome']} (item {num})" if not enviar or ok else
                          f"⏳ Enviado para {it['nome']} (item {num}) — a Za.Ia demorou a confirmar; eu confiro "
                          f"sozinho na conversa do cliente e te aviso")
            contagem["respostas_lucas"] = contagem.get("respostas_lucas", 0) + 1
        if linhas:
            zaia.chamar("enviar_mensagem", assinatura="ia", numero=DR_LUCAS["tel"], texto="\n".join(linhas) + f"\n_{marca(m)}_")
            _log(f"{len(ordens)} ordem(ns) do relatório de pendências tratada(s)")


# ------------------------------------------------------------------ rodada
def rodada(zaia, ej_fn, agora=None, contagem=None):
    """Chamada pelo despachante a cada minuto; trabalha no máximo a cada 2 minutos."""
    agora = agora or datetime.now(timezone.utc)
    contagem = contagem if contagem is not None else {}
    lidas = {}  # telefone -> mensagens baixadas nesta rodada (o porteiro reaproveita)
    if _estado["ultima"] and agora - _estado["ultima"] < INTERVALO:
        return lidas
    _estado["ultima"] = agora
    try:
        conferir_envios(zaia, agora)
    except Exception as erro:
        _log(f"conferência de envios falhou: {type(erro).__name__}")
    for adv, tarefa in [(a, "resumo") for a in ADVOGADAS_RESUMO] + [(DR_LUCAS, "lucas")]:
        try:
            conv = (zaia.chamar("buscar_conversa_por_telefone", telefone=adv["tel"]) or {}).get("conversa")
            if not conv:
                continue
            chave = adv["tel"] + tarefa
            if _estado["visto"].get(chave) == conv.get("lastMessageAt"):
                continue  # nada novo desde a última leitura: não baixa a conversa inteira
            import matinal  # a mensagem única da manhã volta a ser uma mensagem por seção (resumo, retorno...)
            msgs = matinal.expandir(sorted((zaia.chamar("ler_conversa", conversaId=conv["id"]) or {}).get("messages", []),
                                           key=lambda x: x["createdAt"]))
            lidas[adv["tel"]] = msgs
            if tarefa == "resumo":
                comandos_do_resumo(zaia, ej_fn, adv, msgs, agora, contagem)
            else:
                aprovacoes_lucas(zaia, msgs, agora, contagem)
                comandos_do_resumo(zaia, ej_fn, adv, msgs, agora, contagem, so_cliente=True)
            _estado["visto"][chave] = conv.get("lastMessageAt")
        except Exception as erro:
            if type(erro).__name__ == "OrcamentoEasyJur":
                raise
            _log(f"falhou ({adv['chave']}): {type(erro).__name__}: {str(erro)[:300]}")
    return lidas
