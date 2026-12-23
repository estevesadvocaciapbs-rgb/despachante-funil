"""Despachante do funil — Esteves Advocacia.

Roda sem IA, de poucos em poucos minutos, e faz duas coisas:

1. OFERTA: para cada lead triado que ainda não recebeu oferta, consulta a
   agenda do advogado no EasyJur e agenda no WhatsApp do lead a mensagem com
   2 horários livres — o mais próximo de manhã e o mais próximo à tarde.
2. CONFIRMAÇÃO: quando a Annie confirma ao lead o horário escolhido
   ("...ficou marcado para..."), grava a reunião no EasyJur (pessoa,
   oportunidade e ATENDIMENTO), agenda o lembrete de 1 hora antes e avisa o
   grupo "Firma 2026", só para conhecimento, com o resumo do caso e o horário.

Os leads triados são lidos das TAREFAS da Za.Ia (último passo dos roteiros em
"Criar tarefa") e, enquanto os roteiros antigos existirem, também dos
resumos que chegam ao grupo.

Casos que pedem julgamento (atendimento incompleto, criminal urgente, filtro
de viabilidade trabalhista, lead já atendido por alguém da equipe) ficam com as
rotinas com IA.

Credenciais só por variável de ambiente: ZAIA_TOKEN e EASYJUR_TOKEN.
Uso:  python despachante.py            (executa)
      python despachante.py --dry-run  (só mostra o que faria, não grava nem envia)
      python despachante.py --vigia    (plantão: uma rodada por minuto, 24 h)
"""

import json
import os
import re
import sys
import unicodedata
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone

ZAIA_URL = "https://mcp.zaials.com.br/mcp"
EASYJUR_URL = "https://api.easyjur.com/mcp"
GRUPO = "claude-grupo-1"
BRT = timezone(timedelta(hours=-3))
DRY_RUN = "--dry-run" in sys.argv

DANIELLE = {"id": 344269, "nome": "A Dra. Danielle Esteves", "curto": "Dra. Danielle Esteves",
            "tel": "5594992048054", "membro": None,  # usa Outlook: não recebe convite do Google
            # grade definida pela usuária em 26/10 (caso Thiago): só estes inícios; nunca inventar outro horário
            "inicios": ["10:30", "14:30", "15:30", "16:30"]}
FERNANDA = {"id": 378457, "nome": "A Dra. Fernanda Mesquita", "curto": "Dra. Fernanda Mesquita",
            "tel": "5594991742534", "membro": "fernanda",
            "inicios": ["09:30", "10:30", "14:30", "15:30"],  # 10h30 e 15h30 incluídos a pedido da usuária (23/10)
            "bloqueia_dia_audiencia": True}
# so_online: o Dr. Lucas só atende por videochamada; pedido presencial passa para a Dra. Danielle (usuária, 23/10)
LUCAS = {"id": 344268, "nome": "O Dr. Lucas", "curto": "Dr. Lucas", "tel": "5524992432455", "membro": "lucas",
         "so_online": True,
         # sem almoço: manhã até 11h30 (termina 12h), tarde a partir das 14h
         "inicios": ["10:30", "11:00", "11:30", "14:00", "14:30", "15:00", "15:30", "16:00", "16:30"]}
ADVOGADOS = [DANIELLE, FERNANDA, LUCAS]

TIPOS_QUE_OCUPAM = {"ATENDIMENTO", "AUDIENCIA", "REUNIAO", "PERICIA", "DILIGENCIA",
                    "VIAGEM", "EVENTOS", "JULGAMENTO", "CONSULTORIA", "LIGACAO",
                    "PARTICULAR", "PRIVADO"}
DIAS_SEMANA = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
               "sexta-feira", "sábado", "domingo"]
DURACAO_MIN = 30
ANTECEDENCIA_H = 3
DIAS_UTEIS_JANELA = 5
JANELA_LEAD_H = 48
JANELA_CONFIRMACAO_D = 7
OFERTA_RESERVA_H = 3
MARCA_OFERTA = "Tenho estes horários"
MARCA_CONFIRMACAO = "ficou marcado para"

EQUIPE = set(filter(None, os.environ.get(
    "TELEFONES_EQUIPE", "").replace(" ", "").split(",")))

# ---------------------------------------------------------------- orçamento do EasyJur
# A cota da API do EasyJur é mensal (20.000 chamadas no plano lite, conferido no get_api_status em 03/12/2026) e é dividida com as
# rotinas com IA. O despachante só chama o EasyJur ao ofertar, ao gravar a reunião e, uma vez
# por hora, ao conferir atendimentos concluídos. Este contador é uma trava contra qualquer
# defeito que faça chamadas em excesso: passou do limite do plantão, ele continua lendo a
# Za.Ia, mas não toca mais no EasyJur até o próximo plantão (4 plantões por dia).
# Limite por HORA (janela móvel): se estourar, ele espera só a janela liberar, não o plantão inteiro.
EASYJUR_MAX_HORA = int(os.environ.get("EASYJUR_MAX_HORA", "80"))
EASYJUR_MAX_PLANTAO = int(os.environ.get("EASYJUR_MAX_PLANTAO", "250"))
EASYJUR_PAUSA_429_MIN = 60  # cota mensal esgotada (HTTP 429): espera antes de tentar de novo
ESTADO_EJ = {"chamadas": 0, "pausado_ate": None, "avisado": False, "recentes": []}


class OrcamentoEasyJur(Exception):
    """O despachante não pode chamar o EasyJur agora (limite do plantão ou cota mensal)."""


def _registrar_chamada_easyjur():
    """Conta uma requisição ao EasyJur; recusa antes de enviar se o orçamento acabou."""
    pausa = ESTADO_EJ["pausado_ate"]
    if pausa and datetime.now(BRT) < pausa:
        raise OrcamentoEasyJur(f"EasyJur em pausa até {pausa:%H:%M} (cota mensal esgotada)")
    agora = datetime.now(BRT)
    recentes = [t for t in ESTADO_EJ["recentes"] if agora - t < timedelta(hours=1)]
    ESTADO_EJ["recentes"] = recentes
    if len(recentes) >= EASYJUR_MAX_HORA:
        libera = recentes[0] + timedelta(hours=1)
        raise OrcamentoEasyJur(f"limite de {EASYJUR_MAX_HORA} chamadas ao EasyJur por hora atingido; volta às {libera:%H:%M}")
    if ESTADO_EJ["chamadas"] >= EASYJUR_MAX_PLANTAO:
        raise OrcamentoEasyJur(f"limite de {EASYJUR_MAX_PLANTAO} chamadas ao EasyJur neste plantão atingido")
    ESTADO_EJ["chamadas"] += 1
    recentes.append(agora)
    try:  # 18/12: cota mensal quase no fim; saber qual parte do despachante gasta (só o nome do arquivo)
        quem = _modulo_chamador()
        por = ESTADO_EJ.setdefault("por_modulo", {})
        por[quem] = por.get(quem, 0) + 1
        import cota_easyjur
        cota_easyjur.contar(quem)  # fase 1: contador do dia em disco, soma entre reinícios e rotinas
    except Exception:
        pass


def _modulo_chamador():
    """Nome do arquivo que pediu a chamada ao EasyJur (fora do próprio despachante)."""
    import inspect
    for f in inspect.stack()[1:16]:
        nome = os.path.basename(f.filename)
        if nome.endswith(".py") and nome not in ("despachante.py", "texto_html.py", "cota_easyjur.py"):
            return nome[:-3]
    return "despachante"


def _pausar_easyjur_429():
    ESTADO_EJ["pausado_ate"] = datetime.now(BRT) + timedelta(minutes=EASYJUR_PAUSA_429_MIN)
    log(f"EasyJur: cota mensal esgotada (HTTP 429) — sem chamadas por {EASYJUR_PAUSA_429_MIN} min")


def celular_br(tel):
    """5594991234567 -> (94) 99123-4567 (formato que o EasyJur aceita no cadastro)."""
    d = re.sub(r"\D", "", tel or "")
    if len(d) in (12, 13) and d.startswith("55"):
        d = d[2:]
    if len(d) == 11:
        return f"({d[:2]}) {d[2:7]}-{d[7:]}"
    if len(d) == 10:
        return f"({d[:2]}) {d[2:6]}-{d[6:]}"
    return tel


# Avisos de falha anteriores a esta hora não bloqueiam nova tentativa: o celular cru era recusado
# pelo EasyJur (corrigido em 19/10/2026); as reuniões que falharam por isso são gravadas de novo, uma vez.
NOVA_TENTATIVA_DESDE = "2026-10-19T18:40:00"

TEL_ERROS = "5524992432455"  # Dr. Lucas: responsável por corrigir os erros da automação (decisão de 19/10/2026)
_avisos_lucas = {"carregado": False, "textos": []}


def ja_avisou_lucas(zaia, trecho):
    """Confere no privado do Dr. Lucas (lido uma vez por plantão) se um aviso de erro já foi mandado."""
    if not _avisos_lucas["carregado"]:
        _avisos_lucas["carregado"] = True
        try:
            conv = (zaia.chamar("buscar_conversa_por_telefone", telefone=TEL_ERROS) or {}).get("conversa")
            if conv:
                msgs = (zaia.chamar("ler_conversa", conversaId=conv["id"]) or {}).get("messages", [])
                _avisos_lucas["textos"] += [m.get("content") or "" for m in msgs if m.get("sender") != "CONTACT"
                                            and (m.get("createdAt") or "") >= NOVA_TENTATIVA_DESDE]
        except Exception as e:
            log(f"privado do Dr. Lucas não lido: {type(e).__name__}")
    return any(all(t in txt for t in trecho) for txt in _avisos_lucas["textos"])


def avisar_lucas(zaia, texto):
    """Erros da automação vão só ao Dr. Lucas, no privado; o grupo fica só como informe."""
    _avisos_lucas["textos"].append(texto)
    if DRY_RUN:
        return
    try:
        zaia.chamar("enviar_mensagem", assinatura="ia", numero=TEL_ERROS, texto=texto)
    except Exception as e:  # o aviso nunca pode derrubar a rodada
        log(f"não consegui avisar o Dr. Lucas: {type(e).__name__}: {e}")


def _avisar_orcamento(zaia, erro):
    """Avisa o Dr. Lucas uma vez por plantão que o EasyJur ficou fora do alcance do despachante."""
    log(f"EasyJur indisponível para o despachante: {erro}")
    if "cota mensal" not in str(erro):
        return  # limite por hora ou por plantão: volta sozinho, sem incomodar ninguém (05/11)
    if ESTADO_EJ["avisado"] or DRY_RUN:
        return
    ESTADO_EJ["avisado"] = True
    avisar_lucas(zaia, (
        f"🛠️ *DESPACHANTE — EasyJur pausado*\n{erro}. Ofertas de horário e gravação de reuniões "
        "esperam até o horário indicado (no caso de cota mensal, até ela voltar); a leitura do "
        "WhatsApp continua e nada se perde: o que ficou pendente sai assim que liberar."))


# telefone cru (5594991234567) ou formatado ((94) 99123-4567); datas e horas não casam
RE_TELEFONE_LOG = re.compile(r"\+?\d{10,13}|\(?\d{2}\)?\s?9?\d{4}[-\s]\d{4}")
RE_EMAIL_LOG = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def log(msg):
    """Registro de execução. O repositório é público, então o log é público.

    Regra: nunca escrever nome, telefone, e-mail ou conteúdo de conversa. Como
    mensagens de erro podem trazer trechos de resposta dos sistemas, qualquer
    sequência que pareça telefone ou e-mail é mascarada antes de sair, e a
    linha é cortada em 300 caracteres.
    """
    texto = RE_TELEFONE_LOG.sub("[tel]", str(msg))
    texto = RE_EMAIL_LOG.sub("[e-mail]", texto)
    print(f"[{datetime.now(BRT):%d/%m %H:%M:%S}] {texto[:300]}", flush=True)


def sem_acento(texto):
    return "".join(c for c in unicodedata.normalize("NFD", texto or "")
                   if unicodedata.category(c) != "Mn").lower()


def ler_iso(texto):
    return datetime.fromisoformat(texto.replace("Z", "+00:00"))


# ---------------------------------------------------------------- cliente MCP
RE_DIA_DATA = re.compile(r"\b(segunda|ter[çc]a|quarta|quinta|sexta)(-feira)?(,?\s+(?:dia\s+)?)(\d{1,2})/(\d{1,2})\b",
                         re.I)


def dia_da_semana_certo(texto, hoje=None):
    """Troca o dia da semana que não bate com a data ao lado ("quarta-feira, 05/11" → "quinta-feira, 05/11").

    Caso Mônica (03/11): a oferta saiu com 05/11 como quarta. O dia certo é o da data."""
    hoje = hoje or datetime.now(BRT).date()
    nomes = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]

    def certo(m):
        dd, mm = int(m.group(4)), int(m.group(5))
        try:
            ano = hoje.year + (1 if mm < hoje.month - 6 else 0)
            dia = date(ano, mm, dd)
        except ValueError:
            return m.group(0)
        nome = nomes[dia.weekday()]
        if sem_acento(nome) == sem_acento(m.group(1).lower()):
            return m.group(0)
        nome = nome.capitalize() if m.group(1)[0].isupper() else nome
        return f"{nome}{m.group(2) or ''}{m.group(3)}{m.group(4)}/{m.group(5)}"
    return RE_DIA_DATA.sub(certo, texto)


# Freio da Za.Ia (28/11): o conector aceita 60 leituras, 30 escritas e 10 envios de mídia por minuto,
# somando todos os robôs e a cópia ao Supabase (8/min). O plantão fazia as leituras em rajada e estourava.
# Aqui cada processo guarda as chamadas do último minuto e espera antes de passar do teto.
TETO_ZAIA = {"leitura": int(os.environ.get("ZAIA_TETO_LEITURAS", "40")), "escrita": 24, "midia": 8}
CHAMADAS_ZAIA = {"leitura": [], "escrita": [], "midia": []}
RE_LIMITE_ZAIA = re.compile(r"Limite de \d+ \w+ por minuto.*?aguarde (\d+) segundos", re.I)
LEITURAS_ZAIA = ("buscar_", "ler_", "listar_", "estatisticas", "relatorio_", "exportar_", "grupos_do_contato",
                 "comece_por_aqui")


def tipo_chamada_zaia(ferramenta):
    if ferramenta == "enviar_midia":
        return "midia"
    return "leitura" if ferramenta.startswith(LEITURAS_ZAIA) else "escrita"


def freio_zaia(ferramenta, agora=None, dormir=None):
    """Espera o necessário para não passar do teto por minuto da Za.Ia. Devolve os segundos esperados."""
    import time
    agora = agora if agora is not None else time.monotonic()
    dormir = dormir or time.sleep
    fila = CHAMADAS_ZAIA[tipo_chamada_zaia(ferramenta)]
    teto = TETO_ZAIA[tipo_chamada_zaia(ferramenta)]
    while fila and agora - fila[0] >= 60:
        fila.pop(0)
    espera = 0.0
    if len(fila) >= teto:
        espera = 60 - (agora - fila[0]) + 0.5
        dormir(espera)
        agora += espera
        while fila and agora - fila[0] >= 60:
            fila.pop(0)
    fila.append(agora)
    return espera



def data_hora_utc(texto):
    """'2026-12-07T08:15:00-03:00' -> '2026-12-07T11:15:00.000Z'. A Za.Ia passou a recusar o fuso -03:00 no
    agendar_mensagem em 04/12/2026 ('Invalid datetime'): toda a mensagem única e as partes agendadas saíram soltas.
    Sem fuso, entende como horário de Belém. Texto que não é data segue como veio."""
    try:
        dt = datetime.fromisoformat(texto.strip().replace("Z", "+00:00"))
    except ValueError:
        return texto
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone(timedelta(hours=-3)))
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")

