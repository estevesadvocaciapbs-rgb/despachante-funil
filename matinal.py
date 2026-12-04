"""Mensagem única da manhã por advogado (03/12/2026, pedido do Dr. Lucas: proteger o número contra bloqueio).

Antes, cada rotina mandava a sua mensagem ao privado do advogado entre 7h30 e 11h (resumo matinal, briefing,
prazos da controladoria, retorno mensal, pendências do financeiro, fase processual...). Agora:

1. ENTREGA. Nos dias úteis, até as 8h10 (Belém), cada rotina AGENDA a sua parte na Za.Ia para as 8h15, ao
   privado do advogado, com a 1ª linha "🌅 MANHÃ · <seção>" (marca). As rotinas do despachante usam
   `entregar()`; as rotinas na nuvem chamam `agendar_mensagem` com a mesma marca e o mesmo horário.
2. JUNÇÃO. Entre 8h10 e 8h14, `juntar()` lê os agendamentos pendentes das 8h15 com a marca, cancela as
   partes e manda UMA mensagem por advogado ("☀️ *Sua manhã · qui, 04/12*"), com as seções em ordem fixa.
   Passando de ~3.900 caracteres, vira (1/2), (2/2): o limite do WhatsApp, nunca uma mensagem por rotina.
3. SEGURANÇA. Se a junção não rodar (despachante parado), as partes saem sozinhas às 8h15, como antes:
   nada se perde. Fora da janela (fim de semana, depois das 8h10, `MATINAL=0`), `entregar()` manda na hora.
   Aviso urgente (prazo fatal em tempo real, lead para confirmar, audiência designada, documento de cliente)
   não passa por aqui.

O texto de cada seção é o da rotina, sem mudança: a secretaria (LIDA, OK 2, CLIENTE T1...) e as conferências
"já mandei hoje?" acham as seções pela `expandir()`, que desfaz a junção na leitura.

FIM DO DIA (04/12/2026, D78). O mesmo vale à tarde: das 12h às 18h10 as partes (pendências da Dani, do
Dr. Lucas e da Dra. Fernanda, controladoria, relatório da sexta, cronômetro) são agendadas para as 18h15 com
a marca "🌇 TARDE · <seção>"; às 18h10 viram UMA mensagem por advogado, "🌇 *Seu fim de dia · qui, 04/12*".
Entre 8h10 e 12h e depois das 18h10, a parte sai na hora.

Privacidade: o log só leva contagens; nunca nome, telefone ou texto.
"""

import os
import re
from datetime import datetime, time, timedelta, timezone

BRT = timezone(timedelta(hours=-3))
SEPARADOR = "┈┈┈┈┈┈┈┈┈┈"
LIMITE = 3900               # caracteres por mensagem
DIAS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
# Janelas: até `juntar` a parte é guardada para `envio`; antes de `abre` (ou entre janelas) sai na hora.
# Ordem das seções: o que não estiver na lista vai no fim, pela hora em que chegou.
JANELAS = {
    "manha": {"marca": "🌅 MANHÃ · ", "cab": "☀️ *Sua manhã", "abre": time(5, 0), "juntar": time(8, 10),
              "envio": time(8, 15), "nome": "8h15",
              "ordem": ["Prazos", "Publicações e andamentos", "Agenda e e-mails", "Pendências do financeiro",
                        "Retorno mensal", "Fase processual", "Em alta da sexta"]},
    "tarde": {"marca": "🌇 TARDE · ", "cab": "🌇 *Seu fim de dia", "abre": time(12, 0), "juntar": time(18, 10),
              "envio": time(18, 15), "nome": "18h15",
              "ordem": ["Pendências", "Controladoria", "Controladoria da semana", "Cronômetro"]},
}
# Nomes antigos (manhã), mantidos para quem já importa
MARCA, CABECALHO = JANELAS["manha"]["marca"], JANELAS["manha"]["cab"]
HORA_ENVIO, HORA_JUNTAR, HORA_ABRE = JANELAS["manha"]["envio"], JANELAS["manha"]["juntar"], JANELAS["manha"]["abre"]
ORDEM = JANELAS["manha"]["ordem"]
MARCAS = tuple(j["marca"] for j in JANELAS.values())
CABECALHOS = tuple(j["cab"] for j in JANELAS.values())
RE_MARCA = re.compile(r"^\s*(?:🌅 MANHÃ|🌇 TARDE) · ([^\n]*?)(?: \((\d+)/(\d+)\))?\s*\n", re.S)
RE_ASSINATURA = re.compile(r"^\s*\*[^*\n]{1,40}\*\s*:[ \t]*\n?")

_estado = {"manha": None, "tarde": None}


def _log(msg):
    print(f"[matinal] {msg}", flush=True)


def ligado():
    return os.environ.get("MATINAL", "1") != "0"


def hora_envio(dia, janela="manha"):
    return datetime.combine(dia, JANELAS[janela]["envio"], tzinfo=BRT)


