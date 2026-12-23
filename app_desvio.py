"""Aplicativo do advogado, fase 4 (23/12/2026): os avisos automáticos saem do WhatsApp e vão só para o aplicativo. Sem IA.

Uma chave por advogado (app_usuarios.avisos_em = 'whatsapp' ou 'app'), mudada na tela de conta do aplicativo. Nasce em
'whatsapp': nada muda até alguém virar a chave.

Com a chave em 'app':
- DESVIO. MCP.chamar_cru entrega aqui todo enviar_mensagem assinado como Annie para o número do advogado. O aviso é
  gravado em app_avisos e não sai no WhatsApp.
- LEITURA. Muitas rotinas releem a conversa para saber "já avisei?". ler_conversa devolve WhatsApp + avisos desviados.
- LEMBRETES agendados na Za.Ia são recolhidos perto da hora (recolher). Das 20h às 7h eles continuam no WhatsApp.
- REDE. Aviso urgente não aberto em 1 hora vai ao WhatsApp, uma vez, das 7h às 20h (rede).
Continua no WhatsApp: resposta a quem está conversando por lá, arquivo e o que as rotinas da nuvem enviam direto.
NA DÚVIDA, WHATSAPP: banco fora do ar, gravação que falhou ou nenhum aparelho com notificação = sai como antes.
Desligar tudo de uma vez: APP_DESVIO=0. Privacidade: o log só leva contagens.
"""
import os
import re
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

BRT = timezone(timedelta(hours=-3))
VALE_S, LINHAS_S = 60, 20
CONVERSANDO = timedelta(minutes=5)
MARCA_REDE = "📲 *Urgente ainda não aberto no aplicativo*"
SEM_JUNTAR = {"copia_zaia", "conversas_dia"}     # copiam a conversa como ela é no WhatsApp
RE_RESPOSTA = re.compile(r"^\s*(?:🧭|✅ \*?Item)")
_cfg = {"em": 0.0, "por": {}}
_linhas = {}          # advogado -> (quando, linhas desviadas)
_fala = {}            # advogado -> última mensagem dele no WhatsApp
_local = threading.local()


def _log(msg):
    print(f"[app-desvio] {msg}", flush=True)


def _iso(t):
    return datetime.fromisoformat(str(t).replace("Z", "+00:00"))


def _banco():
    import banco
    return banco


@contextmanager
def direto():
    """Dentro deste bloco a Za.Ia responde sem desvio e sem junção."""
    antes, _local.direto = getattr(_local, "direto", False), True
    try:
        yield
    finally:
        _local.direto = antes


def config(banco=None):
    """advogado -> {'app': chave ligada e aparelho pronto, 'desde': já teve aviso desviado, 'id'}. {} se não deu para saber."""
    if os.environ.get("APP_DESVIO", "1") == "0":
        return {}
    if time.time() - _cfg["em"] < VALE_S:
        return _cfg["por"]
    banco = banco or _banco()
    if not banco.disponivel():
        return {k: dict(v, app=False) for k, v in _cfg["por"].items()}
    try:
        us = banco._req("GET", "app_usuarios?select=id,advogado,avisos_em,app_desde&ativo=is.true") or []
        com = {a["usuario"] for a in banco._req("GET", "app_aparelhos?select=usuario") or []} \
            if any(u["avisos_em"] == "app" for u in us) else set()
        _cfg["por"] = {u["advogado"]: {"app": u["avisos_em"] == "app" and u["id"] in com, "desde": bool(u["app_desde"]),
                                       "id": u["id"]} for u in us}
    except Exception as erro:  # noqa: BLE001 — sem saber, sai no WhatsApp
        _log(f"chave não lida ({type(erro).__name__}); avisos no WhatsApp")
        _cfg["por"] = {k: dict(v, app=False) for k, v in _cfg["por"].items()}
    _cfg["em"] = time.time()
    return _cfg["por"]


