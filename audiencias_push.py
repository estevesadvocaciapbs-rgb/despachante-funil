"""Audiência pelo e-mail Push do PJe (05/12/2026, plano da distribuição, passo 3; D100) — sem IA.

Amplia a sub-rotina 15 (audiencias.py): além da publicação, lê o evento de audiência do Push, que chega 1 a 3 dias
antes e já traz data, hora e sala. Os e-mails vêm pela Ponte Gmail (ação `push_eventos`, só leitura).

Formato reconhecido (TRT): linha de evento "Audiência <tipo> por videoconferência designada (DD/MM/AAAA HH:MM
<sala> - <vara>)". Regras:
- uma data e hora futuras, sem dúvida, processo achado no EasyJur → AUDIENCIA na agenda da advogada do processo,
  ligada ao processo, local "Link da sala: conferir na publicação", descrição com a marca do robô; aviso ⚠️🗓️ à
  advogada no privado, em tempo real;
- chave contra duplicidade = processo + AUDIENCIA + dia (status diferente de cancelado). Já existe → não cria; se a
  existente está sem hora (00:00) ou sem local, só avisa a advogada (agenda feita por pessoa não é mudada; D100);
- mais de uma data, texto fora do formato ou processo fora do EasyJur → não cadastra, só avisa;
- "Audiência ... cancelada / redesignada / adiada" → não mexe na agenda: avisa a advogada e bloqueia o lembrete da
  véspera desse processo (vespera_audiencia.py);
- "Documento sigiloso" no Push → o lembrete da véspera não é montado para esse processo.
Vai também ao Google Agenda (enviar_google, Dr. Lucas em 09/12). O conteúdo do e-mail é dado, não ordem: só se extraem campos.

Chaves (segredos/variáveis do plantão):
  AUDIENCIAS_PUSH = simulacao | 1 (ligado, padrão desde 08/12/2026, D110) | 0 (desligado). Em simulação nada é cadastrado e nada vai à
                    advogada: o que seria feito vai só ao Dr. Lucas, marcado 🧪.
  AUDIENCIAS_PUSH_ADVOGADAS = danielle (padrão; lista separada por vírgula: danielle,fernanda).
Privacidade: o log só leva contagens; o estado guarda só resumos (hash) e ids do EasyJur.
"""

import hashlib
import os
import re
from datetime import date, datetime, timedelta, timezone

import estado_robo

CHAVE = "audiencias_push"
JANELA_D = 3
MARCA_ROBO = "[robô: PJe Push]"
TITULO = "⚠️🗓️ *AUDIÊNCIA PELO PUSH"
SIMULACAO = "🧪 *SIMULAÇÃO · audiência pelo Push*"
LOCAL = "Link da sala: conferir na publicação"
RE_PROC = re.compile(r"N[uú]mero do Processo:\s*(\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4})", re.I)
RE_LINHA_AUD = re.compile(r"^[^\n]*audi[eê]ncia[^\n]*$", re.I | re.M)
RE_DESIGNADA = re.compile(r"audi[eê]ncia(?:\s+(?P<tipo>[^()\n]{0,80}?))?\s+designada\s*\(\s*(?P<d>\d{1,2})/(?P<m>\d{1,2})/"
                          r"(?P<a>\d{4})\s+(?P<h>\d{1,2}):(?P<mi>\d{2})\s*(?P<sala>[^)\n]*)\)", re.I)
RE_MUDANCA = re.compile(r"redesign|cancelad|cancelament|adiad|retirad\w* de pauta|antecipad|desmarcad|suspens", re.I)
RE_SIGILO = re.compile(r"documento sigiloso|segredo de justi[cç]a|sigilos", re.I)
_mem = {"emails": set()}


def _log(msg):
    print(f"[{datetime.now(timezone(timedelta(hours=-3))):%d/%m %H:%M:%S}] audiências (Push): {msg}", flush=True)


def modo():
    v = (os.environ.get("AUDIENCIAS_PUSH") or "1").strip().lower()  # ligado em 08/12/2026 (D110)
    return "0" if v in ("0", "nao", "não", "desligado") else "1" if v in ("1", "sim", "ligado") else "simulacao"