def janela_de(agora):
    """'manha' ou 'tarde' se a parte ainda pode entrar numa mensagem única de hoje; None se sai na hora."""
    local = agora.astimezone(BRT)
    if not ligado() or local.weekday() >= 5:
        return None
    return next((k for k, j in JANELAS.items() if j["abre"] <= local.time() < j["juntar"]), None)


def na_janela(agora):
    return janela_de(agora) is not None


def _iso(dt):
    return dt.astimezone(BRT).isoformat(timespec="seconds")


def pendentes(zaia, dia, telefones=None, janela="manha"):
    """Partes com a marca da janela, PENDING, marcadas para o horário de envio dela (8h15 ou 18h15) de `dia`."""
    h = hora_envio(dia, janela)
    marca = JANELAS[janela]["marca"].split(" · ")[0]
    args = {"status": "PENDING", "tipo": "MESSAGE", "desde": _iso(h - timedelta(minutes=1)),
            "ate": _iso(h + timedelta(minutes=1)), "limit": 100}
    if telefones:
        args["telefones"] = list(telefones)
    saida, offset = [], 0
    for _ in range(10):
        r = zaia.chamar("listar_agendamentos", offset=offset, **args) or {}
        for a in r.get("agendamentos") or []:
            texto = "\n".join(m.get("texto") or "" for m in (a.get("mensagens") or []) if m.get("tipo") == "texto") \
                or a.get("content") or ""
            m = RE_MARCA.match(texto)
            if not m or not texto.lstrip().startswith(marca):
                continue
            saida.append({"id": a["id"], "tel": "".join(ch for ch in str((a.get("contact") or {}).get("phone") or "")
                                                        if ch.isdigit()),
                          "titulo": m.group(1).strip(), "parte": int(m.group(2) or 1), "texto": texto[m.end():].strip(),
                          "quando": a.get("scheduledAt") or ""})
        if not r.get("temMais"):
            break
        offset = r.get("proximoOffset") or offset + 100
    return saida


def _contato(zaia, tel):
    conv = (zaia.chamar("buscar_conversa_por_telefone", telefone=tel) or {}).get("conversa") or {}
    return (conv.get("contact") or {}).get("id"), conv.get("id")


def entregar(zaia, tel, titulo, textos, agora=None):
    """Entrega a parte de uma rotina. 'agendado' (entra na mensagem única), 'ja' (já estava agendada hoje)
    ou 'enviado' (fora da janela, ou sem contato na Za.Ia: saiu na hora, como antes)."""
    textos = [t for t in ([textos] if isinstance(textos, str) else list(textos)) if t and t.strip()]
    if not textos:
        return None
    agora = agora or datetime.now(timezone.utc)
    jan = janela_de(agora)
    if jan:
        j = JANELAS[jan]
        try:
            hoje = agora.astimezone(BRT).date()
            if any(p["titulo"] == titulo for p in pendentes(zaia, hoje, [tel], jan)):
                return "ja"  # o plantão reiniciou depois de agendar: não duplica
            cid, conv_id = _contato(zaia, tel)
            if cid:
                n = len(textos)
                for i, t in enumerate(textos, 1):
                    zaia.chamar("agendar_mensagem", _guarda="humano", contatoId=cid, conversaId=conv_id,
                                dataHora=_iso(hora_envio(hoje, jan)), assinatura="ia", ativarIaAoResponder=False,
                                mensagem=f"{j['marca']}{titulo}" + (f" ({i}/{n})" if n > 1 else "") + "\n" + t)
                _log(f"parte guardada para as {j['nome']}: {titulo} ({n})")
                return "agendado"
        except Exception as erro:  # agenda da Za.Ia fora: manda na hora, como antes
            _log(f"não guardei a parte ({type(erro).__name__}); vai na hora")
    for t in textos:
        zaia.chamar("enviar_mensagem", assinatura="ia", numero=tel, texto=t)
    return "enviado"


def _ordem(p, ordem=ORDEM):
    i = ordem.index(p["titulo"]) if p["titulo"] in ordem else len(ordem)
    return (i, p["quando"], p["titulo"], p["parte"])


def _pedacos(texto, limite):
    """Divide um texto grande por linhas (só quando uma seção sozinha passa do limite)."""
    saida, atual = [], ""
    for linha in texto.splitlines():
        while len(linha) > limite:
            saida.append(atual) if atual else None
            atual = ""
            saida.append(linha[:limite])
            linha = linha[limite:]
        if len(atual) + len(linha) + 1 > limite and atual:
            saida.append(atual)
            atual = ""
        atual = f"{atual}\n{linha}" if atual else linha
    if atual:
        saida.append(atual)
    return saida


