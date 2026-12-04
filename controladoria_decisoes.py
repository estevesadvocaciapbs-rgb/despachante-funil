"""Base de decisões da controladoria (pedido do Dr. Lucas em 03/12/2026). Sem IA.

Por cerca de 6 meses as advogadas continuam aprovando cada sugestão do resumo das 7h30 (linha ⚙️), e cada reação
vira um registro. Com essa base, depois, se montam as palavras-chave publicação → workflow e a controladoria
automática.

1. REGISTRO: o secretaria.py anota uma linha por decisão no momento em que executa o comando (OK, OK n <workflow>,
   PRAZO, TAREFA, LIDA, MANTER). Reações: aceitou · trocou · prazo_manual · divergencia · so_ciencia · lida ·
   manter · tarefa.
2. ONDE FICA: ramo "sinal" do repositório (o mesmo meio do porteiro; funciona no VPS pela chave de implantação e na
   reserva do GitHub pelo GH_TOKEN), um arquivo por mês: controladoria_decisoes_AAAA-MM.jsonl, uma linha JSON por
   decisão. O ramo é PÚBLICO: o registro leva só códigos internos (código da publicação, id do andamento, id do
   processo no EasyJur, id do workflow), datas e a reação. NUNCA nome, CPF, número CNJ, telefone nem texto da
   publicação; o texto se busca depois pelo código da publicação no EasyJur. Cópia privada no Supabase (tabela
   eventos, tipo "controladoria_decisao") quando o banco estiver ligado.
   Se a gravação falhar, as linhas ficam na memória do plantão e vão na rodada seguinte.
3. RELATÓRIO MENSAL ao privado do Dr. Lucas, dia 1 a partir das 9h (Belém), uma vez: por workflow sugerido,
   quantas sugestões, % aceitas sem troca, para qual foi trocado, quantas viraram prazo manual, divergências de
   data fatal e os candidatos a automático (≥ 20 decisões e ≥ 95% de aceite). Sem decisões no mês, não envia.
"""
import base64
import json
import re
import urllib.error
from collections import Counter, OrderedDict
from datetime import datetime, timedelta, timezone

BRT = timezone(timedelta(hours=-3))
RAMO = "sinal"
PREFIXO = "controladoria_decisoes_"
LUCAS_TEL = "5524992432455"
MARCA = "📊 *Controladoria · decisões"
HORA_RELATORIO = 9
MIN_DECISOES = 20
MIN_ACEITE = 0.95
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
         "novembro", "dezembro"]
REACOES = ("aceitou", "trocou", "prazo_manual", "divergencia", "so_ciencia", "lida", "manter", "tarefa")
CAMPOS = ("em", "adv", "resumo", "item", "tipo", "cod_pub", "andamento", "id_processo", "sugerido", "sugerido_nome",
          "reacao", "escolhido", "resultado", "fatal", "interno", "fatal_easyjur", "interno_easyjur", "dif_fatal_dias",
          "canal")   # "easyjur" (04/12): tratada direto no EasyJur, sem resposta pelo WhatsApp (controladoria_alertas)
RE_CNJ = re.compile(r"\d{7}-?\d{2}\.?\d{4}\.?\d\.?\d{2}\.?\d{4}")

_pendentes = []          # registros ainda não gravados no ramo
_estado = {"mes": None}  # relatório mensal: uma tentativa por plantão e por mês


def _log(msg):
    print(f"[{datetime.now(BRT):%d/%m %H:%M:%S}] controladoria (decisões): {msg}", flush=True)


def _nome_wf(nome):
    """Nome do workflow (vem da tabela aprovada, ex.: 'RECURSO ORDINARIO - 8 dias uteis'), sem números longos."""
    nome = re.sub(r"\d{5,}", "", str(nome or ""))
    return re.sub(r"[^\w .,()/+-]", "", nome).strip()[:60]


def _iso(d):
    return d.isoformat() if hasattr(d, "isoformat") else (str(d)[:10] if d else None)