def gravar(adv, texto, banco=None, agora=None, assunto=None):
    """O aviso vira linha(s) de app_avisos, uma por seção. False se não gravou."""
    import app_avisos
    banco = banco or _banco()
    if not banco.disponivel():
        return False
    agora = agora or datetime.now(timezone.utc)
    ident = str(uuid.uuid4())
    novas = app_avisos.linhas(adv, [{"id": ident, "sender": "AGENT", "content": "*Annie*:\n" + (texto or ""),
                                     "createdAt": agora.isoformat(timespec="milliseconds").replace("+00:00", "Z")}], agora)
    if not novas:
        return False
    for n in novas:
        n.update(chave=n["chave"].replace("zaia:", "app:", 1), whatsapp_em=None,
                 urgente=n["urgente"] or app_avisos.fatal(n["texto"]))
        if assunto and n["assunto"] in ("secretario", "sistema", "marketing", "outros"):
            n["assunto"] = assunto
    try:
        banco._req("POST", "app_avisos", novas, {"Prefer": "return=minimal"})
    except Exception as erro:  # noqa: BLE001
        _log(f"aviso não gravado ({type(erro).__name__}); vai no WhatsApp")
        return False
    c = _cfg["por"].get(adv) or {}
    if not c.get("desde"):
        c["desde"] = True
        try:
            banco._req("PATCH", f"app_usuarios?advogado=eq.{adv}&app_desde=is.null", {"app_desde": agora.isoformat()},
                       {"Prefer": "return=minimal"})
        except Exception:  # noqa: BLE001 — a próxima gravação de outro processo marca
            _log("início não marcado")
    if adv in _linhas:
        _linhas[adv] = (_linhas[adv][0], novas + _linhas[adv][1])
    return ident


def desviar(ferramenta, args, advogados, banco=None, agora=None):
    """Resposta pronta se o aviso foi para o aplicativo; None = segue para o WhatsApp."""
    if ferramenta != "enviar_mensagem" or args.get("assinatura") != "ia" or getattr(_local, "direto", False):
        return None
    adv = advogados.get("".join(c for c in str(args.get("numero") or "") if c.isdigit()))
    if not adv or not (config(banco).get(adv) or {}).get("app"):
        return None
    agora = agora or datetime.now(timezone.utc)
    texto = str(args.get("texto") or "")
    if RE_RESPOSTA.match(texto) or (adv in _fala and agora - _fala[adv] < CONVERSANDO):
        return None   # ele está conversando pelo WhatsApp: a resposta sai lá
    ident = gravar(adv, texto, banco, agora)
    return {"success": True, "id": f"app:{ident}", "desviado_app": True} if ident else None


def _desviadas(adv, banco):
    em, linhas = _linhas.get(adv, (0.0, []))
    if time.time() - em < LINHAS_S:
        return linhas
    if banco.disponivel():
        try:
            linhas = banco._req("GET", f"app_avisos?select=chave,texto,criado_em&advogado=eq.{adv}&chave=like.app:*"
                                       "&order=criado_em.desc&limit=1000") or []
        except Exception as erro:  # noqa: BLE001 — vale a última leitura
            _log(f"avisos do aplicativo não lidos ({type(erro).__name__})")
        _linhas[adv] = (time.time(), linhas)
    return linhas


