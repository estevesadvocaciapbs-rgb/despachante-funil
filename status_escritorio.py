"""Status ao vivo do painel ESTEVES CRAFT, sem Claude (14/12/2026).

A cada 5 minutos, dentro do plantão do VPS, monta um JSON pequeno com o estado de cada componente que o servidor
enxerga (o próprio despachante e suas sub-rotinas, as rotinas do cron, o robô do EasyJur) e grava no ramo
"painel" do repositório (commit sem histórico, como o ponto do ramo "plantao"). O painel 3D lê esse arquivo por
raw.githubusercontent a cada 60 s.

O ramo é PÚBLICO. Por isso o arquivo só leva: id do funcionário (os mesmos do dados.js do painel), estado, hora em
UTC e uma frase GENÉRICA montada aqui por modelo fixo, com contagens. Nunca copia texto de log, nome, telefone, CPF,
número de processo, valor, token ou ID de rotina.

Fontes (só leitura, tudo no próprio VPS):
- ~/despachante/logs/plantao-AAAA-MM-DD.log  (linhas "[dd/mm HH:MM:SS] ... falhou: Tipo");
- ~/despachante/logs/rotinas-AAAA-MM-DD.log  (linhas "ISO [NOME] início" e "ISO [NOME] fim (código N)");
- ~/actions-runner/robo-status.json          (ponto de vida do robô e se a tela está liberada);
- ESTADO_DIR/agenda_dia.json                 (dia em que a agenda do dia saiu);
- a linha do secretário com IA, se estiver no mesmo processo.

Desligar: STATUS_ESCRITORIO=0 (ou o arquivo estado/status_escritorio_desligado).
"""

import glob
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone

BRT = timezone(timedelta(hours=-3))
INTERVALO = timedelta(minutes=5)
RAMO = os.environ.get("STATUS_RAMO", "painel")
ARQUIVO = "escritorio_status.json"
JANELA_ERRO = timedelta(minutes=30)       # falha mais nova que isto = estado "erro"
TOLERANCIA = timedelta(minutes=15)        # horário passou há mais que isto sem início = "atrasado"
ROBO_OK, ROBO_PARADO = timedelta(minutes=15), timedelta(minutes=35)   # cron do robô: a cada 10 min
_mem = {"ultimo": None}

