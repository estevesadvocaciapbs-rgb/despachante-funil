"""Fase processual e arquivamento definitivo pelos andamentos do EasyJur — sem IA (pedido do Dr. Lucas, 03/12/2026).

Uma vez por dia útil, entre 7h e 9h de Belém (uma tentativa por dia), lê os andamentos CADASTRADOS no EasyJur desde a
última rodada, só de processos ativos. A lista não traz o texto: o texto (get_andamento) só é lido do mais recente para
o mais antigo de cada processo, até achar um que decida alguma coisa.

1. FASE: regras de texto fixas (sem acento, sem maiúsculas), só quando o texto é inequívoco. Andamento neutro (juntada
   de petição, certidão, conclusos para decisão, decorrido prazo, publicação, intimação...) não muda nada. Grava
   `fase_atual` (update_processo só com processo_id e fase_atual) quando a fase nova é diferente e não faz o processo
   voltar de fase (ex.: "citação" num processo já em execução fica de fora). Acordo vale em qualquer fase.
2. ARQUIVAMENTO: "arquivado definitivamente", "arquivados os autos definitivamente", "baixa definitiva" (nunca provisório,
   sobrestado, suspenso, remessa/baixa à origem ou ao 1º grau), no processo principal (não em desdobramento) e em
   processo de 1º grau. Antes de arquivar confere: (a) nada mais novo no processo; (b) nenhum desdobramento com
   movimento depois; (c) nenhuma agenda aberta ou atrasada do processo. Passou: status_processo=3 e encerramento = data
   do andamento. Não passou: não arquiva e vai ao relatório como "verificar".
3. RELATÓRIO: uma mensagem por dia ao Dr. Lucas no privado, só com id/pasta do processo e a fase (sem nome de cliente).
   Nada mudou e nada a verificar: sem mensagem.

Gasto: no máximo MAX_CHAMADAS chamadas ao EasyJur por rodada e para antes se a folga da hora do plantão ficar pequena.
O que sobrar fica para o dia seguinte (o estado guarda os andamentos já vistos).
Padrão: SIMULAÇÃO (lê e relata sem gravar nada no EasyJur). Gravar de verdade: FASE_PROCESSUAL=1.
Desligar: FASE_PROCESSUAL=0 (ou o arquivo estado/fase_processual_desligada). Repositório PÚBLICO: log só com contagens; nenhum texto de andamento é guardado.
"""
import json
import os
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone

BRT = timezone(timedelta(hours=-3))
HORA_INICIO, HORA_FIM = 7, 9
LUCAS = 344268
MAX_CHAMADAS = int(os.environ.get("FASE_MAX_CHAMADAS", "60"))
FOLGA_HORA = 20            # deixa ao menos 20 chamadas da hora para a oferta de horários e o resto do plantão
JANELA_ANDAMENTO = 30      # andamento com data mais velha que isto (histórico importado) não decide nada
MAX_ATRAS = 7              # andamentos pendentes de mais de 7 dias de cadastro são deixados de lado
MAX_DESDOBRAMENTOS = 5
TITULO = "⚖️ *Fase processual"
CHAVE = "fase_processual"

FASES = ("acordo", "em_andamento", "execucao", "aguardando_arquivamento", "aguardando_sentenca", "cumprimento_sentenca",
         "aguardando_pericia", "aguardando_homologacao_acordo", "recursal", "liquidacao", "postulatoria", "decisao",
         "transito_julgado", "instrucao", "citacao", "execucao_prov", "conhecimento")
NOMES = {"acordo": "acordo", "em_andamento": "em andamento", "execucao": "execução",
         "aguardando_arquivamento": "aguardando arquivamento", "aguardando_sentenca": "aguardando sentença",
         "cumprimento_sentenca": "cumprimento de sentença", "aguardando_pericia": "aguardando perícia",
         "aguardando_homologacao_acordo": "aguardando homologação do acordo", "recursal": "recursal",
         "liquidacao": "liquidação", "postulatoria": "postulatória", "decisao": "decisão",
         "transito_julgado": "trânsito em julgado", "instrucao": "instrução", "citacao": "citação",
         "execucao_prov": "execução provisória", "conhecimento": "conhecimento"}
