"""Andamentos vagos explicados pelo DJEN ("↳ o que foi"), fase 2 do plano dos andamentos detalhados (D100, 05/12/2026).

O DJEN (comunicaapi.pje.jus.br) responde 403 à VPS e à nuvem do Claude, mas 200 ao PC do escritório. Por isso:
1. PEDIDOS (VPS). A sub-rotina 36 (fase_processual.py) já lê o texto dos andamentos novos uma vez por dia útil (7h–9h).
   Os que ela trata como NEUTROS (juntada, certidão, conclusos, expedição, intimação...: os vagos) e que são de processo
   de uma advogada ligada (DETALHE_ADVOGADAS, padrão danielle) viram pedidos em ~/despachante/estado/djen_pedidos.json:
   só o número do processo e a janela de datas. Zero chamada extra ao EasyJur.
2. CONSULTA (PC). A tarefa do Windows "Esteves Advocacia - DJEN dos andamentos vagos" (djen_ponte.py, fora deste
   repositório) busca os pedidos por SSH, faz 1 consulta ao DJEN por processo (pausa de ~1 s) e devolve
   ~/despachante/estado/djen_respostas.json. O PC não decide nada: só repassa o que o DJEN publicou.
3. ENTREGA (VPS, aqui). A cada rodada do plantão, se chegaram as respostas de hoje, casa cada andamento vago com a
   publicação do mesmo processo (do dia do andamento até 3 dias úteis depois; "expedido intimação a X" prefere a
   publicação com X entre os destinatários) e monta, por REGRA FIXA e sem IA, a linha
   "↳ o que foi: <tipo> · para <destinatários> · "<trecho>" (DJEN de DD/MM)". O trecho começa no dispositivo
   ("ante o exposto", "isto posto"...) ou, sem ele, na intimação, e tem até 300 caracteres. Nada casou: o andamento não
   aparece (a fase 1, no Resumo matinal, já cobre com a tabela fixa) e entra só na contagem "(+N sem publicação)".
   Até 8h10 a parte vai para a mensagem única das 8h15 (sub-rotina 38, `matinal.entregar`); depois, sai sozinha, até
   HORA_LIMITE. Passou da hora sem resposta do PC: a parte não sai e o Dr. Lucas recebe 1 aviso curto no dia (nunca a
   advogada).
4. SUB-ROTINA 36. Publicação de sentença, acórdão ou homologação num processo com andamento vago vira só "verificar"
   (seção "Fase processual (DJEN)", ao Dr. Lucas). Nunca grava fase.

Chaves: DETALHE_ANDAMENTOS = simulacao (padrão: a seção vai só ao Dr. Lucas, marcada 🧪) | 1 (vai à advogada) | 0;
o arquivo ~/despachante/estado/detalhe_andamentos_desligado também desliga. DETALHE_ADVOGADAS = danielle.
No VPS, ligado (= 1) desde 08/12/2026 pelo segredos.json: a seção vai à Dra. Danielle, a pedido do Dr. Lucas.
Privacidade (repositório PÚBLICO): log só com contagens. Pedidos, respostas e o estado do dia ficam só na pasta de
estado da VPS (fora do clone e do banco), são apagados depois da entrega e, no máximo, no dia útil seguinte.
"""
import hashlib
import json
import os
import re
import unicodedata
from datetime import date, datetime, time, timedelta, timezone

BRT = timezone(timedelta(hours=-3))
LUCAS = 344268
IDS = {344269: "danielle", 378457: "fernanda", 344268: "lucas"}
NOMES = {"danielle": "Dra. Danielle", "fernanda": "Dra. Fernanda", "lucas": "Dr. Lucas"}
SECAO = "O que foi (DJEN)"
SECAO_SIM = "Simulação: o que foi (DJEN)"
SECAO_FASE = "Fase processual (DJEN)"
ARQ_PEDIDOS = "djen_pedidos.json"
ARQ_RESPOSTAS = "djen_respostas.json"
ARQ_DIA = "detalhe_andamentos_dia.json"
HORA_LIMITE = time(12, 0)       # depois disto, sem resposta do PC, a parte do dia não sai mais
DIAS_DEPOIS = 3                 # janela de casamento: do dia do andamento até 3 dias úteis depois
MAX_ITENS = 25                  # andamentos com detalhe por mensagem
TAM_TRECHO = 300
_mem = {}