def registro(adv, num, it, reacao, agora, resumo_em=None, **extra):
    """Monta o registro de uma decisão. Só códigos internos, datas e a reação (repositório público)."""
    assert reacao in REACOES, reacao
    tipo, ref = it["ref"]
    wf = it.get("workflow")
    r = {"em": agora.astimezone(BRT).isoformat(timespec="minutes"), "adv": adv["chave"],
         "resumo": resumo_em.astimezone(BRT).date().isoformat() if resumo_em else None,
         "item": num, "tipo": tipo,
         "cod_pub": ref if tipo == "P" else None,
         "andamento": ref if tipo == "A" else None,   # tipo E (só no PJe) tem o número CNJ no 🔖: não vai
         "sugerido": wf[0] if wf else (it.get("sugestao") or "nenhum"),
         "sugerido_nome": _nome_wf(wf[1]) if wf else None,
         "reacao": reacao}
    for k, v in extra.items():
        if k in CAMPOS and v not in (None, ""):
            r[k] = _iso(v) if k in ("fatal", "interno", "fatal_easyjur", "interno_easyjur") else v
    return {k: r[k] for k in CAMPOS if r.get(k) not in (None, "")}


def seguro(reg):
    """Confere que o registro só tem campos conhecidos e nenhum número CNJ (trava do repositório público)."""
    return set(reg) <= set(CAMPOS) and not RE_CNJ.search(json.dumps(reg, ensure_ascii=False))


def anotar(regs, log=_log):
    """Põe os registros na fila de gravação (e a cópia privada no Supabase, se ligado)."""
    for reg in regs:
        if not seguro(reg):
            log("registro recusado pela trava de privacidade")
            continue
        _pendentes.append(reg)
        try:
            import banco
            banco.evento_seguro("controladoria_decisao", reg, log)
        except Exception:
            pass


def arquivo(mes):
    return f"{PREFIXO}{mes}.jsonl"


def ler_ramo(nome):
    """Conteúdo do arquivo no ramo sinal ('' se não existe). Erro de leitura sobe (para não sobrescrever)."""
    import porteiro
    try:
        r = porteiro._github("GET", f"contents/{nome}?ref={RAMO}")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return ""
        raise
    if "content" not in r or r.get("encoding") == "none":
        raise RuntimeError("arquivo grande demais para a API de conteúdo")
    return base64.b64decode(r["content"]).decode("utf-8")


def gravar_pendentes(ler=None, gravar=None, log=_log):
    """Acrescenta as decisões da fila ao arquivo do mês no ramo sinal. Devolve quantas gravou."""
    if not _pendentes:
        return 0
    import porteiro
    ler = ler or ler_ramo
    gravar = gravar or (lambda nome, conteudo, msg: porteiro.gravar_no_ramo(nome, conteudo, msg))
    por_mes = OrderedDict()
    for reg in _pendentes:
        por_mes.setdefault(reg["em"][:7], []).append(reg)
    gravados = 0
    for mes, regs in por_mes.items():
        try:
            atual = ler(arquivo(mes))
        except Exception as erro:
            log(f"não li o arquivo de {mes} ({type(erro).__name__}); tento na próxima rodada")
            continue
        if atual and not atual.endswith("\n"):
            atual += "\n"
        novo = atual + "".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n" for r in regs)
        if gravar(arquivo(mes), novo, f"controladoria: {len(regs)} decisão(ões) registrada(s)"):
            for r in regs:
                _pendentes.remove(r)
            gravados += len(regs)
    if gravados:
        log(f"{gravados} decisão(ões) gravada(s) no ramo {RAMO}")
    return gravados


def ler_mes(mes, ler=None):
    texto = (ler or ler_ramo)(arquivo(mes)) or ""
    regs = []
    for linha in texto.splitlines():
        try:
            regs.append(json.loads(linha))
        except ValueError:
            continue
    return regs


# ---------------------------------------------------------------- relatório mensal
def _chave(r):
    return r.get("cod_pub") or r.get("andamento") or f"{r.get('adv')}|{r.get('resumo')}|{r.get('item')}"


