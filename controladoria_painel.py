"""Controladoria no Painel de Gestão (pedido do Dr. Lucas em 12/12/2026). Sem IA.

O quadro geral de prazos (manhã), o bloco "paradas há mais de 48 h" (tarde) e o resumo da semana (sexta) iam para o
WhatsApp do Dr. Lucas e viraram ruído. Desde 12/12 eles vão para o Painel de Gestão, aba Controladoria, e o WhatsApp
dele recebe só o que é dele (prazos e protocolos em que ele é o responsável no EasyJur). As advogadas continuam
recebendo as mensagens delas.

Caminho: a mesma "Ponte Planilha" do painel (segredos GOOGLE_PLANILHA_URL e GOOGLE_PLANILHA_CHAVE), ação
"painel_controladoria", uma parte por vez. Cada parte troca inteira a aba escondida "_ctrl_<parte>" da planilha do
painel; a aba "_ctrl_em" guarda quando cada parte foi gravada. O site lê essas abas.

Partes: prazos (os que pedem atenção hoje), vencidos (todos os vencidos em aberto), publicacoes (sem providência há
mais de 24 h), protocolo (concluídos sem confirmação de protocolo nos últimos 7 dias) e semana (números da semana).
Ponte fora do ar não trava a rotina: só fica no log. Repositório PÚBLICO: o log leva só contagens.
"""
import os

import controladoria

PONTE = None   # os testes trocam por uma função falsa
PARTES = {
    "prazos": ["situacao", "responsavel", "cliente", "processo", "o_que_fazer", "interno", "fatal", "id"],
    "vencidos": ["situacao", "responsavel", "cliente", "processo", "o_que_fazer", "interno", "fatal", "id"],
    "publicacoes": ["responsavel", "processo", "partes", "vara", "cadastro", "dias"],
    "protocolo": ["responsavel", "cliente", "processo", "o_que_fazer", "concluido", "situacao", "id"],
    "semana": ["indicador", "valor"],
}
SITUACAO = {"vencido": "venceu", "interno": "data interna passou", "hoje": "para hoje",
            "d1": "próximo dia útil", "d3": "em 3 dias úteis"}
SITUACAO_PROT = {"sem_peca": "sem juntada nem peça nova", "sem_pasta": "pasta do cliente não achada",
                 "nao_conferido": "não deu para conferir o Drive"}


def gravar(parte, linhas):
    """Manda uma parte ao painel. Devolve a resposta da ponte ou None (sem segredo ou ponte fora)."""
    ponte = PONTE
    if ponte is None:
        if not (os.environ.get("GOOGLE_PLANILHA_URL") and os.environ.get("GOOGLE_PLANILHA_CHAVE")):
            return None
        from conversas_dia import ponte_padrao as ponte
    try:
        return ponte("painel_controladoria", parte=parte, colunas=PARTES[parte], linhas=linhas)
    except Exception as erro:
        controladoria._log(f"painel ({parte}) não gravado: {type(erro).__name__}")
        return None


def _resp(item, nomes):
    adv = item.get("id_advogado")
    return nomes.get(adv) or controladoria._texto(item.get("advogado")) or "sem responsável"


def linha_prazo(item, situacao, nomes):
    acao, proc = controladoria.assunto(item)
    return [situacao, _resp(item, nomes), controladoria.nome_proprio(item.get("nome_cliente")) or "Sem cliente vinculado",
            proc or "", acao, str(item.get("data") or "")[:10], str(item.get("data_fim") or item.get("data") or "")[:10],
            str(item.get("id") or "")]


def prazos(por_adv, sem_resp, nomes):
    """Linhas do quadro geral (o que ia ao WhatsApp do Dr. Lucas de manhã), na ordem dos grupos."""
    linhas = []
    for chave, _ in controladoria.GRUPOS:
        for grupos in list(por_adv.values()) + [sem_resp]:
            linhas += [linha_prazo(i, SITUACAO[chave], nomes) for i in grupos.get(chave) or []]
    return linhas


def vencidos(itens, nomes):
    return [linha_prazo(i, "venceu", nomes) for i in sorted(itens, key=lambda i: str(i.get("data_fim") or ""))]


def publicacoes(paradas, nomes, lucas):
    linhas = []
    for x in paradas:
        p = x["pub"]
        cad = controladoria._data(p.get("dataCadastro") or p.get("dataDisponibilizacao"))
        vara = controladoria._texto(p.get("varaDescricao") or p.get("orgao"))[:80]
        partes = [n.strip() for n, _ in controladoria.secretaria.RE_PARTE_PUB.findall(p.get("conteudoPublicacao") or "")]
        dono = "sem dono (nome não monitorado)" if x["dono"] == lucas else nomes.get(x["dono"], str(x["dono"]))
        linhas.append([dono, str(p.get("numProcesso") or "sem número"),
                       controladoria.nome_proprio(" x ".join(partes[:2])), vara,
                       cad.isoformat() if cad else "", str(x["dias"])])
    return linhas


def protocolo(prots, nomes):
    linhas = []
    for item, situacao in prots:
        acao, proc = controladoria.assunto(item)
        linhas.append([_resp(item, nomes), controladoria.nome_proprio(item.get("nome_cliente")) or "Sem cliente vinculado",
                       proc or "", acao, str(item.get("data_conclusao") or "")[:10],
                       SITUACAO_PROT.get(situacao, situacao), str(item.get("id") or "")])
    return linhas


def preencher_agora(hoje=None):
    """Grava todas as partes do dia de uma vez, sem mandar mensagem a ninguém. Uso no VPS:
    ~/despachante/rotina.sh painel-ctrl controladoria_painel.py"""
    from datetime import date, timedelta
    import controladoria_alertas as ca
    import despachante
    hoje = hoje or date.today()
    ej = despachante.MCP(despachante.EASYJUR_URL, os.environ.get("EASYJUR_TOKEN"), "EasyJur")
    paradas, _ = ca.separar_tratadas(ej, ca.publicacoes_paradas(ca.publicacoes_da_janela(ej, hoje), hoje))
    prots = ca.protocolos_sem_peca(ej, hoje - timedelta(days=ca.JANELA_PROT), hoje - timedelta(days=ca.FOLGA_PROT),
                                   ca.drive_padrao)
    ca.painel_do_dia(ej, hoje, paradas, prots, {k: v["nome"] for k, v in ca.ADVOGADOS.items()})
    controladoria._log(f"painel preenchido: publicações {len(paradas)}, protocolo {len(prots)}")


if __name__ == "__main__":
    preencher_agora()
