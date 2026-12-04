"""Controladoria: lembretes de prazo (pedido do Dr. Lucas em 27/11/2026, liberado em 28/11). Sem IA.

Todo dia útil, entre 8h e 10h de Belém, lê no EasyJur os prazos (agenda tipo PRAZO) em aberto e manda:
- a cada advogado, no privado, os prazos dele que vencem hoje, no próximo dia útil (D-1) ou daqui a 3 dias
  úteis (D-3), os que já passaram da data interna e os vencidos (data fatal já passou);
- ao Dr. Lucas (controlador desde 30/09), o quadro de todos, separado por advogado, com os prazos sem
  responsável à parte.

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
    ("vencido", "🔴 *Vencidos* (data fatal já passou)"),
    ("interno", "🟠 *Data interna já passou* (ainda no prazo fatal)"),
    ("hoje", "🟠 *Hoje*"),
    ("d1", "🟡 *Próximo dia útil*"),
    ("d3", "🔵 *Em 3 dias úteis*"),
]


def linha(item):
    interna, fatal = _data(item.get("data")), _data(item.get("data_fim"))
    quando = f"{interna:%d/%m}" if interna else "?"
    if fatal and fatal != interna:
        quando += f" (fatal {fatal:%d/%m})"
    cliente = _texto(item.get("nome_cliente")).title() or "sem cliente"
    # só a 1ª linha: desde 02/12 a descrição do prazo traz também o trecho da decisão (secretaria.descricao_prazo)
    desc = (secretaria.texto_da_descricao(item.get("descricao")) or "").splitlines()
    desc = _texto(desc[0] if desc else "")
    desc = desc[:110] + ("…" if len(desc) > 110 else "")
    return f"• {quando} · {cliente} · {desc}"


def blocos(itens_por_grupo, cabecalho=""):
    """Um bloco por grupo; grupo grande vira vários blocos de até ~3.000 caracteres."""
    saida = []
    for chave, titulo in GRUPOS:
        itens = itens_por_grupo.get(chave) or []
        topo = (cabecalho + "\n" if cabecalho else "") + titulo
        atual = []
        for i in itens:
            if atual and len(topo) + sum(len(x) + 1 for x in atual) + len(linha(i)) > 3000:
                saida.append(topo + "\n" + "\n".join(atual))
                topo, atual = titulo + " (continuação)", []
            atual.append(linha(i))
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


RODAPE = "_Prazo já protocolado: conclua no EasyJur, e ele sai desta lista amanhã._"


def mensagens_advogado(adv, grupos, hoje):
    titulo = f"{INICIO} · prazos de {hoje:%d/%m}*"
    intro = f"_{adv['nome']}, seus prazos que pedem atenção hoje:_"
    return em_partes(titulo, intro, blocos(grupos), RODAPE)


def mensagens_controlador(por_adv, sem_resp, hoje, nomes):
    titulo = f"{INICIO} geral · {hoje:%d/%m}*"
    totais = {}
    for grupos in list(por_adv.values()) + [sem_resp]:
        for k, v in grupos.items():
            totais[k] = totais.get(k, 0) + len(v)
    resumo = " · ".join(f"{t.split('*')[1]}: {totais[k]}" for k, t in GRUPOS if totais.get(k))
    intro = f"_Dr. Lucas, quadro da controladoria de hoje._\n{resumo}"
    lista = []
    if sem_resp:
        lista += blocos(sem_resp, "⚠️ *SEM RESPONSÁVEL* (defina no EasyJur)")
    for adv_id, grupos in sorted(por_adv.items(), key=lambda kv: nomes.get(kv[0], "")):
        lista += blocos(grupos, f"👤 *{nomes.get(adv_id, 'Responsável ' + str(adv_id))}*")
    return em_partes(titulo, intro, lista, RODAPE)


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
        if adv_id == LUCAS or adv_id not in ADVOGADOS:
            continue  # os prazos do Dr. Lucas e de quem não tem WhatsApp cadastrado vão no quadro geral
        envios.append((ADVOGADOS[adv_id]["tel"], mensagens_advogado(ADVOGADOS[adv_id], grupos, hoje)))
    if por_adv or sem_resp:
        envios.append((ADVOGADOS[LUCAS]["tel"], mensagens_controlador(por_adv, sem_resp, hoje, nomes)))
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
