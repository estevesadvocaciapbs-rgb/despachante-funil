"""Aplicativo do advogado, fase 3 (23/12/2026): executa as respostas a clientes pedidas no aplicativo. Sem IA.

O aplicativo só grava o pedido em app_envios (Supabase); a regra do banco garante que a pessoa pede só em nome próprio e só
para cliente da lista dela. Aqui, numa linha própria do plantão, a cada 8 s:
  enviar    -> manda ao cliente com a assinatura do advogado e tira a etiqueta PENDÊNCIA dele
  documento -> pedido de documento da aba "Casos para decidir": igual a enviar, sem mexer em etiqueta
  mensagem  -> mensagem avulsa preparada por app_mensagens.py: igual a enviar, sem mexer em etiqueta
  dispensar -> só tira a etiqueta ("não precisa responder"); o cliente volta à lista se escrever de novo
Travas:
- Cada pedido é reservado no banco antes do envio: dois plantões ao mesmo tempo não mandam duas vezes.
- Se a conversa andou depois do que o advogado viu (cliente escreveu ou alguém respondeu), nada sai: volta "mudou".
- Pedido com mais de 10 min não sai (plantão fora do ar): resposta velha não vai de surpresa.
- Nunca reenvia. Na dúvida, confere na conversa do cliente por 15 min e, se não achar, diz "nao_confirmado".
Repositório PÚBLICO: o log leva só contagens e situações.
"""
import os
import re
import threading
import time
import urllib.parse
from datetime import datetime, timedelta, timezone

INTERVALO_S = 8
VALE = timedelta(minutes=10)
CONFERIR_APOS, DESISTIR_APOS = timedelta(minutes=3), timedelta(minutes=15)
GUARDA_DIAS = 60
_estado = {"thread": None, "faxina": None}


def _log(msg):
    print(f"[app-ordens] {msg}", flush=True)


def _iso(t):
    return t.astimezone(timezone.utc).isoformat()


def _mudar(banco, ordem, de, para, motivo=None):
    """Troca a situação só se ela ainda for a esperada. Devolve True para quem conseguiu."""
    r = banco._req("PATCH", f"app_envios?id=eq.{ordem['id']}&situacao=eq.{de}",
                   {"situacao": para, "motivo": motivo, "atualizado_em": _iso(datetime.now(timezone.utc))},
                   {"Prefer": "return=representation"})
    return bool(r)


def _itens(ordem, tipos="resposta,rascunho"):
    return f"app_itens?advogado=eq.{ordem['advogado']}&tipo=in.({tipos})&chave=eq.{ordem['contato']}"


def limpar_texto(texto, assinatura):
    """Tira a assinatura que o advogado tenha escrito por hábito: o programa põe a dele."""
    t = str(texto or "").strip()
    return re.sub(r"^\*?\s*" + re.escape(assinatura.strip("*:")) + r"\s*\*?\s*:\s*\*?\s*", "", t, flags=re.I).strip()


def _concluir(banco, zaia, ordem, adv, de, para):
    """Fim bom: marca, tira a etiqueta e tira da lista. Falha na etiqueta não desfaz o envio."""
    import secretaria
    _mudar(banco, ordem, de, para)
    if ordem["acao"] == "mensagem":
        import app_mensagens
        app_mensagens.enviada(banco, ordem)
    if ordem["acao"] in ("documento", "mensagem"):
        return
    try:
        secretaria.tirar_etiqueta(zaia, ordem["contato"], adv["etiqueta"])
        banco._req("DELETE", _itens(ordem), None, {"Prefer": "return=minimal"})
    except Exception as erro:  # noqa: BLE001
        _log(f"etiqueta ou lista não atualizada: {type(erro).__name__}")


def _atualizar_item(banco, ordem, conv, msgs):
    """O advogado precisa ver a conversa como ela está agora; o rascunho antigo sai."""
    import app_itens
    from copia_zaia import mascarar_cpf
    linha = banco._req("GET", _itens(ordem, "resposta") + "&select=dados") or []
    if not linha:
        return
    novo = dict(linha[0]["dados"], mexeu=conv.get("lastMessageAt"), **app_itens.situacao_conversa(msgs, mascarar_cpf))
    banco._req("PATCH", _itens(ordem, "resposta"), {"dados": novo}, {"Prefer": "return=minimal"})
    banco._req("DELETE", _itens(ordem, "rascunho"), None, {"Prefer": "return=minimal"})