# Prefixo da linha de falha no log do plantão (despachante.main) → funcionário do painel.
# O que não tem funcionário próprio cai no Dante (o despachante).
FALHAS = [
    ("rodada falhou", "dante"), ("falhou:", None),  # "falhou:" sozinho = main() de execução avulsa
    ("leads que voltaram", "ofelia"), ("retomada", "ofelia"), ("encerramento de concluídos", "ofelia"),
    ("resgate", "fred"), ("follow-up de lead", "fred"), ("aviso de lead em dúvida", "fred"),
    ("fechador", "teodoro"), ("dados do contrato", "teodoro"),
    ("cadastro de processo novo", "dora"), ("analista", "hugo"),
    ("comprovantes", "cris"), ("asaas", "cris"), ("aviso de documento", "cris"),
    ("não contatar", "guido"), ("lista da LGPD", "guido"), ("alma", "amelia"),
    ("vigia da Annie repetindo", "annie_repete"),
    ("faxina das conversas", "fatima"), ("limpeza das tarefas", "fatima"), ("atribuição de conversa", "fatima"),
    ("pasta do cliente", "otavio"), ("ficha do cliente", "otavio"), ("análise da documentação", "otavio"),
    ("lista de documentos", "lista_docs"),
    ("vigia de reunião", "vitor"), ("reunião sem link", "vitor"),
    ("véspera de audiência", "vespera_aud"), ("alinhamento de audiência", "vespera_aud"),
    ("audiências designadas", "vespera_aud"),
    ("secretaria", "celeste"), ("GRAVAR pelo grupo", "celeste"), ("agenda do secretário", "celeste"),
    ("controladoria", "lourdes"),
    ("fase processual", "fase_proc"), ("detalhe dos andamentos", "fase_proc"),
    ("agenda do dia", "r_agenda"), ("vigia do fechador", "t_vigia_fechador"),
    ("mensagem única", "matinal"), ("porteiro", "ze"),
    ("andamento do cliente", "dante"), ("retorno mensal", "dante"), ("pauta da reunião", "dante"),
    ("competência das parcelas", "dante"), ("rede das pendências", "dante"),
    ("fila de agendamentos assinados", "dante"), ("batimento do banco", "dante"),
    ("etiqueta de tráfego", "dante"), ("status do escritório", "dante"),
]
# Sub-rotinas do plantão: (id, rótulo genérico, contínua?). Contínua = trabalha a cada rodada de 60 s.
PLANTAO = [
    ("dante", "Plantão do despachante", True), ("ofelia", "Oferta e confirmação de horários", True),
    ("fred", "Follow-up e resgate", True), ("teodoro", "Fechador do lead", True),
    ("dora", "Processo novo distribuído", True), ("hugo", "Analista de viabilidade", True),
    ("cris", "Comprovantes e documentos", True), ("guido", "Guarda de envios", True),
    ("amelia", "Alma da Annie", True), ("annie_repete", "Vigia da Annie repetindo", True),
    ("fatima", "Faxina", False), ("otavio", "Pasta do cliente", True), ("lista_docs", "Lista de documentos", True),
    ("vitor", "Vigia de reunião e link", True), ("vespera_aud", "Audiências", True),
    ("celeste", "Secretaria de comandos", True), ("lourdes", "Controladoria", False),
    ("fase_proc", "Fase processual", True), ("matinal", "Mensagem da manhã e do fim do dia", False),
    ("ze", "Porteiro do sinal", True), ("t_vigia_fechador", "Vigia do fechador", False),
]
# Rotinas do cron (vps/crontab-rotinas.txt), horários de Belém. dias: 0 = segunda (datetime.weekday()).
UTEIS, TODOS = {0, 1, 2, 3, 4}, {0, 1, 2, 3, 4, 5, 6}
ROTINAS = {
    "contatos-zaia": ("contatos_2h", "Contatos da Za.Ia a cada 2 h", [(UTEIS, h, 0) for h in (8, 10, 12, 14, 16, 18, 20)]),
    "painel-easyjur": ("paco", "Painel de Gestão", [(TODOS, 6, 40), (TODOS, 19, 55)]),
    "conversas-dia": ("paco", "Conversas do dia", [(TODOS, 19, 0)]),
    "painel-andamentos": ("paco", "Movimentações do Painel", [(TODOS, 1, 10)]),
    "story-do-dia": ("estela", "Story do dia", [(UTEIS, 7, 30), ({5, 6}, 9, 0)]),
    "copia-zaia": ("sancho", "Cópia da Za.Ia", [(TODOS, 3, 10)]),
    "lembrete-cronometro": ("benedito", "Lembrete do cronômetro", [(UTEIS, 18, 0)]),
    "recebimentos": ("parcela", "Parcelas do mês", [(TODOS, 8, 0, 7)]),
    "funil-semanal": ("funil_semanal", "Funil da semana", [({4}, 17, 30)]),
}
GRAVIDADE = {"erro": 5, "parado": 4, "atrasado": 3, "trabalhando": 2, "ok": 1}
RE_PLANTAO = re.compile(r"^\[(\d\d)/(\d\d) (\d\d):(\d\d):(\d\d)\] (.*)$")
RE_ROTINA = re.compile(r"^(\S+) \[([\w-]+)\] (início|fim \(código (\d+)\))")


def _pasta_estado():
    return os.environ.get("ESTADO_DIR") or (os.path.expanduser("~/despachante/estado")
                                            if os.environ.get("PLANTAO_LOCAL") == "vps" else "")