class MCP:
    def __init__(self, url, token, nome):
        token = re.sub(r"^\s*(bearer\s+)?", "", token or "", flags=re.I).strip().strip('"\'')
        if not token:
            raise SystemExit(f"Falta a variável de ambiente do token de {nome}.")
        log(f"{nome}: token com {len(token)} caracteres")
        self.url, self.token, self.nome = url, token, nome
        self.sessao, self.seq, self.quebrado = None, 0, False
        self._post({"jsonrpc": "2.0", "id": self._id(), "method": "initialize",
                    "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                               "clientInfo": {"name": "despachante-funil", "version": "2.0"}}})
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"}, espera=False)

    def _id(self):
        self.seq += 1
        return self.seq

    def _post(self, corpo, espera=True):
        if self.nome == "EasyJur":
            _registrar_chamada_easyjur()  # conta também o initialize da sessão
        cab = {"Content-Type": "application/json",
               "Accept": "application/json, text/event-stream",
               "Authorization": f"Bearer {self.token}",
               "User-Agent": "despachante-funil/2.0 (+https://github.com/estevesadvocaciapbs-rgb/despachante-funil)"}
        if self.sessao:
            cab["Mcp-Session-Id"] = self.sessao
        req = urllib.request.Request(self.url, data=json.dumps(corpo).encode(), headers=cab)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                if r.headers.get("Mcp-Session-Id"):
                    self.sessao = r.headers["Mcp-Session-Id"]
                bruto = r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            detalhe = e.read().decode("utf-8", "replace")[:300].replace("\n", " ")
            self.quebrado = True
            if self.nome == "EasyJur" and e.code == 429:
                _pausar_easyjur_429()
                raise OrcamentoEasyJur("cota mensal da API do EasyJur esgotada (HTTP 429)") from None
            raise RuntimeError(f"{self.nome}: HTTP {e.code} — {detalhe}") from None
        except (urllib.error.URLError, OSError) as e:
            self.quebrado = True
            raise RuntimeError(f"{self.nome}: sem conexão — {e}") from None
        if not espera or not bruto.strip():
            return None
        if bruto.lstrip().startswith("{"):
            return json.loads(bruto)
        ultimo = None  # resposta em SSE
        for linha in bruto.splitlines():
            if linha.startswith("data:"):
                try:
                    ultimo = json.loads(linha[5:].strip())
                except ValueError:
                    pass
        return ultimo

    def chamar(self, ferramenta, **args):
        args = {k: v for k, v in args.items() if v is not None}
        if self.nome == "Za.Ia":  # lista Não contatar e teto das mensagens puxadas (28/11)
            import guarda_envio
            pronto = guarda_envio.filtrar(self, ferramenta, args, EQUIPE | {a["tel"] for a in ADVOGADOS},
                                          self.chamar_cru, log)
            if pronto is not None:
                return pronto
        return self.chamar_cru(ferramenta, **args)

    def chamar_cru(self, ferramenta, **args):
        args = {k: v for k, v in args.items() if v is not None}
        if self.nome.startswith("EasyJur"):  # 09/12: descrição em parágrafos e tópicos, nunca uma linha só
            import texto_html
            texto_html.ajustar(ferramenta, args)
            # 14/12 (caso Andressa 💖): o EasyJur quebra ("'latin-1' codec can't encode") com emoji no nome
            # buscado ou cadastrado. Nome e filtros de busca saem só com letras, números e acentos.
            for k in [k for k, v in args.items() if isinstance(v, str)]:
                if k in ("nome", "apelido") or (ferramenta.startswith("list_") and k not in ("descricao",)):
                    args[k] = nome_sem_emoji(args[k]) or args[k]
        if self.nome == "Za.Ia":  # nada sai como "*Automação*:": Annie por regra, advogado só com o sim dele (07/12)
            import assinatura_envio
            desvio = assinatura_envio.ajustar(ferramenta, args)
            if desvio and desvio[0] == "fila":
                item = desvio[1]
                if assinatura_envio.guardar(item):
                    log("assinatura: mensagem de advogado programada guardada para sair com a assinatura dele")
                    return {"agendado_local": True}
                quando = assinatura_envio._quando(item.get("quando"))
                if quando and quando - datetime.now(timezone.utc) <= assinatura_envio.TOLERANCIA:
                    return self.chamar_cru("enviar_mensagem", assinatura="nenhuma", numero=item["numero"],
                                           texto=item["texto"])
                args["assinatura"] = "ia"  # sem fila (fora do VPS): melhor Annie em cima do que Automação
            elif desvio and desvio[0] == "legenda" and args.get("numero"):
                self.chamar_cru("enviar_mensagem", assinatura="nenhuma", numero=args["numero"], texto=desvio[1])
            elif desvio and desvio[0] == "legenda":
                args["legenda"], args["assinatura"] = desvio[1], "ia"
        if isinstance(args.get("dataHora"), str):  # a Za.Ia só aceita horário em UTC ("Z"); "-03:00" é recusado (04/12)
            args["dataHora"] = data_hora_utc(args["dataHora"])
        for k in ("mensagem", "texto"):
            if ferramenta.startswith(("agendar_mensagem", "enviar_mensagem")) and isinstance(args.get(k), str):
                args[k] = sem_nome_vazio(dia_da_semana_certo(args[k]))
        if self.nome.startswith("EasyJur"):  # 18/12, economia da API (fase 1): cache, erro sem repetição
            return self._easyjur_economico(ferramenta, args)
        if self.nome != "Za.Ia":
            return self._chamar_uma_vez(ferramenta, args)
        import app_desvio  # 23/12, fase 4 do aplicativo: com a chave do advogado ligada, o aviso vai só para o aplicativo
        tels = app_desvio.telefones(sys.modules[__name__])
        pronto = app_desvio.desviar(ferramenta, args, tels)
        if pronto:
            return pronto
        for tentativa in range(3):
            freio_zaia(ferramenta)
            try:
                resultado = self._chamar_uma_vez(ferramenta, args)
                import app_avisos  # 22/12: cópia dos avisos do privado dos advogados para o aplicativo (só observa)
                app_avisos.observar(ferramenta, args, resultado, tels, log)
                return app_desvio.juntar(ferramenta, resultado, tels, _modulo_chamador)
            except RuntimeError as e:
                m = RE_LIMITE_ZAIA.search(str(e))
                instavel = re.search(r"HTTP (50[0234]|52\d)\b|prisma|timed out|resposta sem dados", str(e))  # 14/12 e 17/12: queda da Za.Ia some em segundos
                if not (m or instavel) or tentativa == 2:
                    raise
                if instavel and ferramenta == "enviar_mensagem" and args.get("assinatura") == "nenhuma":
                    # 23/12: mensagem de advogado a cliente NUNCA se repete na instabilidade: a Za.Ia costuma entregar mesmo
                    # assim (caso de 22/10, chegou 3 vezes). Quem chamou confere na conversa do cliente
                    raise
                if instavel:
                    log(f"Za.Ia: instabilidade ({instavel.group(0)}) em {ferramenta}, tento de novo em 8 s")
                    import time
                    time.sleep(8)
                    continue
                espera = min(int(m.group(1)) + 2, 65)
                log(f"Za.Ia: limite por minuto em {ferramenta}, espero {espera} s e tento de novo")
                import time
                time.sleep(espera)

    def _easyjur_economico(self, ferramenta, args):
        import cota_easyjur as ce
        guardada = ce.ler(ferramenta, args)
        if guardada is not None:
            return guardada
        quem = _modulo_chamador()
        ate = ce.bloqueado(quem, ferramenta, args)
        if ate:
            raise RuntimeError(f"{self.nome}.{ferramenta}: falhou há pouco; nova tentativa só depois das {ate:%H:%M}")
        try:
            r = self._chamar_uma_vez(ferramenta, args)
        except OrcamentoEasyJur:
            raise
        except RuntimeError:
            ce.falhou(quem, ferramenta, args)
            raise
        if ferramenta.startswith(("list_", "get_")):
            ce.guardar(ferramenta, args, r)
        else:
            ce.invalidar(ferramenta)
        return r

    def _chamar_uma_vez(self, ferramenta, args):
        resp = self._post({"jsonrpc": "2.0", "id": self._id(), "method": "tools/call",
                           "params": {"name": ferramenta, "arguments": args}})
        if not resp or "error" in resp:
            self.quebrado = True  # sessão pode ter expirado: a próxima rodada reconecta
            detalhe = str((resp or {}).get("error", "resposta vazia"))[:300]
            raise RuntimeError(f"{self.nome}.{ferramenta}: erro na chamada — {detalhe}")
        res = resp.get("result", {})
        if res.get("isError"):
            motivo = "".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
            motivo = re.sub(r"\s+", " ", motivo)[:400]
            if self.nome.startswith("EasyJur") and re.search(r"QUOTA_MENSAL_ESGOTADA|Quota mensal esgotada", motivo):
                # 22/12: a cota esgotada passou a vir dentro da resposta (HTTP 200), não mais como HTTP 429. Virava erro
                # comum e derrubava a rodada inteira na oferta de horário (357 rodadas no dia)
                _pausar_easyjur_429()
                raise OrcamentoEasyJur("cota mensal da API do EasyJur esgotada")
            raise RuntimeError(f"{self.nome}.{ferramenta}: a ferramenta devolveu erro — {motivo}")
        texto = "".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
        try:
            return json.loads(texto)
        except ValueError:
            if self.nome == "Za.Ia" and ferramenta.startswith(("ler_", "buscar_", "listar_")):
                # 15-17/12: na instabilidade a Za.Ia devolve texto solto; virava "'str' object has no attribute 'get'"
                raise RuntimeError(f"{self.nome}.{ferramenta}: resposta sem dados ({re.sub(r'\s+', ' ', texto)[:120]})")
            return texto


# ---------------------------------------------------------------- leitura dos leads
RE_CONTATO_GRUPO = re.compile(r"Contato\s*-\s*\*([^*]+)\*\s*\((\d{10,13})\)")
RE_LEAD = re.compile(r"(?:LEAD|CONTATO):\s*([^\n(]+?)\s*\((\d{10,13})\)")
RE_CONTATO_TAREFA = re.compile(r"Contato:\s*([^\n(]+?)\s*\((\d{10,13})\)")
RE_DEPARTAMENTO = re.compile(r"Departamento:\s*(\S+)")
DEPARTAMENTOS_CLIENTE = {"suporte", "acompanhamento_de_clientes", "recepcao",
                         "atendimento-reclamada", "licenca-maternidade-decisao-do-stf"}


def eh_briefing(texto):
    sa = sem_acento(texto)
    return any(k in sa for k in ("nova oportunidade", "novo lead", "atendimento incompleto"))


def resumo_do_caso(texto):
    """Extrai o resumo do briefing, sem cabeçalhos nem o raciocínio interno da tarefa."""
    corpo = texto.split("Resumo do atendimento:")[0]
    linhas = []
    for l in corpo.splitlines():
        s = l.strip()
        if not s or s.startswith(("Contato -", "LEAD:", "CONTATO:", "ÁREA:", "AREA:",
                                  "RESPONSÁVEL:", "RESPONSAVEL:", "‼", "*🆕", "🆕", "🔔",
                                  "Dados coletados", "Departamento:", "CONTATO DE CLIENTE",
                                  "CLIENTE:", "SITUAÇÃO:", "SITUACAO:", "O que a equipe precisa fazer")):
            continue
        if re.match(r"^[a-z_]+:\s", s):  # campos salvos (salario_atrasado: sim ...)
            continue
        linhas.append(s)
    texto = " ".join(linhas)
    # o briefing é escrito para o advogado da área; a reunião pode ficar com outro (regra de 03/11), então o nome
    # do advogado sai de "Ponto a verificar com a Dra. Danielle Esteves:" (caso Valdemir, 17/11)
    texto = re.sub(r"\s+com\s+(?:a\s+|o\s+)?Dr\.?a?\.?\s+(?:Danielle|Fernanda|Lucas)(?:\s+[A-ZÀ-Ú][a-zà-ú]+){0,2}(?=\s*:)",
                   "", texto)
    return (texto[:700] + "…") if len(texto) > 700 else texto


def leads_recentes(grupo, tarefas, agora, janela_h=JANELA_LEAD_H):
    leads = {}

    def guardar(nome, tel, texto, quando, origem):
        if tel in EQUIPE or agora - quando > timedelta(hours=janela_h):
            return
        atual = leads.get(tel)
        if not atual or quando > atual["quando"] or (origem == "tarefa" and atual["origem"] == "grupo"):
            leads[tel] = {"nome": nome.strip(), "tel": tel, "texto": texto,
                          "quando": quando, "origem": origem}

    for t in tarefas:
        texto = f"{t.get('title', '')}\n{t.get('description', '')}"
        dep = RE_DEPARTAMENTO.search(texto)
        if dep and dep.group(1) in DEPARTAMENTOS_CLIENTE:
            continue
        if not eh_briefing(texto):
            continue
        achado = RE_CONTATO_TAREFA.search(texto) or RE_LEAD.search(texto)
        if achado:
            guardar(achado.group(1), achado.group(2), texto, ler_iso(t["createdAt"]), "tarefa")

    for m in grupo.get("mensagens", []):
        txt = m.get("content", "")
        if m.get("sender") != "AGENT" or not eh_briefing(txt) or "Oferta de horários" in txt:
            continue
        achado = RE_CONTATO_GRUPO.search(txt) or RE_LEAD.search(txt)
        if achado:
            guardar(achado.group(1), achado.group(2), txt, ler_iso(m["createdAt"]), "grupo")
    return list(leads.values())


# Lead novo que a Annie tratou num roteiro de cliente (caso Vera, 27/10): a tarefa veio sem "NOVA OPORTUNIDADE"
# e com "Departamento: suporte", e o despachante pulava. Vale como lead se o contato é novo (criado há até 7 dias,
# sem etiqueta Cliente), ninguém da equipe escreveu na conversa e o título da tarefa diz a área.
CONTATO_NOVO_D = 7
_contatos = {}


def leads_de_suporte(zaia, conversas, tarefas, agora, ja, janela_h=JANELA_LEAD_H):
    extras = []
    for t in tarefas:
        texto = f"{t.get('title', '')}\n{t.get('description', '')}"
        dep = RE_DEPARTAMENTO.search(texto)
        if not dep or dep.group(1) not in ("suporte", "recepcao") or eh_briefing(texto):
            continue
        achado = RE_CONTATO_TAREFA.search(texto) or RE_LEAD.search(texto)
        if not achado:
            continue
        nome, tel, quando = achado.group(1).strip(), achado.group(2), ler_iso(t["createdAt"])
        if tel in EQUIPE or tel in ja or agora - quando > timedelta(hours=janela_h):
            continue
        area, pular = classificar(t.get("title") or "")
        if pular:
            continue
        if tel not in _contatos:
            cs = (zaia.chamar("buscar_contatos", query=tel, limit=5) or {}).get("contatos", [])
            _contatos[tel] = next((c for c in cs if (c.get("phone") or "") == tel), None)
        c = _contatos[tel]
        if not c or agora - ler_iso(c["createdAt"]) > timedelta(days=CONTATO_NOVO_D):
            continue
        # "Finalizado" não barra: é a etiqueta que a Annie põe ao encerrar o roteiro de Suporte (caso Vera, 27/10)
        if any(sem_acento(e.get("name") or "") == "cliente" for e in c.get("labels") or []):
            continue
        conv, msgs = conversas.de(tel)
        if not conv or any(escrita_por_humano(m) for m in msgs):
            continue
        ja.add(tel)
        extras.append({"nome": nome, "tel": tel, "texto": f"ÁREA: {NOME_AREA[area]}\n{texto}", "quando": quando,
                       "origem": "tarefa"})
    return extras


# Contato que volta pedindo atendimento (caso Damiana, 08/12): a Annie trata como "CONTATO DE CLIENTE"
# (Departamento: acompanhamento_de_clientes) porque a conversa é antiga, e nem a oferta nem o briefing saíam.
# Vale como lead se a tarefa pede para agendar/combinar horário, diz a área, o contato não tem a etiqueta Cliente
# e não tem processo no EasyJur. Área e advogado vêm da própria tarefa (ÁREA: / RESPONSÁVEL:).
RE_PEDE_HORARIO = re.compile(r"\bagend|combinar (?:o |um )?horario|marcar (?:o |um |uma )?(?:atendimento|reuniao|horario)")
_sem_processo = {}


def sem_processo_no_easyjur(ej, tel):
    """True se nenhuma pessoa com este telefone tem processo no EasyJur (cliente com processo não é lead)."""
    if tel not in _sem_processo:
        pessoas = (ej.chamar("list_pessoas", telefone=tel, page_size=10) or {}).get("data") or []
        tem = False
        for p in pessoas:
            r = (ej.chamar("list_processos", id_cliente=p["id"], page_size=1) or {}).get("data") or []
            if r:
                tem = True
                break
        _sem_processo[tel] = not tem
    return _sem_processo[tel]


def leads_retornantes(zaia, ej_fn, conversas, tarefas, agora, ja, janela_h=JANELA_LEAD_H):
    extras = []
    for t in tarefas:
        titulo = t.get("title") or ""
        texto = f"{titulo}\n{t.get('description', '')}"
        dep = RE_DEPARTAMENTO.search(texto)
        if not dep or dep.group(1) not in DEPARTAMENTOS_CLIENTE or eh_briefing(texto):
            continue
        if sem_acento(titulo).startswith("duplicada"):
            continue
        if not RE_PEDE_HORARIO.search(sem_acento(texto.split("Resumo do atendimento:")[0])):
            continue
        achado = RE_CONTATO_TAREFA.search(texto) or RE_LEAD.search(texto)
        if not achado:
            continue
        nome, tel, quando = achado.group(1).strip(), achado.group(2), ler_iso(t["createdAt"])
        if tel in EQUIPE or tel in ja or agora - quando > timedelta(hours=janela_h):
            continue
        area, pular = classificar(texto)
        if pular:
            continue
        if tel not in _contatos:
            cs = (zaia.chamar("buscar_contatos", query=tel, limit=5) or {}).get("contatos", [])
            _contatos[tel] = next((c for c in cs if (c.get("phone") or "") == tel), None)
        c = _contatos[tel]
        if not c or any(sem_acento(e.get("name") or "") == "cliente" for e in c.get("labels") or []):
            continue
        conv, _ = conversas.de(tel)
        if not conv or not sem_processo_no_easyjur(ej_fn(), tel):
            continue
        resp = re.search(r"RESPONS[ÁA]VEL:\s*([^\n]+)", texto)
        ja.add(tel)
        extras.append({"nome": nome, "tel": tel, "texto": texto, "quando": quando, "origem": "tarefa",
                       "retorno": True, "adv": advogado_por_nome(resp.group(1)) if resp else None})
    return extras


def classificar(texto):
    """Devolve (area, motivo_para_pular)."""
    sa_todo = sem_acento(texto)
    if "duvida informativa" in sa_todo or "orientacao (sem agendamento)" in sa_todo:
        return None, "informativo"  # ex.: salário-maternidade de empregada com carteira (só orientação)
    if "atendimento incompleto" in sa_todo:
        return None, "incompleto"
    if "violencia domestica" in sa_todo:  # vem marcado "URGENTE", mas recebe horário na hora
        return "vd", None
    if "urgente" in sa_todo:
        return None, "urgente"
    linha = re.search(r"(?:area:|novo lead\s*[·\-—]+)\s*([^\n*]+)", sa_todo)
    sa = linha.group(1) if linha else sa_todo
    if "licenca-maternidade" in sa or "licenca maternidade" in sa:
        return None, "informativo"
    if "violencia domestica" in sa:
        return "vd", None
    if "familia" in sa:
        return "familia", None
    if "criminal" in sa or "penal" in sa:
        return "criminal", None
    if "previdenci" in sa:
        return "previdenciario", None
    if "trabalhista" in sa or "rescisao indireta" in sa:
        return "trabalhista", None
    if any(k in sa for k in ("civel", "consumidor", "tributari", "juros", "revisao contratual")):
        return "civel", None
    return None, "area_incerta"


NOME_AREA = {"vd": "Família — Violência Doméstica", "familia": "Família", "criminal": "Criminal",
             "previdenciario": "Previdenciário", "trabalhista": "Trabalhista",
             "civel": "Cível / Consumidor / Tributário"}


def pediu_fernanda(texto):
    sa = sem_acento(texto)
    return "pedido do cliente" in sa and "fernanda" in sa


def reprova_viabilidade(texto):
    """Filtro de entrada do POP: experiência até 45 dias (exceto gestante)."""
    sa = sem_acento(texto)
    if any(k in sa for k in ("gestante", "gravida", "gravidez")) or "experiencia" not in sa:
        return False
    return any(int(n) <= 45 for n in re.findall(r"(\d{1,3})\s*dias", sa))


# Critérios de viabilidade do escritório (Gem "Atendimento cliente trabalhista" + POP do
# NotebookLM): quatro eixos que somam 10. Aqui a nota é uma aproximação pelas palavras do
# briefing; na dúvida o lead NÃO recebe horário e vai ao grupo para o advogado decidir.
# Exceções que sempre recebem horário (decisão da usuária, 02/10/2026). Sem registro na
# carteira NÃO é exceção: conta como falta objetiva e depende do tempo sem registro.
EXCECOES = {
    "gestante": r"gestante|gravid",
    "acidente ou doença": r"acidente|doenca ocupacional|afastad|\binss\b|auxilio.doenca|lesao|cirurgia|\bcat\b",
    # 12/11 (caso Fabrícia, ~3 meses de casa): só o assédio SEXUAL agenda sozinho; o moral entra na nota normal
    "assédio sexual": r"assedio sexual|abuso sexual|importunacao sexual|investida\w* sexua|conotacao sexual",
}
ASSEDIO_MORAL = r"assedio|humilha|xinga|constrang"
MIN_ASSEDIO_MORAL_DIAS = 90  # assédio moral com menos de 3 meses de empresa é descartado (usuária, 12/11)
FALTAS_OBJETIVAS = {
    "FGTS irregular": r"fgts",
    "salário atrasado ou por fora": r"salario\w* (atrasad|por fora)|atras\w* (no |do |de )?(pagamento|salario)"
                                    r"|por fora|nao (recebe|recebi|recebeu|pag\w*) (o )?salario",
    "sem registro na carteira": r"sem (registro|carteira)|nao assin\w* (a )?carteira|carteira nao (foi )?assinada",
    "horas extras sem pagamento": r"hora\w* extra",
    "intervalo suprimido": r"intervalo",
    "folgas/domingos/DSR": r"\bfolgas?\b|domingo|feriado|\bdsr\b",
    "insalubridade/periculosidade": r"insalubr|periculos",
    "acúmulo ou desvio de função": r"acumulo de funcao|desvio de funcao|acumul\w* funca",
    "férias ou 13º": r"ferias|13o|13º|decimo terceiro",
    "verbas rescisórias": r"rescis|verbas|seguro.desemprego",
}
PROVA_DOCUMENTO = (r"extrato|holerite|contracheque|comprovante|documento|laudo|atestado|\baso\b"
                   r"|cartao de ponto|folha de ponto|espelho de ponto")
PROVA_TESTEMUNHA = r"testemunha|print|conversa|audio|video|foto|mensage"
RISCO_ALTO = r"justa causa|abandono|quitacao|acordo assinado|assinou (o )?acordo|advertenc|suspens"
NUMEROS = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6}
MESES = {"jan": 1, "fev": 2, "mar": 3, "abr": 4, "mai": 5, "jun": 6, "jul": 7, "ago": 8, "set": 9,
         "out": 10, "nov": 11, "dez": 12}


def tempo_de_empresa_dias(sa, agora):
    """Tempo de empresa em dias a partir do briefing (None se não der para saber).

    A data de início tem prioridade; depois, "N anos/meses/dias" que não seja
    a duração do contrato de experiência.
    """
    m = re.search(r"(?:comec\w*|admitid\w*|entrou|desde|inicio)\D{0,25}?(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?", sa)
    if m:
        ano = int(m.group(3)) if m.group(3) else agora.year
        ano = ano + 2000 if ano < 100 else ano
        try:
            inicio = date(ano, int(m.group(2)), int(m.group(1)))
            if inicio > agora.date():
                inicio = date(ano - 1, inicio.month, inicio.day)
            return (agora.date() - inicio).days
        except ValueError:
            pass
    m = re.search(r"desde (" + "|".join(MESES) + r")\w*(?: de)? (\d{4})", sa)
    if m:
        return (agora.date() - date(int(m.group(2)), MESES[m.group(1)], 1)).days
    for m in re.finditer(r"\b(\d+|um|uma|dois|duas|tres|quatro|cinco|seis)\s*(anos?|mes(?:es)?|semanas?|dias?)\b"
                         r"(?! de experiencia)", sa):
        n = NUMEROS.get(m.group(1)) or int(m.group(1))
        return n * {"ano": 365, "mes": 30, "sem": 7, "dia": 1}[m.group(2)[:3]]
    return None


def avaliar_trabalhista(texto, agora):
    """Nota 0-10 pelos quatro eixos; decide se o lead recebe horário sozinho."""
    corpo = sem_acento(texto.split("Resumo do atendimento:")[0])
    excecao = next((nome for nome, rx in EXCECOES.items() if re.search(rx, corpo)), None)
    faltas = [nome for nome, rx in FALTAS_OBJETIVAS.items() if re.search(rx, corpo)]
    dias = tempo_de_empresa_dias(corpo, agora)
    moral = not excecao and bool(re.search(ASSEDIO_MORAL, corpo))
    solidez = 3 if len(faltas) >= 2 else 2 if faltas else (1 if moral or excecao == "assédio sexual" else 0)
    prova = 3 if re.search(PROVA_DOCUMENTO, corpo) else 2 if re.search(PROVA_TESTEMUNHA, corpo) else 1
    if dias is None:
        economico = 1
    else:
        economico = 2 if dias >= 730 or (dias >= 365 and len(faltas) >= 2) else 1 if dias >= 180 else 0
    risco = 0 if re.search(RISCO_ALTO, corpo) else 2
    nota = prova + solidez + economico + risco
    motivo = None
    if reprova_viabilidade(texto) and (dias is None or dias <= 45):
        motivo = "contrato de experiência de até 45 dias (filtro de entrada)"
    elif moral and dias is not None and dias < MIN_ASSEDIO_MORAL_DIAS:
        motivo = "assédio moral com menos de 3 meses de empresa (descartado pela regra do escritório)"
    elif solidez == 0:
        motivo = "nenhuma falta objetiva identificada no relato"
    elif economico == 0 and len(faltas) < 2:
        motivo = "contrato curto com falta pontual (expressão econômica baixa)"
    elif nota < 5:
        motivo = f"nota {nota}/10, abaixo de 5"
    return {"nota": nota,
            "eixos": f"Prova {prova}/3 · Solidez {solidez}/3 · Econômico {economico}/2 · Risco {risco}/2",
            "faltas": faltas, "dias": dias, "excecao": excecao, "motivo": motivo,
            "agenda": bool(excecao) or motivo is None}


# ---------------------------------------------------------------- agenda
class Agenda:
    def __init__(self, easyjur, agora):
        self.ej, self.agora, self.feriados = easyjur, agora, {}

    def e_feriado(self, d):
        if d not in self.feriados:
            r = self.ej.chamar("e_feriado", data=d.isoformat())
            self.feriados[d] = bool((r or {}).get("data", {}).get("e_feriado"))
        return self.feriados[d]

    def dias_possiveis(self):
        # a partir do próximo dia útil (nunca o próprio dia do contato)
        dias, d = [], self.agora.date() + timedelta(days=1)
        while len(dias) < DIAS_UTEIS_JANELA and d <= self.agora.date() + timedelta(days=21):
            if d.weekday() <= 3 and not self.e_feriado(d):  # segunda a quinta
                dias.append(d)
            d += timedelta(days=1)
        return dias

    def itens(self, adv_id, inicio, fim, tipo=None):
        todos, pag = [], 1
        while True:
            r = self.ej.chamar("list_agenda", id_responsavel_qualquer=adv_id, tipo=tipo,
                               data_interna_inicio=inicio.isoformat(),
                               data_interna_fim=fim.isoformat(), page=pag, page_size=100)
            todos += r.get("data", [])
            if pag >= r.get("meta", {}).get("total_pages", 1):
                return todos
            pag += 1

    def livres(self, adv, reservados):
        dias = self.dias_possiveis()
        if not dias:
            return []
        ocupado, dia_bloqueado = {}, set()
        for it in self.itens(adv["id"], dias[0], dias[-1]):
            if it.get("status") == "S":
                continue
            tipo = (it.get("tipo") or "").upper()
            d0 = date.fromisoformat(it["data"])
            d1 = date.fromisoformat(it.get("data_fim") or it["data"])
            sem_hora = (it.get("hora_inicio") or "00:00:00")[:5] == "00:00"
            if adv.get("bloqueia_dia_audiencia") and tipo == "AUDIENCIA":
                dia_bloqueado.add(d0)
            if tipo not in TIPOS_QUE_OCUPAM:
                continue
            if sem_hora:
                if tipo == "VIAGEM":
                    d = d0
                    while d <= d1:
                        dia_bloqueado.add(d)
                        d += timedelta(days=1)
                continue
            h0 = datetime.strptime(it["hora_inicio"][:5], "%H:%M")
            hf = (it.get("hora_fim") or "00:00:00")[:5]
            h1 = datetime.strptime(hf, "%H:%M") if hf != "00:00" else h0 + timedelta(hours=1)
            if h1 <= h0:
                h1 = h0 + timedelta(hours=1)
            ocupado.setdefault(d0, []).append((h0.time(), h1.time()))
        limite = self.agora + timedelta(hours=ANTECEDENCIA_H)
        saida = []
        for d in dias:
            if d in dia_bloqueado:
                continue
            for hhmm in adv["inicios"]:
                ini = datetime.combine(d, datetime.strptime(hhmm, "%H:%M").time(), BRT)
                fim = ini + timedelta(minutes=DURACAO_MIN)
                if ini < limite or (adv["id"], ini) in reservados:
                    continue
                if any(ini.time() < b and fim.time() > a for a, b in ocupado.get(d, [])):
                    continue
                saida.append(ini)
        return saida


def manha_e_tarde(slots):
    """O horário livre mais próximo de manhã e o mais próximo à tarde.

    Como os dias começam no próximo dia útil, os dois saem desse dia; se um
    turno estiver lotado nele, vem do dia útil seguinte que tiver o turno livre.
    """
    manha = next((s for s in slots if s.hour < 12), None)
    tarde = next((s for s in slots if s.hour >= 12), None)
    escolhidos = sorted(s for s in (manha, tarde) if s)
    if len(escolhidos) < 2:  # só há um turno livre: completa com o próximo horário
        escolhidos = sorted(set(escolhidos) | set(slots[:2]))[:2]
    return escolhidos


def dois_mais_proximos(listas):
    """Os 2 horários da oferta, juntando as agendas de quem pode atender o lead.

    listas: [(advogado, horários livres)], na ordem de preferência. Pedido da Dra. Danielle (04/11): os DOIS
    horários seguem a regra do horário mais próximo; a Dra. Danielle só tem 10h30 de manhã e, com ele ocupado,
    a manhã ia para a semana seguinte. Manhã e tarde do dia mais próximo; no mesmo dia, fica o primeiro da
    lista. Um turno que só exista depois do dia útil seguinte dá lugar ao horário livre mais próximo.
    Devolve [(advogado, horário)] em ordem de horário."""
    pares = sorted((s, i) for i, (_, livres) in enumerate(listas) for s in livres)
    if not pares:
        return []

    def melhor(cond):
        cand = [p for p in pares if cond(p[0])]
        if not cand:
            return None
        dia = min(s.date() for s, _ in cand)
        return min((p for p in cand if p[0].date() == dia), key=lambda p: (p[1], p[0]))

    escolha = [p for p in (melhor(lambda s: s.hour < 12), melhor(lambda s: s.hour >= 12)) if p]
    primeiro = min(s.date() for s, _ in escolha)
    limite = primeiro + timedelta(days=1)
    while limite.weekday() > 3:  # atende de segunda a quinta
        limite += timedelta(days=1)
    escolha = [p for p in escolha if p[0].date() <= limite]
    for p in sorted(pares, key=lambda p: (p[0].date(), p[1], p[0])):
        if len(escolha) >= 2:
            break
        if all(p[0] != s for s, _ in escolha):
            escolha.append(p)
    return [(listas[i][0], s) for s, i in sorted(escolha)]


def texto_slot(s):
    return f"{DIAS_SEMANA[s.weekday()]}, {s:%d/%m}, às {s:%H}h{s:%M}"


def item_da_oferta(s, adv=None):
    """Uma linha da lista da oferta ao lead (pedido da usuária em 23/10: horários em lista, "10/10 às 14:30").

    Com o advogado (oferta com horários de advogados diferentes): "... às 14:30 com o Dr. Lucas"."""
    quem = f" com {adv['nome'][0].lower()}{adv['nome'][1:]}" if adv else ""
    return f"• {DIAS_SEMANA[s.weekday()]}, {s:%d/%m} às {s:%H}:{s:%M}{quem}"


def texto_da_oferta(nome, adv, dois):
    lista = "\n".join(item_da_oferta(s) for s in dois)
    return (f"Olá, {nome}! {adv['nome']} analisou o seu caso e pode te atender por videochamada. "
            f"{MARCA_OFERTA}:\n\n{lista}\n\nQual fica melhor pra você?")


def texto_da_oferta_pares(nome, pares):
    """Oferta inicial; com advogados diferentes, cada horário diz com quem é."""
    if len({a["id"] for a, _ in pares}) == 1:
        return texto_da_oferta(nome, pares[0][0], [s for _, s in pares])
    lista = "\n".join(item_da_oferta(s, a) for a, s in pares)
    return (f"Olá, {nome}! Nossa equipe analisou o seu caso e pode te atender por videochamada. "
            f"{MARCA_OFERTA}:\n\n{lista}\n\nQual fica melhor pra você?")


# Aceita o formato antigo ("às 14h30") e o da lista ("às 14:30"), e "as"/"ás" digitados com o acento trocado.
RE_SLOT = re.compile(r"(\d{2})/(\d{2}),?\s+[àáa]s\s+(\d{1,2})[h:](\d{2})")


RE_HORA_CITADA = re.compile(r"\b(\d{1,2})[h:](\d{2})\b")
FRASES_DE_PERGUNTA = ("qual horario", "qual fica melhor", "qual prefere", "qual dos", "me diga", "ou as ", "ou às ")


def e_confirmacao(texto, ofertados):
    """True só se a Annie confirmou UM dos horários oferecidos.

    Caso Hana (18/10): "me diga só qual horário fica melhor: segunda, 19/10, às 09h30 ou às 14h30?"
    cita a data só no primeiro horário; não é confirmação, é a pergunta repetida.
    """
    batem = [s for s in RE_SLOT.findall(texto) if s in ofertados]
    if len(batem) != 1:
        return False
    horas_ofertadas = {(int(s[2]), s[3]) for s in ofertados}
    citadas = {(int(h), m) for h, m in RE_HORA_CITADA.findall(texto)} & horas_ofertadas
    if len(citadas) > 1:
        return False  # cita mais de um horário da oferta: ainda está perguntando
    t = sem_acento(texto)
    if any(f in t for f in FRASES_DE_PERGUNTA):
        return False
    if RE_NAO_CONFIRMA.search(t):
        return False  # "cancelei seu horário de 25/11, às 14h00" repete o horário, mas não confirma (19/11)
    return True


RE_NAO_CONFIRMA = re.compile(r"cancel|desmarc|remarc|ocupad|nao (vai|podera|sera) (mais )?possivel|"
                             r"nao (esta|estara) (mais )?disponivel")


RE_PEDE_OUTRO = re.compile(
    r"\b\d{1,2}\s*(?:h|hs|hrs|horas|:\d{2})\b|trabalh|outro horario|outro dia|outra hora|nao posso|nao consigo|"
    r"nao da\b|mais tarde|mais cedo|sabado|domingo|a noite|depois das|antes das|horario de almoco")


def pediu_outro_horario(texto, ofertados):
    """Lead respondeu à oferta pedindo outro dia/hora (caso Hana, 18/10: "estou trabalhando... teria 13h?")."""
    t = sem_acento(texto)
    if not RE_PEDE_OUTRO.search(t):
        return False
    horas_ofertadas = {f"{int(s[2])}h{s[3]}" for s in ofertados} | {f"{int(s[2])}:{s[3]}" for s in ofertados}
    citou_ofertada = any(h in t.replace(" ", "") for h in horas_ofertadas)
    return not citou_ofertada  # citar um horário da oferta é escolha, não pedido de outro


# Caso Júnior (21/10): o último passo do roteiro transfere a conversa para o advogado (TRANSFER_HUMAN) e a
# Annie para de responder. O lead escolheu "Amanhã às 10h30" e ninguém confirmou. Se o lead escolhe
# claramente UM horário da oferta e a Annie não confirma em 5 minutos, o despachante confirma e grava.
ESPERA_ESCOLHA = timedelta(minutes=5)
# "9.30" também é hora (caso de 19/10: "Pode ser 9.30 presencial" ficou sem confirmação)
RE_HORA_LEAD = re.compile(r"\b(\d{1,2})\s*(?:h|hs|hrs|horas|:|\.(?=\d{2}\b))\s*(\d{2})?\b")
RE_ORDINAL = re.compile(r"^(?:a |o |opcao |horario |numero )?(1|2|primeir[ao]|segund[ao])(?: opcao| horario| opção)?$")


def slot_escolhido(texto, slots):
    """slots: horários da oferta, na ordem (dd, mm, hh, mi). Devolve o ÚNICO que o texto escolhe, ou None."""
    t = sem_acento(texto)
    if re.search(r"\bnao\b", t):
        return None  # "não posso às 10h30": não é escolha
    citadas = {(int(h), mi or "00") for h, mi in RE_HORA_LEAD.findall(t)}
    if citadas:  # "14h" casa com o 14h00 da oferta; hora fora da oferta ("teria 16h?") não casa com nada
        cand = [s for s in slots if (int(s[2]), s[3]) in citadas]
        datas = {(int(d), int(m)) for d, m in re.findall(r"\b(\d{1,2})/(\d{1,2})\b", t)}
        if datas:
            cand = [s for s in cand if (int(s[0]), int(s[1])) in datas]
        return cand[0] if len(set(cand)) == 1 and len(citadas) == 1 else None
    if pediu_outro_horario(texto, set(slots)):
        return None
    o = RE_ORDINAL.match(re.sub(r"[^\w ]", "", t).strip())
    if o and len(slots) >= 2:
        return slots[0] if o.group(1) in ("1", "primeira", "primeiro") else slots[1]
    manha, tarde = bool(re.search(r"\bmanha\b", t)), bool(re.search(r"\btarde\b", t))  # "amanhã" não é manhã
    turno = [s for s in slots if (manha and int(s[2]) < 12) or (tarde and int(s[2]) >= 12)]
    return turno[0] if len(turno) == 1 and not (manha and tarde) else None


def escolha_do_lead(msgs, oferta, txt_oferta, agora):
    """(mensagem do lead, slot) quando o lead escolheu UM horário e a Annie não respondeu em 5 min; senão None."""
    slots = list(dict.fromkeys(RE_SLOT.findall(txt_oferta)))
    depois = [m for m in msgs if m["createdAt"] > oferta["createdAt"]]
    for i in range(len(depois) - 1, -1, -1):
        m = depois[i]
        if m.get("sender") != "CONTACT":
            continue
        slot = slot_escolhido(m.get("content") or "", slots)
        if not slot:
            continue
        resto = depois[i + 1:]
        if any(x.get("sender") == "AGENT" and (x.get("content") or "").startswith("*Annie*") for x in resto):
            return None  # a Annie respondeu depois da escolha: o fluxo normal cuida
        if any(x.get("sender") == "CONTACT" and (re.search(r"\bnao\b", sem_acento(x.get("content")))
                                                 or pediu_outro_horario(x.get("content") or "", set(slots)))
               for x in resto):
            return None  # o lead voltou atrás ou pediu outro horário
        if agora - ler_iso(m["createdAt"]) < ESPERA_ESCOLHA or agora - ler_iso(m["createdAt"]) > timedelta(hours=24):
            return None
        return m, slot
    return None


# Pedido da usuária em 23/10: a oferta continua sendo por videochamada, mas se o lead disser que quer
# atendimento presencial a conversa não pode parar (houve caso em que a Annie e a automação pararam):
# oferecem-se os MESMOS horários e a reunião é gravada como presencial, no escritório, sem link.
MARCA_PRESENCIAL = "pode te atender presencialmente"
RE_PRESENCIAL = re.compile(r"presencia|pessoalmente|\bir (?:ai|la|ate ai|ate la)\b|\b(?:no|ao|ate o|na sede do) escritorio\b")
RE_ONLINE = re.compile(r"\bon ?line\b|video ?chamada|chamada de video|\bvideo\b|\bmeet\b")
RE_NEGA_ANTES = re.compile(r"\bnao\b(?:\s+\w+){0,2}\s*$")
ESPERA_PRESENCIAL = timedelta(minutes=3)
_presencial_oferecido = set()


def pede_presencial(texto):
    """'presencial', 'online' ou None para uma mensagem do lead ("não precisa ser presencial" = online)."""
    t = sem_acento(texto)
    p = RE_PRESENCIAL.search(t)
    if p and not RE_NEGA_ANTES.search(t[:p.start()]):
        return "presencial"
    o = RE_ONLINE.search(t)
    if p or (o and not RE_NEGA_ANTES.search(t[:o.start()])):
        return "online"
    return None


def modo_da_conversa(msgs, desde):
    """'presencial' se, a partir de `desde`, o lead pediu presencial (e não voltou atrás) ou a reunião já
    foi tratada como presencial pela Annie ou pelo despachante; senão 'online' (a regra da oferta)."""
    modo = "online"
    for m in msgs:
        if m["createdAt"] < desde:
            continue
        c = m.get("content") or ""
        if m.get("sender") == "CONTACT":
            modo = pede_presencial(c) or modo
        elif MARCA_PRESENCIAL in c or (MARCA_CONFIRMACAO in sem_acento(c) and "presencia" in sem_acento(c)):
            modo = "presencial"
    return modo


def inicio_do_ciclo(ofertas):
    """createdAt da primeira oferta do ciclo atual (a repetição presencial é uma nova oferta do mesmo ciclo)."""
    ultima = ler_iso(ofertas[-1]["createdAt"])
    return min(o["createdAt"] for o in ofertas if ultima - ler_iso(o["createdAt"]) <= timedelta(days=3))


ESPERA_TROCA = timedelta(minutes=1)  # Dr. Lucas → Dra. Danielle: a Annie não tem os horários dela, não há o que esperar


def oferecer_presencial(zaia, conv, lead, msgs, oferta, txt_oferta, agora, contagem, agenda_fn=None,
                        reservados_fn=None):
    """O lead pediu atendimento presencial depois da oferta: repete os MESMOS horários, agora presencial.

    Se a oferta era de advogado que só atende online (Dr. Lucas), oferece no lugar os horários livres da
    Dra. Danielle, presencial. Espera a Annie (3 min; 1 min na troca de advogado). Devolve True enquanto
    cuida do pedido (esperando ou acabou de enviar), para o aviso de "outro horário" não disparar por causa
    da mesma mensagem.
    """
    adv = advogado_do_texto(txt_oferta)
    da_oferta = [(advogado_do_slot(txt_oferta, s) or adv, s) for s in dict.fromkeys(RE_SLOT.findall(txt_oferta))]
    troca = all(a.get("so_online") for a, _ in da_oferta) if da_oferta else bool(adv.get("so_online"))
    if not troca:  # oferta com o Dr. Lucas e a Dra. Danielle: presencial fica com os horários dela
        adv = next(a for a, _ in da_oferta if not a.get("so_online")) if da_oferta else adv
    depois = [m for m in msgs if m["createdAt"] > oferta["createdAt"]]
    pedidos = [m for m in depois if m.get("sender") == "CONTACT"
               and pede_presencial(m.get("content") or "") == "presencial"]
    if not pedidos or modo_da_conversa(depois, pedidos[-1]["createdAt"]) != "presencial":
        return False
    p = pedidos[-1]
    resto = [m for m in depois if m["createdAt"] > p["createdAt"]]
    if any(m.get("sender") != "CONTACT" and (MARCA_PRESENCIAL in (m.get("content") or "")
                                             or (not troca and RE_SLOT.search(m.get("content") or "")))
           for m in resto):
        return False  # os horários já foram repetidos (pela Annie ou por aqui): segue o fluxo normal
    if any(m.get("sender") != "CONTACT" and not (m.get("content") or "").startswith("*Annie*") for m in resto):
        return False  # alguém da equipe assumiu a conversa
    idade = agora - ler_iso(p["createdAt"])
    if idade > timedelta(hours=24):
        return False
    chave = (lead["tel"], p["createdAt"])
    if idade < (ESPERA_TROCA if troca else ESPERA_PRESENCIAL) or chave in _presencial_oferecido:
        return True
    nome = primeiro_nome(conv["contact"].get("name") or lead["nome"])
    if troca:
        if not agenda_fn:
            return True
        _presencial_oferecido.add(chave)
        slots = manha_e_tarde(agenda_fn().livres(DANIELLE, reservados_fn() if reservados_fn else set()))
        nome_todo = (conv["contact"].get("name") or lead["nome"]).strip()
        if not slots:
            if not DRY_RUN:
                zaia.chamar("enviar_mensagem_grupo", assinatura="ia", grupoId=GRUPO, texto=(
                    f"📍 *PRESENCIAL SEM HORÁRIO — {nome_todo} ({lead['tel']})*\n"
                    f"Era do {adv['curto']} (só online) e pediu atendimento presencial, mas a Dra. Danielle não tem "
                    f"horário livre nos próximos {DIAS_UTEIS_JANELA} dias úteis. 👉 Equipe: combinar com o lead."))
            log("presencial pedido em oferta do Dr. Lucas, Dra. Danielle sem horário — grupo avisado")
            return True
        quem = f"{DANIELLE['nome'][0].lower()}{DANIELLE['nome'][1:]}"
        texto = (f"Claro, {nome}! {adv['nome']} atende só por videochamada, mas {quem} {MARCA_PRESENCIAL}, "
                 f"aqui no escritório. {MARCA_OFERTA}:\n\n" + "\n".join(item_da_oferta(s) for s in slots)
                 + "\n\nQual fica melhor pra você?")
    else:
        slots = [data_do_texto(*s, agora) for a, s in da_oferta if not a.get("so_online")]
        slots = [s for s in slots if s - agora >= timedelta(hours=1)]
        if not slots:
            return False  # os horários já passaram: fica com a equipe (aviso de outro horário)
        _presencial_oferecido.add(chave)
        texto = (f"Claro, {nome}! {adv['nome']} {MARCA_PRESENCIAL}, aqui no escritório, nos mesmos horários. "
                 f"{MARCA_OFERTA}:\n\n" + "\n".join(item_da_oferta(s) for s in slots) + "\n\nQual fica melhor pra você?")
    if DRY_RUN:
        log("[simulação] ofereceria horários presenciais")
        return True
    quando = (datetime.now(timezone.utc) + timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:00.000Z")
    zaia.chamar("agendar_mensagem", _guarda="janela", contatoId=conv["contact"]["id"], conversaId=conv["id"],
                mensagem=texto, dataHora=quando, assinatura="ia", ativarIaAoResponder=True)
    if troca:
        zaia.chamar("enviar_mensagem_grupo", assinatura="ia", grupoId=GRUPO, texto=(
            f"🔁 *PRESENCIAL COM A DRA. DANIELLE — {nome_todo} ({lead['tel']})*\n"
            f"Era do {adv['curto']} (só online) e pediu atendimento presencial. Ofereci os horários da Dra. Danielle: "
            f"{'; '.join(texto_slot(s) for s in slots)}.\n_(aviso só para conhecimento)_"))
    contagem["presencial_oferecido"] = contagem.get("presencial_oferecido", 0) + 1
    log("lead pediu presencial: horários presenciais oferecidos" + (" (Dra. Danielle no lugar do Dr. Lucas)"
                                                                     if troca else ""))
    return True


def ja_confirmado_ao_lead(msgs, m_lead, inicio):
    alvo = (f"{inicio:%d}", f"{inicio:%m}", inicio.hour, f"{inicio:%M}")
    return any(x.get("sender") != "CONTACT" and x["createdAt"] > m_lead["createdAt"]
               and MARCA_CONFIRMACAO in sem_acento(x.get("content"))
               and alvo in [(d, m, int(h), mi) for d, m, h, mi in RE_SLOT.findall(x.get("content") or "")]
               for x in msgs)


def data_do_texto(dd, mm, hh, mi, agora):
    ano = agora.year + (1 if int(mm) < agora.month - 6 else 0)
    return datetime(ano, int(mm), int(dd), int(hh), int(mi), tzinfo=BRT)


def sem_assinatura(txt):
    """Tira a linha de assinatura do topo ("*Annie*:", "*Dra Danielle Esteves*:" ...)."""
    return re.sub(r"^(\s*\*[^*\n]{1,40}\*:?\s*\n)+", "", txt or "")


def advogado_do_texto(txt):
    txt = sem_assinatura(txt)
    return DANIELLE if "Danielle" in txt else FERNANDA if "Fernanda" in txt else LUCAS


def advogado_do_slot(txt, slot):
    """Advogado escrito na linha do horário (oferta com advogados diferentes), ou None se a linha não diz."""
    for linha in sem_assinatura(txt).splitlines():
        if slot in RE_SLOT.findall(linha) and any(n in linha for n in ("Danielle", "Fernanda", "Lucas")):
            return advogado_do_texto(linha)
    return None


def reservas_recentes(mensagens, agora):
    """Horários oferecidos nas últimas horas a qualquer lead contam como ocupados.

    Lê as próprias conversas: listar_agendamentos não devolve o texto da mensagem.
    """
    reservados = set()
    for m in mensagens:
        txt = m.get("content") or ""
        quando = m.get("createdAt") or m.get("scheduledAt")
        if MARCA_OFERTA not in txt or agora - ler_iso(quando) > timedelta(hours=OFERTA_RESERVA_H):
            continue
        adv = advogado_do_texto(txt)
        for s in RE_SLOT.findall(txt):
            reservados.add(((advogado_do_slot(txt, s) or adv)["id"], data_do_texto(*s, agora)))
    return reservados


def id_de(resposta):
    if isinstance(resposta, dict):
        dado = resposta.get("data") if isinstance(resposta.get("data"), dict) else resposta
        return dado.get("id")
    return None


def primeiro_nome(nome):
    """Primeira palavra com letras do nome; "" quando o nome do WhatsApp é só emoji (caso Valdemir, 17/11)."""
    for p in re.split(r"\s+", (nome or "").strip()):
        p = re.sub(r"[^\w'-]", "", p).strip("_'-")
        if re.search(r"[^\W\d_]", p):
            return p[:1].upper() + p[1:].lower()
    return ""


def sem_nome_vazio(txt):
    """Arruma a saudação quando o nome veio vazio: "Olá, !" -> "Olá!", ", me desculpe" no começo -> "Me desculpe"."""
    txt = re.sub(r"\b(Olá|Oi|Bom dia|Boa tarde|Boa noite|Sem problema|Perfeito|Pronto),\s*([!.,?])", r"\1\2", txt)
    txt = re.sub(r"^(\*[^*\n]{1,40}\*:?\s*\n)?,\s*(\w)", lambda m: (m.group(1) or "") + m.group(2).upper(), txt)
    return txt


class Conversas:
    """Lê cada conversa no máximo uma vez por rodada."""

    def __init__(self, zaia):
        self.zaia, self.cache = zaia, {}

    def de(self, tel):
        if tel not in self.cache:
            conv = self.zaia.chamar("buscar_conversa_por_telefone", telefone=tel).get("conversa")
            msgs = []
            if conv:
                msgs = self.zaia.chamar("ler_conversa", conversaId=conv["id"]).get("messages", [])
                msgs = sorted(msgs, key=lambda m: m["createdAt"])
            self.cache[tel] = (conv, msgs)
        return self.cache[tel]


# ---------------------------------------------------------------- etapa 1: oferta
RE_AGENDAR = re.compile(r"^\s*\*?AGENDAR\*?\s+(.+)", re.I | re.M)


def liberado_pelo_grupo(lead, grupo):
    """Advogado respondeu no grupo "AGENDAR <nome ou telefone>"."""
    nome = sem_acento(lead["nome"]).strip()
    for m in grupo.get("mensagens", []):
        if m.get("sender") == "AGENT":
            continue
        for alvo in RE_AGENDAR.findall(m.get("content") or ""):
            alvo = sem_acento(alvo).strip().strip("*")
            digitos = re.sub(r"\D", "", alvo)
            if (len(digitos) >= 8 and lead["tel"].endswith(digitos[-8:])) or \
                    (alvo and nome and alvo.split()[0] == nome.split()[0]):
                return True
    return False


def avisar_nao_agendado(zaia, grupo, lead, av):
    ja = any("LEAD NÃO AGENDADO" in (m.get("content") or "") and lead["tel"] in (m.get("content") or "")
             for m in grupo.get("mensagens", []))
    if ja:
        return
    if DRY_RUN:
        log(f"[simulação] lead trabalhista não agendado — {av['motivo']}")
        return
    tempo = f"{av['dias']} dias de empresa" if av["dias"] is not None else "tempo de empresa não informado"
    faltas = ", ".join(av["faltas"]) or "nenhuma"
    zaia.chamar("enviar_mensagem_grupo", assinatura="ia", grupoId=GRUPO, texto=(
        f"🔎 *LEAD NÃO AGENDADO — {lead['nome']} ({lead['tel']})*\n"
        f"Trabalhista · nota {av['nota']}/10 ({av['eixos']}) · {tempo}\n"
        f"Motivo: {av['motivo']}. Faltas objetivas no relato: {faltas}.\n"
        f"*Caso:* {resumo_do_caso(lead['texto'])}\n"
        f"👉 Para oferecer horários mesmo assim, responda aqui: *AGENDAR {primeiro_nome(lead['nome'])}*"))
    log("lead trabalhista não agendado (viabilidade) — avisado no grupo")


# Matéria criminal também aparece dentro de lead de outra área (caso de 29/10: agressão num lead de Família).
RE_CRIMINAL = re.compile(r"\b(criminal|penal|crimes?|agress\w*|violencia domestica|maria da penha|medida protetiva|"
                         r"ameac\w*|boletim de ocorrencia|delegacia|flagrante|inquerito|pres[oa]|estupro|homicidio|"
                         r"furto|roubo|estelionato|calunia|difamacao|injuria)\b")
# Em lead trabalhista ou previdenciário as palavras comuns do assédio moral não bastam (7 dos 9 avisos de 03 a 20/11
# foram falsos: "ameaçado de demissão", "ia na delegacia denunciar a humilhação", "chefe agressiva", "boletim de
# ocorrência" do assédio, "nunca roubei nada"). Ali só avisa a Dra. Fernanda o sinal forte de matéria penal;
# acusação de furto para justa causa também fica no trabalhista.
RE_CRIMINAL_FORTE = re.compile(
    r"\b(processo criminal|acao penal|inquerito|flagrante|estupro|homicidio|latrocinio|lesao corporal|trafico|"
    r"violencia domestica|maria da penha|medida protetiva|audiencia de custodia|tornozeleira|"
    r"(fui|foi|esta|estou|ficou|fiquei|saiu|sai) (pres[oa]|detid[oa])|prisao|mandado de prisao|"
    r"(fui|foi|estou|esta|sou) (indiciad[oa]|denunciad[oa] pelo ministerio publico|investigad[oa] pela policia))\b")
AREAS_TRIAGEM_PROPRIA = ("trabalhista", "previdenciario")
MARCA_CRIMINAL = "🚨 *CASO CRIMINAL"
_criminais = set()  # telefones já conferidos neste plantão (evita baixar a conversa da Dra. Fernanda a cada minuto)


def avisar_criminal(zaia, conversas, lead, area):
    """Todo lead com matéria criminal vai ao privado da Dra. Fernanda, seja qual for a área (pedido da usuária, 30/10)."""
    if lead["tel"] in _criminais:
        return
    relato = sem_acento(lead["texto"])
    padrao = RE_CRIMINAL_FORTE if area in AREAS_TRIAGEM_PROPRIA else RE_CRIMINAL
    if area not in ("criminal", "vd") and not padrao.search(relato):
        return
    _criminais.add(lead["tel"])
    if any(MARCA_CRIMINAL in (m.get("content") or "") and lead["tel"] in (m.get("content") or "")
           for m in conversas.de(FERNANDA["tel"])[1]):
        return  # já avisada (outro plantão)
    if DRY_RUN:
        log("[simulação] aviso de caso criminal à Dra. Fernanda")
        return
    zaia.chamar("enviar_mensagem", assinatura="ia", numero=FERNANDA["tel"], texto=(
        f"{MARCA_CRIMINAL} — {lead['nome']} ({lead['tel']})*\n"
        f"{NOME_AREA.get(area, 'Área a confirmar')}\n*Caso:* {resumo_do_caso(lead['texto'])}\n"
        "_Aviso automático: todo lead com matéria criminal vem para a senhora._"))
    log("lead com matéria criminal — Dra. Fernanda avisada")


def colegas(adv, lead):
    """Quem mais pode atender o lead quando quem ofertou não tem o horário pedido (só Dra. Danielle e Dr. Lucas)."""
    area, _ = classificar(lead.get("texto", ""))
    if adv is FERNANDA or pediu_fernanda(lead.get("texto", "")) or area in ("familia", "vd", "criminal", "civel"):
        return []
    return [c for c in (DANIELLE, LUCAS) if c is not adv]


RE_PEDE_NOVO_HORARIO = re.compile(r"\b(?:agend\w*|marca\w*|horario\w*|reuniao|atendimento|consulta|conversar com)\b")
JA_ATENDIDO_D = 15


def cliente_ja_atendido(msgs, quando):
    """Autocorreção de 09/12 (caso do lead previdenciário que já tinha sido atendido no escritório em 02/12 e só
    perguntou do relatório): se alguém da equipe escreveu na conversa nos 15 dias antes deste pedido e o contato
    não pediu horário, não é lead novo; a oferta automática não sai (a pendência vai à equipe pelo informe)."""
    antes = [m for m in msgs if quando - timedelta(days=JA_ATENDIDO_D) <= ler_iso(m["createdAt"]) < quando]
    def da_equipe(m):  # assinada por alguém da equipe, ou mandada do celular (AGENT sem a assinatura da Annie)
        c = (m.get("content") or "").lstrip()
        return escrita_por_humano(m) or (m.get("sender") == "AGENT" and c and not c.startswith("*Annie*")
                                         and m.get("contentType") not in ("STICKER",))
    if not any(da_equipe(m) for m in antes):
        return False
    pedidos = " ".join(sem_acento(m.get("content") or "") for m in msgs
                       if m.get("sender") == "CONTACT" and ler_iso(m["createdAt"]) >= quando - timedelta(minutes=30))
    return not RE_PEDE_NOVO_HORARIO.search(pedidos)


def ofertar(zaia, conversas, agenda_fn, leads, agora, contagem, grupo):
    todas = [m for l in leads for m in conversas.de(l["tel"])[1]]
    reservados = reservas_recentes(todas, agora)
    for lead in leads:
        area, pular = classificar(lead["texto"])
        try:
            avisar_criminal(zaia, conversas, lead, area)
        except Exception as erro:
            log(f"aviso de caso criminal falhou: {type(erro).__name__}")
        if pular:
            contagem["pulados"] += 1
            log(f"lead pulado ({pular}) — fica com a rotina com IA")
            continue
        conv, msgs = conversas.de(lead["tel"])
        if not conv:
            continue
        contato_id = conv["contact"]["id"]
        recentes = [m for m in msgs if agora - ler_iso(m["createdAt"]) <= timedelta(days=JANELA_CONFIRMACAO_D)]
        if any(MARCA_OFERTA in (m.get("content") or "") or MARCA_CONFIRMACAO in (m.get("content") or "")
               for m in recentes):
            continue
        import fechador  # lead novo é do fechador (trabalhista 28/11; outras áreas quando ligadas, D50 02/12); a oferta
        do_fechador = not lead.get("retorno") and fechador.cuida(lead, sys.modules[__name__])  # REUNIAO/devolvido
        liberado_f = do_fechador and fechador.libera_oferta(lead, msgs, grupo)
        if do_fechador and not liberado_f and not liberado_pelo_grupo(lead, grupo):
            continue
        if (area == "trabalhista" and not lead.get("retorno") and not liberado_f
                and not liberado_pelo_grupo(lead, grupo)):
            av = avaliar_trabalhista(lead["texto"], agora)
            if not av["agenda"]:
                avisar_nao_agendado(zaia, grupo, lead, av)
                contagem["pulados"] += 1
                log("lead pulado (viabilidade) — aguarda decisão do advogado no grupo")
                continue
        depois = [m for m in msgs if ler_iso(m["createdAt"]) >= lead["quando"] - timedelta(minutes=5)]
        if any(m.get("sender") == "USER" for m in depois) and not liberado_f:
            contagem["pulados"] += 1
            log("lead pulado (alguém da equipe já está atendendo)")
            continue
        if cliente_ja_atendido(msgs, lead["quando"]) and not liberado_f and not liberado_pelo_grupo(lead, grupo):
            contagem["pulados"] += 1
            log("lead pulado (cliente já atendido pela equipe, não pediu novo horário)")
            continue
        import hesitacao
        if hesitacao.recusou(msgs, sys.modules[__name__]):
            contagem["pulados"] += 1
            log("lead pulado (recusou: Defensoria, outro advogado, desistiu)")
            continue
        if area == "criminal" and re.search(r"\b(pres[oa]|depoimento|audiencia)\b",
                                           sem_acento(" ".join(m.get("content") or "" for m in msgs))):
            contagem["pulados"] += 1
            log("lead pulado (criminal com possível urgência) — fica com a rotina com IA")
            continue

        agenda = agenda_fn()
        if lead.get("adv"):  # contato que voltou: o responsável que a tarefa indicou (caso Damiana, 08/12)
            candidatos = [lead["adv"]]
        elif pediu_fernanda(lead["texto"]) or area in ("familia", "vd", "criminal"):
            candidatos = [FERNANDA]
        elif area in ("trabalhista", "previdenciario"):
            # regra da usuária (26/10): Dra. Danielle primeiro; sem horário livre dela na janela, o Dr. Lucas.
            # Nunca se inventa horário fora da grade de quem atende.
            candidatos = [DANIELLE, LUCAS]
        elif area == "civel":
            candidatos = [LUCAS]
        else:
            candidatos = [DANIELLE, LUCAS]

        # pedidos da Dra. Danielle (03/11 e 04/11): cada um dos 2 horários é o mais próximo entre quem pode atender
        pares = dois_mais_proximos([(c, agenda.livres(c, reservados)) for c in candidatos])

        if not pares:
            contagem["sem_horario"] += 1
            grupo = zaia.chamar("ler_grupo", grupoId=GRUPO, limit=60)
            ja = any("SEM HORÁRIO DISPONÍVEL" in m.get("content", "") and lead["tel"] in m.get("content", "")
                     for m in grupo.get("mensagens", []))
            if not ja and not DRY_RUN:
                zaia.chamar("enviar_mensagem_grupo", assinatura="ia", grupoId=GRUPO, texto=(
                    f"⚠️ *SEM HORÁRIO DISPONÍVEL — {lead['nome']} ({lead['tel']})*\n"
                    f"{NOME_AREA.get(area, '')}. Não há horário livre nos próximos {DIAS_UTEIS_JANELA} "
                    "dias úteis. 👉 Equipe: abrir um horário e combinar com o lead.\n"
                    f"*Caso:* {resumo_do_caso(lead['texto'])}"))
            log("sem horário livre — avisado no grupo")
            continue

        dois = [s for _, s in pares]
        quem = " + ".join(dict.fromkeys(a["curto"] for a, _ in pares))
        lista = "; ".join(texto_slot(s) for s in dois)  # forma corrida, só para o aviso no grupo
        oferta = texto_da_oferta_pares(primeiro_nome(lead["nome"]), pares)
        if DRY_RUN:
            log(f"[simulação] ofereceria 2 horários ({quem})")
            print("    " + oferta)
        else:
            quando = (datetime.now(timezone.utc) + timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:00.000Z")
            zaia.chamar("agendar_mensagem", _guarda="janela", contatoId=contato_id, conversaId=conv["id"],
                        mensagem=oferta, dataHora=quando, assinatura="ia", ativarIaAoResponder=True)
            if area == "vd":
                zaia.chamar("enviar_mensagem_grupo", assinatura="ia", grupoId=GRUPO, texto=(
                    f"🚨 *PRIORIDADE — VIOLÊNCIA DOMÉSTICA — {lead['nome']} ({lead['tel']})*\n"
                    f"Horários mais próximos da Dra. Fernanda oferecidos: {lista}.\n"
                    "👉 Equipe: acompanhar e, se houver risco imediato, contatar a cliente agora."))
            log(f"oferta agendada ({quem})")
        for a, s in pares:
            reservados.add((a["id"], s))
        contagem["ofertas"] += 1


# ---------------------------------------------------------------- etapa 2: confirmação
_conflitos_avisados = set()


LEMBRETE_MANHA_H = 8  # lembrete no começo do dia do atendimento (além do de 1 hora antes)


def lembretes(zaia, contato_id, conv_id, nome, adv, inicio, agora, link="", modo="online"):
    """Agenda os lembretes ao cliente: 8h do dia (se a reunião for às 10h ou depois) e 1 hora antes."""
    quem = f"{adv['nome'][0].lower()}{adv['nome'][1:]}"
    if modo == "presencial":
        link = ""  # presencial: o link do evento do escritório não vai ao cliente
    como = "aqui no escritório" if modo == "presencial" else "por videochamada"
    hora = f"{inicio:%H}h{inicio:%M}"
    pn = primeiro_nome(nome)
    um_h = inicio - timedelta(hours=1)
    manha = inicio.replace(hour=LEMBRETE_MANHA_H, minute=0, second=0, microsecond=0)
    agendados = []
    # reunião antes das 10h: o lembrete de 1 hora antes já cai no começo do dia; não manda dois seguidos
    if inicio.hour >= 10 and manha - agora > timedelta(minutes=10):
        zaia.chamar("agendar_mensagem", _guarda="reuniao", contatoId=contato_id, conversaId=conv_id,
                    dataHora=manha.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:00.000Z"),
                    assinatura="ia", ativarIaAoResponder=True, mensagem=(
                        f"Bom dia, {pn}! Passando para lembrar do seu atendimento de hoje, às {hora}, com {quem}, "
                        f"{como}." + (f" O link de acesso é: {link}" if link else "")
                        + " Uma hora antes eu te mando outro lembrete. Até mais tarde!"))
        agendados.append("8h")
    if um_h - agora > timedelta(minutes=10):
        zaia.chamar("agendar_mensagem", _guarda="reuniao", contatoId=contato_id, conversaId=conv_id,
                    dataHora=um_h.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:00.000Z"),
                    assinatura="ia", ativarIaAoResponder=True, mensagem=(
                        f"Olá, {pn}! Passando para confirmar nosso atendimento de hoje às {hora} com {quem}"
                        + (", aqui no escritório. " if modo == "presencial" else ". ")
                        + (f"O link da videochamada é: {link} — é só clicar nele na hora marcada. " if link else "")
                        + "Podemos confirmar sua presença?"))
        agendados.append("1h antes")
    return agendados


def _html(t):
    return (t or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def descricao_atendimento(nome, tel, area, origem, resumo, link="", presencial=False):
    """Descrição do ATENDIMENTO no EasyJur em blocos com título, para ler de relance (pedido do Dr. Lucas, 08/12)."""
    modo = "ATENDIMENTO PRESENCIAL no escritório" if presencial else "ATENDIMENTO ONLINE (videochamada)"
    blocos = [f"<p><b>{modo}</b><br>Área: {_html(NOME_AREA.get(area, 'a confirmar'))}"
              + (f"<br>Link: {_html(link)}" if link and not presencial else "") + "</p>",
              f"<p><b>QUEM É</b><br>{_html(nome)} ({tel})</p>",
              f"<p><b>O CASO</b><br>{_html(resumo)}</p>",
              f"<p><b>ORIGEM</b><br>Agendada automaticamente ({_html(origem)}).</p>"]
    return "".join(blocos)


def nome_sem_emoji(texto):
    """Tira emoji e símbolos fora do latin-1 (o EasyJur não aceita); mantém letras acentuadas e números."""
    limpo = "".join(c for c in str(texto or "") if ord(c) < 256 and (c.isalnum() or c in " .,'-&/()@_"))
    return re.sub(r"\s+", " ", limpo).strip()


def pessoa_do_lead(ej, nome, tel):
    """Acha ou cria a PESSOA do lead no EasyJur (autocorreção de 09/12, caso Carlos).

    1º pelo telefone (o mesmo cliente com outro nome no cadastro); 2º pelo nome exato com o mesmo celular;
    senão cria. O EasyJur recusa (409) nome repetido ("Já existe um cadastro no sistema com esse nome"):
    lead só com o primeiro nome ("Carlos") bate com outra pessoa. Aí cria com o celular no nome, que é único.
    """
    digitos = {tel, tel[2:]}
    for busca in (tel, tel[2:]):
        try:
            achadas = (ej.chamar("list_pessoas", telefone=busca, page_size=10) or {}).get("data") or []
        except Exception:
            achadas = []
        achadas = [p for p in achadas if any(re.sub(r"\D", "", p.get(c) or "").endswith(tel[-8:])
                                             for c in ("celular", "telefone", "whatsapp"))] or achadas
        if len(achadas) == 1:
            return achadas[0]["id"]
        if achadas:
            break
    pessoas = (ej.chamar("list_pessoas", nome=nome, page_size=20) or {}).get("data", [])
    mesma = [p for p in pessoas if (p.get("nome") or "").strip().lower() == nome.lower()
             and re.sub(r"\D", "", p.get("celular") or "") in ({""} | digitos)]
    if len(mesma) == 1:
        return mesma[0]["id"]
    # O EasyJur recusa (HTTP 422) o celular cru "5594991234567"; aceita "(94) 99123-4567".
    try:
        return id_de(ej.chamar("create_pessoa", nome=nome, fisica_juridica="F", celular=celular_br(tel), tipos=["lead"]))
    except OrcamentoEasyJur:
        raise
    except Exception as erro:
        if "409" not in str(erro) and "Já existe um cadastro" not in str(erro):
            raise
        log("pessoa com nome repetido no EasyJur: cria com o celular no nome")
        return id_de(ej.chamar("create_pessoa", nome=f"{nome} {celular_br(tel)}", fisica_juridica="F",
                               celular=celular_br(tel), tipos=["lead"]))


def gravar_reuniao(zaia, ej, conv, nome, tel, adv, inicio, area, resumo, pendentes, agora, contagem, chave,
                   origem, marca="", modo="online", nova_tentativa=True):
    """Grava pessoa, oportunidade e ATENDIMENTO no EasyJur, agenda os lembretes e avisa o grupo.

    modo "presencial": local "Presencial — escritório", e nenhum link vai ao cliente (o evento do Google
    continua sendo criado na agenda do escritório; a ponte sempre põe Meet, que fica só de reserva).
    Devolve True se gravou. Se o EasyJur recusar, avisa o grupo uma vez e não tenta de novo sozinho.
    """
    presencial = modo == "presencial"
    rotulo = "Presencial (escritório)" if presencial else "Online"
    fim = inicio + timedelta(minutes=DURACAO_MIN)
    google, link, aviso_google = None, "", "Google Agenda: ponte não configurada (o auditor cria o evento)"
    feito = _parciais.setdefault(chave, {})  # o que já foi gravado numa tentativa anterior (não duplica)
    try:
        import agenda_google
        google = feito.get("google") or agenda_google.criar_reuniao(
            f"Reunião {'PRESENCIAL ' if presencial else ''}{adv['curto'].replace(' Esteves', '').replace(' Mesquita', '')}"
            f" — {nome}", nome, inicio, fim,
            ("ATENDIMENTO PRESENCIAL no escritório. " if presencial else "") + f"Lead: {nome} ({tel}). {resumo}",
            email_do_advogado(zaia, adv))
        if google:
            feito["google"] = google
            link = google.get("link") or ""
            aviso_google = ("Google Agenda: evento criado" + (" · sala aberta (entra sem pedir permissão)"
                            if google.get("aberta") else " · sala com controle de entrada padrão do Meet"))
    except Exception as erro:
        log(f"Google Agenda falhou: {type(erro).__name__}: {erro}")
        aviso_google = "Google Agenda: falhou (o auditor tenta de novo)"
    try:
        pessoa_id = feito.get("pessoa")
        if not pessoa_id:
            pessoa_id = pessoa_do_lead(ej, nome, tel)
            feito["pessoa"] = pessoa_id
        oport_id = feito.get("oport")
        if not oport_id:
            oport = ej.chamar("create_oportunidade", nome=f"{NOME_AREA.get(area, 'Atendimento')} — {nome}"[:100],
                              status="1", responsavel=adv["id"], cliente=pessoa_id,
                              data_atendimento=inicio.date().isoformat(), descricao=resumo)
            oport_id = id_de(oport)
            feito["oport"] = oport_id
        ej.chamar("create_agenda", tipo="ATENDIMENTO", id_advogado=adv["id"],
                  cliente=pessoa_id, oportunidade=oport_id, data=inicio.date().isoformat(),
                  data_fim=inicio.date().isoformat(), hora_inicio=f"{inicio:%H:%M}", hora_fim=f"{fim:%H:%M}",
                  local="Presencial — escritório" if presencial else (link or "Online"),
                  descricao=descricao_atendimento(nome, tel, area, origem, resumo, link, presencial))
    except OrcamentoEasyJur:
        raise
    except Exception as erro:
        log(f"gravação da reunião falhou: {type(erro).__name__}: {erro}")
        if nova_tentativa and programar_nova_tentativa(chave, erro):
            return False  # erro passageiro: tenta de novo sozinho mais tarde, sem avisar ninguém (05/11)
        # Não tenta de novo a cada minuto (caso Hana, 18/10: gastou a cota do plantão repetindo o erro).
        _falhas.add(chave)
        motivo = re.sub(r"^\S+: ", "", str(erro))[:350]
        avisar_lucas(zaia, (
            f"🛠️ *NÃO CONSEGUI GRAVAR A REUNIÃO — {nome} ({tel})*\n"
            f"{origem}: {texto_slot(inicio)} com {adv['curto']}, mas o EasyJur recusou a gravação "
            f"({motivo}).\n👉 Gravar à mão no EasyJur (ou corrigir e usar o comando GRAVAR no grupo) "
            f"e conferir o lembrete. Não vou tentar de novo sozinho.{marca}"))
        return False
    _gravadas.add(chave)
    contato_id, conv_id = conv["contact"]["id"], conv["id"]
    try:  # remarcação: os lembretes da data antiga saem da fila; só não agenda de novo se já houver para ESTE horário
        import vigia_reuniao
        tem_pendente = vigia_reuniao.trocar_lembretes(zaia, pendentes, contato_id, inicio, sys.modules[__name__])
    except Exception as erro:
        log(f"troca de lembretes falhou: {type(erro).__name__}")
        tem_pendente = any(p.get("contactId") == contato_id for p in pendentes)
    agendados = [] if tem_pendente else lembretes(zaia, contato_id, conv_id, nome, adv, inicio, agora, link, modo)
    if presencial:  # confirmação dizendo que é no escritório (a Annie pode ter falado em videochamada)
        zaia.chamar("agendar_mensagem", _guarda="reuniao", contatoId=contato_id, conversaId=conv_id,
                    dataHora=(datetime.now(timezone.utc) + timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:00.000Z"),
                    assinatura="ia", ativarIaAoResponder=True, mensagem=(
                        f"Olá, {primeiro_nome(nome)}! Sua reunião com {adv['nome'][0].lower()}{adv['nome'][1:]} "
                        f"está confirmada para {texto_slot(inicio)}, presencialmente, aqui no escritório. "
                        "Eu te mando lembrete no dia. Até lá!"))
    elif link:  # confirmação com o link já, para o cliente guardar
        zaia.chamar("agendar_mensagem", _guarda="reuniao", contatoId=contato_id, conversaId=conv_id,
                    dataHora=(datetime.now(timezone.utc) + timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:00.000Z"),
                    assinatura="ia", ativarIaAoResponder=True, mensagem=(
                        f"Olá, {primeiro_nome(nome)}! Sua reunião com {adv['nome'][0].lower()}{adv['nome'][1:]} "
                        f"está confirmada para {texto_slot(inicio)}, por videochamada. Este é o link de acesso: {link} "
                        "— é só clicar nele na hora marcada. Eu te mando lembrete no dia. Até lá!"))
    zaia.chamar("enviar_mensagem_grupo", assinatura="ia", grupoId=GRUPO, texto=(
        f"📅 *REUNIÃO AGENDADA — {nome} ({tel})*\n"
        f"{adv['curto']} · {NOME_AREA.get(area, 'área a confirmar')} · {texto_slot(inicio)} · {rotulo} · "
        "já está na agenda do EasyJur\n"
        f"*Caso:* {resumo}\n"
        f"Lembretes ao cliente: {', '.join(agendados) if agendados else 'já havia mensagem agendada'} · {aviso_google}\n"
        f"_(aviso só para conhecimento)_{marca}"))
    try:  # o advogado responsável recebe também no privado, com o link
        zaia.chamar("enviar_mensagem", assinatura="ia", numero=adv["tel"], texto=(
            f"📅 *REUNIÃO AGENDADA COM VOCÊ — {nome} ({tel})*\n"
            f"{texto_slot(inicio)} · {rotulo} · {NOME_AREA.get(area, 'área a confirmar')}\n"
            f"*Caso:* {resumo}\n" + ("📍 O cliente vem ao escritório (sem link)" if presencial
                                     else f"🔗 Link: {link}" if link else "🔗 Link: sai no Google Agenda em seguida")))
    except Exception as erro:
        log(f"aviso ao advogado no privado falhou: {type(erro).__name__}")
    contagem["reunioes"] += 1
    log(f"reunião gravada e grupo avisado ({adv['curto']})")
    return True


# ---------------------------------------------------------------- GRAVAR pelo grupo (horário combinado à mão)
RE_GRAVAR = re.compile(r"^\s*\*?gravar\*?\s+(.+?)\s+(\d{1,2})/(\d{1,2})(?:/\d{2,4})?\s*(?:as|às|a)?\s*"
                       r"(\d{1,2})(?:[:h](\d{2}))?\s*h?\b(.*)$", re.I | re.S)
COMECO_GRAVAR = datetime(2026, 10, 18, 18, 0, tzinfo=timezone.utc)


def ler_gravar(texto):
    """'GRAVAR Hana 19/10 13h com Fernanda' -> (nome, dia, mes, hora, minuto, resto) ou None."""
    m = RE_GRAVAR.match(texto or "")
    if not m:
        return None
    nome, dd, mm, hh, mi, resto = m.groups()
    if int(hh) > 23 or int(mi or 0) > 59:
        return None
    return nome.strip(" ,"), int(dd), int(mm), int(hh), int(mi or 0), (resto or "").strip()


def advogado_por_nome(texto):
    t = sem_acento(texto)
    for chave, adv in (("fernanda", FERNANDA), ("lucas", LUCAS), ("danielle", DANIELLE), ("dani", DANIELLE)):
        if re.search(rf"\b{chave}\b", t):
            return adv
    return None


def e_advogado(m):
    if m.get("sender") == "CONTACT":
        return any(n in sem_acento(m.get("senderName")) for n in ("danielle", "fernanda", "lucas"))
    return m.get("sender") == "USER" and bool(re.match(r"^\*dra?\.?\s*(danielle|fernanda|lucas)",
                                                          sem_acento(m.get("content"))))


RE_OFERECER = re.compile(
    r"^\s*\*?oferecer\*?\s+(.+?)\s+(\d{1,2})/(\d{1,2})(?:/\d{2,4})?\s*(?:as|às|a)?\s*(\d{1,2})(?:[:h](\d{2}))?\s*h?"
    r"(?:\s*(?:e|ou|,)\s*(?:(\d{1,2})/(\d{1,2})(?:/\d{2,4})?\s*)?(?:as|às|a)?\s*(\d{1,2})(?:[:h](\d{2}))?\s*h?)?\b(.*)$",
    re.I | re.S)


def ler_oferecer(texto):
    """'OFERECER Ana 28/10 19h e 29/10 12h30' -> (nome, [(dia, mes, hora, minuto), ...], resto) ou None."""
    m = RE_OFERECER.match(texto or "")
    if not m:
        return None
    nome, d1, m1, h1, i1, d2, m2, h2, i2, resto = m.groups()
    horarios = [(int(d1), int(m1), int(h1), int(i1 or 0))]
    if h2:
        horarios.append((int(d2 or d1), int(m2 or m1), int(h2), int(i2 or 0)))
    if any(h > 23 or i > 59 for _, _, h, i in horarios):
        return None
    return nome.strip(" ,"), horarios, (resto or "").strip()


def comandos_dos_advogados(zaia, conversas, easyjur_fn, agenda_fn, leads, pendentes, agora, contagem, grupos,
                           privados=None):
    """GRAVAR e OFERECER, sem IA, nos grupos (Firma 2026 e AUTOMAÇÃO) e no privado de cada advogado com o escritório.

    GRAVAR Hana 19/10 13h [com Fernanda] [presencial] → grava a reunião combinada fora da oferta.
    OFERECER Ana 28/10 19h e 29/10 12h → manda ao lead esses horários (podem ser fora do expediente).
    privados: {telefone do advogado: mensagens da conversa dele com o escritório}.
    """
    canais = [(g, m, None) for g, msgs in grupos.items() for m in msgs]
    canais += [(None, m, tel) for tel, msgs in (privados or {}).items() for m in msgs]
    ja = "\n".join(m.get("content") or "" for _, m, _ in canais if m.get("sender") != "CONTACT")
    for g, m, tel_adv in canais:
        quando = ler_iso(m["createdAt"])
        dono = next((a for a in ADVOGADOS if a["tel"] == tel_adv), None)
        if quando < COMECO_GRAVAR or agora - quando > timedelta(hours=24):
            continue
        if not ((m.get("sender") == "CONTACT" and dono) if tel_adv else e_advogado(m)):
            continue
        texto = re.sub(r"^\*[^*]+\*:\s*", "", m.get("content") or "")  # tira a assinatura do painel
        pedido, oferecer = ler_gravar(texto), ler_oferecer(texto)
        if not pedido and not oferecer:
            continue
        marca = f" _#{re.sub(chr(92) + 'D', '', m.get('id', ''))[-8:]}_"
        if marca.strip() in ja:
            continue
        cmd = "GRAVAR" if pedido else "OFERECER"

        def responder(t, g=g, tel_adv=tel_adv, marca=marca):
            if DRY_RUN:
                return
            if tel_adv:
                zaia.chamar("enviar_mensagem", assinatura="ia", numero=tel_adv, texto=t + marca)
            else:
                zaia.chamar("enviar_mensagem_grupo", assinatura="ia", grupoId=g, texto=t + marca)

        nome_pedido = pedido[0] if pedido else oferecer[0]
        resto = pedido[5] if pedido else oferecer[2]
        alvo = sem_acento(nome_pedido).split()[0]
        if re.fullmatch(r"\d{10,13}", alvo):
            candidatos = [{"nome": alvo, "tel": alvo, "texto": ""}]
        else:
            candidatos = [l for l in leads if sem_acento(l["nome"]).split()[:1] == [alvo]]
        if len(candidatos) != 1:
            r = (zaia.chamar("buscar_contatos", query=nome_pedido, limit=5) or {}).get("contatos") or []
            candidatos = [{"nome": c.get("name") or nome_pedido, "tel": re.sub(r"\D", "", c.get("phone") or ""),
                           "texto": ""} for c in r if c.get("phone")]
        if len(candidatos) != 1:
            responder(f"❓ {cmd} {nome_pedido}: achei {len(candidatos)} contatos com esse nome. "
                      f"Mande de novo com o telefone: {cmd} 5594... 19/10 13h")
            continue
        lead = candidatos[0]
        try:
            horarios = [pedido[1:5]] if pedido else oferecer[1]
            inicios = [data_do_texto(f"{dd:02d}", f"{mm:02d}", hh, mi, agora.astimezone(BRT))
                       for dd, mm, hh, mi in horarios]
        except ValueError:
            responder(f"❓ {cmd} {nome_pedido}: data inválida.")
            continue
        if any(i < agora + timedelta(minutes=30) for i in inicios):
            responder(f"❓ {cmd} {nome_pedido}: {texto_slot(min(inicios))} já passou ou é daqui a menos de 30 minutos.")
            continue
        conv, msgs = conversas.de(lead["tel"])
        if not conv:
            responder(f"❓ {cmd} {nome_pedido}: não achei a conversa desse contato na Za.Ia.")
            continue
        ofertas = [x for x in msgs if MARCA_OFERTA in (x.get("content") or "")]
        adv = advogado_por_nome(resto) or dono or (advogado_do_texto(ofertas[-1]["content"]) if ofertas else None)
        if not adv:
            responder(f"❓ {cmd} {nome_pedido}: com qual advogado? Ex.: {cmd} {nome_pedido} "
                      f"{inicios[0]:%d/%m} {inicios[0]:%H}h com Fernanda")
            continue
        nome = (conv["contact"].get("name") or lead["nome"]).strip()
        modo = ("presencial" if re.search(r"presencia", sem_acento(resto))
                else "online" if re.search(r"online|video", sem_acento(resto))
                else modo_da_conversa(msgs, inicio_do_ciclo(ofertas)) if ofertas else "online")
        if modo == "presencial" and adv.get("so_online"):
            responder(f"❓ {cmd} {nome}: o {adv['curto']} atende só por videochamada. Para presencial, "
                      "acrescente \"com Danielle\"; para videochamada, escreva \"online\".")
            continue
        if oferecer:
            ocupados = [i for i in inicios if ocupado(agenda_fn(), adv, i)]
            if ocupados:
                responder(f"⚠️ OFERECER {nome}: {adv['curto']} já tem compromisso em "
                          f"{'; '.join(texto_slot(i) for i in ocupados)}. Nada enviado.")
                continue
            como = f"{MARCA_PRESENCIAL}, aqui no escritório" if modo == "presencial" else "pode te atender por videochamada"
            texto_lead = (f"Olá, {primeiro_nome(nome)}! {adv['nome']} {MARCA_ESPECIAL} para você e {como}. "
                          f"{MARCA_OFERTA}:\n\n" + "\n".join(item_da_oferta(i) for i in sorted(inicios))
                          + "\n\nQual fica melhor pra você?")
            if DRY_RUN:
                log("[simulação] OFERECER")
                continue
            q = (datetime.now(timezone.utc) + timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:00.000Z")
            zaia.chamar("agendar_mensagem", _guarda="janela", contatoId=conv["contact"]["id"], conversaId=conv["id"],
                        mensagem=texto_lead, dataHora=q, assinatura="ia", ativarIaAoResponder=True)
            responder(f"✅ Ofereci a {nome}: {'; '.join(texto_slot(i) for i in sorted(inicios))}"
                      f"{' (presencial)' if modo == 'presencial' else ''}. Quando escolher, eu gravo e te aviso.")
            contagem["oferecer"] = contagem.get("oferecer", 0) + 1
            log("OFERECER do advogado enviado ao lead")
            continue
        inicio = inicios[0]
        chave = (lead["tel"], inicio.isoformat())
        ej = easyjur_fn()
        existentes = agenda_fn().itens(adv["id"], inicio.date(), inicio.date(), tipo="ATENDIMENTO")
        if any((i.get("hora_inicio") or "")[:5] == f"{inicio:%H:%M}" and i.get("status") != "S" for i in existentes):
            _gravadas.add(chave)
            responder(f"ℹ️ {nome}: já existe atendimento de {adv['curto']} em {texto_slot(inicio)} no EasyJur. "
                      "Nada gravado de novo.")
            continue
        if ocupado(agenda_fn(), adv, inicio):
            # caso Thiago (26/10): nunca gravar por cima de outro compromisso do advogado
            _gravadas.add(chave)
            responder(f"⚠️ GRAVAR {nome}: {adv['curto']} já tem compromisso em {texto_slot(inicio)} no EasyJur. "
                      "Nada gravado. Escolha outro horário livre e mande o GRAVAR de novo.")
            continue
        area, _ = classificar(lead.get("texto", ""))
        resumo = resumo_do_caso(lead.get("texto", "")) or "ver a conversa no WhatsApp."
        if DRY_RUN:
            log("[simulação] GRAVAR")
            continue
        origem = "Horário combinado pela equipe (GRAVAR " + ("no privado)" if tel_adv else "no grupo)")
        ok = gravar_reuniao(zaia, ej, conv, nome, lead["tel"], adv, inicio, area, resumo, pendentes, agora,
                            contagem, chave, origem, marca if g == GRUPO else "", modo=modo,
                            nova_tentativa=False)  # comando de advogado: responde na hora
        if ok and g != GRUPO:
            responder(f"✅ Gravado: {nome}, {texto_slot(inicio)} com {adv['curto']}"
                      f"{' (presencial)' if modo == 'presencial' else ''} (aviso no grupo Firma 2026).")


gravar_pelo_grupo = comandos_dos_advogados  # nome antigo, usado nos testes


_emails = {}


def email_do_advogado(zaia, adv):
    """E-mail do advogado para o convite do Google, lido na hora da Za.Ia (não fica no código público)."""
    if not adv.get("membro"):
        return None
    if adv["membro"] not in _emails:
        membros = (zaia.chamar("listar_membros") or {}).get("membros") or []
        for m in membros:
            n = sem_acento(m.get("nome") or m.get("name") or "")
            if adv["membro"] in n and "automa" not in n:
                _emails[adv["membro"]] = m.get("email")
                break
        else:
            _emails[adv["membro"]] = None
    return _emails[adv["membro"]]


# ---------------------------------------------------------------- presença confirmada → link ao advogado
MARCA_LEMBRETE_1H = "Passando para confirmar nosso atendimento de hoje"
RE_MEET = re.compile(r"https://meet\.google\.com/[a-z0-9-]+")
_presenca_avisada = set()


def avisar_presenca(zaia, conversas, leads, grupo17, agora, contagem):
    """Cliente respondeu "sim/confirmo" ao lembrete de 1 hora antes: manda o link ao advogado no privado."""
    for lead in leads:
        tel = lead["tel"]
        if tel in _presenca_avisada:
            continue
        conv, msgs = conversas.de(tel)
        if not conv:
            continue
        lembretes_1h = [m for m in msgs if m.get("sender") in ("AGENT", "USER")
                        and MARCA_LEMBRETE_1H in (m.get("content") or "")]
        if not lembretes_1h:
            continue
        lem = lembretes_1h[-1]
        if agora - ler_iso(lem["createdAt"]) > timedelta(hours=3):
            continue  # lembrete de outro dia
        respostas = [m for m in msgs if m.get("sender") == "CONTACT" and m["createdAt"] > lem["createdAt"]
                     and RE_ACEITE.search(sem_acento(m.get("content") or ""))]
        if not respostas:
            continue
        if any("PRESENÇA CONFIRMADA" in (m.get("content") or "") and tel in (m.get("content") or "")
               for m in (grupo17 or {}).get("mensagens", [])):
            _presenca_avisada.add(tel)
            continue
        _presenca_avisada.add(tel)
        adv = advogado_do_texto(sem_assinatura(lem.get("content") or ""))
        links = [l for m in msgs if m.get("sender") in ("AGENT", "USER") for l in RE_MEET.findall(m.get("content") or "")]
        link = links[-1] if links else ""
        hora = re.search(r"hoje,? às (\d{1,2}h\d{2})", lem.get("content") or "")
        hora = hora.group(1) if hora else "hoje"
        nome = (conv["contact"].get("name") or lead["nome"]).strip()
        if DRY_RUN:
            continue
        presencial = "no escritório" in (lem.get("content") or "")
        zaia.chamar("enviar_mensagem", assinatura="ia", numero=adv["tel"], texto=(
            f"✅ *{nome} confirmou presença* no atendimento de hoje às {hora}.\n"
            + ("📍 Atendimento presencial: o cliente vem ao escritório." if presencial
               else f"🔗 Link da videochamada: {link}" if link
               else "🔗 Link: veja o evento no Google Agenda do escritório")))
        zaia.chamar("enviar_mensagem_grupo", assinatura="ia", grupoId="claude-grupo-17", texto=(
            f"✅ PRESENÇA CONFIRMADA — {nome} ({tel}) · {hora} · {adv['curto']} · "
            + ("presencial, advogado avisado no privado" if presencial else "link enviado no privado do advogado")))
        contagem["presencas"] = contagem.get("presencas", 0) + 1
        log("presença confirmada — link enviado ao advogado")


_sugestao_gravar = set()
RE_HORA_LIVRE = re.compile(r"\b(\d{1,2})\s*(?:h|hs|hrs|horas)\b|\b(\d{1,2})[:h](\d{2})\b", re.I)
LIMITE_ACEITE = 200  # caso Rogério (04/11): relato longo em áudio com "beleza" no meio não é aceite
RE_ACEITE = re.compile(r"\b(sim|ok|okay|pode ser|combinado|perfeito|fechado|beleza|blz|otimo|certo|"
                       r"confirmo|confirmado|pode marcar|esta otimo|ta otimo|pode)\b")


def so_horas_da_oferta(texto, ofertados):
    """True se todas as horas citadas são horas da oferta (e as datas citadas, datas da oferta).

    Caso de 05/11: a Annie repetiu a pergunta "14h30 ou 15h30?" sem a data; não é horário fora da oferta."""
    horas = {(int(a), "00") if a else (int(b), c) for a, b, c in RE_HORA_LIVRE.findall(texto)}
    if not horas or not horas <= {(int(o[2]), o[3]) for o in ofertados}:
        return False
    datas = {(int(d), int(m)) for d, m in re.findall(r"\b(\d{1,2})/(\d{1,2})\b", texto)}
    return datas <= {(int(o[0]), int(o[1])) for o in ofertados}


def sugerir_gravar(zaia, conv, lead, msgs, oferta, ofertados, grupo, contagem):
    """A equipe propôs ao lead um horário fora da oferta e ele aceitou: sugere no grupo o comando GRAVAR.

    Não grava sozinho (o horário foi combinado por gente, fora das regras de agenda); só deixa o
    comando pronto para um advogado confirmar. Caso Hana (18/10): equipe disse "consegue às 13hs".
    """
    tel = lead["tel"]
    if tel in _sugestao_gravar:
        return
    depois = [m for m in msgs if m["createdAt"] > oferta["createdAt"]]
    propostas = [m for m in depois if m.get("sender") in ("AGENT", "USER")
                 and MARCA_OFERTA not in (m.get("content") or "") and RE_HORA_LIVRE.search(m.get("content") or "")
                 and not set(RE_SLOT.findall(m.get("content") or "")) & set(ofertados)  # caso Rogério (04/11)
                 and not so_horas_da_oferta(m.get("content") or "", ofertados)]
    if not propostas:
        return
    prop = propostas[-1]
    aceites = [m for m in depois if m.get("sender") == "CONTACT" and m["createdAt"] > prop["createdAt"]
               and len(m.get("content") or "") <= LIMITE_ACEITE and RE_ACEITE.search(sem_acento(m.get("content") or ""))]
    if not aceites:
        return
    if datetime.now(timezone.utc) - ler_iso(aceites[-1]["createdAt"]) > timedelta(hours=6):
        return
    if any("HORÁRIO COMBINADO" in (m.get("content") or "") and tel in (m.get("content") or "")
           for m in (grupo or {}).get("mensagens", [])):
        _sugestao_gravar.add(tel)
        return
    _sugestao_gravar.add(tel)
    h = RE_HORA_LIVRE.search(prop["content"])
    hora = f"{int(h.group(1))}h" if h.group(1) else f"{int(h.group(2))}h{h.group(3)}"
    data = re.search(r"\b(\d{1,2}/\d{1,2})\b", prop["content"])
    data = data.group(1) if data else "DD/MM"
    nome = (conv["contact"].get("name") or lead["nome"]).strip()
    p_txt = re.sub(r"\s+", " ", sem_assinatura(prop.get("content") or ""))[:160]
    a_txt = re.sub(r"\s+", " ", aceites[-1].get("content") or "")[:120]
    if not DRY_RUN:
        zaia.chamar("enviar_mensagem_grupo", assinatura="ia", grupoId=GRUPO, texto=(
            f"📌 *HORÁRIO COMBINADO FORA DA OFERTA — {nome} ({tel})*\n"
            f"Escritório: \"{p_txt}\"\nLead: \"{a_txt}\"\n"
            f"Ainda NÃO está no EasyJur. 👉 Para gravar e agendar os lembretes, um advogado responde aqui: "
            f"*GRAVAR {primeiro_nome(nome)} {data} {hora}*" + (" (troque DD/MM pela data)" if data == "DD/MM" else "")))
    contagem["sugestao_gravar"] = contagem.get("sugestao_gravar", 0) + 1
    log("horário combinado fora da oferta — sugerido GRAVAR no grupo")


# ---------------------------------------------------------------- lead não aceitou a oferta (pedido da usuária, 23/10)
# Pediu outro dia/hora → a automação manda mais 2 horários livres (até 2 vezes por ciclo).
# Exceção de horário (noite, almoço, fim de semana) ou "sem horário"/conflito na agenda do lead → aviso no
# PRIVADO do advogado (não no grupo), com os horários livres dele e os comandos OFERECER/GRAVAR prontos.
MARCA_MAIS = "em outros horários também"
MARCA_ESPECIAL = "separou um horário especial"
MARCA_COLEGA = "quem tem horário livre"
MAX_REOFERTAS = 2
ESPERA_OUTROS = timedelta(minutes=1)    # a Annie responde primeiro ("já te mando outras opções")
ESPERA_ADVOGADO = timedelta(minutes=5)  # o lead costuma mandar a disponibilidade em várias mensagens
RE_EXCECAO = re.compile(r"\b(noite|noitinha|sabado|domingo|fim de semana|final de semana|feriado|almoco|"
                        r"horario comercial|(depois|apos) (das|as) (1[89]|2\d)|antes (das|as) [5-7]|"
                        # mesmo dia (Dr. Lucas, 03/12): só com horário livre no EasyJur E o OK do advogado no
                        # WhatsApp dele, então o pedido vai ao privado do advogado (OFERECER), nunca à oferta automática
                        r"hoje mesmo|ainda hoje|mesmo dia|(hoje|hj) (a|as|de|pela|no|na|mais|depois|ainda) "
                        r"(tarde|manha|noite|cedo|\d)|(pode|poderia|podia|consegue|conseguiria|da|tem|teria|seria|"
                        r"queria|gostaria|prefiro|preferia|pra|para|e|so) (ser )?(hoje|hj))\b")
RE_SEM_HORARIO = re.compile(r"\bsem (horario|tempo)\b|nao tenho (horario|tempo)|agenda (cheia|lotada|apertada)|viaj|"
                            r"fora da cidade|nao sei quando|depois (eu )?(vejo|marco|te falo|te aviso|aviso)|"
                            r"mais (pra|para) frente|outro momento|depois (e que )?(eu )?vou (ver|olhar|confirmar)|vamos ver|ainda nao sei|"
                            r"(posso|consigo) nem (dar|falar|responder)|nao (posso|consigo) (dar|te dar) (a )?resposta|(essa|esta) semana (nao|ta|esta|fica) "
                            r"(da|complicad|corrid|dificil)|nao (vou )?(consigo|posso) (essa|esta) semana")
LIMITE_PEDIDO = 400  # mensagem maior que isso é relato do caso, não resposta à oferta
DIAS_NOME = {"segunda": 0, "terca": 1, "quarta": 2, "quinta": 3, "sexta": 4}
_reofertas, _avisos_advogado = set(), set()


def sem_saudacao(texto):
    """Bom dia, boa tarde e boa noite são cumprimento, não pedido de horário."""
    return re.sub(r"\b(bom dia|boa tarde|boa noite)\b", " ", sem_acento(texto))


def tipo_de_recusa(textos, ofertados):
    """'excecao', 'sem_horario', 'outro' ou None, lendo o que o lead escreveu depois da oferta."""
    textos = [x for x in textos if len(x) <= LIMITE_PEDIDO]  # caso Francinildo (27/10): "não tinha hora para almoçar"
    t = sem_saudacao(" ".join(textos))
    horas = [int(h) for h, _ in RE_HORA_LEAD.findall(t)]
    if RE_EXCECAO.search(t) or any(h < 8 or h >= 18 or h in (12, 13) for h in horas):
        return "excecao"
    if RE_SEM_HORARIO.search(t):
        return "sem_horario"
    if any(pediu_outro_horario(x, ofertados) for x in textos):
        return "outro"
    return None


def escolher_outros(livres, ja, texto, agora):
    """Até 2 horários livres que não foram oferecidos, respeitando dia, data, turno ou hora citados pelo lead.

    Devolve (horários, atendeu_ao_pedido)."""
    t = sem_saudacao(texto)
    cand = [s for s in livres if s not in ja]
    f = cand
    dias = {v for k, v in DIAS_NOME.items() if re.search(rf"\b{k}\b", t)}
    datas = {(int(d), int(m)) for d, m in re.findall(r"\b(\d{1,2})/(\d{1,2})\b", t)}
    if re.search(r"\bamanha\b", t):
        amanha = agora.astimezone(BRT) + timedelta(days=1)
        datas.add((amanha.day, amanha.month))
    turno = "manha" if re.search(r"\bmanha\b", t) else "tarde" if re.search(r"\btarde\b", t) else None
    horas = [int(h) * 60 + int(mi or 0) for h, mi in RE_HORA_LEAD.findall(t)]
    if dias:
        f = [s for s in f if s.weekday() in dias]
    if datas:
        f = [s for s in f if (s.day, s.month) in datas]
    if re.search(r"semana que vem|proxima semana", t):
        seg = (agora.astimezone(BRT) + timedelta(days=7 - agora.astimezone(BRT).weekday())).date()
        f = [s for s in f if s.date() >= seg]
    if turno:
        f = [s for s in f if (s.hour < 12) == (turno == "manha")]
    pediu = bool(dias or datas or turno or horas)
    if not f:
        return manha_e_tarde(cand) if cand else [], not pediu
    if horas:
        f = sorted(f, key=lambda s: (min(abs(s.hour * 60 + s.minute - h) for h in horas), s))
        return sorted(f[:2]), True
    return (sorted(f[:2]) if turno else manha_e_tarde(f)), True


def ofertados_no_ciclo(msgs, ofertas, agora):
    desde = inicio_do_ciclo(ofertas)
    return {data_do_texto(*s, agora) for m in msgs if m["createdAt"] >= desde and MARCA_OFERTA in (m.get("content") or "")
            for s in RE_SLOT.findall(m.get("content") or "")}


def ocupado(agenda, adv, inicio):
    """True se o advogado já tem compromisso que ocupa esse horário (para horário fora da grade, OFERECER)."""
    fim = inicio + timedelta(minutes=DURACAO_MIN)
    for it in agenda.itens(adv["id"], inicio.date(), inicio.date()):
        if it.get("status") == "S" or (it.get("tipo") or "").upper() not in TIPOS_QUE_OCUPAM:
            continue
        h0 = (it.get("hora_inicio") or "00:00")[:5]
        if h0 == "00:00":
            continue
        a = datetime.combine(inicio.date(), datetime.strptime(h0, "%H:%M").time(), BRT)
        hf = (it.get("hora_fim") or "00:00")[:5]
        b = datetime.combine(inicio.date(), datetime.strptime(hf, "%H:%M").time(), BRT) if hf != "00:00" \
            else a + timedelta(hours=1)
        if inicio < b and fim > a:
            return True
    return False


def ofertado_continua_livre(agenda, adv, inicio, agora):
    """Horário que o próprio despachante ofereceu: continua livre se não passou, não bate com compromisso e o dia
    não ficou bloqueado (audiência/viagem). Caso de 05/11: livres() descarta o dia de hoje e as próximas 3 h, então
    o lead que respondia de manhã escolhendo o horário daquele dia gerava CONFLITO DE AGENDA falso."""
    if inicio <= agora:
        return False
    if inicio in agenda.livres(adv, set()):
        return True
    if ocupado(agenda, adv, inicio):
        return False
    for it in agenda.itens(adv["id"], inicio.date(), inicio.date()):
        if it.get("status") == "S":
            continue
        tipo = (it.get("tipo") or "").upper()
        if adv.get("bloqueia_dia_audiencia") and tipo == "AUDIENCIA":
            return False
        if tipo == "VIAGEM" and (it.get("hora_inicio") or "00:00")[:5] == "00:00":
            return False
    return True


def outros_horarios(zaia, conversas, conv, lead, msgs, ofertas, agenda_fn, reservados_fn, agora, contagem):
    """O lead respondeu à oferta sem escolher: manda mais 2 horários ou avisa o advogado no privado."""
    oferta, txt = ofertas[-1], ofertas[-1]["content"]
    ofertados = set(RE_SLOT.findall(txt))
    depois = [m for m in msgs if m["createdAt"] > oferta["createdAt"]]
    do_lead = [m for m in depois if m.get("sender") == "CONTACT"]
    if not do_lead:
        return
    ultimo = do_lead[-1]
    if any(m.get("sender") != "CONTACT" and not (m.get("content") or "").startswith("*Annie*")
           for m in depois if m["createdAt"] > do_lead[0]["createdAt"]):
        return  # alguém da equipe ou o advogado já está tratando
    idade = agora - ler_iso(ultimo["createdAt"])
    if idade > timedelta(hours=24):
        return
    tipo = tipo_de_recusa([m.get("content") or "" for m in do_lead], ofertados)
    if not tipo:
        return
    ciclo = [o for o in ofertas if o["createdAt"] >= inicio_do_ciclo(ofertas)]
    if tipo == "outro" and sum(MARCA_MAIS in (o.get("content") or "") or MARCA_COLEGA in (o.get("content") or "")
                               for o in ciclo) >= MAX_REOFERTAS:
        tipo = "recusou"
    adv = advogado_do_texto(txt)
    nome = (conv["contact"].get("name") or lead["nome"]).strip()
    chave = (lead["tel"], oferta["createdAt"])
    if tipo == "outro":
        if idade < ESPERA_OUTROS or chave in _reofertas:
            return
        ja = ofertados_no_ciclo(msgs, ofertas, agora)
        pedido = " ".join(m.get("content") or "" for m in do_lead)
        slots, atendeu = escolher_outros(agenda_fn().livres(adv, reservados_fn()), ja, pedido, agora)
        presencial = modo_da_conversa(msgs, inicio_do_ciclo(ofertas)) == "presencial"
        colega, pares = None, [(adv, s) for s in slots]
        if escolher_outros([], set(), pedido, agora)[1]:  # pedido sem dia, data, turno ou hora
            listas = [(adv, [s for s in agenda_fn().livres(adv, reservados_fn()) if s not in ja])]
            listas += [(c, [s for s in agenda_fn().livres(c, reservados_fn()) if s not in ja])
                       for c in colegas(adv, lead) if not (presencial and c.get("so_online"))]
            pares = dois_mais_proximos(listas) or pares
            slots, atendeu = [s for _, s in pares], True
        elif not (slots and atendeu):
            # pedido da Dra. Danielle (03/11): sem o período pedido na agenda de quem ofertou, procura a do colega
            for c in colegas(adv, lead):
                if presencial and c.get("so_online"):
                    continue
                s2, ok2 = escolher_outros(agenda_fn().livres(c, reservados_fn()), ja, pedido, agora)
                if s2 and (ok2 or not slots):
                    colega, slots, atendeu = c, s2, ok2
                    pares = [(c, s) for s in s2]
                    break
        if not colega and len({a["id"] for a, _ in pares}) == 1 and pares[0][0] is not adv:
            colega = pares[0][0]
        if slots:
            _reofertas.add(chave)
            como = f"{MARCA_PRESENCIAL}, aqui no escritório," if presencial else "pode te atender por videochamada"
            if len({a["id"] for a, _ in pares}) > 1:
                texto = (f"Sem problema, {primeiro_nome(nome)}! Nossa equipe {como} {MARCA_MAIS}. {MARCA_OFERTA}:\n\n"
                         + "\n".join(item_da_oferta(s, a) for a, s in pares) + "\n\nQual fica melhor pra você?")
            elif colega:  # o texto não cita quem ofertou antes: o advogado da oferta é lido pelo nome no texto
                texto = (f"Sem problema, {primeiro_nome(nome)}! Nesse período {MARCA_COLEGA} é "
                         f"{colega['nome'][0].lower()}{colega['nome'][1:]}, que {como}. "
                         + ("" if atendeu else "No período exato que você pediu não há vaga, mas ")
                         + f"{MARCA_OFERTA}:\n\n" + "\n".join(item_da_oferta(s) for s in slots)
                         + "\n\nQual fica melhor pra você?")
            else:
                texto = (f"Sem problema, {primeiro_nome(nome)}! {adv['nome']} {como} {MARCA_MAIS}. "
                         + ("" if atendeu else "No período que você pediu não tenho horário livre, mas ")
                         + f"{MARCA_OFERTA}:\n\n" + "\n".join(item_da_oferta(s) for s in slots)
                         + "\n\nQual fica melhor pra você?")
            if not DRY_RUN:
                quando = (datetime.now(timezone.utc) + timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:00.000Z")
                zaia.chamar("agendar_mensagem", _guarda="janela", contatoId=conv["contact"]["id"], conversaId=conv["id"],
                            mensagem=texto, dataHora=quando, assinatura="ia", ativarIaAoResponder=True)
            contagem["reofertas"] = contagem.get("reofertas", 0) + 1
            log("lead pediu outro horário: mais 2 horários oferecidos" + (f" ({colega['curto']})" if colega else ""))
            return
        tipo = "vazio"
    # exceção, sem horário, recusou as ofertas ou agenda sem vaga: o advogado decide, no privado dele
    if idade < ESPERA_ADVOGADO or chave in _avisos_advogado:
        return
    _avisos_advogado.add(chave)
    titulo = {"excecao": "🕐 *EXCEÇÃO DE HORÁRIO", "sem_horario": "📵 *LEAD SEM HORÁRIO (agenda dele)",
              "recusou": "🔁 *LEAD NÃO ACEITOU AS OFERTAS", "vazio": "📭 *SEM HORÁRIO LIVRE NA SUA AGENDA"}[tipo]
    _, msgs_adv = conversas.de(adv["tel"])
    if any(titulo in (m.get("content") or "") and lead["tel"] in (m.get("content") or "")
           and m["createdAt"] > oferta["createdAt"] for m in msgs_adv):
        return  # já avisado (rodada de outro plantão)
    livres = [s for s in agenda_fn().livres(adv, reservados_fn()) if s not in ofertados_no_ciclo(msgs, ofertas, agora)]
    sugestoes = []  # manhã e tarde dos 3 próximos dias com vaga
    for dia in sorted({s.date() for s in livres})[:3]:
        sugestoes += manha_e_tarde([s for s in livres if s.date() == dia])
    frases = " / ".join("\"" + re.sub(r"\s+", " ", m.get("content") or "")[:150] + "\"" for m in do_lead[-3:])
    pn = primeiro_nome(nome)
    exemplo = " e ".join(f"{s:%d/%m} {s:%H}h{s:%M}".replace("h00", "h") for s in sugestoes[:2]) or "28/10 19h"
    area, _ = classificar(lead.get("texto", ""))
    if not DRY_RUN:
        zaia.chamar("enviar_mensagem", assinatura="ia", numero=adv["tel"], texto=(
            f"{titulo} — {nome} ({lead['tel']})*\n"
            f"{NOME_AREA.get(area, 'área a confirmar')} · oferta: {'; '.join(texto_slot(data_do_texto(*s, agora)) for s in sorted(ofertados))}\n"
            f"O lead disse: {frases}\n"
            f"📅 Seus próximos horários livres: {'; '.join(texto_slot(s) for s in sugestoes) or 'nenhum nos próximos dias úteis'}\n"
            f"👉 Para eu mandar ao lead até 2 horários (pode ser fora do expediente), responda aqui:\n"
            f"*OFERECER {pn} {exemplo}*\n"
            f"Se já combinou com ele: *GRAVAR {pn} DD/MM HHh*"))
    contagem["avisos_advogado"] = contagem.get("avisos_advogado", 0) + 1
    log(f"lead sem acordo de horário ({tipo}): advogado avisado no privado")


def ja_na_agenda(ej, tel, nome, inicio):
    """Já existe atendimento deste cliente neste dia e hora no EasyJur, de QUALQUER advogado e em QUALQUER status.

    Antes só se olhava a agenda do advogado da oferta e se ignorava o Cancelado: reunião passada para o Dr. Lucas
    (Danielle como 2ª responsável) foi gravada de novo depois do reinício do plantão, com a confirmação repetida
    às 23h08 de 21/11 (3 clientes); e reunião cancelada (S) voltava a ser gravada (19/11)."""
    itens = (ej.chamar("list_agenda", tipo="ATENDIMENTO", data_interna_inicio=inicio.date().isoformat(),
                       data_interna_fim=inicio.date().isoformat(), page_size=100) or {}).get("data", [])
    alvo = sem_acento(nome or "").strip()
    for i in itens:
        if (i.get("hora_inicio") or "")[:5] != f"{inicio:%H:%M}":
            continue
        tels = RE_TEL.findall(i.get("descricao") or "")
        if tel in tels or tel[2:] in tels or (alvo and sem_acento(i.get("nome_cliente") or "").strip() == alvo):
            return True
    return False


def confirmar(zaia, conversas, easyjur_fn, agenda_fn, leads, pendentes, agora, contagem, grupo=None):
    for lead in leads:
        conv, msgs = conversas.de(lead["tel"])
        if not conv:
            continue
        ofertas = [m for m in msgs if MARCA_OFERTA in (m.get("content") or "")]
        if not ofertas:
            continue
        txt = ofertas[-1]["content"]
        # Confirmação = mensagem da Annie, depois da oferta, que repete um dos horários oferecidos
        # (ela nem sempre usa "ficou marcado para"; ex.: "O atendimento ... será amanhã, quarta-feira,
        # 07/10, às 12h30").
        ofertados = set(RE_SLOT.findall(txt))
        conf = []
        for m in msgs:
            if m.get("sender") != "AGENT" or m["createdAt"] < ofertas[-1]["createdAt"]:
                continue
            if not (m.get("content") or "").startswith("*Annie*"):
                continue  # mensagem de advogado/rotina citando o horário não é a escolha do cliente
            if e_confirmacao(m.get("content") or "", ofertados):
                batem = [s for s in RE_SLOT.findall(m.get("content") or "") if s in ofertados]
                conf.append((m, batem[0]))
        motivo = "A Annie confirmou"
        modo = modo_da_conversa(msgs, inicio_do_ciclo(ofertas))
        if modo == "presencial" and advogado_do_texto(txt).get("so_online"):
            # Dr. Lucas só atende online: nada de confirmar presencial com ele; a vez é da Dra. Danielle
            oferecer_presencial(zaia, conv, lead, msgs, ofertas[-1], txt, agora, contagem, agenda_fn,
                                lambda: reservas_recentes([x for l in leads for x in conversas.de(l["tel"])[1]], agora))
            continue
        if not conf:
            escolha = escolha_do_lead(msgs, ofertas[-1], txt, agora)
            if not escolha:
                if oferecer_presencial(zaia, conv, lead, msgs, ofertas[-1], txt, agora, contagem):
                    continue
                outros_horarios(zaia, conversas, conv, lead, msgs, ofertas, agenda_fn,
                                lambda: reservas_recentes([x for l in leads for x in conversas.de(l["tel"])[1]], agora),
                                agora, contagem)
                sugerir_gravar(zaia, conv, lead, msgs, ofertas[-1], ofertados, grupo, contagem)
                continue
            m_lead, slot = escolha
            inicio_esc = data_do_texto(*slot, agora)
            adv_esc = advogado_do_slot(txt, slot) or advogado_do_texto(txt)
            if inicio_esc > agora and not DRY_RUN and not ja_confirmado_ao_lead(msgs, m_lead, inicio_esc):
                nome_lead = primeiro_nome(conv["contact"].get("name") or lead["nome"])
                zaia.chamar("enviar_mensagem", _guarda="reuniao", assinatura="ia", numero=lead["tel"], texto=(
                    f"Perfeito, {nome_lead}! Seu atendimento {MARCA_CONFIRMACAO} {texto_slot(inicio_esc)}, "
                    + (f"presencialmente, aqui no escritório, com {adv_esc['curto']}. "
                       if modo == "presencial" else
                       f"por videochamada com {adv_esc['curto']}. Antes do horário você recebe aqui o link de acesso. ")
                    + "Qualquer imprevisto, é só avisar por aqui."))
                contagem["confirmadas_pelo_despachante"] = contagem.get("confirmadas_pelo_despachante", 0) + 1
                log("lead escolheu o horário e a Annie não confirmou: o despachante confirmou")
            conf = [({"content": txt}, slot)]  # a gravação segue o fluxo normal (advogado vem da oferta)
            motivo = "O lead escolheu o horário e a Annie não confirmou (conversa já transferida)"
        ultima = conf[-1][0]["content"]
        inicio = data_do_texto(*conf[-1][1], agora)
        if inicio < agora:
            continue
        corpo = sem_assinatura(ultima)
        adv = advogado_do_slot(txt, conf[-1][1]) or (
            advogado_do_texto(corpo) if any(n in corpo for n in ("Danielle", "Fernanda", "Lucas"))
            else advogado_do_texto(txt))
        contato_id, conv_id = conv["contact"]["id"], conv["id"]
        nome = (conv["contact"].get("name") or lead["nome"]).strip()
        tel = lead["tel"]
        chave = (tel, inicio.isoformat())
        if chave in _gravadas:
            continue  # já conferida neste plantão: não consulta o EasyJur de novo a cada minuto
        if not tentativa_liberada(chave):
            continue  # erro passageiro na gravação: espera a próxima tentativa programada
        if chave in _falhas or any("NÃO CONSEGUI GRAVAR" in (m.get("content") or "") and tel in (m.get("content") or "")
                                   for m in (grupo or {}).get("mensagens", [])) \
                or ja_avisou_lucas(zaia, ("NÃO CONSEGUI GRAVAR", tel, texto_slot(inicio))):
            continue  # a gravação já falhou e o Dr. Lucas foi avisado: não tenta de novo a cada minuto

        ej = easyjur_fn()
        agenda = agenda_fn()
        if ja_na_agenda(ej, tel, nome, inicio):
            _gravadas.add(chave)
            continue  # já gravado (pela equipe, pelo auditor ou numa rodada anterior), ou cancelado depois
        area, _ = classificar(lead.get("texto", ""))
        resumo = resumo_do_caso(lead.get("texto", "")) or "ver a conversa no WhatsApp."
        # horário especial (OFERECER do advogado) pode ser fora da grade: só não pode bater com outro compromisso
        if ocupado(agenda, adv, inicio) if MARCA_ESPECIAL in txt else not ofertado_continua_livre(agenda, adv, inicio, agora):
            avisado = any("CONFLITO DE AGENDA" in (m.get("content") or "") and tel in (m.get("content") or "")
                          for m in (grupo or {}).get("mensagens", []))
            if avisado or tel in _conflitos_avisados:
                continue  # avisa uma vez só
            _conflitos_avisados.add(tel)
            # Autocorreção (05/11): o horário foi ocupado depois da oferta: o próprio despachante pede desculpas e
            # manda outros 2 horários do mesmo advogado (online). Só avisa a equipe se não houver vaga ou for presencial.
            if modo != "presencial" and MARCA_ESPECIAL not in txt:
                ja = ofertados_no_ciclo(msgs, ofertas, agora)
                novos = manha_e_tarde([s for s in agenda.livres(adv, reservas_recentes(
                    [x for l in leads for x in conversas.de(l["tel"])[1]], agora)) if s not in ja and s != inicio])
                if novos:
                    if not DRY_RUN:
                        quando = (datetime.now(timezone.utc) + timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:00.000Z")
                        zaia.chamar("agendar_mensagem", _guarda="reuniao", contatoId=contato_id, conversaId=conv_id, assinatura="ia",
                                    ativarIaAoResponder=True, dataHora=quando, mensagem=(
                                        f"{primeiro_nome(nome)}, me desculpe! O horário de {texto_slot(inicio)} acabou de "
                                        f"ser ocupado na agenda d{adv['nome'][0].lower()}{adv['nome'][1:]}. "
                                        f"{MARCA_OFERTA} para a sua videochamada:\n\n"
                                        + "\n".join(item_da_oferta(x) for x in novos) + "\n\nQual fica melhor pra você?"))
                    contagem["conflitos"] += 1
                    log("conflito de agenda — outros 2 horários oferecidos ao lead (sem aviso à equipe)")
                    continue
            if not DRY_RUN:
                zaia.chamar("enviar_mensagem_grupo", assinatura="ia", grupoId=GRUPO, texto=(
                    f"⚠️ *CONFLITO DE AGENDA — {nome} ({tel})*\nEscolheu {texto_slot(inicio)} com "
                    f"{adv['curto']}, que foi ocupado depois da oferta. 👉 Equipe: oferecer outro horário."))
            contagem["conflitos"] += 1
            log("conflito de agenda — avisado no grupo")
            continue
        if DRY_RUN:
            log(f"[simulação] gravaria reunião no EasyJur ({adv['curto']}) e avisaria o grupo")
            contagem["reunioes"] += 1
            continue

        if not gravar_reuniao(zaia, ej, conv, nome, tel, adv, inicio, area, resumo, pendentes, agora,
                              contagem, chave, motivo, modo=modo):
            continue


# ---------------------------------------------------------------- etapa 3: retomada
# Se a Annie mandou uma mensagem que NÃO termina com pergunta e o cliente ficou em
# silêncio, a conversa trava (a Annie só fala quando o cliente fala). Depois de alguns
# minutos o despachante manda, em nome da Annie, uma pergunta curta de retomada; quando
# a pessoa responde, a Annie volta a conduzir o roteiro.
MARCA_RETOMADA = "para eu dar sequência ao seu atendimento"
# silêncio de ~2 min dispara; checagem a cada minuto + envio no minuto seguinte = chega em 2–3 min
RETOMADA_MIN, RETOMADA_MAX = timedelta(seconds=100), timedelta(minutes=4)
ENCERRAMENTOS = ("equipe vai", "vai te chamar", "vai chamar", "entrará em contato", "entraremos em contato",
                 "retorna pra marcar", "ficou marcado", "avaliação", "avaliacao", "g.page", "google",
                 "até logo", "ate logo", "tenha um", "bom descanso", "disponha",
                 # pedido que não espera resposta agora (caso Antônio Móveis, 23/10: "é só me encaminhar o comprovante")
                 "é só me", "e so me", "quando fizer", "quando realizar", "quando puder", "fico no aguardo",
                 "aguardo o", "aguardo seu", "aguardo sua",
                 # a Annie disse que ela mesma continua (lead do consórcio, 07/12: "Já sigo com você por aqui." depois do
                 # "Sim" dele; a retomada pediu "responda a última pergunta", que ele já tinha respondido)
                 "sigo com voce", "ja sigo", "ja volto", "ja te respondo", "um instante", "um momento",
                 "so um minuto", "vou verificar", "vou conferir", "vou analisar", "deixa eu ver")
# Conversa em que alguém da equipe (Thalyta, advogado) escreveu nos últimos 30 dias é de cliente já atendido:
# a retomada é só para quem está na triagem com a Annie (caso Antônio Móveis, 23/10).
RETOMADA_SEM_HUMANO_D = 30
RE_ASSINATURA_HUMANA = re.compile(r"^\s*\*([^*:\n]{2,40})(?::\*|\*\s*:)")  # "*Thalyta*:" ou "*Thalyta:*"


def escrita_por_humano(m):
    """Mensagem da equipe: assinada por alguém que não é a Annie (*Thalyta*:, *Dra. Danielle Esteves*:...) ou
    enviada pelo painel (USER) sem a assinatura da Annie."""
    if m.get("sender") == "CONTACT":
        return False
    txt = m.get("content") or ""
    assin = RE_ASSINATURA_HUMANA.match(txt)
    if assin:
        return "annie" not in sem_acento(assin.group(1))
    return m.get("sender") == "USER" and (m.get("senderName") or "") not in ("", "Automação")


def precisa_retomar(msgs, agora):
    """Devolve o texto da Annie que travou a conversa, ou None."""
    if not msgs:
        return None
    ultimas = []
    for m in reversed(msgs):  # bloco final de mensagens seguidas da Annie (ela divide em várias)
        if m.get("sender") == "AGENT" and (m.get("content") or "").startswith("*Annie*"):
            ultimas.append(m)
        else:
            break
    if not ultimas:
        return None
    import fechador
    marcas = (fechador.INTRO, fechador.INTRO_BASICAS, fechador.ESCOLHA)  # o resumo não: a Annie da Za.Ia também usa
    if any(x in (m.get("content") or "").lower() for m in msgs for x in (y.lower() for y in marcas)):
        return None  # conversa do fechador (qualquer etapa, não só a coleta): ele mesmo cobra a resposta
    idade = agora - ler_iso(ultimas[0]["createdAt"])
    if not (RETOMADA_MIN <= idade <= RETOMADA_MAX):
        return None
    texto = " ".join((m.get("content") or "") for m in reversed(ultimas))
    sa = sem_acento(texto)
    if "?" in texto or any(sem_acento(e) in sa for e in ENCERRAMENTOS):
        return None
    if any(escrita_por_humano(m) and agora - ler_iso(m["createdAt"]) <= timedelta(days=RETOMADA_SEM_HUMANO_D)
           for m in msgs):
        return None  # cliente já atendido pela equipe: não é triagem travada
    recentes = [m for m in msgs if agora - ler_iso(m["createdAt"]) <= timedelta(minutes=30)]
    if any(MARCA_RETOMADA in (m.get("content") or "") for m in recentes):
        return None
    return texto


def retomar_conversas(zaia, agora, contagem):
    inicio = (agora - RETOMADA_MAX - timedelta(minutes=2)).astimezone(timezone.utc)
    lista = zaia.chamar("listar_conversas", limit=30, periodo={
        "inicio": inicio.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        "fim": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")})
    for at in (lista or {}).get("atendimentos", []):
        conv = at.get("conversa") or {}
        tel = (at.get("phone") or "").strip()
        if conv.get("status") != "OPEN" or not tel or tel in EQUIPE:
            continue  # ASSIGNED = humano atendendo; CLOSED = encerrada
        msgs = zaia.chamar("ler_conversa", conversaId=conv["id"]).get("messages", [])
        msgs = sorted(msgs, key=lambda m: m["createdAt"])
        if not precisa_retomar(msgs, agora):
            continue
        nome = primeiro_nome((at.get("contact") or {}).get("name") or at.get("name") or "")
        texto = (f"{nome + ', ' if nome else ''}{MARCA_RETOMADA}, pode me responder a última "
                 "pergunta ou me contar o que mais aconteceu no seu caso?")
        contagem["retomadas"] += 1
        if DRY_RUN:
            log("[simulação] conversa parada sem pergunta — mandaria retomada")
            continue
        quando = (datetime.now(timezone.utc) + timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:00.000Z")
        zaia.chamar("agendar_mensagem", _guarda="ativo", contatoId=(at.get("contact") or {}).get("id"), conversaId=conv["id"],
                    mensagem=texto, dataHora=quando, assinatura="ia", ativarIaAoResponder=True)
        log("conversa parada sem pergunta — retomada agendada")


# ---------------------------------------------------------------- etapa 4: atendimento concluído
# Atendimento marcado como Concluído no EasyJur = a reunião aconteceu. O despachante encerra a
# conversa do cliente na Za.Ia (não manda mensagem nenhuma ao cliente). Não encerra se a última
# mensagem da conversa for do cliente depois da reunião: ele está esperando resposta.
CONCLUIDOS_A_CADA = timedelta(minutes=60)  # era 10 min: 3 consultas ao EasyJur a cada rodada estouravam a cota mensal
CONCLUIDOS_HORAS = range(7, 20)  # só confere concluídos em horário de expediente (BRT)
CONCLUIDOS_JANELA_D = 3
RE_TEL = re.compile(r"\b55\d{10,11}\b")
_concluidos = {"ultima": None, "feitos": set()}
_tel_cache = {}  # id do atendimento -> telefone (evita repetir get_pessoa a cada rodada)
_gravadas = set()  # (telefone, início) de reuniões já conferidas/gravadas no EasyJur neste plantão
_falhas = set()  # (telefone, início) cuja gravação falhou: a equipe é avisada e não se tenta de novo
_parciais = {}  # (telefone, início) -> {"pessoa": id, "oport": id} já criados antes de uma falha
_tentativas = {}  # (telefone, início) -> (falhas passageiras, quando pode tentar de novo)
ESPERAS_GRAVACAO_MIN = (10, 30, 60)  # depois disso, avisa o Dr. Lucas


def erro_passageiro(erro):
    """Queda de conexão, demora ou erro do lado do servidor (5xx): vale tentar de novo sem mudar nada."""
    t = str(erro)
    return ("sem conexão" in t or "timed out" in t.lower() or "resposta vazia" in t
            or bool(re.search(r"HTTP 5\d\d", t)))


def programar_nova_tentativa(chave, erro):
    """True se o erro é passageiro e ainda há tentativa: agenda a próxima e não avisa ninguém."""
    n = _tentativas.get(chave, (0, None))[0]
    if not erro_passageiro(erro) or n >= len(ESPERAS_GRAVACAO_MIN):
        return False
    quando = datetime.now(BRT) + timedelta(minutes=ESPERAS_GRAVACAO_MIN[n])
    _tentativas[chave] = (n + 1, quando)
    log(f"erro passageiro na gravação; tentativa {n + 2} às {quando:%H:%M}")
    return True


def tentativa_liberada(chave):
    quando = _tentativas.get(chave, (0, None))[1]
    return not quando or datetime.now(BRT) >= quando
_ej_cliente = {}  # cliente MCP do EasyJur reaproveitado entre as rodadas do plantão


def telefone_do_atendimento(ej, zaia, item):
    achado = RE_TEL.search(item.get("descricao") or "")
    if achado:
        return achado.group(0)
    if item.get("id") in _tel_cache:
        return _tel_cache[item["id"]]
    tel = _telefone_por_pessoa(ej, zaia, item)
    _tel_cache[item["id"]] = tel
    return tel


def _telefone_por_pessoa(ej, zaia, item):
    if item.get("cliente"):
        import telefones  # celular antigo sem o 9 ganha o 9 (caso de 27/10)
        tel = telefones.do_cadastro((ej.chamar("get_pessoa", pessoa_id=item["cliente"]) or {}).get("data"))
        if tel:
            return tel
    nome = (item.get("nome_cliente") or "").strip()
    if not nome:
        return None
    r = zaia.chamar("buscar_contatos", query=nome, limit=5) or {}
    iguais = [c for c in r.get("contatos", r.get("contacts", [])) if
              sem_acento((c.get("name") or c.get("nome") or "").strip()) == sem_acento(nome) and
              (c.get("phone") or c.get("telefone"))]
    if len(iguais) == 1:  # nome repetido = não arrisca
        return iguais[0].get("phone") or iguais[0].get("telefone")
    return None


AVALIACAO_LINK = "https://g.page/r/CbDL-iHVUfu-EB0/review"
AVALIACAO_DESDE = "2026-10-23"  # só atendimentos concluídos a partir da entrada no ar
AVALIACAO_HORAS = range(8, 20)
_avaliados = set()


def texto_avaliacao(nome, adv):
    quem = f"{adv['nome'][0].lower()}{adv['nome'][1:]}"
    pn = primeiro_nome(nome)
    return (f"Oi{', ' + pn if pn else ''}! Obrigada pela conversa com {quem}. 💙\n\n"
            "Se puder, tire um minutinho para avaliar nosso trabalho no Google. A sua opinião ajuda outras pessoas "
            f"a encontrarem o escritório:\n{AVALIACAO_LINK}\n\n"
            "E para acompanhar conteúdos sobre os seus direitos, siga a Dra. Danielle Esteves no Instagram e no "
            "TikTok (@dra.danielleesteves) e no YouTube (Dra Danielle Esteves).")


def enviar_avaliacao(zaia, conv, msgs, item, adv, tel, agora, contagem):
    """Atendimento concluído no EasyJur → o cliente recebe uma vez o pedido de avaliação no Google
    (pedido da usuária em 23/10). Devolve True quando a conversa pode seguir para o encerramento."""
    if item["id"] in _avaliados or str(item.get("data_conclusao") or item.get("data") or "") < AVALIACAO_DESDE:
        return True
    inicio = datetime.fromisoformat(f"{item['data']}T00:00").replace(tzinfo=BRT)
    if any("g.page/r/CbDL-iHVUfu-EB0" in (m.get("content") or "") and ler_iso(m["createdAt"]) >= inicio for m in msgs):
        _avaliados.add(item["id"])
        return True
    if agora.astimezone(BRT).hour not in AVALIACAO_HORAS:
        return False  # fora do horário: manda na próxima volta e só então encerra
    nome = (conv.get("contact") or {}).get("name") or item.get("nome_cliente") or ""
    contagem["avaliacoes"] = contagem.get("avaliacoes", 0) + 1
    if DRY_RUN:
        log("[simulação] mandaria o pedido de avaliação no Google")
        return False
    zaia.chamar("enviar_mensagem", _guarda="ativo", assinatura="ia", numero=tel, texto=texto_avaliacao(nome, adv))
    _avaliados.add(item["id"])
    log("atendimento concluído — pedido de avaliação no Google enviado")
    return True


def encerrar_concluidos(zaia, easyjur_fn, agora, contagem):
    if _concluidos["ultima"] and agora - _concluidos["ultima"] < CONCLUIDOS_A_CADA:
        return
    if agora.hour not in CONCLUIDOS_HORAS:
        return
    _concluidos["ultima"] = agora
    ej = easyjur_fn()
    desde = (agora - timedelta(days=CONCLUIDOS_JANELA_D)).date().isoformat()
    for adv in (DANIELLE, LUCAS, FERNANDA):
        r = ej.chamar("list_agenda", id_responsavel_qualquer=adv["id"], tipo="ATENDIMENTO", status="C",
                      data_conclusao_inicio=desde, page_size=50)
        for item in (r or {}).get("data", []):
            if item["id"] in _concluidos["feitos"]:
                continue
            tel = telefone_do_atendimento(ej, zaia, item)
            if not tel or tel in EQUIPE:
                _concluidos["feitos"].add(item["id"])
                continue
            conv = (zaia.chamar("buscar_conversa_por_telefone", telefone=tel) or {}).get("conversa")
            if not conv:
                _concluidos["feitos"].add(item["id"])
                continue
            fim = datetime.fromisoformat(f"{item['data']}T{(item.get('hora_fim') or '23:59')[:5]}").replace(tzinfo=BRT)
            msgs = sorted(zaia.chamar("ler_conversa", conversaId=conv["id"]).get("messages", []),
                          key=lambda m: m["createdAt"])
            if msgs and msgs[-1].get("sender") == "CONTACT" and ler_iso(msgs[-1]["createdAt"]) > fim:
                continue  # cliente escreveu depois da reunião e espera resposta: fica aberta (avaliação depois)
            dono = next((a for a in ADVOGADOS if a["id"] == item.get("id_advogado")), adv)
            try:
                if not enviar_avaliacao(zaia, conv, msgs, item, dono, tel, agora, contagem):
                    continue
            except Exception as erro:
                log(f"pedido de avaliação falhou: {type(erro).__name__}")
            if conv.get("status") == "CLOSED":
                # a mensagem de avaliação reabre a conversa: fecha de novo
                conv = (zaia.chamar("buscar_conversa_por_telefone", telefone=tel) or {}).get("conversa") or conv
                if conv.get("status") == "CLOSED":
                    _concluidos["feitos"].add(item["id"])
                    continue
            nome = conv.get("contact", {}).get("name") or item.get("nome_cliente") or ""
            contagem["encerradas"] += 1
            if DRY_RUN:
                log("[simulação] atendimento concluído no EasyJur — encerraria a conversa")
                continue
            zaia.chamar("encerrar_conversa", conversaId=conv["id"],
                        motivo=f"Atendimento de {item['data']} concluído no EasyJur ({adv['curto']})")
            _concluidos["feitos"].add(item["id"])
            log("atendimento concluído no EasyJur — conversa encerrada na Za.Ia")
            try:  # reunião realizada: a pós-reunião acompanha contrato e documentos a partir daqui
                import porteiro
                porteiro.avisar_posreuniao("reunião concluída no EasyJur", datetime.now(timezone.utc))
            except Exception as erro:
                log(f"sinal da pós-reunião falhou: {type(erro).__name__}")


# ---------------------------------------------------------------- principal
def main():
    agora = datetime.now(BRT)
    zaia = MCP(ZAIA_URL, os.environ.get("ZAIA_TOKEN"), "Za.Ia")
    grupo = zaia.chamar("ler_grupo", grupoId=GRUPO, limit=80)
    tarefas = zaia.chamar("listar_tarefas", limit=100).get("tarefas", [])
    try:  # todas as páginas (antes só as 50 primeiras: o resto parecia "sem mensagem agendada")
        import vigia_reuniao
        pendentes = vigia_reuniao.todos_pendentes(zaia)
    except Exception as erro:
        log(f"lista completa de agendamentos falhou: {type(erro).__name__}")
        pendentes = zaia.chamar("listar_agendamentos", status="PENDING", limit=100).get("agendamentos", [])
    leads = leads_recentes(grupo, tarefas, agora)
    leads_conf = leads_recentes(grupo, tarefas, agora, janela_h=24 * JANELA_CONFIRMACAO_D)
    conversas = Conversas(zaia)
    try:  # lead novo tratado pela Annie no roteiro de cliente (caso Vera, 27/10)
        leads += leads_de_suporte(zaia, conversas, tarefas, agora, {l["tel"] for l in leads})
        leads_conf += leads_de_suporte(zaia, conversas, tarefas, agora, {l["tel"] for l in leads_conf},
                                       janela_h=24 * JANELA_CONFIRMACAO_D)
    except Exception as erro:
        log(f"leads do suporte falhou: {type(erro).__name__}: {erro}")
    log(f"leads triados nas últimas {JANELA_LEAD_H} h: {len(leads)}")

    cache = {}

    def easyjur_fn():
        # Um cliente só por plantão: o initialize de sessão também conta na cota do EasyJur.
        ej = _ej_cliente.get("ej")
        if ej is None or ej.quebrado:
            ej = _ej_cliente["ej"] = MCP(EASYJUR_URL, os.environ.get("EASYJUR_TOKEN"), "EasyJur")
        return ej

    def agenda_fn():
        if "ag" not in cache:
            cache["ag"] = Agenda(easyjur_fn(), agora)
        return cache["ag"]

    if DRY_RUN:  # na simulação, confere também a conexão com o EasyJur
        itens = easyjur_fn().chamar("list_agenda", id_responsavel_qualquer=DANIELLE["id"], page_size=1)
        log(f"EasyJur: conexão ok ({len(itens.get('data', [])) if isinstance(itens, dict) else '?'} item lido)")
        livres = agenda_fn().livres(DANIELLE, set())
        log("EasyJur: próximos 2 horários da Dra. Danielle: "
            + "; ".join(texto_slot(s) for s in manha_e_tarde(livres)))

    try:  # contato que volta pedindo atendimento, sem etiqueta Cliente e sem processo (caso Damiana, 08/12)
        leads += leads_retornantes(zaia, easyjur_fn, conversas, tarefas, agora, {l["tel"] for l in leads})
        leads_conf += leads_retornantes(zaia, easyjur_fn, conversas, tarefas, agora, {l["tel"] for l in leads_conf},
                                        janela_h=24 * JANELA_CONFIRMACAO_D)
    except OrcamentoEasyJur as erro:
        _avisar_orcamento(zaia, erro)
    except Exception as erro:
        log(f"leads que voltaram falhou: {type(erro).__name__}: {erro}")
    contagem = {"ofertas": 0, "pulados": 0, "sem_horario": 0, "reunioes": 0, "conflitos": 0,
                "retomadas": 0, "encerradas": 0}
    try:  # reunião desmarcada, remarcada ou cancelada pelo cliente: cancela lembretes e confirmações pendentes (24/11)
        import vigia_reuniao
        vigia_reuniao.rodada(zaia, easyjur_fn, conversas, pendentes, datetime.now(timezone.utc), contagem,
                             sys.modules[__name__])
    except OrcamentoEasyJur as erro:
        _avisar_orcamento(zaia, erro)
    except Exception as erro:
        log(f"vigia de reunião falhou: {type(erro).__name__}: {erro}")
    try:  # resgate: cliente que não veio à reunião recebe novos horários de tempos em tempos (23/10)
        import resgate
        resgatados = resgate.rodada(
            zaia, easyjur_fn, agenda_fn, conversas, datetime.now(timezone.utc), contagem, sys.modules[__name__],
            pendentes, lambda: reservas_recentes([m for l in leads_conf for m in conversas.de(l["tel"])[1]], agora))
        vistos = {l["tel"] for l in leads_conf}
        leads_conf = leads_conf + [l for l in resgatados if l["tel"] not in vistos]
    except OrcamentoEasyJur as erro:
        _avisar_orcamento(zaia, erro)
    except Exception as erro:  # o resgate nunca pode derrubar a oferta
        log(f"resgate falhou: {type(erro).__name__}: {erro}")
    leads_oferta = leads
    try:  # fechador do lead trabalhista: perguntas, parecer à Dra. Danielle, proposta e dados do contrato (28/11)
        import fechador
        fechador.rodada(zaia, conversas, leads_conf, grupo, datetime.now(timezone.utc), contagem,
                        sys.modules[__name__])
        ja = {l["tel"] for l in leads}
        leads_oferta = leads + [l for l in leads_conf if l["tel"] not in ja and fechador.cuida(l, sys.modules[__name__])
                                and fechador.libera_oferta(l, conversas.de(l["tel"])[1], grupo)]
    except Exception as erro:
        log(f"fechador falhou: {type(erro).__name__}")
    try:
        ofertar(zaia, conversas, agenda_fn, leads_oferta, agora, contagem, grupo)
        confirmar(zaia, conversas, easyjur_fn, agenda_fn, leads_conf, pendentes, agora, contagem, grupo)
    except OrcamentoEasyJur as erro:  # sem EasyJur não dá para ofertar nem gravar; o resto segue
        _avisar_orcamento(zaia, erro)
    try:  # dados do contrato que a Annie colheu ao marcar a reunião: nota no contato + registro do fechador (03/12)
        import dados_contrato
        dados_contrato.rodada(zaia, conversas, leads_conf, datetime.now(timezone.utc), contagem, sys.modules[__name__])
    except Exception as erro:
        log(f"dados do contrato falhou: {type(erro).__name__}")
    try:  # processo novo distribuído (e-mail Push do PJe) que ninguém cadastrou no EasyJur: o robô cadastra (25/11)
        import agenda_google
        import distribuicoes
        distribuicoes.rodada(zaia, easyjur_fn, agenda_google.distribuicoes, datetime.now(BRT), contagem,
                             sys.modules[__name__], grupo.get("mensagens", []))
    except OrcamentoEasyJur as erro:
        _avisar_orcamento(zaia, erro)
    except Exception as erro:
        log(f"cadastro de processo novo falhou: {type(erro).__name__}")
    try:  # analista de viabilidade do lead trabalhista, em modo teste: parecer só para a equipe (24/11)
        import analista
        analista.rodada(zaia, conversas, leads, grupo, datetime.now(timezone.utc), contagem, sys.modules[__name__])
    except Exception as erro:
        log(f"analista falhou: {type(erro).__name__}")
    try:  # "GRAVAR Fulano 19/10 13h" de advogado no grupo: horário combinado fora da oferta
        grupo17 = zaia.chamar("ler_grupo", grupoId="claude-grupo-17", limit=30) or {}
        # privado de cada advogado com o escritório: lido a cada 2 minutos (GRAVAR/OFERECER também valem lá)
        privados = {a["tel"]: conversas.de(a["tel"])[1] for a in ADVOGADOS} if agora.minute % 2 == 0 else {}
        comandos_dos_advogados(zaia, conversas, easyjur_fn, agenda_fn, leads_conf, pendentes,
                               datetime.now(timezone.utc), contagem,
                               {GRUPO: grupo.get("mensagens", []), "claude-grupo-17": grupo17.get("mensagens", [])},
                               privados)
        avisar_presenca(zaia, conversas, leads_conf, grupo17, datetime.now(timezone.utc), contagem)
    except OrcamentoEasyJur as erro:
        _avisar_orcamento(zaia, erro)
    except Exception as erro:
        log(f"GRAVAR pelo grupo falhou: {type(erro).__name__}: {erro}")
    try:  # comprovante de pagamento enviado pelo cliente: aviso no grupo do financeiro + rotina financeira acordada
        import comprovantes
        import porteiro
        comprovantes.rodada(zaia, datetime.now(timezone.utc), contagem, sys.modules[__name__],
                            None if DRY_RUN else porteiro.avisar_financeiro)
    except Exception as erro:
        log(f"comprovantes falhou: {type(erro).__name__}: {erro}")
    try:  # cobrança paga no Asaas (e-mail "para mim"): mesmo aviso 🧾 do comprovante, sem duplicar (03/12)
        import agenda_google
        import asaas_pagos
        import porteiro
        asaas_pagos.rodada(zaia, agenda_google.emails_asaas, datetime.now(timezone.utc), contagem,
                           sys.modules[__name__], None if DRY_RUN else porteiro.avisar_financeiro)
    except Exception as erro:
        log(f"asaas falhou: {type(erro).__name__}: {erro}")
    try:  # lead que chegou pelo anúncio (mensagem pronta ou "vi o anúncio"): etiqueta Tráfego Pago (13/11)
        import origem_trafego
        origem_trafego.rodada(zaia, datetime.now(timezone.utc), contagem, sys.modules[__name__], DRY_RUN)
    except Exception as erro:
        log(f"etiqueta de tráfego falhou: {type(erro).__name__}")
    try:
        retomar_conversas(zaia, agora, contagem)
    except Exception as erro:  # a retomada nunca pode derrubar a oferta
        log(f"retomada falhou: {type(erro).__name__}: {erro}")
    try:  # lead que parou de responder na triagem: a Annie chama de novo (1 h, dia seguinte, 3 dias)
        import followup_lead
        followup_lead.rodada(zaia, datetime.now(timezone.utc), contagem, sys.modules[__name__], pendentes)
    except Exception as erro:
        log(f"follow-up de lead falhou: {type(erro).__name__}: {erro}")
    try:  # banco privado: um batimento por dia (o Supabase grátis pausa depois de 7 dias parado) (28/11)
        import banco
        banco.batimento(datetime.now(BRT), "vps" if os.environ.get("PLANTAO_LOCAL") == "vps" else "github", log)
    except Exception as erro:
        log(f"batimento do banco falhou: {type(erro).__name__}")
    try:  # LGPD: dia 1, lista ao Dr. Lucas quem passou de 180 dias sem virar cliente (28/11)
        import lgpd_retencao
        lgpd_retencao.rodada(zaia, conversas, datetime.now(timezone.utc), contagem, sys.modules[__name__])
    except Exception as erro:
        log(f"lista da LGPD falhou: {type(erro).__name__}")
    try:  # lista Não contatar: quem pede para parar ganha a etiqueta e sai das mensagens puxadas (28/11)
        import nao_contatar
        nao_contatar.rodada(zaia, conversas, datetime.now(timezone.utc), contagem, sys.modules[__name__])
    except Exception as erro:
        log(f"não contatar falhou: {type(erro).__name__}")
    try:  # alma da Annie: correção da equipe vira sugestão de FAQ; APRENDE n do Dr. Lucas aprova (28/11)
        import alma
        alma.rodada(zaia, conversas, datetime.now(timezone.utc), contagem, sys.modules[__name__])
    except Exception as erro:
        log(f"alma falhou: {type(erro).__name__}")
    try:  # lead de caso prioritário hesitando: aviso imediato no grupo (30/10)
        import hesitacao
        hesitacao.rodada(zaia, datetime.now(timezone.utc), contagem, sys.modules[__name__])
    except Exception as erro:
        log(f"aviso de lead em dúvida falhou: {type(erro).__name__}")
    try:  # Annie repetindo o passo: conclui a tarefa repetida, pausa a IA no contato, cancela agendada repetida (03/12)
        import annie_repete
        annie_repete.rodada(zaia, conversas, tarefas, pendentes, datetime.now(timezone.utc), contagem,
                            sys.modules[__name__])
    except Exception as erro:
        log(f"vigia da Annie repetindo falhou: {type(erro).__name__}")
    try:  # tarefa sem o raciocínio da IA e briefing repetido juntado na primeira (04/11)
        import tarefas_limpas
        tarefas_limpas.rodada(zaia, tarefas, contagem, log, DRY_RUN)
    except Exception as erro:
        log(f"limpeza das tarefas falhou: {type(erro).__name__}")
    try:  # conversa de cliente da Dra. Fernanda no nome dela, para ela ver no celular (04/11)
        import responsavel_conversa
        responsavel_conversa.rodada(zaia, contagem, log, DRY_RUN)
    except Exception as erro:
        log(f"atribuição de conversa falhou: {type(erro).__name__}")
    try:  # conversa resolvida (Finalizado ou cliente encerrou): fecha e tira a etiqueta de pendência (05/11)
        import faxina
        faxina.rodada(zaia, datetime.now(timezone.utc), contagem, sys.modules[__name__], pendentes, tarefas)
    except Exception as erro:
        log(f"faxina das conversas falhou: {type(erro).__name__}")
    try:  # cliente mandou documento: aviso no privado da advogada (caso Wellington, 04/11)
        import aviso_documento
        aviso_documento.rodada(zaia, datetime.now(timezone.utc), contagem, sys.modules[__name__], tarefas)
    except Exception as erro:
        log(f"aviso de documento falhou: {type(erro).__name__}")
    try:  # contrato assinado no ZapSign completa a ficha do cliente no EasyJur (Dr. Lucas, 28/11)
        import ficha_cliente
        ficha_cliente.rodada(datetime.now(timezone.utc), contagem, sys.modules[__name__])
    except Exception as erro:
        log(f"ficha do cliente falhou: {type(erro).__name__}")
    try:  # contrato assinado: "Analisar documentação" na agenda do EasyJur no dia útil seguinte (Dr. Lucas, 04/12)
        import analise_documentacao
        analise_documentacao.rodada(zaia, datetime.now(timezone.utc), contagem, sys.modules[__name__])
    except OrcamentoEasyJur as erro:
        _avisar_orcamento(zaia, erro)
    except Exception as erro:
        log(f"análise da documentação falhou: {type(erro).__name__}")
    try:  # arquivos do cliente para Processos › Área › Nome › Docs de Prova, com a decisão do advogado (12/11)
        import pasta_cliente
        pasta_cliente.rodada(zaia, datetime.now(timezone.utc), contagem, sys.modules[__name__])
    except Exception as erro:
        log(f"pasta do cliente falhou: {type(erro).__name__}")
    try:  # lista de documentos depois da reunião gravada: IA monta, advogado aprova com OK Dn (pendência 57, 02/12)
        import lista_documentos
        lista_documentos.rodada(zaia, datetime.now(timezone.utc), contagem, sys.modules[__name__], easyjur_fn)
    except OrcamentoEasyJur as erro:
        _avisar_orcamento(zaia, erro)
    except Exception as erro:
        log(f"lista de documentos falhou: {type(erro).__name__}")
    try:  # cliente pergunta do processo: rascunho com o andamento do EasyJur, advogado aprova (D109, 08/12)
        import andamento_cliente
        andamento_cliente.rodada(zaia, easyjur_fn, datetime.now(timezone.utc), contagem, sys.modules[__name__])
    except OrcamentoEasyJur as erro:
        _avisar_orcamento(zaia, erro)
    except Exception as erro:
        log(f"andamento do cliente falhou: {type(erro).__name__}")
    try:
        encerrar_concluidos(zaia, easyjur_fn, agora, contagem)
    except OrcamentoEasyJur as erro:
        _avisar_orcamento(zaia, erro)
    except Exception as erro:
        log(f"encerramento de concluídos falhou: {type(erro).__name__}: {erro}")
    try:  # reunião online gravada à mão no EasyJur sem link: cria o Meet e manda ao cliente (caso Janilza, 27/10)
        import reuniao_sem_link
        reuniao_sem_link.rodada(zaia, easyjur_fn, conversas, datetime.now(timezone.utc), contagem,
                                sys.modules[__name__], pendentes)
    except OrcamentoEasyJur as erro:
        _avisar_orcamento(zaia, erro)
    except Exception as erro:
        log(f"reunião sem link falhou: {type(erro).__name__}: {erro}")
    try:  # audiência designada em publicação → agenda do EasyJur (link do tribunal) + alerta ao advogado (26/10)
        import agenda_google
        import audiencias  # + evento de audiência do e-mail PJe Push (05/12, AUDIENCIAS_PUSH, em simulação)
        audiencias.rodada(zaia, easyjur_fn, datetime.now(timezone.utc), contagem, sys.modules[__name__],
                          agenda_google.push_eventos)
    except OrcamentoEasyJur as erro:
        _avisar_orcamento(zaia, erro)
    except Exception as erro:
        log(f"audiências designadas falhou: {type(erro).__name__}: {erro}")
    if not DRY_RUN:
        lidas = {}
        try:  # comandos de formato fixo dos advogados (LIDA, PRAZO, AGENDAR, OK 2...), sem IA
            import secretaria
            lidas = secretaria.rodada(zaia, easyjur_fn, datetime.now(timezone.utc), contagem) or {}
        except OrcamentoEasyJur as erro:
            _avisar_orcamento(zaia, erro)
        except Exception as erro:
            log(f"secretaria falhou: {type(erro).__name__}")
        try:  # véspera de audiência (05/12, D100): rascunho às 8h15, cliente só com CLIENTE Vn (VESPERA_AUDIENCIA)
            import vespera_audiencia
            vespera_audiencia.rodada(zaia, easyjur_fn, datetime.now(timezone.utc), contagem, sys.modules[__name__])
        except OrcamentoEasyJur as erro:
            _avisar_orcamento(zaia, erro)
        except Exception as erro:
            log(f"véspera de audiência falhou: {type(erro).__name__}")
        try:  # audiência nova → reunião de alinhamento + aviso automático ao cliente + lembretes (D110, 08/12)
            import alinhamento_audiencia
            alinhamento_audiencia.rodada(zaia, easyjur_fn, datetime.now(timezone.utc), contagem, sys.modules[__name__])
        except OrcamentoEasyJur as erro:
            _avisar_orcamento(zaia, erro)
        except Exception as erro:
            log(f"alinhamento de audiência falhou: {type(erro).__name__}")
        try:  # retorno mensal: rascunhos de notícia aos clientes sem contato há 25 dias, para o advogado aprovar
            import retorno
            retorno.rodada(zaia, easyjur_fn, datetime.now(timezone.utc), contagem)
        except OrcamentoEasyJur as erro:
            _avisar_orcamento(zaia, erro)
        except Exception as erro:
            log(f"retorno mensal falhou: {type(erro).__name__}")
        try:  # controladoria: lembretes de prazo (vencido, hoje, D-1, D-3) aos advogados e quadro ao Dr. Lucas (28/11)
            import controladoria
            controladoria.rodada(zaia, easyjur_fn, datetime.now(timezone.utc), contagem)
        except OrcamentoEasyJur as erro:
            _avisar_orcamento(zaia, erro)
        except Exception as erro:
            log(f"controladoria falhou: {type(erro).__name__}")
        try:  # controladoria 4-6 (03/12): protocolo sem peça, publicação parada (15h-18h) e relatório da sexta
            import controladoria_alertas
            controladoria_alertas.rodada(zaia, easyjur_fn, datetime.now(timezone.utc), contagem)
        except OrcamentoEasyJur as erro:
            _avisar_orcamento(zaia, erro)
        except Exception as erro:
            log(f"controladoria (alertas) falhou: {type(erro).__name__}")
        try:  # base de decisões da controladoria (03/12): grava as reações no ramo sinal; relatório no dia 1, 9h
            import controladoria_decisoes
            controladoria_decisoes.rodada(zaia, datetime.now(timezone.utc), contagem)
        except Exception as erro:
            log(f"controladoria (decisões) falhou: {type(erro).__name__}")
        try:  # fase processual e arquivamento definitivo pelos andamentos do EasyJur, dias úteis 7h-9h (03/12)
            import fase_processual
            fase_processual.rodada(zaia, easyjur_fn, datetime.now(timezone.utc), contagem, sys.modules[__name__])
        except OrcamentoEasyJur as erro:
            _avisar_orcamento(zaia, erro)
        except Exception as erro:
            log(f"fase processual falhou: {type(erro).__name__}")
        try:  # agenda do dia no Firma 2026, sem Claude (14/12, D119; substitui a rotina na nuvem)
            import agenda_dia
            agenda_dia.rodada(zaia, easyjur_fn, datetime.now(timezone.utc), contagem, log)
        except OrcamentoEasyJur as erro:
            _avisar_orcamento(zaia, erro)
        except Exception as erro:
            log(f"agenda do dia falhou: {type(erro).__name__}")
        try:  # vigia do fechador prev/cível, sem Claude (14/12, D119; substitui a tarefa do PC)
            import vigia_fechador
            vigia_fechador.rodada(zaia, datetime.now(timezone.utc), log)
        except Exception as erro:
            log(f"vigia do fechador falhou: {type(erro).__name__}")
        try:  # andamentos vagos explicados pelo DJEN (05/12, D100): respostas do PC → seção "O que foi (DJEN)"
            import detalhe_andamentos
            detalhe_andamentos.rodada(zaia, datetime.now(timezone.utc), contagem, sys.modules[__name__])
        except Exception as erro:
            log(f"detalhe dos andamentos falhou: {type(erro).__name__}")
        try:  # mensagem única da manhã (03/12): às 8h10 troca as partes agendadas por 1 mensagem por advogado
            import matinal
            matinal.juntar(zaia, datetime.now(timezone.utc), contagem)
        except Exception as erro:
            log(f"mensagem única (manhã ou fim do dia) falhou: {type(erro).__name__}")
        try:  # rede de segurança das pendências (04/12): sem relatório no privado até 18h45, vai a versão simples
            import pendencias_rede
            pendencias_rede.rodada(zaia, datetime.now(timezone.utc), contagem)
        except Exception as erro:
            log(f"rede das pendências falhou: {type(erro).__name__}")
        try:  # agendamentos de advogado que saem com a assinatura dele, na hora marcada (07/12)
            import assinatura_envio
            assinatura_envio.rodada(zaia, datetime.now(timezone.utc), log)
        except Exception as erro:
            log(f"fila de agendamentos assinados falhou: {type(erro).__name__}")
        try:  # pauta da reunião de sexta: pedido na quinta 17h, reunião no EasyJur, pauta às 8h de sexta (29/10)
            import pauta
            pauta.rodada(zaia, easyjur_fn, lidas, datetime.now(timezone.utc), log)
        except OrcamentoEasyJur as erro:
            _avisar_orcamento(zaia, erro)
        except Exception as erro:
            log(f"pauta da reunião falhou: {type(erro).__name__}")
        try:  # competência das parcelas em aberto = mês do vencimento, às 6h (30/10)
            import competencias
            competencias.rodada(easyjur_fn, datetime.now(timezone.utc), log)
        except OrcamentoEasyJur as erro:
            _avisar_orcamento(zaia, erro)
        except Exception as erro:
            log(f"competência das parcelas falhou: {type(erro).__name__}")
        try:  # porteiro: sinaliza ao Claude só quando chega pedido novo de advogado
            import porteiro
            porteiro.rodada(zaia, datetime.now(timezone.utc), contagem, conversas_lidas=lidas)
        except Exception as erro:
            log(f"porteiro falhou: {type(erro).__name__}")
        try:  # 13/11: o despachante grava no EasyJur as ordens 🤖 S aprovadas do Secretário geral
            import agenda_robo
            agenda_robo.rodada(zaia, easyjur_fn, datetime.now(timezone.utc), log, conversas_lidas=lidas,
                               dry_run=DRY_RUN)
        except OrcamentoEasyJur as erro:
            _avisar_orcamento(zaia, erro)
        except Exception as erro:
            log(f"agenda do secretário falhou: {type(erro).__name__}")
    try:  # status ao vivo do painel ESTEVES CRAFT, sem Claude (14/12): JSON no ramo "painel" a cada 5 min
        import status_escritorio
        status_escritorio.rodada(datetime.now(timezone.utc), log)
    except Exception as erro:
        log(f"status do escritório falhou: {type(erro).__name__}")
    contagem["easyjur_no_plantao"] = ESTADO_EJ["chamadas"]
    if ESTADO_EJ.get("por_modulo"):
        contagem["easyjur_por_modulo"] = dict(sorted(ESTADO_EJ["por_modulo"].items(), key=lambda x: -x[1])[:8])
    log(f"resumo: {contagem}")


def vigia(minutos, intervalo_s=60):
    """Fica de plantão: roda uma rodada por minuto, 24 horas por dia.

    O agendador do GitHub atrasa e não roda em menos de 5 minutos; um job só,
    acordado, checando a cada 60 s, deixa a oferta sair em até ~2 minutos.
    """
    import time
    try:  # confere a ponte do Google Agenda no início do plantão (só o resultado vai ao log)
        import agenda_google
        if not agenda_google.configurado():
            log("Google Agenda: sem os segredos da ponte (o auditor cria o evento)")
        else:
            agenda_google.testar()
            log("Google Agenda: ponte respondendo")
    except Exception as erro:
        log(f"Google Agenda: ponte com problema: {erro}")
    import trava  # 28/11: o VPS é o titular, o GitHub fica de reserva (só um plantão por vez)
    onde = trava.local()
    log(f"plantão no {onde}")
    if onde == "vps":
        trava.esperar_github(log)
        try:  # 03/12: secretário com IA nos privados dos advogados, em tempo real (linha própria, ~20 s).
            # Só no VPS: na reserva do GitHub o porteiro volta a acordar as rotinas da nuvem pelos privados.
            import secretario_ia
            secretario_ia.iniciar(sys.modules[__name__])
            import app_ordens  # 23/12: respostas a clientes pedidas no aplicativo do advogado (linha própria, 8 s)
            app_ordens.iniciar(sys.modules[__name__])
            import app_tela  # 23/12: "atualizar" pedido na tela do aplicativo (linha própria, 8 s)
            app_tela.iniciar(sys.modules[__name__])
            import app_lancar  # 23/12: baixas, receitas e despesas pedidas no aplicativo (linha própria, 10 s)
            app_lancar.iniciar(sys.modules[__name__])
        except Exception as erro:
            log(f"secretário com IA não iniciou: {type(erro).__name__}")
    fim = time.monotonic() + minutos * 60
    rodadas = 0
    while time.monotonic() < fim:
        if onde == "vps" and not trava.ponto_em_dia(log):
            time.sleep(intervalo_s)
            continue
        try:
            main()
        except Exception as erro:
            log(f"rodada falhou: {type(erro).__name__}: {erro}")
        rodadas += 1
        if rodadas % 5 == 0 and codigo_novo():
            log("plantão encerrado: código novo publicado, o próximo plantão já começa com ele")
            return
        if rodadas % 5 == 0 and onde == "github" and trava.vps_vivo():
            trava.marcar_assumido()
            log("plantão encerrado: o VPS voltou e assumiu o plantão")
            return
        time.sleep(intervalo_s)
    log("plantão encerrado")


def codigo_novo():
    """Há commit novo no main desde o início do plantão? (caso de 04/11: a correção publicada às 16h só ia
    valer no plantão seguinte, horas depois). Se o git falhar, segue o plantão."""
    import subprocess
    try:
        subprocess.run(["git", "fetch", "-q", "origin", "main"], timeout=30, check=True, capture_output=True)
        atual = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout
        remoto = subprocess.run(["git", "rev-parse", "FETCH_HEAD"], capture_output=True, text=True, check=True).stdout
        return atual.strip() != remoto.strip()
    except Exception:
        return False


if __name__ == "__main__":
    if "--vigia" in sys.argv:
        minutos = int(os.environ.get("VIGIA_MINUTOS", "350"))
        vigia(minutos)
        sys.exit(0)
    try:
        main()
    except Exception as erro:
        log(f"falhou: {type(erro).__name__}: {erro}")
        sys.exit(1)