def classificar(regs):
    """Uma situação final por publicação (várias reações sobre o mesmo item contam uma vez)."""
    grupos = OrderedDict()
    for r in sorted(regs, key=lambda x: x.get("em", "")):
        grupos.setdefault(_chave(r), []).append(r)
    saida = []
    for rs in grupos.values():
        reacoes = [r["reacao"] for r in rs]
        sug = rs[0].get("sugerido", "nenhum")
        div = [r for r in rs if r["reacao"] == "divergencia"]
        troca = [r for r in rs if r["reacao"] == "trocou"]
        if div:
            final = "divergencia"
        elif troca:
            final = "trocou"
        elif "prazo_manual" in reacoes:
            final = "prazo_manual"
        elif "aceitou" in reacoes or "so_ciencia" in reacoes:
            final = "aceitou"
        elif "tarefa" in reacoes:
            final = "tarefa"
        elif "lida" in reacoes:
            final = "lida"
        else:
            final = "manter"
        aceito = (final == "aceitou") or (sug == "sem_workflow" and final == "prazo_manual")
        saida.append({"sugerido": sug, "nome": next((r.get("sugerido_nome") for r in rs if r.get("sugerido_nome")), ""),
                      "final": final, "aceito": aceito, "adv": rs[0].get("adv"),
                      "escolhido": troca[-1].get("escolhido") if troca else None,
                      "fatal_diferente": any(r.get("dif_fatal_dias") for r in div),
                      "prazo_manual": "prazo_manual" in reacoes, "decisoes": len(rs)})
    return saida


def estatisticas(regs):
    por = OrderedDict()
    for c in classificar(regs):
        e = por.setdefault(c["sugerido"], {"nome": c["nome"], "n": 0, "aceitas": 0, "trocas": Counter(),
                                           "prazo_manual": 0, "divergencias": 0, "fatal_diferente": 0,
                                           "so_lida": 0, "tarefa": 0, "mantidas": 0})
        e["nome"] = e["nome"] or c["nome"]
        e["n"] += 1
        e["aceitas"] += c["aceito"]
        if c["escolhido"]:
            e["trocas"][c["escolhido"]] += 1
        e["prazo_manual"] += c["prazo_manual"]
        e["divergencias"] += c["final"] == "divergencia"
        e["fatal_diferente"] += c["fatal_diferente"]
        e["so_lida"] += c["final"] == "lida"
        e["tarefa"] += c["final"] == "tarefa"
        e["mantidas"] += c["final"] == "manter"
    return por


def _rotulo(sug, nome):
    """Nome do prazo em português (sem o número do workflow, 04/12)."""
    if sug == "so_ciencia":
        return "Só ciência"
    if sug == "sem_workflow":
        return "Sem prazo sugerido"
    if sug == "nenhum":
        return "Sem sugestão no resumo"
    try:
        import secretaria
        return secretaria.WORKFLOWS.get(int(sug)) or (nome or f"workflow {sug}").capitalize()
    except (ValueError, TypeError, ImportError):
        return (nome or str(sug)).capitalize()


def _vezes(n, um, varios):
    return f"{n} {um if n == 1 else varios}"


def candidatos(por):
    return [(s, e) for s, e in por.items() if s not in ("sem_workflow", "nenhum")
            and e["n"] >= MIN_DECISOES and e["aceitas"] / e["n"] >= MIN_ACEITE]


