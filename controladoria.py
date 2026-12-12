"""Controladoria: lembretes de prazo (pedido do Dr. Lucas em 27/11/2026, liberado em 28/11). Sem IA.

Todo dia útil, entre 8h e 10h de Belém, lê no EasyJur os prazos (agenda tipo PRAZO) em aberto e manda:
- a cada advogado, no privado, os prazos dele que vencem hoje, no próximo dia útil (D-1) ou daqui a 3 dias
  úteis (D-3), os que já passaram da data interna e os vencidos (data fatal já passou);
- o quadro de todos (por advogado, com os prazos sem responsável à parte) vai para o Painel de Gestão, aba
  Controladoria (controladoria_painel.py). Até 11/12 ia ao WhatsApp do Dr. Lucas; em 12/12 ele pediu o painel,
  porque a mensagem virou ruído. No WhatsApp ele recebe só os prazos em que é o responsável, como os demais.

Datas: "data" é a data interna (quando o escritório quer protocolar) e "data_fim" é a data fatal. Os avisos
D-3/D-1/hoje contam pela data interna, em dias úteis (sem sábado, domingo e feriado do EasyJur).
Uma mensagem por pessoa por dia. Antes de enviar, confere no privado se a de hoje já foi.

Repositório PÚBLICO: o log leva só contagens. Nomes e descrições vão só para o WhatsApp dos advogados.
"""
import re
from datetime import date, datetime, timedelta, timezone

import secretaria
from retorno import ADVOGADOS

BRT = timezone(timedelta(hours=-3))
HORA_INICIO, HORA_FIM = 7, 10   # 7h: entra na mensagem única das 8h15 (matinal.py, 03/12)
LUCAS = 344268
INICIO = "📌 *Controladoria"
JANELA_ATRAS = 30          # prazos em aberto com data interna até 30 dias atrás
JANELA_FRENTE = 10         # e até 10 dias corridos à frente (cobre D-3 em dias úteis com feriado)
LIMITE_PARTE = 3500
_QUEBRADO = re.compile(r"[ÂÃ][\u0080-¿]")

_estado = {"feito": None}


def _log(msg):
    print(f"[{datetime.now(BRT):%d/%m %H:%M:%S}] controladoria: {msg}", flush=True)


def _texto(s):
    s = " ".join(str(s or "").split())
    return _QUEBRADO.sub(lambda m: m.group().encode("latin-1").decode("utf-8", "replace"), s)


def _data(s):
    try:
        return date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def dia_util(ej, d):
    return d.weekday() < 5 and not secretaria.e_feriado(ej, d)


def dias_uteis_ate(ej, hoje, alvo):
    """Quantos dias úteis de hoje até o alvo (0 = hoje; negativo = já passou, em dias corridos)."""
    if alvo <= hoje:
        return (alvo - hoje).days
    n, x = 0, hoje
    while x < alvo:
        x += timedelta(days=1)
        if dia_util(ej, x):
            n += 1
    return n


def classificar(ej, item, hoje):
    """'vencido', 'interno', 'hoje', 'd1', 'd3' ou None (não precisa de aviso hoje)."""
    interna = _data(item.get("data"))
    fatal = _data(item.get("data_fim")) or interna
    if not interna:
        return None
    if fatal and fatal < hoje:
        return "vencido"
    if interna < hoje:
        return "interno"
    if interna == hoje or fatal == hoje:
        return "hoje"
    dist = dias_uteis_ate(ej, hoje, interna)
    if dist <= 1:          # sábado/domingo/feriado antes do próximo dia útil também cai aqui
        return "d1"
    if dist == 3:
        return "d3"
    return None


GRUPOS = [
    ("vencido", "🔴 *Já venceram* (a data fatal passou e o prazo segue aberto no EasyJur)"),
    ("interno", "🟠 *A data interna já passou* (ainda dentro do fatal)"),
    ("hoje", "🟠 *Para hoje*"),
    ("d1", "🟡 *Para o próximo dia útil*"),
    ("d3", "🔵 *Daqui a 3 dias úteis*"),
]
# como cada grupo aparece na contagem em frase do quadro geral ("2 já venceram, 1 é para hoje")
CONTAGEM = {"vencido": ("já venceu", "já venceram"), "interno": ("passou da data interna", "passaram da data interna"),
            "hoje": ("é para hoje", "são para hoje"), "d1": ("é para o próximo dia útil", "são para o próximo dia útil"),
            "d3": ("vence em 3 dias úteis", "vencem em 3 dias úteis")}
DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
RE_PROC = re.compile(r"\b\d{7}-?\d{2}\.?\d{4}\.?\d\.?\d{2}\.?\d{4}\b")


def nome_proprio(nome):
    """'MARIA DAS DORES DE TESTE' -> 'Maria das Dores de Teste'."""
    return " ".join(p if p in ("da", "de", "do", "das", "dos", "e") else p.capitalize()
                    for p in _texto(nome).lower().split())


def quando(d, hoje=None):
    """'hoje', 'amanhã', 'sexta, 11/12' (até 6 dias à frente) ou '27/11'."""
    if not d:
        return "?"
    if hoje:
        dist = (d - hoje).days
        if dist == 0:
            return "hoje"
        if dist == 1:
            return "amanhã"
        if 1 < dist < 7:
            return f"{DIAS[d.weekday()]}, {d:%d/%m}"
    return f"{d:%d/%m}"


def assunto(item):
    """(o que fazer, número do processo) a partir da descrição do prazo, em linguagem comum."""
    texto = secretaria.texto_da_descricao(item.get("descricao")) or ""
    proc = RE_PROC.search(texto)
    linhas = [_texto(x) for x in texto.splitlines() if x.strip()]
    primeira = linhas[0] if linhas else ""
    if " | " in primeira:   # descrição montada pelo OK/PRAZO do WhatsApp: "RECURSO ORDINARIO | partes | Proc. N"
        acao = primeira.split(" | ")[0].strip()
        wf = secretaria.workflow_por_nome(acao)
        acao = secretaria.WORKFLOWS.get(wf) or acao.capitalize()
    else:
        acao = re.sub(r"(?i)^publica[cç][aã]o\s+processo:?\s*", "", primeira)
        acao = RE_PROC.sub("", acao).strip(" -–:;,.")
        acao = re.sub(r"^0+\s*[-–]\s*", "", acao)   # "0000 - Numero do processo: ..." (número vazio, 12/12)
        n = secretaria.norm(acao)
        if n.startswith(CABECALHO_PUB) or "data de disponibiliza" in n:   # cabeçalho cru da publicação (04/12)
            disp = re.search(r"(?i)disponibiliza\w*:?\s*(\d{2})[/-](\d{2})", texto)
            acao = "Prazo da publicação" + (f" de {disp.group(1)}/{disp.group(2)}" if disp else "")
        elif sum(ch.isupper() for ch in acao) > 0.8 * sum(ch.isalpha() for ch in acao):   # TUDO EM MAIÚSCULAS
            acao = acao.lower()
        acao = acao[:1].upper() + acao[1:]
    acao = acao[:100] + ("…" if len(acao) > 100 else "")
    return acao or "Prazo", proc.group(0) if proc else ""


# começo de publicação copiada inteira para a descrição do prazo (não diz o que fazer)
CABECALHO_PUB = ("orgao", "diario de justica", "no interesse do processo", "tipo de comunicacao",
                 "data de disponibiliza", "poder judiciario", "numero do processo", "participacao")


def situacao(item, grupo, hoje):
    interna, fatal = _data(item.get("data")), _data(item.get("data_fim"))
    fatal = fatal or interna
    if grupo == "vencido":
        return f"O fatal era {quando(fatal)}."
    if grupo == "interno":
        return f"A data interna era {quando(interna)}; o fatal é {quando(fatal, hoje)}."
    if fatal == interna:
        return f"Vence {quando(fatal, hoje)} (data fatal)."
    if grupo == "hoje" and fatal == hoje:
        return f"O fatal é hoje (a data interna era {quando(interna)})."
    return f"Data interna {quando(interna, hoje)}; o fatal é {quando(fatal, hoje)}."