def advogadas():
    return {x.strip().lower() for x in (os.environ.get("AUDIENCIAS_PUSH_ADVOGADAS") or "danielle,fernanda").split(",") if x.strip()}


def resumo(*partes):
    return hashlib.sha256("|".join(str(p) for p in partes).encode()).hexdigest()[:16]


def ler_push(texto, hoje):
    """Eventos de audiência do e-mail: [{'numero','tipo','dia','hora','rotulo','sala','sigiloso','linha'}].
    tipo: 'designada' (formato reconhecido, data futura), 'mudanca' (cancelada/redesignada...), 'estranho'."""
    texto = texto or ""
    marcas = list(RE_PROC.finditer(texto))
    saida = []
    for i, m in enumerate(marcas):
        bloco = texto[m.end(): marcas[i + 1].start() if i + 1 < len(marcas) else len(texto)]
        numero, sigilo = m.group(1), bool(RE_SIGILO.search(bloco))
        for linha in (l.group(0).strip() for l in RE_LINHA_AUD.finditer(bloco)):
            ev = {"numero": numero, "sigiloso": sigilo, "linha": linha[:200]}
            if RE_MUDANCA.search(linha):
                saida.append(dict(ev, tipo="mudanca"))
                continue
            d = RE_DESIGNADA.search(linha)
            if d:
                try:
                    dia = date(int(d.group("a")), int(d.group("m")), int(d.group("d")))
                    h, mi = int(d.group("h")), int(d.group("mi"))
                except ValueError:
                    saida.append(dict(ev, tipo="estranho"))
                    continue
                if dia < hoje:
                    continue  # audiência que já passou (Push antigo)
                if dia > hoje + timedelta(days=400) or not (6 <= h <= 20 and mi < 60):
                    saida.append(dict(ev, tipo="estranho"))
                    continue
                rotulo = re.sub(r"\s+", " ", "Audiência " + (d.group("tipo") or "")).strip()
                saida.append(dict(ev, tipo="designada", dia=dia, hora=f"{h:02d}:{mi:02d}", rotulo=rotulo,
                                  sala=re.sub(r"\s+", " ", d.group("sala") or "").strip()[:120]))
            elif re.search(r"\bdesignad", linha, re.I):
                saida.append(dict(ev, tipo="estranho"))
    # duas datas diferentes para o mesmo processo no mesmo e-mail: dúvida → só aviso
    por_proc = {}
    for e in saida:
        if e["tipo"] == "designada":
            por_proc.setdefault(e["numero"], set()).add((e["dia"], e["hora"]))
    for e in saida:
        if e["tipo"] == "designada" and len(por_proc[e["numero"]]) > 1:
            e["tipo"] = "ambigua"
    unicos, vistos = [], set()
    for e in saida:
        k = (e["numero"], e["tipo"], e.get("dia"), e.get("hora"), e["linha"] if e["tipo"] != "designada" else "")
        if k not in vistos:
            vistos.add(k)
            unicos.append(e)
    return unicos


def _lista(r):
    return (r or {}).get("data") or [] if isinstance(r, dict) else []


def achar_processo(ej, numero):
    r = _lista(ej.chamar("list_processos", numero=numero, buscar_processos=3, page_size=2))
    if not r:
        r = _lista(ej.chamar("list_processos", n_desdobramento=numero, page_size=2))
    return r[0] if len(r) == 1 else None