def ligado():
    if os.environ.get("STATUS_ESCRITORIO", "1").strip() == "0":
        return False
    p = _pasta_estado()
    return not (p and os.path.exists(os.path.join(p, "status_escritorio_desligado")))


def _iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if dt else None


def _hhmm(dt):
    return dt.astimezone(BRT).strftime("%H:%M")


def _quando(dt, agora):
    """'às 14:05' (hoje) ou 'em 13/12 às 14:05' — sempre hora de Belém."""
    d = dt.astimezone(BRT)
    return f"às {d:%H:%M}" if d.date() == agora.astimezone(BRT).date() else f"em {d:%d/%m} às {d:%H:%M}"


def _arquivos(pasta, prefixo, agora):
    """Logs de hoje e de ontem (hora de Belém), do mais velho para o mais novo."""
    hoje = agora.astimezone(BRT).date()
    saida = []
    for d in (hoje - timedelta(days=1), hoje):
        arq = os.path.join(pasta, f"{prefixo}-{d.isoformat()}.log")
        if os.path.exists(arq):
            saida.append((d, arq))
    return saida


def ler_plantao(pasta, agora):
    """Do log do plantão só tira horários: falhas por funcionário, pausas da trava e o secretário com IA."""
    falhas, trava, secretario = {}, [], {"no_ar": None, "falhas": []}
    for dia, arq in _arquivos(pasta, "plantao", agora):
        try:
            f = open(arq, encoding="utf-8", errors="replace")
        except OSError:
            continue
        with f:
            for linha in f:
                if "falhou" not in linha and "trava:" not in linha and "secretario_ia:" not in linha:
                    continue
                m = RE_PLANTAO.match(linha.rstrip("\n"))
                if not m:
                    continue
                dd, mm, hh, mi, ss, msg = m.groups()
                ano = dia.year - (1 if (dia.month == 1 and mm == "12") else 0)
                try:
                    quando = datetime(ano, int(mm), int(dd), int(hh), int(mi), int(ss), tzinfo=BRT)
                except ValueError:
                    continue
                if msg.startswith("secretario_ia:"):
                    corpo = msg[len("secretario_ia:"):].strip()
                    if corpo.startswith("no ar"):
                        secretario["no_ar"] = quando
                    elif "falhou" in corpo:
                        secretario["falhas"].append(quando)
                    continue
                if msg.startswith("trava:"):
                    if "em pausa" in msg:
                        trava.append((quando, "pausa"))
                    elif "voltou" in msg:
                        trava.append((quando, "voltou"))
                    continue
                for prefixo, quem in FALHAS:
                    if msg.startswith(prefixo) and "falhou" in msg:
                        falhas.setdefault(quem or "dante", []).append(quando)
                        break
    return falhas, trava, secretario


def ler_rotinas(pasta, agora):
    """{NOME: {"inicio": dt, "fim": dt, "codigo": int}} com a última execução de cada rotina do cron."""
    saida = {}
    for _, arq in _arquivos(pasta, "rotinas", agora):
        try:
            f = open(arq, encoding="utf-8", errors="replace")
        except OSError:
            continue
        with f:
            for linha in f:
                m = RE_ROTINA.match(linha.strip())
                if not m:
                    continue
                try:
                    quando = datetime.fromisoformat(m.group(1))
                except ValueError:
                    continue
                if quando.tzinfo is None:
                    quando = quando.replace(tzinfo=timezone.utc)
                r = saida.setdefault(m.group(2), {"inicio": None, "fim": None, "codigo": None})
                if m.group(3) == "início":
                    r["inicio"] = quando
                else:
                    r["fim"], r["codigo"] = quando, int(m.group(4))
    return saida