def mensagem(mes, regs):
    """Texto do relatório (None se não houver decisões). Só contagens e nomes de prazo, em frases."""
    if not regs:
        return None
    por = estatisticas(regs)
    ano, m = mes.split("-")
    pubs = sum(e["n"] for e in por.values())
    advs = Counter(c["adv"] for c in classificar(regs))
    quem = " · ".join(f"{'Dr.' if a == 'lucas' else 'Dra.'} {a.capitalize()} {n}" for a, n in advs.most_common())
    linhas = [f"{MARCA} de {MESES[int(m) - 1]}/{ano}* ({m}/{ano})",
              f"Dr. Lucas, em {MESES[int(m) - 1]} as respostas aos prazos sugeridos foram estas: "
              f"{_vezes(pubs, 'publicação decidida', 'publicações decididas')} em "
              f"{_vezes(len(regs), 'resposta', 'respostas')} ({quem}).", "", "*Por prazo sugerido:*"]
    for sug, e in sorted(por.items(), key=lambda x: -x[1]["n"]):
        pct = round(100 * e["aceitas"] / e["n"])
        partes = [f"{_vezes(e['n'], 'vez', 'vezes')}, {pct}% aceito como veio"]
        if e["trocas"]:
            partes.append("trocado por " + ", ".join(f"{_rotulo(w, '').lower()} ({_vezes(n, 'vez', 'vezes')})"
                                                     for w, n in e["trocas"].most_common()))
        if e["prazo_manual"]:
            partes.append(f"{_vezes(e['prazo_manual'], 'lançado com datas à mão', 'lançados com datas à mão')}")
        if e["divergencias"]:
            partes.append(f"data corrigida {_vezes(e['divergencias'], 'vez', 'vezes')}"
                          + (f" ({e['fatal_diferente']} com fatal diferente)" if e["fatal_diferente"] else ""))
        outras = [f"{t} {e[k]}" for k, t in (("so_lida", "só lida"), ("tarefa", "virou tarefa"),
                                              ("mantidas", "mantida")) if e[k]]
        if outras:
            partes.append(", ".join(outras))
        linhas.append(f"• *{_rotulo(sug, e['nome'])}*: " + "; ".join(partes) + ".")
    pelo_ej = len({_chave(r) for r in regs if r.get("canal") == "easyjur"})
    if pelo_ej:
        linhas.append(f"_Destas, {_vezes(pelo_ej, 'foi tratada', 'foram tratadas')} direto no EasyJur, sem resposta "
                      f"pelo WhatsApp._")
    cand = candidatos(por)
    linhas.append("")
    # Decisão do Dr. Lucas (04/12/2026): a controladoria só lança prazo sozinha para a advogada que pedir
    # expressamente. Este relatório só INFORMA os candidatos: nada aqui (tempo, volume ou aceite) liga automação.
    if cand:
        linhas.append("🤖 *Prazos com aceite alto:* " + "; ".join(
            f"{_rotulo(s, e['nome']).lower()} ({e['n']} decisões, {round(100 * e['aceitas'] / e['n'])}% aceitas)"
            for s, e in cand) + ". Só informo: o cadastro sozinho só liga para a advogada que pedir expressamente.")
    else:
        linhas.append(f"🤖 Ainda nenhum prazo com aceite alto: para isso, precisa de pelo menos "
                      f"{MIN_DECISOES} decisões e {round(MIN_ACEITE * 100)}% de aceite.")
    return "\n".join(linhas)


def mes_anterior(local):
    primeiro = local.date().replace(day=1)
    return f"{primeiro - timedelta(days=1):%Y-%m}"


def ja_enviado(zaia, mes):
    from secretaria import sem_assinatura
    conv = (zaia.chamar("buscar_conversa_por_telefone", telefone=LUCAS_TEL) or {}).get("conversa")
    if not conv:
        return False
    msgs = (zaia.chamar("ler_conversa", conversaId=conv["id"]) or {}).get("messages", [])
    ano, m = mes.split("-")
    return any(sem_assinatura(x.get("content")).startswith(MARCA) and f"({m}/{ano})" in (x.get("content") or "")
               for x in msgs if x.get("sender") != "CONTACT")


def rodada(zaia, agora=None, contagem=None, enviar=True, ler=None):
    """Chamada pelo plantão a cada minuto. Grava a fila e, no dia 1 a partir das 9h, manda o relatório do mês."""
    agora = agora or datetime.now(timezone.utc)
    contagem = contagem if contagem is not None else {}
    gravar_pendentes()
    local = agora.astimezone(BRT)
    mes = mes_anterior(local)
    if local.day != 1 or local.hour < HORA_RELATORIO or _estado["mes"] == mes:
        return None
    _estado["mes"] = mes   # uma tentativa por plantão e por mês, mesmo se falhar
    regs = ler_mes(mes, ler)
    texto = mensagem(mes, regs)
    contagem["controladoria_decisoes_mes"] = len(regs)
    if not texto:
        _log(f"sem decisões em {mes}: sem relatório")
        return None
    if not enviar or ja_enviado(zaia, mes):
        return texto
    zaia.chamar("enviar_mensagem", assinatura="ia", numero=LUCAS_TEL, texto=texto)
    _log(f"relatório de {mes} enviado ao Dr. Lucas ({len(regs)} decisões)")
    return texto
