"""Aplicativo do advogado, fase 3 (23/12/2026): o Secretário (secretario_ia.py) atendendo pela tela do aplicativo.

Mesma inteligência e mesmas travas do WhatsApp: nada vai a cliente nem ao EasyJur sem o "sim". Diferenças:
- O plano do aplicativo é separado do plano do WhatsApp (chave "app:<advogado>").
- Cada mensagem do aplicativo diz qual plano estava na tela. "Sim" a um plano que já mudou ou venceu não executa nada.
- Mensagem é reservada antes de tratar. Se o plantão cair no meio, ela NÃO é refeita (poderia repetir a ação): o advogado
  recebe um aviso para conferir.
Repositório PÚBLICO: o log não leva nome nem texto.
"""
import re
from datetime import timedelta

import secretario_ia as sec

RAJADA = timedelta(seconds=4)
PERDIDA = timedelta(minutes=10)
MUDOU = "Esse pedido mudou ou venceu, então não fiz nada. Me diga de novo o que precisa."
SEM_PEDIDO = "Não achei um pedido nessa mensagem. O que você precisa que eu faça?"
CAIU = "Tive um problema no meio deste pedido e não sei se ele foi concluído. Confira antes de pedir de novo."


def _msg(l):
    dele = l["de"] == "advogado"
    return {"id": f"app-{l['id']}", "sender": "CONTACT" if dele else "USER", "contentType": "CHAT",
            "content": l["texto"] if dele else f"{sec.MARCA} {l['texto']}", "createdAt": l["criado_em"].replace("+00:00", "Z")}


def limpar(texto):
    """Sem a marca do WhatsApp e sem a pergunta final: no aplicativo quem pergunta são os botões."""
    return re.sub(r"\n+👉 \*Posso (?:fazer|lançar)\?\*.*$", "", str(texto or ""), flags=re.S).replace(sec.MARCA, "").strip()


def responder(banco, adv, texto, plano=None):
    banco._req("POST", "app_conversa", {"advogado": adv, "de": "secretario", "texto": limpar(texto)[:6000] or SEM_PEDIDO,
                                        "plano": plano, "situacao": "lida"}, {"Prefer": "return=minimal"})


def _situacao(banco, linhas, de, para):
    ids = ",".join(str(int(l["id"])) for l in linhas)
    return banco._req("PATCH", f"app_conversa?id=in.({ids})&situacao=eq.{de}", {"situacao": para},
                      {"Prefer": "return=representation"}) or []


def tratar(s, cliente, adv, novas, historico, e, agora):
    """Devolve o texto da resposta (nunca vazio)."""
    chave = sec.chave_plano("app", adv)
    plano = e["planos"].get(chave)
    if plano and sec.plano_vencido(plano, agora):
        e["planos"].pop(chave, None)
        plano = None
    sec.lembrar_contatos(plano)
    msgs = [_msg(l) for l in novas]
    texto = "\n".join(m["content"] for m in msgs)
    vistos = {l.get("plano") for l in novas}
    viu = bool(plano) and vistos == {plano["id"]}
    if sec.so_sim(texto) or sec.so_nao(texto):
        if not viu:
            return MUDOU if any(vistos) else SEM_PEDIDO
        e["planos"].pop(chave, None)
        if sec.so_nao(texto):
            sec.recusado(e, plano, agora)
            return "Combinado, não fiz nada."
        sec.gravar_estado(e)   # o plano sai do arquivo antes de executar: queda no meio não executa de novo
        sec.aprendizado.resultado_aprovado(e, plano, agora)
        return sec.executar_plano(s, adv, plano, e, agora)
    _, zap = s.conversa(sec.ADVS[adv]["tel"])   # os avisos do escritório no privado dão o contexto ("o item 2")
    conversa = sorted(zap[-sec.HISTORICO:] + [_msg(l) for l in historico] + msgs, key=lambda m: m["createdAt"])
    sec._estado["sem_confirmar"] = not viu
    try:
        return sec.conversar(s, cliente, adv, conversa, msgs, e, agora, canal="app") or SEM_PEDIDO
    finally:
        sec._estado["sem_confirmar"] = False
        sec._estado.pop("confirmado", None)


def rodada(s, cliente, e, agora, banco=None):
    if banco is None:
        import banco
    if not banco.disponivel():
        return 0
    feitas = 0
    abertas = banco._req("GET", "app_conversa?select=*&situacao=in.(nova,lendo)&order=id.asc&limit=60") or []
    if not abertas:
        return 0
    for adv in sec.ADVS:
        presas = [l for l in abertas if l["advogado"] == adv and l["situacao"] == "lendo"]
        if presas:   # só uma volta por vez trata mensagens: "lendo" aqui é resto de um plantão que caiu
            velhas = [l for l in presas if agora - sec.ler_iso(l["criado_em"]) > PERDIDA]
            if velhas and _situacao(banco, velhas, "lendo", "lida"):
                responder(banco, adv, CAIU)
        novas = [l for l in abertas if l["advogado"] == adv and l["situacao"] == "nova"]
        if not novas or agora - sec.ler_iso(novas[-1]["criado_em"]) < RAJADA:
            continue
        novas = sorted(_situacao(banco, novas, "nova", "lendo"), key=lambda l: l["id"])
        if not novas:
            continue
        chave = sec.chave_plano("app", adv)
        try:
            historico = banco._req("GET", f"app_conversa?select=*&advogado=eq.{adv}&id=lt.{int(novas[0]['id'])}"
                                          f"&order=id.desc&limit={sec.HISTORICO}") or []
            texto = tratar(s, cliente, adv, novas, historico, e, agora)
        except Exception as erro:  # noqa: BLE001
            sec._log(f"aplicativo, {adv}: falhou ({type(erro).__name__})")
            texto = "Tive um problema técnico com esse pedido. Confira se algo foi feito antes de pedir de novo."
        plano = e["planos"].get(chave)
        responder(banco, adv, texto, plano["id"] if plano else None)
        _situacao(banco, novas, "lendo", "lida")
        dia = agora.astimezone(sec.BRT).strftime("%Y-%m-%d")
        x = e["uso"].setdefault(dia, {"in": 0, "out": 0, "cache_r": 0, "cache_w": 0, "pedidos": 0, "erros": 0})
        x["pedidos"] += 1
        feitas += 1
        sec._log(f"{adv}: pedido do aplicativo atendido")
    return feitas