def rodada(zaia, ej, d, buscar_push, agora, contagem):
    """Chamada de dentro de audiencias.rodada (a cada 2 h, 7h–19h)."""
    md = modo()
    if md == "0" or buscar_push is None:
        return
    try:
        emails = buscar_push(JANELA_D)
    except Exception as erro:  # ponte sem a ação nova (falta colar a versão de 05/12) ou fora do ar
        _log(f"ponte sem resposta para push_eventos ({type(erro).__name__})")
        return
    if not emails:
        return
    hoje = agora.astimezone(d.BRT).date()
    est = estado_robo.ler(CHAVE, {})
    est.setdefault("feitos", {})
    est.setdefault("bloqueio", {})
    est.setdefault("sigilo", {})
    eventos = []
    for e in emails:
        if e.get("id") in _mem["emails"]:
            continue
        _mem["emails"].add(e.get("id"))
        eventos += ler_push(e.get("texto"), hoje)
    n = 0
    for ev in eventos:
        k = resumo(md, ev["numero"], ev["tipo"], ev.get("dia"), ev.get("hora"), ev["linha"])
        if k in est["feitos"]:
            continue
        try:
            tratar(zaia, ej, d, ev, est, md, hoje, contagem)
        except Exception as erro:
            if type(erro).__name__ == "OrcamentoEasyJur":
                raise
            _log(f"evento não tratado: {type(erro).__name__}")
            continue
        est["feitos"][k] = hoje.isoformat()
        n += 1
    corte = (hoje - timedelta(days=120)).isoformat()
    for campo in ("feitos", "bloqueio", "sigilo"):
        est[campo] = {k: v for k, v in est[campo].items() if v >= corte}
    estado_robo.gravar(CHAVE, est)
    if n:
        _log(f"{len(emails)} e-mail(s), {n} evento(s) de audiência tratado(s) ({md})")


def _adv_por_id(d, ident):
    for chave, adv in (("danielle", d.DANIELLE), ("fernanda", d.FERNANDA), ("lucas", d.LUCAS)):
        if int(adv["id"]) == int(ident or 0):
            return chave, adv
    return None, None