def montar(partes, dia, janela="manha"):
    """Textos da mensagem única (normalmente 1; 2 ou mais só se passar do limite do WhatsApp)."""
    j = JANELAS[janela]
    partes = sorted(partes, key=lambda p: _ordem(p, j["ordem"]))
    titulos = list(dict.fromkeys(p["titulo"] for p in partes))
    cab = f"{j['cab']} · {DIAS[dia.weekday()]}, {dia:%d/%m}*"
    indice = "_" + " · ".join(titulos) + "_"
    folga = LIMITE - len(cab) - len(indice) - 20
    secoes = []
    for p in partes:
        secoes += _pedacos(p["texto"], folga) if len(p["texto"]) > folga else [p["texto"]]
    blocos, atual = [], []
    for s in secoes:
        if atual and sum(len(x) + len(SEPARADOR) + 4 for x in atual) + len(s) > folga:
            blocos.append(atual)
            atual = []
        atual.append(s)
    if atual:
        blocos.append(atual)
    n = len(blocos)
    sep = f"\n\n{SEPARADOR}\n\n"
    return [cab + (f" ({k}/{n})" if n > 1 else "") + "\n" + indice + "\n\n" + sep.join(b)
            for k, b in enumerate(blocos, 1)]


def juntar(zaia, agora=None, contagem=None):
    """Entre 8h10 e 8h14 (e 18h10 e 18h14) dos dias úteis: troca as partes agendadas por uma mensagem por
    advogado."""
    agora = agora or datetime.now(timezone.utc)
    contagem = contagem if contagem is not None else {}
    local = agora.astimezone(BRT)
    hoje = local.date()
    if not ligado() or local.weekday() >= 5:
        return None
    jan = next((k for k, j in JANELAS.items() if j["juntar"] <= local.time() < j["envio"]), None)
    if not jan or _estado[jan] == hoje:
        return None
    partes = pendentes(zaia, hoje, janela=jan)   # falhou → tenta de novo na próxima volta (até o envio)
    _estado[jan] = hoje
    por_tel = {}
    for p in partes:
        if p["tel"]:
            por_tel.setdefault(p["tel"], []).append(p)
    enviadas = 0
    for tel, itens in por_tel.items():
        canceladas = []
        for p in itens:
            try:
                zaia.chamar("cancelar_agendamento", agendamentoId=p["id"])
                canceladas.append(p)
            except Exception as erro:  # essa parte sai sozinha às 8h15; não entra na junção para não repetir
                _log(f"parte não cancelada ({type(erro).__name__}); sai sozinha")
        if not canceladas:
            continue
        textos = montar(canceladas, hoje, jan)
        try:
            for t in textos:
                zaia.chamar("enviar_mensagem", assinatura="ia", numero=tel, texto=t)
                enviadas += 1
        except Exception as erro:
            _log(f"mensagem única não saiu ({type(erro).__name__}); mando as partes uma a uma")
            for p in canceladas:
                try:
                    zaia.chamar("enviar_mensagem", assinatura="ia", numero=tel, texto=p["texto"])
                except Exception as erro2:
                    _log(f"parte perdida, avise o Dr. Lucas ({type(erro2).__name__})")
                    contagem["matinal_perdidas"] = contagem.get("matinal_perdidas", 0) + 1
    contagem["matinal" if jan == "manha" else "fim_do_dia"] = enviadas
    _log(f"{jan}: {len(partes)} parte(s) de {len(por_tel)} advogado(s) em {enviadas} mensagem(ns)")
    return por_tel


def sem_marca(texto):
    """Tira a linha "🌅 MANHÃ · ..." ou "🌇 TARDE · ..." de uma parte que saiu sozinha (junção fora do ar)."""
    corpo = RE_ASSINATURA.sub("", texto or "", count=1)
    m = RE_MARCA.match(corpo)
    return corpo[m.end():] if m else texto


def secoes(texto):
    """As seções de uma mensagem única, cada uma com o texto original da rotina; [] se não for mensagem única."""
    corpo = RE_ASSINATURA.sub("", texto or "", count=1).lstrip()
    if not corpo.startswith(CABECALHOS):
        return []
    partes = corpo.split("\n\n", 1)
    if len(partes) < 2:
        return []
    return [s.strip() for s in partes[1].split(f"\n\n{SEPARADOR}\n\n") if s.strip()]


def expandir(msgs):
    """Desfaz a junção na leitura: a mensagem única vira uma mensagem por seção (mesmo id, hora e remetente),
    e a parte que saiu sozinha perde a linha da marca. Quem procura "*Bom dia, Dra.", "📌 *Controladoria" ou
    "🗓️ *Retorno mensal" no começo da mensagem continua achando."""
    saida = []
    for m in msgs or []:
        texto = m.get("content") or ""
        if m.get("sender") != "CONTACT":
            ss = secoes(texto)
            if ss:
                saida += [dict(m, content=s) for s in ss]
                continue
            if any(mc in texto[:80] for mc in MARCAS):
                saida.append(dict(m, content=sem_marca(texto)))
                continue
        saida.append(m)
    return saida