def ultimo_horario(agendas, agora):
    """Último horário previsto (antes de agora) nas últimas 26 h, ou None."""
    a = agora.astimezone(BRT)
    melhor = None
    for item in agendas:
        dias, h, mi = item[0], item[1], item[2]
        ate_dia = item[3] if len(item) > 3 else 31
        for volta in range(2):
            d = (a - timedelta(days=volta)).date()
            t = datetime(d.year, d.month, d.day, h, mi, tzinfo=BRT)
            if t > a or a - t > timedelta(hours=26) or d.weekday() not in dias or d.day > ate_dia:
                continue
            if melhor is None or t > melhor:
                melhor = t
    return melhor


def estado_rotina(nome, r, agora):
    _, _, agendas = ROTINAS[nome]
    previsto = ultimo_horario(agendas, agora)
    r = r or {"inicio": None, "fim": None, "codigo": None}
    ini, fim, cod = r["inicio"], r["fim"], r["codigo"]
    if ini and (not fim or fim < ini):
        return "trabalhando", ini, f"rodando desde {_hhmm(ini)}"
    rodou_no_horario = ini and previsto and ini >= previsto - timedelta(minutes=2)
    if previsto and not rodou_no_horario and agora - previsto > TOLERANCIA:
        return "atrasado", previsto, f"deveria ter rodado {_quando(previsto, agora)} e não há registro"
    if fim and cod:
        return "erro", fim, f"última execução {_quando(fim, agora)} terminou com erro (código {cod})"
    if fim:
        return "ok", fim, f"última execução {_quando(fim, agora)}, sem erro"
    return "ok", None, "nenhuma execução nas últimas 24 h (fora do horário)"


def _componente(cid, rotulo, estado, ultimo, frase):
    return {"id": cid, "rotulo": rotulo, "estado": estado, "ultimo": _iso(ultimo), "frase": frase[:140]}


def _juntar(lista):
    """Vários itens com o mesmo id (ex.: Paco tem 3 rotinas): fica o pior estado, com as frases juntas."""
    por_id = {}
    for c in lista:
        atual = por_id.get(c["id"])
        if not atual:
            por_id[c["id"]] = dict(c)
            continue
        if GRAVIDADE[c["estado"]] > GRAVIDADE[atual["estado"]]:
            atual["estado"] = c["estado"]
        if c["ultimo"] and (not atual["ultimo"] or c["ultimo"] > atual["ultimo"]):
            atual["ultimo"] = c["ultimo"]
        atual["frase"] = (atual["frase"] + " · " + c["frase"])[:280]
        atual["rotulo"] = atual["rotulo"] if c["rotulo"] in atual["rotulo"] else atual["rotulo"] + " + " + c["rotulo"]
    return list(por_id.values())