def executar(banco, zaia, ordem, agora):
    """Um pedido já reservado ('enviando'). Devolve a situação final."""
    import secretaria
    from secretario_ia import ADVS, ler_iso
    from pendencias_rede import EQUIPE

    def fim(situacao, motivo=None):
        _mudar(banco, ordem, "enviando", situacao, motivo)
        return situacao
    adv = ADVS.get(ordem["advogado"])
    if not adv or ordem["contato"] in EQUIPE:
        return fim("recusado", "Este contato não recebe resposta pelo aplicativo.")
    if agora - ler_iso(ordem["criado_em"]) > VALE:
        return fim("recusado", "O servidor ficou fora do ar e o pedido passou de 10 minutos. Nada foi enviado.")
    texto = limpar_texto(ordem["texto"], adv["assinatura"])
    if ordem["acao"] != "dispensar" and (not texto or re.search(r"[⟨⟩]", texto)):
        return fim("recusado", "O texto está vazio ou tem um trecho para completar.")
    try:   # até aqui nada saiu: qualquer falha pode ser dita como "não enviado"
        conv = (zaia.chamar("buscar_conversa_por_telefone", telefone=ordem["contato"]) or {}).get("conversa") or {}
        ultima = conv.get("lastMessageAt")
        novo = ordem["acao"] == "mensagem" and ordem["base"] == "sem conversa"      # nunca conversou com o escritório
        if novo and ultima:
            return fim("mudou", "Já existe conversa com este cliente. Abra de novo para ler antes de enviar.")
        if not novo and (not conv.get("id") or not ultima):
            return fim("recusado", "Não achei a conversa deste cliente.")
        if not novo and ler_iso(ultima) > ler_iso(ordem["base"]):
            msgs = (zaia.chamar("ler_conversa", conversaId=conv["id"]) or {}).get("messages") or []
            _atualizar_item(banco, ordem, conv, msgs)
            fala = max((m for m in msgs if m.get("createdAt")), key=lambda m: m["createdAt"], default={})
            return fim("mudou", "O cliente escreveu de novo." if fala.get("sender") == "CONTACT"
                       else "Alguém do escritório já escreveu nesta conversa.")
    except Exception as erro:  # noqa: BLE001
        _log(f"conferência antes do envio falhou: {type(erro).__name__}")
        return fim("recusado", "O WhatsApp do escritório não respondeu. Nada foi enviado. Tente de novo.")
    if ordem["acao"] == "dispensar":
        _concluir(banco, zaia, ordem, adv, "enviando", "dispensado")
        return "dispensado"
    try:
        certo = secretaria.enviar_ao_cliente(zaia, ordem["contato"], adv["assinatura"], texto)
    except Exception as erro:  # noqa: BLE001 — erro na hora do envio: não dá para afirmar que não saiu
        _log(f"envio com erro, vou conferir: {type(erro).__name__}")
        certo = False
    if not certo:
        return fim("conferindo", "O WhatsApp demorou a confirmar. Estou conferindo se chegou.")
    _concluir(banco, zaia, ordem, adv, "enviando", "enviado")
    return "enviado"


def conferir(banco, zaia, agora):
    """Pedidos sem confirmação, inclusive os que ficaram em 'enviando' porque o plantão caiu. Nunca reenvia."""
    import secretaria
    from secretario_ia import ADVS, ler_iso
    corte = urllib.parse.quote(_iso(agora - CONFERIR_APOS))
    for o in banco._req("GET", "app_envios?select=*&situacao=in.(enviando,conferindo)&atualizado_em=lt." + corte) or []:
        adv, idade = ADVS[o["advogado"]], agora - ler_iso(o["criado_em"])
        try:
            chegou = o["acao"] != "dispensar" and secretaria.chegou_ao_cliente(
                zaia, o["contato"], limpar_texto(o["texto"], adv["assinatura"]), ler_iso(o["criado_em"]))
        except Exception as erro:  # noqa: BLE001
            _log(f"conferência falhou: {type(erro).__name__}")
            if idade < 2 * DESISTIR_APOS:
                continue
            chegou = False
        if chegou:
            _concluir(banco, zaia, o, adv, o["situacao"], "enviado")
        elif idade >= DESISTIR_APOS:
            _mudar(banco, o, o["situacao"], "nao_confirmado",
                   "Não achei a mensagem na conversa do cliente. Confira na Za.Ia antes de mandar outra vez.")
            _log("1 pedido sem confirmação")


def rodada(banco, zaia_fn, agora=None):
    agora = agora or datetime.now(timezone.utc)
    if not banco.disponivel():
        return []
    feitos = []
    for o in banco._req("GET", "app_envios?select=*&situacao=eq.pendente&order=criado_em.asc&limit=10") or []:
        if _mudar(banco, o, "pendente", "enviando"):
            feitos.append(executar(banco, zaia_fn(), o, agora))
    abertos = banco._req("GET", "app_envios?select=id&situacao=in.(enviando,conferindo)&limit=1")
    if abertos:
        conferir(banco, zaia_fn(), agora)
    if feitos:
        _log("pedidos: " + ", ".join(feitos))
    if _estado["faxina"] != agora.date():
        _estado["faxina"] = agora.date()
        corte = urllib.parse.quote(_iso(agora - timedelta(days=GUARDA_DIAS)))
        for t in ("app_envios", "app_conversa"):
            banco._req("DELETE", f"{t}?criado_em=lt.{corte}", None, {"Prefer": "return=minimal"})
    return feitos


def _laco(d):
    import banco
    z = [None]

    def zaia():
        if z[0] is None or z[0].quebrado:
            z[0] = d.MCP(d.ZAIA_URL, os.environ.get("ZAIA_TOKEN"), "Za.Ia")
        return z[0]
    _log(f"no ar, a cada {INTERVALO_S} s")
    while True:
        try:
            rodada(banco, zaia)
        except Exception as erro:  # noqa: BLE001 — a linha não pode morrer
            _log(f"volta falhou: {type(erro).__name__}: {str(erro)[:120]}")
        time.sleep(INTERVALO_S)


def iniciar(d):
    if getattr(d, "DRY_RUN", False) or os.environ.get("APP_ORDENS", "1") == "0":
        return None
    if _estado["thread"] and _estado["thread"].is_alive():
        return _estado["thread"]
    t = threading.Thread(target=_laco, args=(d,), name="app_ordens", daemon=True)
    t.start()
    _estado["thread"] = t
    return t
