"""Acompanhamento de casos no fechador, avisado ao Dr. Lucas no WhatsApp dele (pedido de 04/12/2026).

O Dr. Lucas marca um cliente para acompanhar e o Secretário avisa no privado dele a cada mudança de etapa do caso
(começou, perguntas, parecer, proposta, contrato, devolvido, assinado) e uma vez quando o cliente fica 24 h sem
responder. Casos do mesmo cliente vão um de cada vez, na ordem da fila do fechador (fechador_fila.json).

A lista fica no estado do VPS, fora do repositório porque tem telefone: acompanhar.json =
  {"itens": [{"tel", "nome", "casos": [{"rotulo", "desde" (ISO ou null), "visto", "parado", "fim"}]}]}
"desde" null = caso ainda na fila; ele começa quando sai da fila do fechador (a tarefa de briefing foi criada).
Roda pelo cron do VPS (rotina.sh acompanha acompanha_caso.py), de 20 em 20 min, das 8h às 20h.
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone

import despachante as d
import fechador as f

PARADO = timedelta(hours=24)
ETAPAS = {
    None: "tarefa de briefing criada; o fechador ainda não falou com o cliente",
    "basicas": "o fechador começou e está fazendo as perguntas básicas",
    "escolha": "o cliente está escolhendo entre seguir pelo WhatsApp ou marcar reunião",
    "coleta": "o fechador está coletando as informações do caso",
    "analise": "informações completas, caso em análise",
    "recap": "o resumo do caso foi enviado ao cliente para ele confirmar",
    "parecer": "o parecer está no grupo Firma 2026 esperando OK, REUNIAO ou NAO de um advogado",
    "proposta": "a proposta de honorários foi enviada ao cliente",
    "dados": "o fechador está pegando os dados para o contrato",
    "fim": "o atendimento do fechador terminou",
}


def _arq():
    base = os.environ.get("ESTADO_DIR") or os.path.expanduser("~/despachante/estado")
    return os.path.join(base, "acompanhar.json")


def _na_fila(tel):
    arq = f._fila_arq()
    if not arq or not os.path.exists(arq):
        return False
    with open(arq, encoding="utf-8") as fh:
        return any(i.get("tel") == tel for i in json.load(fh))


def situacao(caso, msgs, grupo, tel, agora, ler_iso):
    """(chave, frase) do caso agora; chave muda quando há algo novo para contar."""
    desde = ler_iso(caso["desde"])
    meus = [m for m in msgs if ler_iso(m["createdAt"]) >= desde]
    no_grupo = [m for m in (grupo or {}).get("mensagens", []) if ler_iso(m["createdAt"]) >= desde
                and f"({tel})" in f.texto(m)]
    if any(f.MARCA_MOTIVO in f.texto(m) for m in no_grupo):
        return "assinado", "contrato assinado (o motivo do fechamento está no grupo Firma 2026)"
    devolvido = next((f.texto(m) for m in no_grupo if f.MARCA_DEVOLVIDO in f.texto(m)), None)
    if devolvido:
        motivo = next((l for l in devolvido.splitlines() if l.startswith("Motivo:")), "")
        return "devolvido", ("o fechador devolveu o caso ao fluxo antigo (oferta de horários). " + motivo).strip()
    e = f.etapa(meus)
    return (e or "inicio"), ETAPAS.get(e, str(e))


def rodada(zaia, agora=None, ler_iso=d.ler_iso, salvar=True):
    agora = agora or datetime.now(timezone.utc)
    arq = _arq()
    if not os.path.exists(arq):
        return []
    with open(arq, encoding="utf-8") as fh:
        est = json.load(fh)
    grupo = None
    avisos = []
    for item in est.get("itens", []):
        tel, nome = item["tel"], item["nome"]
        casos = item["casos"]
        atual = next((c for c in casos if not c.get("fim")), None)
        if not atual:
            continue
        if not atual.get("desde"):
            if _na_fila(tel):
                continue
            atual["desde"] = (agora - timedelta(minutes=25)).isoformat()
        if ler_iso(atual["desde"]) > agora:
            continue  # tarefa agendada para mais tarde
        if grupo is None:
            grupo = zaia.chamar("ler_grupo", grupoId=d.GRUPO, limit=80) or {}
        conv = (zaia.chamar("buscar_conversa_por_telefone", telefone=tel) or {}).get("conversa")
        msgs = sorted((zaia.chamar("ler_conversa", conversaId=conv["id"]) or {}).get("messages", []) if conv else [],
                      key=lambda m: m["createdAt"])
        chave, frase = situacao(atual, msgs, grupo, tel, agora, ler_iso)
        linhas = []
        if chave != atual.get("visto"):
            atual["visto"], atual["parado"] = chave, False
            linhas.append(f"{atual['rotulo']}: {frase}.")
            if chave in ("assinado", "devolvido", "fim"):
                atual["fim"] = True
                prox = next((c for c in casos if not c.get("fim")), None)
                linhas.append(f"Próximo caso: {prox['rotulo']} (entra no fechador quando sair da fila)." if prox
                              else "Era o último caso deste cliente; paro de acompanhar.")
        else:
            meus = [m for m in msgs if ler_iso(m["createdAt"]) >= ler_iso(atual["desde"])]
            if meus and f.do_escritorio(meus[-1]) and chave != "inicio" and not atual.get("parado") \
                    and agora - ler_iso(meus[-1]["createdAt"]) >= PARADO:
                atual["parado"] = True
                linhas.append(f"{atual['rotulo']}: o cliente está sem responder há mais de 24 h ({frase}).")
        if linhas:
            avisos.append(f"📋 *Secretário: andamento do {nome}*\n" + "\n".join(linhas))
    for texto in avisos:
        if not d.DRY_RUN:
            zaia.chamar("enviar_mensagem", assinatura="ia", numero=d.LUCAS["tel"], texto=texto)
    est["itens"] = [i for i in est.get("itens", []) if any(not c.get("fim") for c in i["casos"])]
    if salvar:
        with open(arq + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(est, fh, ensure_ascii=False, indent=1)
        os.replace(arq + ".tmp", arq)
    return avisos


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    z = d.MCP(d.ZAIA_URL, os.environ.get("ZAIA_TOKEN"), "Za.Ia")
    for a in rodada(z):
        print("aviso enviado:", a.splitlines()[0])