# ordem do processo: a regra não faz voltar de fase (0 = sem fase definida, aceita qualquer uma)
ORDEM = {"postulatoria": 1, "citacao": 1, "conhecimento": 2, "instrucao": 2, "aguardando_pericia": 2,
         "aguardando_sentenca": 3, "decisao": 4, "recursal": 5, "transito_julgado": 6, "liquidacao": 7,
         "execucao_prov": 7, "cumprimento_sentenca": 8, "execucao": 8, "aguardando_arquivamento": 9}
ACORDO = {"acordo", "aguardando_homologacao_acordo"}
DEPOIS_DO_ACORDO = {"liquidacao", "cumprimento_sentenca", "execucao"}   # acordo descumprido

_estado = {"dia": None}
_mem = {}


def _log(msg):
    print(f"[{datetime.now(BRT):%d/%m %H:%M:%S}] fase processual: {msg}", flush=True)


def norm(t):
    t = re.sub(r"<[^>]+>", " ", str(t or ""))
    t = unicodedata.normalize("NFD", t)
    t = "".join(c for c in t if unicodedata.category(c) != "Mn").lower()
    t = t.replace("º", "o").replace("ª", "a")
    return " ".join(t.split())


# ------------------------------------------------------------------ regras de texto
# Só o começo do texto conta (o título da movimentação); despacho/decisão longos citam outras fases no meio.
TAMANHO = 220
NEUTRO = re.compile(
    r"^(?:juntada de (?:peticao|documento|procuracao|substabelecimento|manifestacao|ar\b|aviso|guia|comprovante|"
    r"contrarrazoes|contestacao|replica|embargos|impugnacao|mandado)|certidao(?! de transito)|conclusos? (?:os autos )?"
    r"(?:para|ao) (?:decisao|despacho)|decorrid|decurso|intimacao|intimad|notificacao|notificad|"
    r"expedicao de (?:intimacao|notificacao|oficio|certidao|alvara|mandado de intimacao)|expedid[oa] (?:intimacao|"
    r"notificacao|oficio|certidao|alvara)|ato ordinatorio|mero expediente|proferido despacho|despacho|"
    r"recebidos? os autos|remetidos? os autos|publicacao|disponibiliza|confirmada a intimacao|leitura de)")
REGRAS = [
    ("acordo", re.compile(r"homologa\w*.{0,40}\b(?:acordo|transacao|conciliacao)\b|(?:acordo|transacao) homologad|"
                          r"suspens\w*.{0,80}homologacao de acordo")),
    ("aguardando_homologacao_acordo", re.compile(r"(?:juntada|apresenta\w*|protocol\w*) (?:de |do )?(?:termo de )?acordo\b|"
                                                 r"acordo (?:juntado|apresentado|protocolado)")),
    ("transito_julgado", re.compile(r"transit\w* em julgado")),
    ("execucao_prov", re.compile(r"cumprimento provisorio|execucao provisoria")),
    ("cumprimento_sentenca", re.compile(r"cumprimento (?:definitivo )?de sentenca")),
    ("liquidacao", re.compile(r"\bliquidacao\b")),
    ("decisao", re.compile(r"^sentenca\b|(?:sentenca|julgamento) (?:publicad|proferid|registrad|prolatad)|"
                           r"(?:publicad|proferid|registrad|prolatad)\w* (?:a )?sentenca|"
                           r"julgad\w* (?:procedente|improcedente|parcialmente)|"
                           r"extint\w* (?:o processo|o feito|a execucao)")),
    ("execucao", re.compile(r"\bexecucao\b")),
    ("aguardando_pericia", re.compile(r"quesitos|pericia (?:designada|agendada|marcada)|designad\w* (?:a )?pericia|"
                                      r"nomead\w* (?:o |a )?perit|nomeacao de perit")),
    ("instrucao", re.compile(r"laudo (?:pericial|medico|tecnico)|audiencia (?:de )?instrucao.{0,60}realizada")),
    ("conhecimento", re.compile(r"audiencia.{0,60}\brealizada")),
    ("aguardando_sentenca", re.compile(r"conclusos? (?:os autos )?(?:para|ao) (?:julgamento|sentenca)")),
    ("recursal", re.compile(r"\bacordao\b")),
    ("citacao", re.compile(r"\bcitacao\b|\bcitad[oa]s?\b")),
]
AUDIENCIA_FALHOU = re.compile(r"nao realizada|cancelad|adiad|redesignad|nao compareceu|ausencia")
CITACAO_DE_EXECUCAO = re.compile(r"pagamento|penhora|execucao|cumprimento")
ARQUIVO = re.compile(r"arquivad[oa]s? (?:os autos )?definitivamente|arquivamento definitivo|"
                     r"arquivados os autos definitivamente|baixa definitiva")
