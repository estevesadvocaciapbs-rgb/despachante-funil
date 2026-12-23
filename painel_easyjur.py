"""Painel de Gestão, parte do EasyJur (pedido do Dr. Lucas em 27/11/2026). Sem IA.

Duas vezes por dia (6h40 e 19h55 de Belém) manda para a planilha "Painel de Gestão – produtividade e custos":
- os prazos (agenda tipo PRAZO) de 7 dias atrás a 7 dias à frente: data, lançamento, status, advogado, cliente e
  descrição;
- os clientes com processo ativo (id da pessoa, nome e nº de processos);
- (28/11) para o timesheet e o valor da hora: a equipe (usuários do EasyJur), todos os itens de agenda concluídos
  desde o início (responsável, lançamento, prazo fatal e conclusão), as receitas pagas (honorários por cliente e
  processo) e os repasses (despesas 3.4.02 sócios e 3.4.03 associados, ligadas à receita de origem).

Quem cruza os prazos com as pastas do Drive (documento novo para o prazo?) é o painel.gs, no Google, logo depois
(7h e 20h15). Roda no cron do VPS desde 28/11 (a API do EasyJur aceita o VPS; só a tela recusa), com o GitHub
de reserva. Destino: a mesma "Ponte Planilha"
das conversas do dia (segredos GOOGLE_PLANILHA_URL e GOOGLE_PLANILHA_CHAVE), ação "painel_easyjur".

Repositório PÚBLICO: o log mostra só contagens; nomes e descrições vão direto para a planilha (privada).
"""
import os
import re
import sys
from datetime import datetime, timedelta, timezone

import despachante
from conversas_dia import BRT, ponte_padrao

JANELA_DIAS = 7
FORA_TIMESHEET = {"PARTICULAR", "PRIVADO", "RELATORIO AUTOMATICO"}   # compromisso pessoal ou gerado pelo sistema
PLANOS_REPASSE = {73: "socios", 74: "associados"}                    # 3.4.02 e 3.4.03 do plano de contas
_QUEBRADO = re.compile(r"[ÂÃ][\u0080-¿]")  # "Ã§", "Ã£", "Ãª"...


def _log(msg):
    despachante.log(f"[painel-easyjur] {msg}")


def _todas(ej, ferramenta, **filtros):
    itens = []
    for pagina in range(1, 31):
        r = ej.chamar(ferramenta, page=pagina, page_size=100, **filtros) or {}
        itens += r.get("data") or []
        if pagina >= int((r.get("meta") or {}).get("total_pages") or 1):
            break
    return itens


def _texto(s):
    """Desfaz acento quebrado do EasyJur ('ManifestaÃ§Ã£o' -> 'Manifestação') e junta os espaços."""
    s = " ".join(str(s or "").split())
    # trecho a trecho: o mesmo texto pode ter acento certo e acento quebrado
    return _QUEBRADO.sub(lambda m: m.group().encode("latin-1").decode("utf-8", "replace"), s)


def prazos(ej, hoje):
    lista = []
    for p in _todas(ej, "list_agenda", tipo="PRAZO", data_interna_inicio=(hoje - timedelta(days=JANELA_DIAS)).isoformat(),
                    data_interna_fim=(hoje + timedelta(days=JANELA_DIAS)).isoformat()):
        lista.append({"id": p.get("id"), "data": p.get("data") or "", "data_cadastro": p.get("data_cadastro") or "",
                      "status": p.get("status") or "", "advogado": p.get("advogado") or "",
                      "id_cliente": p.get("cliente") or "", "nome_cliente": _texto(p.get("nome_cliente")),
                      "processo": p.get("processo") or "",
                      "descricao": _texto(p.get("descricao"))[:300],
                      # 16/12: fatal e conclusão, para o painel explicar se o prazo foi cumprido e quando
                      "fatal": p.get("data_fim") or "", "conclusao": p.get("data_conclusao") or ""})
    return lista


def clientes_ativos(ej):
    por_id = {}
    for p in _todas(ej, "list_processos", status="1"):
        pid = p.get("id_cliente")
        if not pid:
            continue
        c = por_id.setdefault(str(pid), {"id_pessoa": str(pid), "nome": _texto(p.get("nome_cliente")),
                                         "processos": 0})
        c["processos"] += 1
    return list(por_id.values())


def equipe(ej):
    return [{"id": u.get("id"), "nome": _texto(u.get("nome")), "email": (u.get("email") or "").strip().lower(),
             "tipo": u.get("tipo") or ""} for u in _todas(ej, "list_users", status="S")]


