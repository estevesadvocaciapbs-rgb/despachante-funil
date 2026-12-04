"""Lembrete do cronômetro do EasyJur, sem IA.

Nos dias úteis, às 18h de Belém, vê no EasyJur o que cada advogado concluiu hoje (prazos, tarefas, reuniões...)
e quais desses itens ficaram SEM tempo no timesheet. Quem tiver item sem tempo recebe no privado a lista e o
pedido para lançar o tempo, porque é com ele que o Painel de Gestão calcula quanto vale cada peça.
Quem lançou tudo não recebe nada.

Só manda mensagem com --enviar (ligado no cron depois do ok do Dr. Lucas). Sem --enviar, só mostra as contagens.
Manual: python lembrete_cronometro.py [AAAA-MM-DD] [--enviar] [--previa] (--previa imprime o texto; só no PC).

Gasto: 1 listagem da agenda concluída no dia + 1 listagem de timesheets do dia + 1 mensagem por pessoa.
Privacidade: repositório público; o log só leva contagens.
"""

import os
import sys
from datetime import datetime, timedelta, timezone

import despachante

BRT = timezone(timedelta(hours=-3))
FORA = {"PARTICULAR", "PRIVADO", "RELATORIO AUTOMATICO"}
# id EasyJur -> (como chamar, WhatsApp). Dra. Diva e Thalyta ficam de fora de propósito (decisão de 29/11: Diva só recebe o que é dos processos dela).
# 04/12: o aviso às advogadas foi retirado (ninguém ia usar); só o Dr. Lucas continua recebendo.
EQUIPE = {344268: ("Dr. Lucas", "5524992432455")}
# Trava (04/12, queixa da Dra. Fernanda na reunião): a pergunta de tempo nunca vai às advogadas, mesmo que alguém
# volte a pôr outra pessoa em EQUIPE. Só o id do Dr. Lucas passa.
SO_RECEBE = {344268}
MAX_ITENS = 8


def _log(msg):
    print(f"[lembrete-cronometro] {msg}", flush=True)


def _todas(ej, ferr, **f):
    itens = []
    for pagina in range(1, 11):
        r = ej.chamar(ferr, page=pagina, page_size=100, **f) or {}
        itens += r.get("data") or []
        if pagina >= int((r.get("meta") or {}).get("total_pages") or 1):
            break
    return itens


def sem_tempo(ej, dia):
    """{id_advogado: [itens concluídos no dia sem timesheet]}"""
    d = dia.isoformat()
    concl = [a for a in _todas(ej, "list_agenda", status="C", data_conclusao_inicio=d, data_conclusao_fim=d)
             if (a.get("tipo") or "") not in FORA and str(a.get("data_conclusao") or "")[:10] == d]
    com = {str(t.get("id_agenda")) for t in _todas(ej, "list_timesheets", data_agenda_conclusao_inicio=d,
                                                     data_agenda_conclusao_fim=d)
           if t.get("status") != "S" and str(t.get("tempo_timesheet") or "00:00:00") != "00:00:00"}
    falta = {}
    for a in concl:
        if str(a.get("id")) in com:
            continue
        falta.setdefault(int(a.get("id_advogado") or 0), []).append(a)
    return falta, len(concl)


def texto(nome, itens):
    linhas = []
    for a in itens[:MAX_ITENS]:
        tipo = (a.get("tipo") or "").capitalize()
        cli = (a.get("nome_cliente") or "").strip()
        desc = " ".join(str(a.get("descricao") or "").split())[:70]
        linhas.append("• " + " - ".join(x for x in (tipo, cli, desc) if x))
    mais = f"\n…e mais {len(itens) - MAX_ITENS}." if len(itens) > MAX_ITENS else ""
    n = len(itens)
    abre = "este item já foi concluído" if n == 1 else f"estes {n} itens já foram concluídos"
    return (f"{nome}, {abre} hoje no EasyJur, mas {'ficou' if n == 1 else 'ficaram'} sem tempo no cronômetro "
            f"(não são pendências).\n\n" + "\n".join(linhas) + mais +
            "\n\nAbra cada um no EasyJur e lance o tempo que levou (aba Timesheet da tarefa). "
            "Na próxima, é só dar play no cronômetro quando começar e pausar quando parar.\n"
            "É com esse tempo que o Painel de Gestão calcula quanto vale cada peça.")


def rodada(ej, zaia, dia, enviar=False, previa=False):
    falta, total = sem_tempo(ej, dia)
    _log(f"{dia:%d/%m}: {total} item(ns) concluído(s), {sum(len(v) for v in falta.values())} sem tempo, "
         f"{len(falta)} pessoa(s)")
    enviados = 0
    for adv, itens in falta.items():
        if adv not in EQUIPE or adv not in SO_RECEBE:
            _log(f"{len(itens)} item(ns) de um responsável sem WhatsApp cadastrado (fica sem aviso)")
            continue
        nome, tel = EQUIPE[adv]
        msg = texto(nome, itens)
        if previa:
            print("-----\n" + msg)
        if enviar:   # dia útil às 18h: entra na mensagem única das 18h15 (matinal.py, D78)
            import matinal
            matinal.entregar(zaia, tel, "Cronômetro", msg)
            enviados += 1
    _log(f"{enviados} lembrete(s) enviado(s)" if enviar else "sem --enviar: nada foi mandado")
    return falta


def main():
    args = sys.argv[1:]
    hoje = datetime.now(BRT).date()
    dia = next((datetime.strptime(a, "%Y-%m-%d").date() for a in args if a[:2] == "20"), hoje)
    if dia.weekday() >= 5 and "--forcar" not in args:
        _log("fim de semana: não roda")
        return
    ej = despachante.MCP(despachante.EASYJUR_URL, os.environ.get("EASYJUR_TOKEN"), "EasyJur")
    zaia = despachante.MCP(despachante.ZAIA_URL, os.environ.get("ZAIA_TOKEN"), "Za.Ia") if "--enviar" in args else None
    rodada(ej, zaia, dia, enviar="--enviar" in args, previa="--previa" in args)


if __name__ == "__main__":
    main()
