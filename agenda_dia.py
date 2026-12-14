"""Agenda do dia no grupo Firma 2026, sem Claude (14/12/2026, D119, pedido do Dr. Lucas para poupar tokens).

Substitui a rotina na nuvem "Agenda do dia no grupo Firma 2026" (trig ...9hhDnG). Dias úteis, a partir das 8h
(Belém), uma vez por dia: lê a agenda do EasyJur (data interna = hoje e data fatal = hoje, geral e por advogado) e
manda ao grupo Firma 2026 os atendimentos, as audiências e os prazos fatais de cada advogado.

Só CONSULTA no EasyJur. Consulta que falha não vira "nenhum": vira aviso no topo. Log só com contagens.
Desligar: AGENDA_DIA=0 (ou o arquivo estado/agenda_dia_desligada).
"""

import json
import os
import re
from datetime import datetime, time, timedelta, timezone

BRT = timezone(timedelta(hours=-3))
GRUPO = "claude-grupo-1"
HORA = time(8, 0)
ATE = time(11, 0)          # depois disso, não manda mais (o dia já começou)
LIMITE = 3900
ADVOGADOS = [(344269, "👩‍⚖️ *DRA. DANIELLE*"), (378457, "👩‍⚖️ *DRA. FERNANDA*"), (344268, "👨‍⚖️ *DR. LUCAS*")]
DIAS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]
CABECALHO = "🗓️ *AGENDA DO DIA"
_mem = {"dia": None}


def _pasta():
    return os.environ.get("ESTADO_DIR") or (os.path.expanduser("~/despachante/estado")
                                            if os.environ.get("PLANTAO_LOCAL") == "vps" else "")


def ligado():
    if os.environ.get("AGENDA_DIA", "1").strip() == "0":
        return False
    p = _pasta()
    return not (p and os.path.exists(os.path.join(p, "agenda_dia_desligada")))


def _ja_enviado(dia):
    if _mem["dia"] == dia:
        return True
    p = _pasta()
    if p:
        try:
            with open(os.path.join(p, "agenda_dia.json"), encoding="utf-8") as f:
                return json.load(f).get("dia") == dia
        except (OSError, ValueError):
            pass
    return False


def _marcar(dia):
    _mem["dia"] = dia
    p = _pasta()
    if p:
        try:
            with open(os.path.join(p, "agenda_dia.json"), "w", encoding="utf-8") as f:
                json.dump({"dia": dia}, f)
        except OSError:
            pass


def _todas(ej, **filtro):
    itens, pagina = [], 1
    while True:
        r = ej.chamar("list_agenda", page=pagina, page_size=100, **filtro) or {}
        itens += r.get("data") or []
        total = int((r.get("meta") or {}).get("total_pages") or 1)
        if pagina >= total or pagina >= 10:
            return itens
        pagina += 1


def _limpa(t):
    t = re.sub(r"<[^>]+>", " ", str(t or ""))
    return re.sub(r"\s+", " ", t).strip()


def modalidade(a):
    t = (_limpa(a.get("local")) + " " + _limpa(a.get("descricao"))).lower()
    if re.search(r"online|on-line|videochamada|v[ií]deo|meet|zoom|link", t):
        return "Online"
    if re.search(r"escrit[óo]rio|presencial", t):
        return "Presencial"
    return "modalidade não informada"


def tipo_prazo(a):
    t = _limpa(a.get("titulo"))
    if not t:
        d = re.sub(r"^(sr\.?|sra\.?)\s*advogad[oa],?\s*", "", _limpa(a.get("descricao")), flags=re.I)
        t = d.split(":")[0] if ":" in d[:60] else d[:50]
    return t.strip(" .-") or "tipo não informado no EasyJur"


def _cliente(a):
    return _limpa(a.get("nome_cliente")).title() or "cliente não informado"


def _hora(a):
    h = str(a.get("hora_inicio") or "")[:5]
    return h if h and h != "00:00" else "horário não informado"