def agenda_concluida(ej):
    """Todo item de agenda concluído (até 3.000), menos os pessoais. A descrição vai curta: só serve para achar a peça."""
    lista = []
    for a in _todas(ej, "list_agenda", status="C"):
        if (a.get("tipo") or "") in FORA_TIMESHEET:
            continue
        lista.append({"id": a.get("id"), "tipo": a.get("tipo") or "", "id_advogado": a.get("id_advogado") or "",
                      "advogado": _texto(a.get("advogado")), "id_advogado2": a.get("id_advogado2") or "",
                      "id_cliente": a.get("cliente") or "", "nome_cliente": _texto(a.get("nome_cliente")),
                      "processo": a.get("processo") or "", "cadastro": a.get("data_cadastro") or "",
                      "data": a.get("data") or "", "fatal": a.get("data_fim") or a.get("data") or "",
                      "conclusao": a.get("data_conclusao") or "", "hora_inicio": a.get("hora_inicio") or "",
                      "hora_fim": a.get("hora_fim") or "", "descricao": _texto(a.get("descricao"))[:160]})
    return lista


def agenda_aberta(ej):
    """Itens em aberto na agenda (16/12): dizem se o cliente tem algo marcado e, portanto, não está parado."""
    lista = []
    for a in _todas(ej, "list_agenda", status="A"):
        if (a.get("tipo") or "") in FORA_TIMESHEET:
            continue
        # 23/12: advogado, cliente, processo, descrição e hora, para a agenda do aplicativo (mesma chamada de antes).
        # Sem cliente também entra; a conta de "clientes parados" ignora as linhas sem id_cliente.
        lista.append({"id": a.get("id"), "tipo": a.get("tipo") or "", "id_cliente": a.get("cliente") or "",
                      "data": a.get("data") or "", "fatal": a.get("data_fim") or a.get("data") or "",
                      "id_advogado": a.get("id_advogado") or "", "advogado": _texto(a.get("advogado")),
                      "nome_cliente": _texto(a.get("nome_cliente")), "processo": a.get("processo") or "",
                      "descricao": _texto(a.get("descricao"))[:300], "hora_inicio": a.get("hora_inicio") or ""})
    return lista


def receitas_pagas(ej):
    lista = []
    for r in _todas(ej, "list_receitas", status="P"):
        v, d, t = r.get("valores") or {}, r.get("datas") or {}, r.get("tipo_receita") or {}
        lista.append({"id": r.get("id"), "id_cliente": r.get("id_cliente") or "", "id_processo": r.get("id_processo") or "",
                      "pagamento": d.get("pagamento") or d.get("competencia") or "",
                      "valor": v.get("valor_liquido") if v.get("valor_liquido") is not None else (v.get("valor") or 0),
                      "plano": _texto(t.get("descricao"))})
    return lista


def repasses(ej):
    """Despesas de repasse (sócios e associados). Quem recebe é o fornecedor: o nome vem do cadastro da pessoa."""
    lista, nomes = [], {}
    for plano, grupo in PLANOS_REPASSE.items():
        for d in _todas(ej, "list_despesas", id_plano_contas=plano):
            if str(d.get("status") or "").lower().startswith("cancel"):
                continue
            f = d.get("id_fornecedor")
            if f and f not in nomes:
                nomes[f] = _texto(((ej.chamar("get_pessoa", pessoa_id=int(f)) or {}).get("data") or {}).get("nome"))
            dt, v = d.get("datas") or {}, d.get("valores") or {}
            lista.append({"id": d.get("id"), "grupo": grupo, "id_fornecedor": f or "", "recebedor": nomes.get(f, ""),
                          "id_receita": d.get("id_receita_comissao") or "", "id_cliente": d.get("id_cliente") or "",
                          "id_processo": d.get("id_processo") or "", "status": d.get("status") or "",
                          "data": dt.get("pagamento") or dt.get("competencia") or "", "valor": v.get("valor") or 0})
    return lista


def timesheets(ej):
    """Horas lançadas à mão no timesheet do EasyJur (só os concluídos). Entram quando o Drive não mediu o tempo."""
    lista = []
    for t in _todas(ej, "list_timesheets", status_timesheet="C"):
        h = [int(x or 0) for x in (str(t.get("tempo_timesheet") or "0:0:0").split(":") + ["0", "0"])[:3]]
        m = h[0] * 60 + h[1] + (1 if h[2] >= 30 else 0)
        if m <= 0 or not t.get("id_agenda"):
            continue
        lista.append({"id_agenda": t.get("id_agenda"), "responsavel": _texto(t.get("nome_responsavel")),
                      "minutos": m, "data": t.get("data_timesheet") or ""})
    return lista