def linha(item, grupo=None, hoje=None):
    """Uma frase por prazo: cliente, o que fazer, processo e as datas."""
    cliente = nome_proprio(item.get("nome_cliente")) or "Sem cliente vinculado"
    acao, proc = assunto(item)
    base = f"• *{cliente}*: {acao}" + (f" (processo {proc})" if proc else "") + ("" if acao.endswith(("…", ".")) and not proc else ".")
    if grupo:
        return f"{base} {situacao(item, grupo, hoje)}"
    interna, fatal = _data(item.get("data")), _data(item.get("data_fim"))
    datas = f"interno {quando(interna)}" + (f", fatal {quando(fatal)}" if fatal and fatal != interna else "")
    return f"{base} ({datas})"


def blocos(itens_por_grupo, cabecalho="", hoje=None):
    """Um bloco por grupo; grupo grande vira vários blocos de até ~3.000 caracteres."""
    saida = []
    for chave, titulo in GRUPOS:
        itens = itens_por_grupo.get(chave) or []
        topo = (cabecalho + "\n" if cabecalho else "") + titulo
        atual = []
        for i in itens:
            ln = linha(i, chave, hoje)
            if atual and len(topo) + sum(len(x) + 1 for x in atual) + len(ln) > 3000:
                saida.append(topo + "\n" + "\n".join(atual))
                topo, atual = titulo + " (continuação)", []
            atual.append(ln)
        if atual:
            saida.append(topo + "\n" + "\n".join(atual))
            cabecalho = ""
    return saida


def em_partes(titulo, intro, blocos, rodape):
    partes, atual = [], [intro]
    for b in blocos:
        if len("\n\n".join(atual + [b])) > LIMITE_PARTE and atual and atual != [intro]:
            partes.append(atual)
            atual = []
        atual.append(b)
    partes.append(atual + [rodape])
    n = len(partes)
    return [(f"{titulo} ({k}/{n})" if n > 1 else titulo) + "\n" + "\n\n".join(p) for k, p in enumerate(partes, 1)]


def secretario_no_ar():
    """Com o Secretário com IA no ar, a resposta é em conversa livre; sem ele, vale o caminho antigo (reserva)."""
    try:
        import secretario_ia
        return secretario_ia.ativo()
    except Exception:
        return False


RODAPE_RESERVA = "_Prazo já protocolado: conclua no EasyJur, e ele sai desta lista amanhã._"
RODAPE = ("_Se algum já foi protocolado, ou se precisar mudar a data ou o responsável, me responda aqui do seu jeito "
          "(por exemplo: \"já protocolei o da Maria\" ou \"o do João passa para sexta\") que eu acerto no EasyJur._")
RODAPE_LUCAS = ("_Para dar baixa, mudar a data ou trocar o responsável de qualquer um deles, é só me dizer aqui, "
                "do seu jeito._")


def contagem_em_frase(totais):
    partes = [f"{n} {CONTAGEM[k][n > 1]}" for k, _ in GRUPOS for n in [totais.get(k, 0)] if n]
    if not partes:
        return ""
    return (", ".join(partes[:-1]) + " e " + partes[-1]) if len(partes) > 1 else partes[0]


def mensagens_advogado(adv, grupos, hoje):
    titulo = f"{INICIO} · prazos de {hoje:%d/%m}*"
    n = sum(len(v) for v in grupos.values())
    intro = f"{adv['nome']}, bom dia. {'Este prazo pede' if n == 1 else 'Estes prazos pedem'} a sua atenção:"
    return em_partes(titulo, intro, blocos(grupos, hoje=hoje), RODAPE if secretario_no_ar() else RODAPE_RESERVA)


def mensagens_controlador(por_adv, sem_resp, hoje, nomes):
    titulo = f"{INICIO} geral · {hoje:%d/%m}*"
    totais = {}
    for grupos in list(por_adv.values()) + [sem_resp]:
        for k, v in grupos.items():
            totais[k] = totais.get(k, 0) + len(v)
    intro = f"Dr. Lucas, bom dia. No quadro de hoje da controladoria, {contagem_em_frase(totais)}."
    lista = []
    if sem_resp:
        lista += blocos(sem_resp, "⚠️ *Sem responsável* (precisa definir quem cuida)", hoje)
    for adv_id, grupos in sorted(por_adv.items(), key=lambda kv: nomes.get(kv[0], "")):
        lista += blocos(grupos, f"👤 *{nomes.get(adv_id, 'Responsável ' + str(adv_id))}*", hoje)
    return em_partes(titulo, intro, lista, RODAPE_LUCAS if secretario_no_ar() else RODAPE_RESERVA)