def montar(itens_por_adv, outros, dia, aviso=""):
    hoje = dia.isoformat()
    linhas = [f"{CABECALHO} | {DIAS[dia.weekday()]}, {dia:%d/%m/%Y}*"]
    if aviso:
        linhas += ["", aviso]

    def bloco(titulo, itens, com_resp=False):
        resp = (lambda a: f" | {_limpa(a.get('advogado')) or 'responsável não informado'}") if com_resp else (lambda a: "")
        at = sorted([a for a in itens if a.get("tipo") == "ATENDIMENTO" and a.get("data") == hoje], key=_hora)
        au = sorted([a for a in itens if a.get("tipo") == "AUDIENCIA" and a.get("data") == hoje], key=_hora)
        pf = [a for a in itens if a.get("data_fim") == hoje and (a.get("tipo") == "PRAZO"
              or "prazo fatal" in _limpa(a.get("descricao")).lower())]
        if com_resp and not (at or au or pf):
            return []
        out = ["", titulo, "*Atendimentos*"]
        out += [f"• {_hora(a)} | {_cliente(a)} | {modalidade(a)}{resp(a)}" for a in at] or ["• nenhum"]
        out += ["*Audiências*"]
        out += [f"• {_hora(a)} | {_cliente(a)}{resp(a)}" for a in au] or ["• nenhum"]
        out += ["*Prazos fatais*"]
        out += [f"• {tipo_prazo(a)} | {_cliente(a)}{resp(a)}" + (" ✅ concluído" if a.get("status") == "C" else "")
                for a in pf] or ["• nenhum"]
        return out

    for idadv, titulo in ADVOGADOS:
        linhas += bloco(titulo, itens_por_adv.get(idadv, []))
    linhas += bloco("👥 *OUTROS RESPONSÁVEIS*", outros, com_resp=True)
    texto = "\n".join(linhas)
    if len(texto) <= LIMITE:
        return [texto]
    partes, atual = [], ""
    for pedaco in texto.split("\n\n"):
        if atual and len(atual) + len(pedaco) + 2 > LIMITE:
            partes.append(atual)
            atual = pedaco
        else:
            atual = f"{atual}\n\n{pedaco}" if atual else pedaco
    return partes + [atual]


def coletar(ej, dia):
    """Devolve ({id_adv: [itens]}, outros, falhas)."""
    hoje = dia.isoformat()
    falhas, por_adv, todos = [], {}, {}
    for filtro in ({"data_interna_inicio": hoje, "data_interna_fim": hoje},
                   {"data_fatal_inicio": hoje, "data_fatal_fim": hoje}):
        try:
            for a in _todas(ej, **filtro):
                todos[a.get("id")] = a
        except Exception as erro:
            if type(erro).__name__ == "OrcamentoEasyJur":
                raise
            falhas.append("consulta geral")
        for idadv, _ in ADVOGADOS:
            try:
                for a in _todas(ej, id_responsavel_qualquer=idadv, **filtro):
                    todos[a.get("id")] = a
                    lista = por_adv.setdefault(idadv, [])
                    if all(x.get("id") != a.get("id") for x in lista):
                        lista.append(a)
            except Exception as erro:
                if type(erro).__name__ == "OrcamentoEasyJur":
                    raise
                falhas.append(f"advogado {idadv}")
    ids = {idadv for idadv, _ in ADVOGADOS}
    for a in todos.values():   # responsável principal ou 2º também conta
        for campo in ("id_advogado", "id_advogado2"):
            v = int(a.get(campo) or 0)
            if v in ids and all(x.get("id") != a.get("id") for x in por_adv.setdefault(v, [])):
                por_adv[v].append(a)
    no_bloco = {a.get("id") for lista in por_adv.values() for a in lista}
    outros = [a for a in todos.values() if a.get("id") not in no_bloco]
    for idadv in list(por_adv):
        por_adv[idadv] = [a for a in por_adv[idadv] if a.get("status") != "S"]
    outros = [a for a in outros if a.get("status") != "S"]
    return por_adv, outros, sorted(set(falhas))


def rodada(zaia, ej_fn, agora=None, contagem=None, log=print):
    agora = (agora or datetime.now(timezone.utc)).astimezone(BRT)
    dia = agora.date()
    if agora.weekday() >= 5 or not HORA <= agora.time() < ATE or not ligado():
        return None
    if _ja_enviado(dia.isoformat()):
        return None
    _marcar(dia.isoformat())   # uma tentativa por dia, mesmo se falhar
    ej = ej_fn()
    aviso = ""
    try:
        import secretaria
        if secretaria.e_feriado(ej, dia):
            aviso = "⚠️ Hoje consta como feriado no EasyJur."
    except Exception:
        pass
    try:
        por_adv, outros, falhas = coletar(ej, dia)
    except Exception as erro:
        log(f"agenda do dia: EasyJur falhou ({type(erro).__name__})")
        zaia.chamar("enviar_mensagem_grupo", assinatura="ia", grupoId=GRUPO, texto=(
            f"⚠️ AGENDA DO DIA {dia:%d/%m/%Y}: não consegui consultar o EasyJur. "
            "Confiram as agendas e os prazos fatais manualmente."))
        return False
    if falhas:
        aviso = (aviso + "\n" if aviso else "") + "⚠️ Não conferido (consulta falhou): " + ", ".join(falhas) + "."
    for texto in montar(por_adv, outros, dia, aviso):
        zaia.chamar("enviar_mensagem_grupo", assinatura="ia", grupoId=GRUPO, texto=texto)
    n = sum(len(v) for v in por_adv.values()) + len(outros)
    log(f"agenda do dia: enviada ({n} itens, {len(falhas)} falhas)")
    if contagem is not None:
        contagem["agenda_dia"] = n
    return True
