"""Nenhuma mensagem ao cliente sai como "*Automação*:" (07/12/2026).

O conector da Za.Ia é do membro "Automação". Em dezembro a Za.Ia passou a pôr o nome do membro na frente de toda
mensagem com assinatura "usuario" ("assinatura do perfil, senão o nome"): em 07/12 dez respostas da Dra. Danielle,
programadas para as 8h, chegaram aos clientes como "*Automação*:". Regra do Dr. Lucas (07/12):
- como regra, a mensagem sai com a assinatura da Annie ("ia");
- com a assinatura do advogado só depois do sim dele, e aí sai só "*Dr. Lucas*:" (sem nada em cima).

Este módulo é chamado por despachante.MCP.chamar_cru antes de toda chamada à Za.Ia, então vale para todo o
código, inclusive o que ainda pede "usuario":
- enviar_mensagem: texto que já começa com a assinatura de alguém da equipe ("*Dr. Lucas*:", "*Dra. Danielle
  Esteves*:") vai com "nenhuma" (a Za.Ia não põe prefixo); o resto vai com "ia".
- agendar_mensagem: a Za.Ia não tem "nenhuma" no agendamento. Texto assinado por advogado fica numa fila local
  (estado do plantão, fora do repositório) e sai na hora marcada por enviar_mensagem com "nenhuma"; o resto vai "ia".
- enviar_midia: legenda assinada por advogado sai antes, como texto com "nenhuma", e o arquivo vai sem legenda
  (sem legenda a Za.Ia não põe nome); legenda sem assinatura vai com "ia".
"""
import json
import os
import re
import unicodedata
from datetime import datetime, timedelta, timezone

RE_ASSINATURA = re.compile(r"^\s*\*([^*:\n]{2,40})(?::\*|\*\s*:)")  # "*Dr. Lucas*:" ou "*Thalyta:*"
ARQ = "agendadas_assinadas.json"
TOLERANCIA = timedelta(minutes=3)  # horário marcado até 3 min à frente: manda já
VALIDADE = timedelta(hours=12)  # item atrasado mais que isso (plantão parado) não sai sozinho: avisa


def _sa(t):
    return "".join(c for c in unicodedata.normalize("NFD", t or "") if unicodedata.category(c) != "Mn").lower()


def assinada_por_humano(txt):
    """Texto que começa com a assinatura de alguém da equipe (não da Annie)."""
    m = RE_ASSINATURA.match(txt or "")
    return bool(m) and "annie" not in _sa(m.group(1)) and "automa" not in _sa(m.group(1))


def _texto_agendado(args):
    if args.get("mensagem"):
        return args["mensagem"]
    for item in args.get("mensagens") or []:
        if item.get("tipo") == "texto":
            return item.get("texto") or ""
    return ""


def ajustar(ferramenta, args):
    """Acerta a assinatura (muda args). Devolve None (segue a chamada normal), ("fila", item) para agendamento
    assinado por advogado, ou ("legenda", texto) para mídia com legenda assinada."""
    numero = args.pop("_numero", None)
    a = args.get("assinatura")
    if ferramenta == "enviar_mensagem":
        if a in ("usuario", "ia") and assinada_por_humano(args.get("texto")):
            args["assinatura"] = "nenhuma"
        elif a == "usuario":
            args["assinatura"] = "ia"
        return None
    if ferramenta == "agendar_mensagem":
        if a not in ("usuario", "ia") or args.get("gatilhoId"):
            return None
        txt = _texto_agendado(args)
        if assinada_por_humano(txt) and numero and args.get("mensagem") and not args.get("mensagens"):
            return ("fila", {"numero": numero, "texto": args["mensagem"], "quando": args.get("dataHora"),
                             "contatoId": args.get("contatoId")})
        if a == "usuario":
            args["assinatura"] = "ia"
        return None
    if ferramenta == "enviar_midia" and a == "usuario":
        leg = args.get("legenda")
        if leg and assinada_por_humano(leg):
            args.pop("legenda")
            return ("legenda", leg)  # quem chama manda o texto com "nenhuma" e depois o arquivo sem legenda
        if leg:
            args["assinatura"] = "ia"
    return None


# ---------------------------------------------------------------- fila local dos agendamentos assinados
def _pasta():
    return os.environ.get("ESTADO_DIR") or (os.path.expanduser("~/despachante/estado")
                                             if os.environ.get("PLANTAO_LOCAL") == "vps" else None)


def _ler():
    p = _pasta()
    if not p:
        return []
    try:
        with open(os.path.join(p, ARQ), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def _gravar(itens):
    p = _pasta()
    if not p:
        return False
    os.makedirs(p, exist_ok=True)
    tmp = os.path.join(p, ARQ + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(itens, f, ensure_ascii=False)
    os.replace(tmp, os.path.join(p, ARQ))
    return True


def _quando(iso):
    try:
        dt = datetime.fromisoformat((iso or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone(timedelta(hours=-3)))


def guardar(item, agora=None):
    """Põe na fila. Devolve False sem lugar para guardar (aí quem chama manda já)."""
    agora = agora or datetime.now(timezone.utc)
    q = _quando(item.get("quando"))
    if not q or q - agora <= TOLERANCIA:
        return False
    itens = _ler()
    item = dict(item, id=f"{item['numero']}-{q.strftime('%Y%m%d%H%M')}-{len(itens)}")
    if any(x["numero"] == item["numero"] and x["texto"] == item["texto"] for x in itens):
        return True  # já está na fila (mesmo pedido de novo)
    return _gravar(itens + [item])


def pendentes():
    return _ler()


def cancelar(numero=None, texto_inicio=None):
    """Tira itens da fila (número e/ou começo do texto). Devolve quantos saíram."""
    itens = _ler()
    fica = [x for x in itens if not ((numero is None or x["numero"] == numero) and
                                    (texto_inicio is None or x["texto"].startswith(texto_inicio)))]
    _gravar(fica)
    return len(itens) - len(fica)


def rodada(zaia, agora, log=print):
    """Manda os itens cuja hora chegou (enviar_mensagem com "nenhuma", guarda "humano": o advogado já disse sim).
    Item vencido há mais de VALIDADE não sai: o Dr. Lucas é avisado. Falha fica para a próxima rodada."""
    itens = _ler()
    if not itens:
        return 0
    fica, enviados = [], 0
    for x in itens:
        q = _quando(x.get("quando"))
        if q and q > agora:
            fica.append(x)
            continue
        if q and agora - q > VALIDADE:
            try:
                zaia.chamar("enviar_mensagem", assinatura="ia", numero="5524992432455", texto=(
                    "⚠️ Uma mensagem de advogado programada para "
                    f"{q.astimezone(timezone(timedelta(hours=-3))):%d/%m às %H:%M} não saiu (o plantão estava parado) "
                    f"e não mandei atrasada. Final do telefone do cliente: {x['numero'][-4:]}. Se ainda valer, "
                    "peça de novo ao Secretário."))
            except Exception as erro:  # noqa: BLE001
                log(f"assinatura: aviso de agendamento vencido falhou ({type(erro).__name__})")
                fica.append(x)
            continue
        try:
            zaia.chamar("enviar_mensagem", _guarda="humano", assinatura="nenhuma", numero=x["numero"], texto=x["texto"])
            enviados += 1
        except Exception as erro:  # noqa: BLE001
            log(f"assinatura: agendamento assinado não saiu, tento de novo ({type(erro).__name__})")
            fica.append(x)
    _gravar(fica)
    if enviados:
        log(f"assinatura: {enviados} mensagem(ns) de advogado programada(s) enviada(s) com a assinatura dele")
    return enviados