# não é o fim do processo: provisório, sobrestado, suspenso, volta à origem / ao 1º grau
NAO_DEFINITIVO = re.compile(r"provisori|sobrest|suspens|remessa|remetid|origem|1o grau|primeiro grau|instancia|"
                            r"retorno dos autos|devolvid")
# é ordem ou condição, não o ato: vai para "verificar"
SO_ORDEM = re.compile(r"sob pena|apos o|determino|caso\b|\bse nao\b|oportunamente")


def classificar(texto):
    """('arquivo', None) | ('fase', código) | ('verificar', motivo) | (None, None) para andamento neutro."""
    t = norm(texto)
    if not t:
        return None, None
    inicio = t[:TAMANHO]
    if ARQUIVO.search(inicio):
        if NAO_DEFINITIVO.search(inicio):
            return None, None
        if SO_ORDEM.search(inicio) or len(t) > TAMANHO:
            return "verificar", "texto fala em arquivamento definitivo, mas como ordem ou dentro de decisão longa"
        return "arquivo", None
    if NEUTRO.match(inicio):
        return None, None
    for fase, rx in REGRAS:
        if not rx.search(inicio):
            continue
        if fase in ("conhecimento", "instrucao") and AUDIENCIA_FALHOU.search(inicio):
            return None, None
        if fase == "citacao" and CITACAO_DE_EXECUCAO.search(inicio):
            return None, None
        return "fase", fase
    return None, None


def pode_mudar(atual, nova):
    if not nova or nova == atual or nova not in FASES:
        return False
    if nova in ACORDO:
        return not (atual == "acordo" and nova == "aguardando_homologacao_acordo")
    if atual in ACORDO:
        return nova in DEPOIS_DO_ACORDO
    return ORDEM.get(nova, 0) >= ORDEM.get(atual, 0)


# ------------------------------------------------------------------ estado (andamentos já vistos)
def pasta_estado():
    return os.environ.get("ESTADO_DIR") or (os.path.expanduser("~/despachante/estado")
                                            if os.environ.get("PLANTAO_LOCAL") == "vps" else "")


def modo():
    """'0' (desligado), 'simulacao' ou '1'."""
    # Começa em simulação (pedido do Dr. Lucas, 03/12/2026): só grava no EasyJur com FASE_PROCESSUAL=1.
    m = (os.environ.get("FASE_PROCESSUAL") or "simulacao").strip().lower()
    if m in ("0", "nao", "não", "off", "desligado"):
        return "0"
    p = pasta_estado()
    if p and os.path.exists(os.path.join(p, "fase_processual_desligada")):
        return "0"
    return "1" if m in ("1", "sim", "on", "ligado", "gravar") else "simulacao"


def _arquivo():
    p = pasta_estado()
    return os.path.join(p, CHAVE + ".json") if p else ""


def _vazio():
    return {"dia": None, "desde": None, "vistos": {}}


def ler_estado():
    try:
        import banco
        if banco.disponivel():
            e = banco.ler_estado(CHAVE)
            if e is not None:
                return dict(_vazio(), **e)
    except Exception:
        pass
    arq = _arquivo()
    if arq and os.path.exists(arq):
        try:
            with open(arq, encoding="utf-8") as f:
                return dict(_vazio(), **json.load(f))
        except (OSError, ValueError):
            pass
    return dict(_vazio(), **json.loads(json.dumps(_mem)))


