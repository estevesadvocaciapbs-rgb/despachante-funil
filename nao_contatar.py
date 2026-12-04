"""Lista "Não contatar" (aprovada pelo Dr. Lucas em 28/11/2026, aula MAI): quem pede para parar sai da lista.

A cada 5 minutos, olha as conversas que se mexeram desde a última volta. Se a última fala do contato é um pedido
claro para não receber mais mensagens ("pare de me mandar mensagem", "não quero mais receber", "me tira da
lista"...), o código:
  1. põe a etiqueta 🔕 Não contatar (guarda_envio passa a segurar toda mensagem puxada para a pessoa);
  2. avisa o advogado da área no privado, uma linha só.
A Annie responde pela FAQ "Pedido para não receber mais mensagens" (sem pergunta no fim). Se a pessoa voltar a
escrever, a Annie atende normalmente; a etiqueta só sai à mão. A detecção é estrita de propósito: "não tenho
interesse" no meio de uma frase não conta. Privacidade: o log não leva nome nem telefone.
"""
import re
from datetime import timedelta, timezone

import guarda_envio

INTERVALO = timedelta(minutes=5)
MAX_LEITURAS = 15  # por volta, para não gastar a cota de leitura da Za.Ia (60 por minuto)
_estado = {"ultima": None, "feitos": set()}

_PEDIDOS = [
    r"\b(pare|para|parem|parar)\s+de\s+(me\s+)?(mandar|enviar|chamar|ligar|encher)",
    r"\bnao\s+(me\s+)?(mande|mandem|envie|enviem|chame|chamem|procure|procurem)\s+mais\b",
    r"\bnao\s+(quero|desejo)\s+(mais\s+)?(receber|ser\s+(contatad|chamad|procurad))",
    r"\bnao\s+quero\s+mais\s+(mensage|contato)",
    r"\b(tira|tire|tirem|remova|remove|removam|exclua|excluam|apague|apaguem)\s+(o\s+)?(meu\s+)?"
    r"(contato|numero|nome)\b",
    r"\b(tira|tire|tirem|remova|removam)\s+(me\s+)?(da|dessa|desta)\s+lista",
    r"\bsair\s+(da|dessa|desta)\s+lista",
    r"\bdescadastr",
    r"\bvou\s+(te\s+|lhe\s+)?(bloquear|denunciar)",
]
_SO = r"^\s*(pare|parar|sair|stop|nao tenho (mais )?interesse|nao quero mais|sem interesse)[\s.!]*$"
RE_PEDIDO = re.compile("|".join(_PEDIDOS), re.I)
RE_SO = re.compile(_SO, re.I)


def pediu_parar(texto, d):
    t = d.sem_acento(texto or "").strip().lower()
    if not t or len(t) > 200:
        return False
    return bool(RE_SO.match(t) or RE_PEDIDO.search(t))


def pediu_nas(msgs, d):
    """A última fala do contato (na conversa toda) é um pedido para parar."""
    fala = [m for m in msgs if m.get("sender") == "CONTACT" and (m.get("content") or "").strip()]
    return bool(fala) and pediu_parar(fala[-1].get("content"), d)


def advogado(contato, d):
    nomes = {d.sem_acento(e.get("name") or "").lower() for e in contato.get("labels") or []}
    if any("fernanda" in n for n in nomes):
        return d.FERNANDA
    if any("lucas" in n for n in nomes):
        return d.LUCAS
    return d.DANIELLE  # lead novo sem dono: quase todos são trabalhistas


def rodada(zaia, conversas, agora, contagem, d):
    ultima = _estado["ultima"]
    if ultima and agora - ultima < INTERVALO:
        return
    _estado["ultima"] = agora
    desde = ultima or agora - INTERVALO
    lista = zaia.chamar("listar_conversas", limit=50, status="OPEN", periodo={
        "inicio": (desde - timedelta(minutes=1)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        "fim": agora.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")}) or {}
    itens = lista.get("conversas") or lista.get("atendimentos") or []
    equipe = d.EQUIPE | {a["tel"] for a in d.ADVOGADOS}
    lidas = 0
    for it in itens:
        conv = it.get("conversa") or it
        contato = it.get("contact") or conv.get("contact") or {}
        tel = (it.get("phone") or contato.get("phone") or "").strip()
        cid = contato.get("id")
        quando = conv.get("lastMessageAt")
        if (not tel or tel in equipe or not cid or not conv.get("id") or (cid, quando) in _estado["feitos"]
                or (quando and d.ler_iso(quando) < desde - timedelta(minutes=1))):
            continue
        _estado["feitos"].add((cid, quando))
        if guarda_envio.na_lista(zaia, cid, tel):
            continue
        if lidas >= MAX_LEITURAS:
            break
        lidas += 1
        if tel in conversas.cache:
            msgs = conversas.cache[tel][1]
        else:
            msgs = sorted((zaia.chamar("ler_conversa", conversaId=conv["id"]) or {}).get("messages", []),
                          key=lambda m: m["createdAt"])
        if not pediu_nas(msgs, d):
            continue
        contagem["nao_contatar"] = contagem.get("nao_contatar", 0) + 1
        if d.DRY_RUN:
            d.log("[simulação] não contatar: poria a etiqueta")
            continue
        zaia.chamar("adicionar_etiqueta_contato", contatoId=cid, etiquetaId=guarda_envio.ETIQUETA)
        guarda_envio.marcar(cid, tel)
        import banco
        banco.nao_contatar(tel, cid, d.log)
        banco.evento_seguro("nao_contatar", None, d.log)
        adv = advogado(contato, d)
        nome = contato.get("name") or it.get("name") or "Contato sem nome"
        zaia.chamar("enviar_mensagem", assinatura="ia", numero=adv["tel"], texto=(
            f"🔕 {nome} ({tel}) pediu para não receber mais mensagens. Saiu da lista: follow-up, resgate e "
            "lembretes não vão mais. Se a pessoa voltar a escrever, a Annie atende normalmente."))
        d.log("não contatar: etiqueta posta e advogado avisado")