def juntar(ferramenta, resultado, advogados, chamador=None, banco=None):
    """ler_conversa do privado de um advogado: soma os avisos que foram só para o aplicativo."""
    if ferramenta != "ler_conversa" or not isinstance(resultado, dict) or getattr(_local, "direto", False):
        return resultado
    tel = "".join(c for c in str((resultado.get("contact") or {}).get("phone") or "") if c.isdigit())
    adv = advogados.get(tel)
    if not adv:
        return resultado
    try:
        msgs = resultado.get("messages") or []
        falas = [m["createdAt"] for m in msgs if m.get("sender") == "CONTACT" and m.get("createdAt")]
        if falas:
            _fala[adv] = _iso(max(falas))
        if not (config(banco).get(adv) or {}).get("desde") or (chamador and chamador() in SEM_JUNTAR):
            return resultado
        extras = [{"id": l["chave"], "sender": "AGENT", "contentType": "CHAT", "content": "*Annie*:\n" + l["texto"],
                   "createdAt": _iso(l["criado_em"]).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"}
                  for l in _desviadas(adv, banco or _banco())]
        return dict(resultado, messages=sorted(msgs + extras, key=lambda m: m.get("createdAt") or ""))
    except Exception as erro:  # noqa: BLE001 — a leitura da Za.Ia nunca se perde por causa do aplicativo
        _log(f"avisos não somados à leitura ({type(erro).__name__})")
        return resultado


def _dia(agora):
    return 7 <= agora.astimezone(BRT).hour < 20


def recolher(zaia, tels, banco=None, agora=None):
    """Lembretes agendados para os próximos minutos. Grava antes de cancelar: na pior hipótese chega nos dois."""
    import matinal
    agora = agora or datetime.now(timezone.utc)
    donos = {t: a for t, a in tels.items() if (config(banco).get(a) or {}).get("app")}
    if not donos or not _dia(agora + timedelta(minutes=6)):
        return 0
    r = zaia.chamar("listar_agendamentos", status="PENDING", tipo="MESSAGE", telefones=list(donos), limit=100,
                    desde=agora.isoformat(timespec="seconds"),
                    ate=(agora + timedelta(minutes=6)).isoformat(timespec="seconds")) or {}
    n = 0
    for a in r.get("agendamentos") or []:
        adv = donos.get("".join(c for c in str((a.get("contact") or {}).get("phone") or "") if c.isdigit()))
        partes = a.get("mensagens") or []
        texto = "\n".join(m.get("texto") or "" for m in partes if m.get("tipo") == "texto") or a.get("content") or ""
        if not adv or not texto.strip() or any(m.get("tipo") != "texto" for m in partes) or matinal.RE_MARCA.match(texto):
            continue   # arquivo sai no WhatsApp; manhã e fim do dia têm a junção própria
        if gravar(adv, texto, banco, agora, assunto="agenda"):
            zaia.chamar("cancelar_agendamento", agendamentoId=a["id"])
            n += 1
    return n


def rede(zaia, tels, banco=None, agora=None):
    """Urgente que ficou 1 hora sem abrir vai ao WhatsApp, uma vez."""
    banco, agora = banco or _banco(), agora or datetime.now(timezone.utc)
    if not _dia(agora):
        return 0
    z = lambda d: d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    total = 0
    for tel, adv in tels.items():
        if not (config(banco).get(adv) or {}).get("desde"):
            continue
        filtro = (f"app_avisos?advogado=eq.{adv}&chave=like.app:*&urgente=is.true&lido_em=is.null&resolvido_em=is.null"
                  f"&whatsapp_em=is.null&criado_em=lt.{z(agora - timedelta(hours=1))}&criado_em=gt.{z(agora - timedelta(hours=24))}")
        # marca antes de enviar: se cair no meio, não repete a mesma mensagem a cada 5 minutos
        presos = banco._req("PATCH", filtro, {"whatsapp_em": agora.isoformat()}, {"Prefer": "return=representation"}) or []
        for a in sorted(presos, key=lambda x: x["criado_em"]):
            try:
                with direto():
                    zaia.chamar("enviar_mensagem", assinatura="ia", numero=tel, texto=f"{MARCA_REDE}\n\n{a['texto']}"[:4000])
                total += 1
            except Exception as erro:  # noqa: BLE001 — desmarca para tentar na próxima volta
                _log(f"urgente não saiu ({type(erro).__name__}); tento de novo")
                banco._req("PATCH", f"app_avisos?id=eq.{int(a['id'])}", {"whatsapp_em": None}, {"Prefer": "return=minimal"})
    return total


def conferir(zaia, tels, banco=None, agora=None):
    """Comparação diária: tudo o que chegou no WhatsApp nas últimas 24 h está no aplicativo? Vira o item 'conferencia'."""
    import app_avisos
    import app_itens
    banco, agora = banco or _banco(), agora or datetime.now(timezone.utc)
    hoje, itens = agora.astimezone(BRT).date().isoformat(), []
    velhos = {v["advogado"]: v["dados"] for v in
              banco._req("GET", "app_itens?select=advogado,dados&tipo=eq.conferencia") or []}
    for tel, adv in tels.items():
        if adv not in config(banco):
            continue
        ha = {a["chave"] for a in banco._req("GET", f"app_avisos?select=chave&advogado=eq.{adv}&order=criado_em.desc&limit=1000") or []}
        with direto():   # as chaves são lidas ANTES: a própria leitura copia o que faltar
            conv = (zaia.chamar("buscar_conversa_por_telefone", telefone=tel) or {}).get("conversa") or {}
            msgs = (zaia.chamar("ler_conversa", conversaId=conv["id"]) or {}).get("messages") or [] if conv else []
        do_dia = [m for m in msgs if m.get("createdAt") and agora - timedelta(hours=24) < _iso(m["createdAt"]) < agora - timedelta(minutes=20)]
        chaves = {l["chave"] for l in app_avisos.linhas(adv, do_dia, agora)}
        dias = [d for d in (velhos.get(adv) or {}).get("dias", []) if d["dia"] != hoje]
        dias = (dias + [{"dia": hoje, "total": len(chaves), "falta": len(chaves - ha)}])[-15:]
        itens.append({"advogado": adv, "tipo": "conferencia", "chave": "avisos", "dados": {"dias": dias}, "quando": None})
        _log(f"conferência {adv}: {len(chaves)} aviso(s), {len(chaves - ha)} faltando")
    if itens:
        app_itens.trocar(banco, "conferencia", itens, agora)
    return itens


def telefones(d):
    return {d.DANIELLE["tel"]: "danielle", d.FERNANDA["tel"]: "fernanda", d.LUCAS["tel"]: "lucas"}