def montar(agora=None, pasta_logs=None, pasta_estado=None, robo_status=None, secretario_vivo=None):
    agora = (agora or datetime.now(timezone.utc)).astimezone(timezone.utc)
    pasta_logs = pasta_logs or os.path.expanduser("~/despachante/logs")
    pasta_estado = pasta_estado if pasta_estado is not None else _pasta_estado()
    robo_status = robo_status or os.path.expanduser("~/actions-runner/robo-status.json")
    lista = []

    # 1) Sub-rotinas do plantão: estão vivas (este código roda dentro do plantão); falha recente = erro.
    falhas, trava, secretario = ler_plantao(pasta_logs, agora)
    pausa = trava[-1][0] if trava and trava[-1][1] == "pausa" else None
    for cid, rotulo, continua in PLANTAO:
        recentes = [t for t in falhas.get(cid, []) if agora - t <= JANELA_ERRO]
        hoje = [t for t in falhas.get(cid, []) if t.astimezone(BRT).date() == agora.astimezone(BRT).date()]
        if cid == "dante" and pausa and agora - pausa <= JANELA_ERRO:
            lista.append(_componente(cid, rotulo, "atrasado", pausa, "rodadas em pausa: o ponto do plantão não foi batido"))
        elif recentes:
            lista.append(_componente(cid, rotulo, "erro", recentes[-1], f"{len(recentes)} falha(s) nos últimos 30 min"))
        elif continua:
            extra = f"; última falha hoje {_quando(hoje[-1], agora)}" if hoje else ""
            lista.append(_componente(cid, rotulo, "trabalhando", agora, "de plantão, confere a cada 60 s" + extra))
        else:
            extra = f"; última falha hoje {_quando(hoje[-1], agora)}" if hoje else ", sem falha hoje"
            lista.append(_componente(cid, rotulo, "ok", agora, "pronta no plantão, trabalha no horário dela" + extra))

    # 2) Secretário com IA (linha própria dentro do plantão).
    if secretario_vivo is None and "secretario_ia" in sys.modules:
        t = getattr(sys.modules["secretario_ia"], "_estado", {}).get("thread")
        secretario_vivo = bool(t and t.is_alive())
    rec = [t for t in secretario["falhas"] if agora - t <= JANELA_ERRO]
    if rec:
        lista.append(_componente("sec_ia", "Secretário com IA", "erro", rec[-1], f"{len(rec)} falha(s) nos últimos 30 min"))
    elif secretario_vivo:
        lista.append(_componente("sec_ia", "Secretário com IA", "trabalhando", agora, "no ar, olha os privados a cada poucos segundos"))
    elif secretario_vivo is False:
        lista.append(_componente("sec_ia", "Secretário com IA", "parado", secretario["no_ar"], "a linha do secretário não está no ar"))

    # 3) Rotinas do cron.
    execucoes = ler_rotinas(pasta_logs, agora)
    for nome, (cid, rotulo, _) in ROTINAS.items():
        estado, quando, frase = estado_rotina(nome, execucoes.get(nome), agora)
        lista.append(_componente(cid, rotulo, estado, quando, frase))

    # 4) Robô do EasyJur (cron do VPS a cada 10 min) e Revalidador.
    try:
        with open(robo_status, encoding="utf-8") as f:
            st = json.load(f)
    except (OSError, ValueError):
        st = None
    if st is not None:
        ponto = None
        try:
            ponto = datetime.fromisoformat(st.get("ponto", ""))
            ponto = ponto if ponto.tzinfo else ponto.replace(tzinfo=timezone.utc)
        except ValueError:
            pass
        tela = {"ok": "tela liberada", "bloqueada": "tela barrada, só API", "sem_login": "tela sem login, só API"}.get(
            st.get("tela"), "tela não testada")
        if not ponto:
            lista.append(_componente("jurandir", "Robô do EasyJur", "parado", None, "sem ponto de vida registrado"))
        elif agora - ponto <= ROBO_OK:
            lista.append(_componente("jurandir", "Robô do EasyJur", "trabalhando", ponto, f"ponto {_quando(ponto, agora)} · {tela}"))
        elif agora - ponto <= ROBO_PARADO:
            lista.append(_componente("jurandir", "Robô do EasyJur", "atrasado", ponto, f"último ponto {_quando(ponto, agora)} (esperado a cada 10 min)"))
        else:
            lista.append(_componente("jurandir", "Robô do EasyJur", "parado", ponto, f"sem ponto desde {_quando(ponto, agora)}"))
        hoje = agora.astimezone(BRT).date().isoformat()
        rev = st.get("revalidar_dia")
        if rev == hoje:
            lista.append(_componente("reinaldo", "Revalidador do financeiro", "ok", None, "conferência de hoje feita"))
        elif agora.astimezone(BRT).hour * 60 + agora.astimezone(BRT).minute >= 7 * 60 + 5:
            lista.append(_componente("reinaldo", "Revalidador do financeiro", "atrasado", None,
                                     "deveria ter rodado às 06:35 e não há registro de hoje"))
        else:
            lista.append(_componente("reinaldo", "Revalidador do financeiro", "ok", None, "próxima às 06:35"))

    # 5) Agenda do dia (sai uma vez por dia útil, 8h às 11h).
    if pasta_estado:
        a = agora.astimezone(BRT)
        try:
            with open(os.path.join(pasta_estado, "agenda_dia.json"), encoding="utf-8") as f:
                dia = json.load(f).get("dia")
        except (OSError, ValueError):
            dia = None
        recentes = [t for t in falhas.get("r_agenda", []) if agora - t <= JANELA_ERRO]
        if recentes:
            pass  # a falha já aparece abaixo, no lugar certo
        elif dia == a.date().isoformat():
            lista.append(_componente("r_agenda", "Agenda do dia", "ok", None, "a agenda de hoje já saiu"))
        elif a.weekday() < 5 and a.hour * 60 + a.minute >= 8 * 60 + 15:
            lista.append(_componente("r_agenda", "Agenda do dia", "atrasado", None,
                                     "deveria ter saído às 08:00 e não há registro de hoje"))
        else:
            lista.append(_componente("r_agenda", "Agenda do dia", "ok", None, "próxima no dia útil, às 08:00"))
        if recentes:
            lista.append(_componente("r_agenda", "Agenda do dia", "erro", recentes[-1], f"{len(recentes)} falha(s) nos últimos 30 min"))

    componentes = _juntar(lista)
    contagem = {k: 0 for k in GRAVIDADE}
    for c in componentes:
        contagem[c["estado"]] += 1
    return {"versao": 1, "gerado_em": _iso(agora), "fonte": "vps", "intervalo_min": int(INTERVALO.total_seconds() // 60),
            "contagem": contagem, "componentes": componentes}


# Trava de privacidade: o ramo é público. Se algo parecer dado pessoal ou segredo, nada é gravado.
PROIBIDO = [re.compile(p) for p in (r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b", r"\b\d{7}-?\d{2}\.?\d{4}\.?\d\.?\d{2}\.?\d{4}\b",
                                    r"\+?\d{10,13}", r"\(?\d{2}\)?\s?9?\d{4}[-\s]\d{4}", r"@[\w-]+\.", r"trig_\w+", r"R\$", r"(?i)token|senha|password")]


def seguro(texto):
    return not any(rx.search(texto) for rx in PROIBIDO)


def _gravar_padrao(conteudo):
    import git_ramo
    if not git_ramo.disponivel():
        return False
    return git_ramo.gravar(RAMO, ARQUIVO, conteudo, "status do escritório", historico=False)


def _arq_ultimo():
    p = _pasta_estado()
    return os.path.join(p, "status_escritorio_ultimo.txt") if p else ""


def _ler_ultimo():
    """14/12: o plantão reinicia o Python a cada volta; o intervalo de 5 min fica num arquivo, não só na memória."""
    try:
        with open(_arq_ultimo(), encoding="utf-8") as f:
            return datetime.fromisoformat(f.read().strip())
    except (OSError, ValueError):
        return None


def _guardar_ultimo(agora):
    if _arq_ultimo():
        try:
            with open(_arq_ultimo(), "w", encoding="utf-8") as f:
                f.write(agora.isoformat())
        except OSError:
            pass


def rodada(agora=None, log=print, gravar=None, **kw):
    """Chamada a cada rodada do plantão; trabalha no máximo a cada 5 min. Devolve o dicionário gravado (ou None)."""
    agora = (agora or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if not ligado():
        return None
    ultimo = _mem["ultimo"] or _ler_ultimo()
    if ultimo and agora - ultimo < INTERVALO:
        return None
    _mem["ultimo"] = agora
    _guardar_ultimo(agora)
    status = montar(agora, **kw)
    conteudo = json.dumps(status, ensure_ascii=False, indent=1) + "\n"
    if not seguro(conteudo):
        log("status do escritório: conteúdo barrado pela trava de privacidade, nada gravado")
        return None
    ok = (gravar or _gravar_padrao)(conteudo)
    c = status["contagem"]
    log(f"status do escritório: {len(status['componentes'])} componentes · {c['erro']} com erro · "
        f"{c['atrasado']} atrasados · {c['parado']} parados" + ("" if ok else " (não gravado: sem chave do ramo)"))
    return status