FATIAS_ANDAMENTOS = 6   # clientes divididos em 6 fatias; cada rodada de madrugada conta uma (~18 clientes, ~36 chamadas)


def andamentos(ej, clientes, hoje, fatia=None):
    """Quantas movimentações os processos de cada cliente ativo têm (no total e nos últimos 12 meses).
    Só lê o total da listagem (page_size=1): 2 chamadas por cliente. Com `fatia`, só os clientes daquela fatia
    (o teto de 80 chamadas por hora não deixa contar todos de uma vez); a planilha junta as fatias."""
    de, ate = (hoje - timedelta(days=365)).isoformat(), hoje.isoformat()
    lista = []
    for c in clientes:
        if fatia is not None and int(c["id_pessoa"]) % FATIAS_ANDAMENTOS != fatia:
            continue
        tot = lambda **f: int(((ej.chamar("list_andamentos", id_cliente=str(c["id_pessoa"]), page=1, page_size=1, **f)
                                or {}).get("meta") or {}).get("total") or 0)
        lista.append({"id_pessoa": c["id_pessoa"], "andamentos": tot(),
                      "andamentos_12m": tot(data_cadastro_inicio=de, data_cadastro_fim=ate)})
    return lista


def rodada(ej, ponte=ponte_padrao, agora=None, gravar=True):
    hoje = (agora or datetime.now(timezone.utc)).astimezone(BRT).date()
    pz, cl = prazos(ej, hoje), clientes_ativos(ej)
    extras = {"equipe": equipe(ej), "agenda": agenda_concluida(ej), "receitas": receitas_pagas(ej),
              "repasses": repasses(ej), "timesheets": timesheets(ej), "abertos": agenda_aberta(ej)}
    abertos = sum(1 for p in pz if p["status"] not in ("C", "S"))
    _log(f"{len(pz)} prazo(s) entre {hoje - timedelta(days=JANELA_DIAS):%d/%m} e "
         f"{hoje + timedelta(days=JANELA_DIAS):%d/%m} ({abertos} em aberto); {len(cl)} cliente(s) com processo ativo")
    _log("timesheet: " + ", ".join(f"{len(v)} {k}" for k, v in extras.items()))
    if gravar:
        r = ponte("painel_easyjur", prazos=pz, clientes=cl, extras=extras)
        _log(f"gravado no painel: {r.get('prazos')} prazo(s), {r.get('clientes')} cliente(s), "
             f"{r.get('extras', 0)} linha(s) do timesheet")
    return pz, cl


def main(argv):
    simular = "--simular" in argv
    if not simular and not (os.environ.get("GOOGLE_PLANILHA_URL") and os.environ.get("GOOGLE_PLANILHA_CHAVE")):
        _log("planilha ainda não configurada; nada a fazer")
        return
    ej = despachante.MCP(despachante.EASYJUR_URL, os.environ.get("EASYJUR_TOKEN"), "EasyJur")
    if "--andamentos" in argv:   # cron de madrugada (1h, 2h e 3h de Belém): uma fatia por rodada
        agora = datetime.now(BRT)
        fatia = (agora.date().toordinal() * 3 + agora.hour % 3) % FATIAS_ANDAMENTOS
        lista = andamentos(ej, clientes_ativos(ej), agora.date(), fatia)
        _log(f"movimentações: fatia {fatia}, {len(lista)} cliente(s)")
        if not simular:
            ponte_padrao("painel_easyjur", prazos=[], clientes=[], extras={"andamentos": lista})
        _log(f"chamadas ao EasyJur: {despachante.ESTADO_EJ['chamadas']}")
        return
    try:
        rodada(ej, gravar=not simular)
    except Exception as e:
        _log(f"falhou: {type(e).__name__}: {e}")
        if not simular:
            zaia = despachante.MCP(despachante.ZAIA_URL, os.environ.get("ZAIA_TOKEN"), "Za.Ia")
            marca = f"{datetime.now(BRT):%d/%m %Hh}"
            if not despachante.ja_avisou_lucas(zaia, ("PAINEL EASYJUR", marca)):
                despachante.avisar_lucas(zaia, f"🛠️ *PAINEL EASYJUR {marca} — prazos não atualizados*\n"
                                         f"{type(e).__name__}: {str(e)[:200]}")
        raise
    finally:
        _log(f"chamadas ao EasyJur: {despachante.ESTADO_EJ['chamadas']}")


if __name__ == "__main__":
    main(sys.argv[1:])