def gravar_estado(e):
    corte = e.get("desde") or ""
    e["vistos"] = {k: v for k, v in (e.get("vistos") or {}).items() if v >= corte}
    _mem.clear()
    _mem.update(json.loads(json.dumps(e)))
    try:
        import banco
        if banco.disponivel():
            banco.gravar_estado(CHAVE, e)
    except Exception:
        pass
    arq = _arquivo()
    if arq:
        os.makedirs(os.path.dirname(arq), exist_ok=True)
        with open(arq + ".tmp", "w", encoding="utf-8") as f:
            json.dump(e, f, ensure_ascii=False)
        os.replace(arq + ".tmp", arq)


# ------------------------------------------------------------------ EasyJur com limite
class Limite(Exception):
    """Acabou a cota desta rodada (ou a folga da hora do plantão)."""


class Conta:
    def __init__(self, ej, d=None, maximo=MAX_CHAMADAS):
        self.ej, self.d, self.maximo, self.n = ej, d, maximo, 0

    def chamar(self, f, **a):
        if self.n >= self.maximo:
            raise Limite(f"{self.maximo} chamadas")
        estado = getattr(self.d, "ESTADO_EJ", None)
        teto = getattr(self.d, "EASYJUR_MAX_HORA", None)
        if estado is not None and teto:
            agora = datetime.now(BRT)
            recentes = [t for t in estado.get("recentes", []) if agora - t < timedelta(hours=1)]
            if len(recentes) >= teto - FOLGA_HORA:
                raise Limite("folga da hora do plantão")
        self.n += 1
        return self.ej.chamar(f, **a) or {}


def _lista(r):
    return (r or {}).get("data") or []


def _data(s):
    try:
        return date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def _chave_ordem(a):
    return (str(a.get("data") or ""), int(a.get("id") or 0))


def listar_novos(c, desde, hoje):
    itens = []
    for pagina in range(1, 6):
        r = c.chamar("list_andamentos", data_cadastro_inicio=desde.isoformat(), data_cadastro_fim=hoje.isoformat(),
                     status_processo="1", ordenar_por="data_andamento", page=pagina, page_size=100)
        itens += _lista(r)
        if pagina >= int(((r or {}).get("meta") or {}).get("total_pages") or 1):
            break
    return itens


def texto_de(c, aid, cache):
    if aid not in cache:
        cache[aid] = (_lista_um(c.chamar("get_andamento", andamento_id=int(aid))).get("descricao") or "")
    return cache[aid]


def _lista_um(r):
    x = (r or {}).get("data")
    return x if isinstance(x, dict) else {}


def conferir_arquivamento(c, pid, proc, andamento, hoje, cache):
    """None = pode arquivar; senão o motivo para verificar."""
    dia = str(andamento.get("data"))[:10]
    if int(andamento.get("id_incidente") or 0):
        return "arquivamento num desdobramento, não no processo principal"
    if str(proc.get("instancia") or "1") not in ("1", ""):
        return "processo cadastrado em instância superior (a baixa pode ser só a volta à origem)"
    # (a) nada mais novo no processo (inclusive desdobramentos, se a lista os trouxer)
    outros = _lista(c.chamar("list_andamentos", id_processo=pid, data_inicio=dia, data_fim=hoje.isoformat(),
                             ordenar_por="data_andamento", page_size=20))
    for x in outros:
        if int(x.get("id") or 0) == int(andamento["id"]):
            continue
        if str(x.get("data"))[:10] > dia:
            return "há andamento posterior ao arquivamento"
        tipo, _ = classificar(texto_de(c, x.get("id"), cache))
        if tipo not in (None, "arquivo"):
            return "há outro andamento no mesmo dia que muda a situação"
    # (b) nenhum desdobramento com movimento depois
    desd = _lista(c.chamar("list_processo_desdobramentos", processo_id=pid, page_size=20))
    if len(desd) > MAX_DESDOBRAMENTOS:
        return "processo com muitos desdobramentos"
    amanha = (_data(dia) + timedelta(days=1)).isoformat()
    for d_ in desd:
        did = int(d_.get("id_incidente") or d_.get("id") or d_.get("id_desdobramento") or 0)
        if not did:
            return "desdobramento sem identificação"
        if amanha > hoje.isoformat():
            break   # arquivado hoje: nada pode ser posterior
        if _lista(c.chamar("list_andamentos", id_processo=pid, id_incidente=did, data_inicio=amanha,
                           data_fim=hoje.isoformat(), page_size=1)):
            return "desdobramento com movimento depois do arquivamento"
    # (c) nenhuma agenda aberta ou atrasada
    for st in ("A", "AT"):
        if _lista(c.chamar("list_agenda", processo=pid, status=st, page_size=1)):
            return "agenda aberta ou atrasada no processo"
    return None


