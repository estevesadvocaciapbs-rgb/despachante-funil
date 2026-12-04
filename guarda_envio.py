"""Guarda das mensagens que o escritório puxa para clientes e leads (aula MAI, aprovado pelo Dr. Lucas em 28/11/2026).

Fica dentro de MCP.chamar (despachante.py): toda mensagem para número de fora da equipe passa por aqui.

Tipos de mensagem (quem chama marca com `with guarda_envio.como("..."):`; sem marca, agendamento vale "ativo" e
mensagem imediata só passa pela lista Não contatar):
  ativo    — o escritório puxa a conversa (F2/F3, resgate, retomada, avaliação, lembrete do fechador...)
  janela   — resposta dentro da conversa que a pessoa acabou de ter (F1, perguntas do fechador, oferta de horário)
  reuniao  — lembrete e confirmação de reunião marcada
  humano   — mensagem que um advogado mandou por comando

1. Lista "Não contatar": quem pediu para parar recebe a etiqueta 🔕 Não contatar (nao_contatar.py). Mensagem
   "ativo" para essa pessoa não sai: a função devolve {"bloqueado": "nao_contatar"} sem chamar a Za.Ia.
   As outras passam (a Annie responde se a pessoa voltar a escrever; lembrete de reunião continua).
2. Teto: no máximo TETO_DIA mensagens puxadas ("ativo" e "reuniao" contam) por dia, com 1 minuto entre elas.
   As do tipo "ativo" só saem das 8h às 19h59, de segunda a sábado; se o dia encheu ou a hora não pode, o
   agendamento é empurrado para o próximo horário livre (nada se perde). Mensagem imediata que precisa esperar
   não sai: devolve {"adiado": ...} e o módulo que mandou tenta de novo na volta seguinte.
   Ao bater o teto, um aviso por dia ao Dr. Lucas. Hoje saem 15 a 20 por dia: é um disjuntor.
O estado fica no banco privado (Supabase, chave "teto"), que o VPS e a reserva do GitHub enxergam igual. Cópia em
~/despachante/estado/teto.json no VPS (fora do clone) e na memória, para quando o banco falhar. Privacidade: o arquivo guarda só horários, nada de nome ou telefone.
"""
import json
import os
import time

import banco
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

ETIQUETA = "claude-etiqueta-18"
ETIQUETA_NOME = "🔕 Não contatar"
TETO_DIA = 40
ESPACO = timedelta(minutes=1)
HORA_INI, HORA_FIM = 8, 20          # das 8h às 19h59
DIAS = range(0, 6)                  # segunda (0) a sábado (5)
BRT = timezone(timedelta(hours=-3))
CACHE_LISTA_S = 10 * 60
FERRAMENTAS = ("agendar_mensagem", "enviar_mensagem", "enviar_midia")

_tipo = []
_lista = {"quando": 0.0, "ids": set(), "tels": set()}
_mem = {"slots": [], "avisado": None}


@contextmanager
def como(tipo):
    _tipo.append(tipo)
    try:
        yield
    finally:
        _tipo.pop()


def tipo_atual():
    return _tipo[-1] if _tipo else None


# ---------------------------------------------------------------- estado (só horários)
def _arquivo():
    pasta = os.environ.get("ESTADO_DIR") or (os.path.expanduser("~/despachante/estado")
                                             if os.environ.get("PLANTAO_LOCAL") == "vps" else "")
    return os.path.join(pasta, "teto.json") if pasta else ""


def _de_json(e):
    return {"slots": [datetime.fromisoformat(x) for x in e.get("slots", [])], "avisado": e.get("avisado")}


def _ler():
    if banco.disponivel():
        try:
            e = banco.ler_estado("teto")
            if e is not None:
                return _de_json(e)
        except (RuntimeError, ValueError, TypeError):
            pass  # banco fora: segue com o arquivo do VPS ou a memória
    arq = _arquivo()
    if arq and os.path.exists(arq):
        try:
            with open(arq, encoding="utf-8") as f:
                return _de_json(json.load(f))
        except (OSError, ValueError):
            pass
    return {"slots": list(_mem["slots"]), "avisado": _mem["avisado"]}


def _gravar(e, agora):
    e["slots"] = [s for s in e["slots"] if s > agora - timedelta(days=2)]
    _mem.update(slots=list(e["slots"]), avisado=e["avisado"])
    dados = {"slots": [x.isoformat() for x in e["slots"]], "avisado": e["avisado"]}
    if banco.disponivel():
        try:
            banco.gravar_estado("teto", dados)
        except RuntimeError:
            pass
    arq = _arquivo()
    if not arq:
        return
    os.makedirs(os.path.dirname(arq), exist_ok=True)
    tmp = arq + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dados, f)
    os.replace(tmp, arq)


# ---------------------------------------------------------------- horário
def permitido(t):
    """Próximo instante >= t dentro do horário de mensagens puxadas."""
    for _ in range(14):
        l = t.astimezone(BRT)
        if l.weekday() not in DIAS or l.hour >= HORA_FIM:
            t = (l + timedelta(days=1)).replace(hour=HORA_INI, minute=0, second=0, microsecond=0)
            continue
        if l.hour < HORA_INI:
            t = l.replace(hour=HORA_INI, minute=0, second=0, microsecond=0)
            continue
        return t
    return t