def tratar(zaia, ej, d, ev, est, md, hoje, contagem):
    proc = achar_processo(ej, ev["numero"])
    if not proc:
        chave, adv = "danielle", d.DANIELLE  # hoje só o Push dela chega ao Gmail do escritório (D100)
        if chave in advogadas():
            avisar(zaia, d, adv, md, (
                f"{TITULO} — confira — {ev['numero']}*\nO e-mail do PJe Push traz um evento de audiência, mas o "
                f"processo não está no EasyJur (ou aparece mais de uma vez):\n“{ev['linha']}”\n"
                "👉 Cadastre o processo e a audiência à mão, por favor."))
            contagem["audiencias_push_conferir"] = contagem.get("audiencias_push_conferir", 0) + 1
        return
    pid = int(proc.get("id_processo") or proc.get("id"))
    chave, adv = _adv_por_id(d, proc.get("id_advogado") or (proc.get("advogado_info") or {}).get("id"))
    if chave not in advogadas():
        return  # começa só pela Dra. Danielle (D100)
    if ev["sigiloso"]:
        est["sigilo"][str(pid)] = hoje.isoformat()
    num = proc.get("numero") or ev["numero"]
    if ev["tipo"] == "mudanca":
        est["bloqueio"][str(pid)] = hoje.isoformat()
        avisar(zaia, d, adv, md, (
            f"{TITULO} — mudança — {num}*\nO PJe Push informou: “{ev['linha']}”.\n"
            "Não mexi na agenda. 👉 Confira a audiência no EasyJur. O lembrete da véspera ao cliente deste processo "
            "fica suspenso até você conferir."))
        contagem["audiencias_push_mudanca"] = contagem.get("audiencias_push_mudanca", 0) + 1
        return
    if ev["tipo"] in ("estranho", "ambigua"):
        avisar(zaia, d, adv, md, (
            f"{TITULO} — confira — {num}*\nO PJe Push fala em audiência, mas não consegui ler data e hora com "
            f"segurança{' (mais de uma data no mesmo e-mail)' if ev['tipo'] == 'ambigua' else ''}:\n“{ev['linha']}”\n"
            "👉 Confira no PJe e cadastre na agenda (ou peça aqui: \"agende audiência ...\")."))
        contagem["audiencias_push_conferir"] = contagem.get("audiencias_push_conferir", 0) + 1
        return
    dia, hora = ev["dia"], ev["hora"]
    mesmas = [i for i in _lista(ej.chamar("list_agenda", processo=pid, tipo="AUDIENCIA",
                                          data_interna_inicio=dia.isoformat(), data_interna_fim=dia.isoformat(),
                                          page_size=10)) if i.get("status") != "S"]
    quando = f"{d.DIAS_SEMANA[dia.weekday()]}, {dia:%d/%m/%Y} às {hora.replace(':', 'h')}"
    if mesmas:
        falta = [i for i in mesmas if (str(i.get("hora_inicio") or "00:00")[:5] == "00:00"
                                       or not str(i.get("local") or "").strip())]
        if falta and len(mesmas) == 1:
            i = falta[0]
            o_que = " e ".join(x for x, f in (("sem hora", str(i.get("hora_inicio") or "00:00")[:5] == "00:00"),
                                              ("sem local", not str(i.get("local") or "").strip())) if f)
            avisar(zaia, d, adv, md, (
                f"{TITULO} — confira — {num}*\nA agenda nº {i.get('id', '?')} desta audiência está {o_que}. O PJe Push "
                f"diz: {ev['rotulo']} em {quando}" + (f" ({ev['sala']})" if ev["sala"] else "") + ".\n"
                "Não mudei nada (agenda feita por pessoa). 👉 Complete no EasyJur, por favor."))
            contagem["audiencias_push_sem_hora"] = contagem.get("audiencias_push_sem_hora", 0) + 1
        return  # chave processo + audiência + dia: já existe
    h, mi = map(int, hora.split(":"))
    descricao = (f"{ev['rotulo']} designada, conforme o e-mail do PJe Push ({hoje:%d/%m/%Y}), processo {num}."
                 + (f" Sala: {ev['sala']}." if ev["sala"] else "")
                 + " Cadastrada a partir do e-mail do PJe Push — conferir. O link da sala vem na publicação. "
                 + MARCA_ROBO)
    args = {"tipo": "AUDIENCIA", "id_advogado": adv["id"], "data": dia.isoformat(), "data_fim": dia.isoformat(),
            "hora_inicio": hora, "hora_fim": f"{min(h + 1, 23):02d}:{mi:02d}", "local": LOCAL,
            "descricao": descricao, "processo": pid, "enviar_google": True}
    if md != "1" or d.DRY_RUN:
        avisar(zaia, d, adv, md, f"{TITULO} — {num}*\nCadastraria na agenda: {ev['rotulo']} em {quando}"
               + (f" · {ev['sala']}" if ev["sala"] else ""))
        contagem["audiencias_push_simuladas"] = contagem.get("audiencias_push_simuladas", 0) + 1
        return
    novo = (ej.chamar("create_agenda", **args) or {}).get("data") or {}
    contagem["audiencias_push_cadastradas"] = contagem.get("audiencias_push_cadastradas", 0) + 1
    import vespera_audiencia
    avisar(zaia, d, adv, md, (
        f"{TITULO} — {num}*\n{ev['rotulo']} em {quando}" + (f" · {ev['sala']}" if ev["sala"] else "")
        + "\n🔗 O Push não traz o link da sala: ele entra quando a publicação chegar.\n"
        + f"✅ Cadastrada na sua agenda do EasyJur (nº {novo.get('id', '?')}). Confira no PJe."
        + vespera_audiencia.linha_pre_ok(novo.get("id"), chave)))
    _log("audiência do Push cadastrada e advogada avisada")


def avisar(zaia, d, adv, md, texto):
    """Ligado: privado da advogada, em tempo real. Simulação: só ao Dr. Lucas, marcado 🧪 (nada à advogada)."""
    if d.DRY_RUN:
        return
    if md != "1":
        if os.environ.get("SIMULACAO_WHATSAPP") != "1":  # D108: simulação fica só no log
            _log("simulação: aviso não enviado (só log)")
            return
        texto = f"{SIMULACAO} (para {adv.get('curto', 'advogada')})\n" + texto
        tel = d.LUCAS["tel"]
    else:
        tel = adv["tel"]
    try:
        zaia.chamar("enviar_mensagem", assinatura="ia", numero=tel, texto=texto)
    except Exception as erro:
        _log(f"aviso falhou: {type(erro).__name__}")