def _ident(proc, pid):
    pasta = proc.get("n_pasta") or proc.get("pasta")
    return f"processo {pid}" + (f" (pasta {pasta})" if pasta else "")


def processar(c, andamentos, hoje, e, simulacao=False, coletar=None):
    """Decide processo a processo, do andamento mais novo para o mais velho. Devolve o resultado da rodada.
    `coletar` (lista): recebe (andamento, texto) dos neutros lidos, para o detalhe pelo DJEN (detalhe_andamentos.py)."""
    res = {"fases": [], "arquivados": [], "verificar": [], "voltaria": 0, "neutros": 0, "sobrou": 0}
    vistos = e.setdefault("vistos", {})
    por_proc = {}
    for a in andamentos:
        if str(a.get("id")) in vistos:
            continue
        if not a.get("id_processo"):
            vistos[str(a.get("id"))] = str(a.get("data_cadastro") or hoje.isoformat())[:10]
            continue
        por_proc.setdefault(int(a["id_processo"]), []).append(a)
    ordem = sorted(por_proc.items(), key=lambda kv: max(_chave_ordem(a) for a in kv[1]), reverse=True)
    cache = {}
    limite = (hoje - timedelta(days=JANELA_ANDAMENTO)).isoformat()
    for k, (pid, lista) in enumerate(ordem):
        lista.sort(key=_chave_ordem, reverse=True)
        decidido = None
        feitos = []
        try:
            for a in lista:
                if str(a.get("data") or "")[:10] < limite:
                    feitos.append(a)
                    continue
                texto = texto_de(c, a["id"], cache)
                tipo, valor = classificar(texto)
                feitos.append(a)
                if not tipo and coletar is not None:
                    coletar.append((a, texto))
                if tipo:
                    decidido = (tipo, valor, a)
                    break
            if not decidido:
                res["neutros"] += 1
            else:
                tipo, valor, a = decidido
                proc = _lista_um(c.chamar("get_processo", processo_id=pid))
                if proc and int(proc.get("status") or proc.get("status_processo") or 0) == 1:
                    ident = _ident(proc, pid)
                    if tipo == "verificar":
                        res["verificar"].append(f"{ident}: {valor}")
                    elif tipo == "fase":
                        atual = proc.get("fase_atual") or ""
                        if valor == atual:
                            pass
                        elif not pode_mudar(atual, valor):
                            res["voltaria"] += 1
                        else:
                            if not simulacao:
                                c.chamar("update_processo", processo_id=pid, fase_atual=valor)
                            res["fases"].append((ident, atual, valor))
                    else:
                        motivo = conferir_arquivamento(c, pid, proc, a, hoje, cache)
                        if motivo:
                            res["verificar"].append(f"{ident}: arquivamento definitivo não aplicado — {motivo}")
                        else:
                            if not simulacao:
                                c.chamar("update_processo", processo_id=pid, status_processo=3,
                                         encerramento=str(a["data"])[:10])
                            res["arquivados"].append((ident, str(a["data"])[:10]))
            for a in lista:   # o que é mais velho que o andamento que decidiu também fica resolvido
                vistos[str(a["id"])] = str(a.get("data_cadastro") or hoje.isoformat())[:10]
        except Limite:
            res["sobrou"] = sum(len(v) for _, v in ordem[k:])
            break
    return res