def _log(msg):
    print(f"[{datetime.now(BRT):%d/%m %H:%M:%S}] detalhe dos andamentos: {msg}", flush=True)


# ------------------------------------------------------------------ chaves e arquivos
def pasta():
    return os.environ.get("ESTADO_DIR") or (os.path.expanduser("~/despachante/estado")
                                            if os.environ.get("PLANTAO_LOCAL") == "vps" else "")


def modo():
    """'0' (desligado), 'simulacao' (padrão) ou '1'. Sem pasta de estado (reserva do GitHub) fica desligado: o PC só
    alcança a VPS."""
    p = pasta()
    if not p or os.path.exists(os.path.join(p, "detalhe_andamentos_desligado")):
        return "0"
    v = (os.environ.get("DETALHE_ANDAMENTOS") or "simulacao").strip().lower()
    return "0" if v in ("0", "nao", "não", "off", "desligado") else "1" if v in ("1", "sim", "on", "ligado") \
        else "simulacao"


def advogadas():
    return [x.strip().lower() for x in (os.environ.get("DETALHE_ADVOGADAS") or "danielle").split(",") if x.strip()]


def _caminho(nome):
    return os.path.join(pasta(), nome)


def _ler(nome):
    try:
        with open(_caminho(nome), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _gravar(nome, valor):
    os.makedirs(pasta(), exist_ok=True)
    arq = _caminho(nome)
    with open(arq + ".tmp", "w", encoding="utf-8") as f:
        json.dump(valor, f, ensure_ascii=False)
    os.replace(arq + ".tmp", arq)
    try:
        os.chmod(arq, 0o600)
    except OSError:
        pass


def _apagar(*nomes):
    for n in nomes:
        try:
            os.remove(_caminho(n))
        except OSError:
            pass


# ------------------------------------------------------------------ texto
def _sem_acento(t):
    t = unicodedata.normalize("NFD", str(t or ""))
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower()


def limpar_html(t):
    t = re.sub(r"(?i)<br\s*/?>|</p>|</div>", "\n", str(t or ""))
    t = re.sub(r"<[^>]+>", " ", t)
    for a, b in (("&nbsp;", " "), ("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&#39;", "'")):
        t = t.replace(a, b)
    return " ".join(t.split())


def digitos(n):
    return "".join(c for c in str(n or "") if c.isdigit())


def mascara(n):
    d = digitos(n)
    if len(d) != 20:
        return str(n or "")
    return f"{d[:7]}-{d[7:9]}.{d[9:13]}.{d[13]}.{d[14:16]}.{d[16:]}"


# Onde começa o trecho: o dispositivo (o último "ante o exposto"...) ou, sem ele, a intimação.
RE_DISPOSITIVO = re.compile(r"ante o exposto|diante do exposto|pelo exposto|isto posto|posto isso|dispositivo|"
                            r"julgo (?:procedente|improcedente|parcialmente|extint)|homologo|defiro|indefiro|"
                            r"dou provimento|nego provimento|acordam")
RE_INTIMACAO = re.compile(r"fica(?:m)? (?:a parte |o |a |as |os )?\w*\s?intimad|intime-se|intimem-se|notifique-se|"
                          r"intimad|notificad|para,? querendo|no prazo de")


def trecho(texto, tamanho=TAM_TRECHO):
    """Até `tamanho` caracteres a partir do dispositivo (último marcador) ou da intimação; sem marcador, o começo."""
    t = limpar_html(texto)
    n = _sem_acento(t)
    if len(n) != len(t):        # caractere que muda de tamanho ao tirar o acento: usa o texto como está
        n = t.lower()
    ini = 0
    disp = list(RE_DISPOSITIVO.finditer(n))
    if disp:
        ini = disp[-1].start()
    else:
        m = RE_INTIMACAO.search(n)
        if m:
            ini = m.start()
    s = t[ini:ini + tamanho + 1]
    if len(t) - ini > tamanho:
        s = s[:tamanho].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"
    return s.strip()


# ------------------------------------------------------------------ 1. pedidos (chamado pela sub-rotina 36)
def _uteis_depois(d, n):
    while n > 0:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


# "Expedido(a) intimação a(o) X": o "(a)" do PJe fica fora da NEUTRO da 36 (que não muda nada com ele de qualquer jeito)
VAGO_EXTRA = re.compile(r"^(?:expedid[oa]|expedicao)")


def registrar(coletados, hoje, agora=None):
    """coletados: [(andamento da lista do EasyJur, texto)] que a 36 leu e achou neutros. Grava os pedidos do dia.
    Devolve quantos pedidos (processos) foram gravados."""
    if modo() == "0":
        return 0
    import fase_processual as fp
    ligadas = set(advogadas())
    itens, pedidos = [], {}
    for a, texto in coletados:
        n = digitos(a.get("numero_processo"))
        adv = IDS.get(int(a.get("id_advogado_processo") or 0))
        if len(n) != 20 or adv not in ligadas or not texto:
            continue
        inicio = fp.norm(texto)[:fp.TAMANHO]
        if not (fp.NEUTRO.match(inicio) or VAGO_EXTRA.match(inicio)):
            continue    # só os vagos: a lista NEUTRO da 36 e o "Expedido(a) ..." do PJe
        dia = str(a.get("data") or "")[:10]
        try:
            d0 = date.fromisoformat(dia)
        except ValueError:
            continue
        titulo = limpar_html(texto)
        itens.append({"aid": int(a.get("id") or 0), "pid": int(a.get("id_processo") or 0), "numero": n, "adv": adv,
                      "data": dia, "titulo": titulo[:140], "cliente": str(a.get("cliente") or "")[:60]})
        fim = min(_uteis_depois(d0, DIAS_DEPOIS), hoje)
        p = pedidos.setdefault(n, {"numero": n, "inicio": dia, "fim": fim.isoformat()})
        p["inicio"] = min(p["inicio"], dia)
        p["fim"] = max(p["fim"], fim.isoformat())
    if not itens:
        return 0
    lista = sorted(pedidos.values(), key=lambda p: p["numero"])
    ident = hashlib.sha256(json.dumps(lista, sort_keys=True).encode()).hexdigest()[:16]
    agora = agora or datetime.now(timezone.utc)
    _gravar(ARQ_DIA, {"dia": hoje.isoformat(), "pedido": ident, "itens": itens, "entregue": False, "avisado": False})
    _gravar(ARQ_PEDIDOS, {"dia": hoje.isoformat(), "pedido": ident, "criado": agora.isoformat(timespec="seconds"),
                          "pedidos": lista})
    _apagar(ARQ_RESPOSTAS)
    _log(f"{len(lista)} pedido(s) ao DJEN para {len(itens)} andamento(s) vago(s) ({modo()})")
    return len(lista)


# ------------------------------------------------------------------ 3. casar e montar
POLOS = {"A": "ativo", "P": "passivo", "T": "terceiro"}
RE_EXPEDIDO = re.compile(r"expedi\w*(?:\([ao]\))? (?:de )?(?:intimacao|notificacao)\w*(?: a\(?o\)?| ao| a| para)? (.+)$")
RE_FASE_DJEN = re.compile(r"senten|acordao|homolog")


def _destinatarios(item):
    saida = []
    for x in item.get("destinatarios") or []:
        nome = " ".join(str(x.get("nome") or "").split())
        if nome:
            polo = POLOS.get(str(x.get("polo") or "").upper()[:1])
            saida.append(nome + (f" ({polo})" if polo else ""))
    return saida


def casar(andamento, publicacoes):
    """Publicação do DJEN que explica o andamento vago, ou None. Mesma janela do pedido; a intimação expedida a X
    prefere a publicação com X entre os destinatários; senão, a mais próxima do dia do andamento."""
    d0 = date.fromisoformat(andamento["data"])
    fim = _uteis_depois(d0, DIAS_DEPOIS)
    cand = []
    for p in publicacoes:
        try:
            dp = date.fromisoformat(str(p.get("data_disponibilizacao") or "")[:10])
        except ValueError:
            continue
        if d0 <= dp <= fim:
            cand.append((dp, p))
    if not cand:
        return None
    m = RE_EXPEDIDO.search(_sem_acento(andamento.get("titulo")))
    if m:
        alvo = set(w for w in re.findall(r"[a-z]{3,}", m.group(1)) if w not in ("das", "dos", "para", "parte"))
        com_alvo = [(dp, p) for dp, p in cand
                    if alvo and alvo & set(re.findall(r"[a-z]{3,}", _sem_acento(" ".join(_destinatarios(p)))))]
        if com_alvo:
            cand = com_alvo
    cand.sort(key=lambda x: (x[0], str(x[1].get("id") or "")))
    return cand[0][1]


def linha(pub):
    """O que a publicação diz, em tópicos (um dado por linha; pedido do Dr. Lucas em 08/12: "tudo muito embolado")."""
    partes = []
    for x in (str(pub.get("tipoComunicacao") or "").strip(), str(pub.get("tipoDocumento") or "").strip()):
        if x and x.lower() not in (p.lower() for p in partes):   # "Intimação · Intimação" vira uma vez só
            partes.append(x)
    tipo = " de ".join(partes) if len(partes) == 2 and partes[0].lower() == "intimação" else (
        ", ".join(partes) or "publicação")
    dest = _destinatarios(pub)
    tr = trecho(pub.get("texto"))
    dp = date.fromisoformat(str(pub.get("data_disponibilizacao"))[:10])
    linhas = [f"   - O que foi: {tipo}"]
    if dest:
        linhas.append("   - Para: " + ", ".join(dest[:2]) + (f" e mais {len(dest) - 2}" if len(dest) > 2 else ""))
    if tr:
        linhas.append(f'   - Trecho: "{tr}"')
    linhas.append(f"   - Publicado no DJEN em {dp:%d/%m}")
    return "\n".join(linhas)


def montar(dia_est, respostas):
    """{adv: (texto da seção ou None, quantos com detalhe, quantos sem)} e as linhas de "verificar" da 36."""
    por_num = {}
    for r in (respostas or {}).get("respostas") or []:
        if r.get("status") == "ok":
            por_num[digitos(r.get("numero"))] = r.get("itens") or []
    por_adv, verificar, vistos_fase = {}, [], set()
    for it in dia_est.get("itens") or []:
        if it["numero"] not in por_num:
            continue    # o PC não conseguiu consultar este processo: não conta como "sem publicação"
        pubs = por_num[it["numero"]]
        bloco = por_adv.setdefault(it["adv"], {"com": [], "sem": 0})
        pub = casar(it, pubs)
        if pub:
            bloco["com"].append((it, pub))
        else:
            bloco["sem"] += 1
        if it["numero"] not in vistos_fase:
            for p in pubs:
                if RE_FASE_DJEN.search(_sem_acento(p.get("tipoDocumento"))):
                    vistos_fase.add(it["numero"])
                    dp = str(p.get("data_disponibilizacao") or "")[:10]
                    verificar.append(f"• processo {it['pid']} ({mascara(it['numero'])}): o DJEN de "
                                     f"{dp[8:10]}/{dp[5:7]} traz {str(p.get('tipoDocumento')).lower()}; "
                                     f"conferir a fase no EasyJur (nada foi gravado)")
                    break
    saida = {}
    for adv, b in por_adv.items():
        if not b["com"]:
            saida[adv] = (None, 0, b["sem"])
            continue
        b["com"].sort(key=lambda x: (x[0]["data"], x[0]["numero"]))
        linhas = ["🔎 *O que foi (DJEN)* — andamentos vagos explicados pela publicação do processo"]
        for it, pub in b["com"][:MAX_ITENS]:
            d = date.fromisoformat(it["data"])
            linhas.append(f"\n• *{it['cliente']}*" if it.get("cliente") else "\n• *Sem cliente vinculado*")
            linhas.append(f"   - Processo: {mascara(it['numero'])}")
            linhas.append(f"   - Andamento de {d:%d/%m}: {it['titulo'][:90]}")
            linhas.append(linha(pub))
        resto = len(b["com"]) - MAX_ITENS
        if resto > 0:
            linhas.append(f"\n(+{resto} com publicação, não listados)")
        if b["sem"]:
            linhas.append(f"\n_(+{b['sem']} andamento(s) vago(s) ainda sem publicação no DJEN; ver o resumo)_")
        linhas.append("_Fonte: DJEN, só o que está publicado; nada aqui é prazo._")
        saida[adv] = ("\n".join(linhas), len(b["com"]), b["sem"])
    return saida, verificar


# ------------------------------------------------------------------ entrada do plantão
def rodada(zaia, agora=None, contagem=None, d=None):
    agora = agora or datetime.now(timezone.utc)
    contagem = contagem if contagem is not None else {}
    if not pasta():
        return None
    md = modo()
    local = agora.astimezone(BRT)
    hoje = local.date().isoformat()
    dia_est = _ler(ARQ_DIA)
    if not dia_est:
        return None
    if dia_est.get("dia") != hoje or md == "0":   # sobra de outro dia, ou desligado: apaga tudo (nada fica guardado)
        _apagar(ARQ_DIA, ARQ_PEDIDOS, ARQ_RESPOSTAS)
        _log("arquivos do detalhe apagados" + (" (desligado)" if md == "0" else " (de outro dia)"))
        return None
    if dia_est.get("entregue"):
        return None
    resp = _ler(ARQ_RESPOSTAS)
    dry = bool(getattr(d, "DRY_RUN", False))
    if not resp or resp.get("dia") != hoje or resp.get("pedido") != dia_est.get("pedido"):
        if local.time() >= HORA_LIMITE and not dia_est.get("avisado"):
            dia_est["avisado"] = True
            _gravar(ARQ_DIA, dia_est)
            _apagar(ARQ_PEDIDOS)    # o PC não pega mais o pedido de hoje
            _log("sem resposta do PC até o limite; parte do DJEN não sai hoje")
            if d is not None and not dry:
                d.avisar_lucas(zaia, "🔎 DJEN dos andamentos vagos: o PC não devolveu a consulta até as "
                                     f"{HORA_LIMITE:%Hh} (desligado ou sem rede?). A parte \"O que foi (DJEN)\" não "
                                     "saiu hoje; a advogada não foi avisada. Nada a fazer.")
        return None
    ok = sum(1 for r in resp.get("respostas") or [] if r.get("status") == "ok")
    erros = len(resp.get("respostas") or []) - ok
    secoes, verificar = montar(dia_est, resp)
    dia_est["entregue"] = True
    _gravar(ARQ_DIA, dia_est)
    _apagar(ARQ_PEDIDOS, ARQ_RESPOSTAS)
    if local.time() >= HORA_LIMITE:
        _log("resposta do PC chegou depois do limite; descartada")
        return None
    com = sum(v[1] for v in secoes.values())
    sem = sum(v[2] for v in secoes.values())
    contagem["detalhe_djen"] = com
    _log(f"respostas: {ok} processo(s) ok, {erros} com erro; {com} andamento(s) com detalhe, {sem} sem publicação, "
         f"{len(verificar)} para verificar ({md})")
    if dry or d is None:
        return secoes, verificar
    import matinal
    if erros and not ok:
        d.avisar_lucas(zaia, f"🔎 DJEN dos andamentos vagos: o PC consultou, mas o DJEN falhou nos {erros} "
                             "processo(s). A parte \"O que foi (DJEN)\" não saiu hoje.")
    for adv, (texto, _, _) in secoes.items():
        if not texto:
            continue
        if md == "1":
            alvo = next((a for a in d.ADVOGADOS if IDS.get(a.get("id")) == adv), None)
            if alvo:
                matinal.entregar(zaia, alvo["tel"], SECAO, texto, agora)
        elif os.environ.get("SIMULACAO_WHATSAPP") == "1":  # D108: simulação fica só no log
            matinal.entregar(zaia, d.LUCAS["tel"], SECAO_SIM,
                             f"🧪 *SIMULAÇÃO* — seção que iria à {NOMES.get(adv, adv)} (nada foi a ela):\n" + texto,
                             agora)
    if verificar:
        matinal.entregar(zaia, d.LUCAS["tel"], SECAO_FASE,
                         "⚖️ *Fase processual · verificar pelo DJEN*\n" + "\n".join(verificar[:20]), agora)
    return secoes, verificar