def ja_enviado_hoje(zaia, tel, hoje):
    conv = (zaia.chamar("buscar_conversa_por_telefone", telefone=tel) or {}).get("conversa")
    if not conv:
        return False
    import matinal
    for m in matinal.expandir((zaia.chamar("ler_conversa", conversaId=conv["id"]) or {}).get("messages", [])):
        if (m.get("sender") != "CONTACT" and secretaria.sem_assinatura(m.get("content")).startswith(INICIO)
                and secretaria.ler_iso(m["createdAt"]).astimezone(BRT).date() == hoje):
            return True
    return False


def prazos_abertos(ej, hoje):
    itens = []
    for pagina in range(1, 21):
        r = ej.chamar("list_agenda", tipo="PRAZO", page=pagina, page_size=100,
                      data_interna_inicio=(hoje - timedelta(days=JANELA_ATRAS)).isoformat(),
                      data_interna_fim=(hoje + timedelta(days=JANELA_FRENTE)).isoformat()) or {}
        itens += r.get("data") or []
        if pagina >= int((r.get("meta") or {}).get("total_pages") or 1):
            break
    return [i for i in itens if i.get("status") not in ("C", "S")]


def montar(ej, hoje):
    """{adv_id: {grupo: [itens]}}, {grupo: [itens sem responsável]}, {adv_id: nome}"""
    por_adv, sem_resp, nomes = {}, {}, {}
    for item in prazos_abertos(ej, hoje):
        g = classificar(ej, item, hoje)
        if not g:
            continue
        adv = item.get("id_advogado")
        if not adv:
            sem_resp.setdefault(g, []).append(item)
            continue
        nomes[adv] = ADVOGADOS[adv]["nome"] if adv in ADVOGADOS else _texto(item.get("advogado")) or str(adv)
        por_adv.setdefault(adv, {}).setdefault(g, []).append(item)
    for grupos in list(por_adv.values()) + [sem_resp]:
        for v in grupos.values():
            v.sort(key=lambda i: (str(i.get("data_fim") or i.get("data")), str(i.get("data"))))
    return por_adv, sem_resp, nomes


def rodada(zaia, ej_fn, agora=None, contagem=None, enviar=True):
    agora = agora or datetime.now(timezone.utc)
    contagem = contagem if contagem is not None else {}
    local = agora.astimezone(BRT)
    hoje = local.date()
    if local.weekday() >= 5 or not HORA_INICIO <= local.hour < HORA_FIM or _estado["feito"] == hoje:
        return None
    _estado["feito"] = hoje  # uma tentativa por plantão e por dia, mesmo se falhar (poupa a cota)
    ej = ej_fn()
    if secretaria.e_feriado(ej, hoje):
        return None
    por_adv, sem_resp, nomes = montar(ej, hoje)
    envios = []
    for adv_id, grupos in por_adv.items():
        if adv_id not in ADVOGADOS:
            continue  # quem não tem WhatsApp cadastrado (Dra. Diva) e os sem responsável: só no painel
        envios.append((ADVOGADOS[adv_id]["tel"], mensagens_advogado(ADVOGADOS[adv_id], grupos, hoje)))
    if enviar:   # quadro geral no Painel de Gestão (12/12), no lugar da mensagem ao Dr. Lucas
        import controladoria_painel
        controladoria_painel.gravar("prazos", controladoria_painel.prazos(por_adv, sem_resp, nomes))
    enviados = 0
    for tel, textos in envios:
        if not enviar or ja_enviado_hoje(zaia, tel, hoje):
            continue
        import matinal  # até 8h10 vira seção da mensagem única das 8h15; depois sai na hora, como antes
        matinal.entregar(zaia, tel, "Prazos", textos, agora)
        enviados += 1
    n = {k: sum(len(g.get(k, [])) for g in list(por_adv.values()) + [sem_resp]) for k, _ in GRUPOS}
    contagem["controladoria_avisos"] = enviados
    _log(f"{enviados} mensagem(ns); vencidos {n['vencido']}, interno passou {n['interno']}, hoje {n['hoje']}, "
         f"D-1 {n['d1']}, D-3 {n['d3']}, sem responsável {sum(len(v) for v in sem_resp.values())}")
    return envios