def relatorio(res, hoje, simulacao=False):
    if not (res["fases"] or res["arquivados"] or res["verificar"]):
        return None
    linhas = [f"{TITULO} · {hoje:%d/%m}*" + (" _(simulação: nada foi gravado)_" if simulacao else "")]

    def bloco(titulo, itens):
        if not itens:
            return
        linhas.append("")
        linhas.append(f"{titulo} ({len(itens)})")
        linhas.extend(itens[:30])
        if len(itens) > 30:
            linhas.append(f"• … e mais {len(itens) - 30}")

    bloco("*Fase atualizada no EasyJur*",
          [f"• {i}: {NOMES.get(a, a or 'sem fase')} → *{NOMES[n]}*" for i, a, n in res["fases"]])
    bloco("*Arquivados (definitivo)*", [f"• {i}: encerramento {_data(d):%d/%m/%Y}" for i, d in res["arquivados"]])
    bloco("*Verificar*", [f"• {v}" for v in res["verificar"]])
    if res["sobrou"]:
        linhas.append(f"\n_{res['sobrou']} andamento(s) ficaram para amanhã (limite de consultas ao EasyJur)._")
    return "\n".join(linhas)[:3900]


# ------------------------------------------------------------------ entrada do plantão
def rodada(zaia, ej_fn, agora=None, contagem=None, d=None):
    agora = agora or datetime.now(timezone.utc)
    contagem = contagem if contagem is not None else {}
    local = agora.astimezone(BRT)
    hoje = local.date()
    if local.weekday() >= 5 or not HORA_INICIO <= local.hour < HORA_FIM or _estado["dia"] == hoje:
        return None
    m = modo()
    if m == "0":
        return None
    _estado["dia"] = hoje
    e = ler_estado()
    if e.get("dia") == hoje.isoformat():
        return None   # outro plantão já tentou hoje
    e["dia"] = hoje.isoformat()   # uma tentativa por dia, mesmo se falhar (poupa a cota)
    gravar_estado(e)
    simulacao = m == "simulacao" or bool(getattr(d, "DRY_RUN", False))
    ej = ej_fn()
    import secretaria
    if secretaria.e_feriado(ej, hoje):
        return None
    c = Conta(ej, d)
    desde = max(_data(e.get("desde")) or hoje - timedelta(days=1), hoje - timedelta(days=MAX_ATRAS))
    try:
        andamentos = listar_novos(c, desde, hoje)
    except Limite:
        return None
    neutros = []
    try:
        res = processar(c, andamentos, hoje, e, simulacao, neutros)
    finally:   # cota do plantão acabou no meio (OrcamentoEasyJur): o que já foi resolvido não volta amanhã
        pendentes = [a for a in andamentos if str(a.get("id")) not in e["vistos"]]
        e["desde"] = min([str(a.get("data_cadastro") or hoje.isoformat())[:10] for a in pendentes]
                         + [hoje.isoformat()])
        gravar_estado(e)
    try:  # fase 2 dos andamentos detalhados (D100): os neutros viram pedidos ao DJEN, consultado pelo PC
        import detalhe_andamentos
        detalhe_andamentos.registrar(neutros, hoje, agora)
    except Exception as erro:
        _log(f"pedidos ao DJEN falharam: {type(erro).__name__}")
    texto = relatorio(res, hoje, simulacao)
    if texto and not getattr(d, "DRY_RUN", False):
        from retorno import ADVOGADOS
        import matinal  # até 8h10 vira seção da mensagem única das 8h15; depois sai na hora, como antes
        matinal.entregar(zaia, ADVOGADOS[LUCAS]["tel"], "Fase processual", texto, agora)
    contagem["fase_processual"] = len(res["fases"])
    contagem["arquivados"] = len(res["arquivados"])
    _log(f"{len(andamentos)} andamento(s) lidos, {c.n} chamada(s); fase mudou em {len(res['fases'])}, arquivados "
         f"{len(res['arquivados'])}, verificar {len(res['verificar'])}, voltaria de fase {res['voltaria']}, "
         f"sem mudança {res['neutros']}, para amanhã {res['sobrou']}" + (" (simulação)" if simulacao else ""))
    return res