def encaixar(t, slots, tipo="ativo"):
    """(horário, bateu_teto) para uma mensagem pedida para t."""
    bateu = False
    for _ in range(5000):
        if tipo == "ativo":
            t = permitido(t)
        dia = t.astimezone(BRT).date()
        do_dia = [s for s in slots if s.astimezone(BRT).date() == dia]
        if tipo == "ativo" and len(do_dia) >= TETO_DIA:
            bateu = True
            t = (t.astimezone(BRT) + timedelta(days=1)).replace(hour=HORA_INI, minute=0, second=0, microsecond=0)
            continue
        perto = [s for s in do_dia if abs(s - t) < ESPACO]
        if perto and tipo == "ativo":
            t = max(perto) + ESPACO
            continue
        return t, bateu
    return t, bateu


def _iso(t):
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _ler_iso(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


# ---------------------------------------------------------------- lista Não contatar
def lista(mcp, forcar=False):
    if forcar or time.time() - _lista["quando"] > CACHE_LISTA_S:
        ids, tels, off = set(), set(), 0
        while off < 2000:
            r = mcp.chamar("listar_contatos", etiqueta=ETIQUETA_NOME, limit=100, offset=off) or {}
            itens = r.get("contatos") or []
            ids |= {c.get("id") for c in itens}
            tels |= {"".join(ch for ch in (c.get("phone") or "") if ch.isdigit()) for c in itens}
            off += 100
            if len(itens) < 100:
                break
        _lista.update(quando=time.time(), ids=ids - {None, ""}, tels=tels - {""})
    return _lista


def marcar(contato_id, tel=""):
    """Põe na lista em memória logo depois de etiquetar (sem esperar o cache)."""
    _lista["ids"].add(contato_id)
    if tel:
        _lista["tels"].add("".join(ch for ch in tel if ch.isdigit()))


def na_lista(mcp, contato_id=None, tel=None):
    l = lista(mcp)
    tel = "".join(ch for ch in (tel or "") if ch.isdigit())
    return bool((contato_id and contato_id in l["ids"]) or (tel and any(
        tel[-8:] == t[-8:] for t in l["tels"] if len(t) >= 8)))


# ---------------------------------------------------------------- o portão
def filtrar(mcp, ferramenta, args, equipe, chamar_cru, log=print, agora=None):
    """None = segue como está (args pode ter mudado); dict = resposta pronta, nada foi enviado."""
    marca = args.pop("_guarda", None)
    if ferramenta not in FERRAMENTAS:
        return None
    numero = "".join(ch for ch in str(args.get("numero") or "") if ch.isdigit())
    if numero and numero in equipe:
        return None
    # sem marca: agendamento é sempre de cliente ("ativo"); mensagem imediata pode ser a alguém da equipe que
    # não está na lista de telefones, então só confere a lista Não contatar, sem horário nem teto
    tipo = marca or tipo_atual() or ("ativo" if ferramenta == "agendar_mensagem" else "lista")
    if tipo in ("ativo", "lista"):
        try:
            if na_lista(mcp, args.get("contatoId"), numero):
                log("guarda: mensagem puxada não saiu (contato pediu para não receber mais)")
                return {"bloqueado": "nao_contatar"}
        except Exception as erro:  # lista fora do ar: não trava o envio, mas registra
            log(f"guarda: não consegui ler a lista Não contatar ({type(erro).__name__})")
    if tipo not in ("ativo", "reuniao"):
        return None
    agora = agora or datetime.now(timezone.utc)
    pedido = _ler_iso(args["dataHora"]) if ferramenta == "agendar_mensagem" and args.get("dataHora") else agora
    e = _ler()
    t, bateu = encaixar(max(pedido, agora), e["slots"], tipo)
    if bateu and e["avisado"] != str(agora.astimezone(BRT).date()):
        e["avisado"] = str(agora.astimezone(BRT).date())
        banco.evento_seguro("teto_atingido", {"teto": TETO_DIA}, log)
        try:
            chamar_cru("enviar_mensagem", assinatura="ia", numero="5524992432455", texto=(
                f"⚠️ Teto de mensagens puxadas: hoje já saíram ou estão marcadas {TETO_DIA}. As próximas não "
                "urgentes ficam para o dia seguinte, sozinhas. Se isso se repetir, é hora de ver o número novo."))
        except Exception:
            pass
    if ferramenta != "agendar_mensagem" and t - agora >= timedelta(seconds=90):
        # mensagem imediata fora da hora ou com o dia cheio: não sai agora. O módulo que mandou tenta de novo na
        # próxima volta (ele olha a conversa, e a mensagem não está lá), e sai quando o horário abrir.
        _gravar(e, agora)
        log(f"guarda: mensagem puxada segurada até {t.astimezone(BRT):%d/%m %H:%M} (horário ou teto)")
        return {"adiado": _iso(t)}
    e["slots"].append(t)
    _gravar(e, agora)
    if ferramenta == "agendar_mensagem" and args.get("dataHora") and t != pedido:
        args["dataHora"] = _iso(t)
        if t - pedido >= timedelta(seconds=90):
            log(f"guarda: agendamento empurrado para {t.astimezone(BRT):%d/%m %H:%M} (horário ou teto)")
    return None
