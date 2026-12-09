"""Vigia da Annie repetindo o passo (pedido do Dr. Lucas em 03/12/2026: um agente que impeça a repetição, sem
esperar o suporte da Za.Ia). Sem IA, só regras. Roda no plantão a cada 3 minutos.

O que se viu na Za.Ia (leitura de 03/12, tarefas de 20/11 a 03/12):
- depois do passo final ("vou informar a Dra. ..."), o contato responde só "ok", "obrigado", "tá bom" ou um emoji e
  a Annie roda o passo final de novo: nasce outra tarefa do mesmo contato 8 a 15 minutos depois, igual à anterior
  ou só com "encerrou as perguntas e agradeceu". Cada novo "ok" pode abrir mais uma;
- a mesma mensagem da Annie pode sair duas vezes em poucos minutos, e uma mensagem agendada pode repetir uma que
  já saiu.

Regras (o mínimo de falso positivo):
1. Tarefa repetida: tarefa aberta da Annie (tem "Departamento:"), criada nas últimas 2 h, até 45 min depois de
   outra tarefa do mesmo contato, sem ninguém da equipe ter escrito no meio e com o contato tendo dito no meio só
   agradecimento/confirmação (ou nada). Sem a conversa, vale a tarefa não trazer nada novo (tarefas_limpas.novidades).
   Ação: conclui a repetida ("REPETIDA (ver claude-tarefa-N)") e pausa a IA no contato.
2. Mensagem repetida: duas mensagens da Annie quase iguais (90% do texto) em até 30 min, sem equipe no meio e sem
   o contato ter repetido a mesma pergunta. Ação: pausa a IA no contato.
3. Agendamento repetido: mensagem agendada pendente igual a outra pendente do mesmo contato, ou igual a uma que já
   saiu para ele nas últimas 12 h. Ação: cancela a repetida.
Pausa = etiqueta "Bloquear IA" (claude-etiqueta-3) por 4 h; depois o vigia tira a etiqueta, só se foi ele que pôs.
Só pausa no plantão da VPS (precisa do estado guardado); na reserva do GitHub conclui, cancela e avisa.
Contato já bloqueado (Bloquear IA ou 🤖 FECHAMENTO) não é mexido. O vigia nunca fala com o contato: avisa a equipe no
Firma 2026, uma mensagem curta por contato e por ocorrência.
Estado (só ids claude-contato-N e horários): ~/despachante/estado/annie_repete.json. O log não leva nome nem telefone.
Desligar: ANNIE_REPETE=0.
"""

import json
import os
import re
from datetime import datetime, timedelta
from difflib import SequenceMatcher

import tarefas_limpas

INTERVALO = timedelta(minutes=3)
RECENTE = timedelta(hours=2)          # tarefas e mensagens mais velhas que isso não são olhadas
JANELA_TAREFA = timedelta(minutes=45)
JANELA_MSG = timedelta(minutes=30)
JANELA_ENVIADA = timedelta(hours=12)
PAUSA = timedelta(hours=4)
FOLGA_PAUSA = timedelta(seconds=90)  # resposta da IA que já estava saindo quando a etiqueta entrou
MAX_LEITURAS = 12                     # conversas lidas por volta (cota de leitura da Za.Ia)
PARECIDA = 0.9
MIN_TEXTO = 40
ETIQUETA = "claude-etiqueta-3"        # Bloquear IA
BLOQUEIOS = {"claude-etiqueta-3", "claude-etiqueta-17"}  # Bloquear IA, 🤖 FECHAMENTO
MARCA_TAREFA = "REPETIDA (ver "
MARCA_AVISO = "🔁 *ANNIE REPETIU"
RE_DEPARTAMENTO = re.compile(r"Departamento:\s*\S+")
RE_TEL_CONTATO = re.compile(r"Contato:[^\n(]*\((\+?\d[\d\s()-]{9,})\)")
RE_NOME_CONTATO = re.compile(r"Contato:\s*([^\n(]+?)\s*\(")
RE_ANNIE = re.compile(r"^\s*\*?Annie\*?\s*:\s*\**", re.I)
FECHO = set("""ok okay okk blz beleza obrigado obrigada obrigadao obg brigado brigada grato grata valeu vlw ta tá
bom boa certo certinho sim entendi entendido combinado aguardo aguardando fico ficarei no na perfeito show otimo
otima amem deus abencoe de nada momento nao por enquanto isso so tudo bem tarde noite dia tchau ate mais muito
mto mt pela atencao e o a voces vcs vc voce senhora senhor dra doutora dr doutor annie top joia legal massa
igualmente agradeco""".split())
_estado = {"ultima": None, "visto": {}}


# ---------------------------------------------------------------- regras (puras, testadas)
def _ler(d, iso):
    return d.ler_iso(iso)


def normal(texto, d):
    t = d.sem_acento(RE_ANNIE.sub("", texto or "")).lower()
    return " ".join(re.findall(r"\w+", t))


def e_fechamento(texto, d):
    """"ok", "obrigado", "tá bom", "no momento não", emoji... nada que peça ou conte algo novo."""
    pal = normal(texto, d).split()
    return len(pal) <= 8 and all(p in FECHO for p in pal)


def parecidas(a, b, d):
    a, b = normal(a, d), normal(b, d)
    return len(a) >= MIN_TEXTO and len(b) >= MIN_TEXTO and SequenceMatcher(None, a, b).ratio() >= PARECIDA


def da_annie(m, d):
    return m.get("sender") == "AGENT" and not d.escrita_por_humano(m) and (m.get("content") or "").strip() != ""


def da_annie_tarefa(t):
    return bool(RE_DEPARTAMENTO.search(t.get("description") or "")) and not (t.get("title") or "").startswith(
        (MARCA_TAREFA, tarefas_limpas.MARCA_DUP, tarefas_limpas.PLATAFORMA))


def pares_de_tarefas(tarefas, agora, d):
    """(repetida, anterior): tarefa aberta da Annie criada até 45 min depois de outra do mesmo contato."""
    por_contato = {}
    for t in tarefas:
        if t.get("contatoId") and t.get("createdAt") and not (t.get("title") or "").startswith(
                tarefas_limpas.PLATAFORMA):
            por_contato.setdefault(t["contatoId"], []).append(t)
    pares = []
    for grupo in por_contato.values():
        grupo.sort(key=lambda t: t["createdAt"])
        for ant, t in zip(grupo, grupo[1:]):
            if (not t.get("completedAt") and da_annie_tarefa(t) and agora - _ler(d, t["createdAt"]) <= RECENTE
                    and _ler(d, t["createdAt"]) - _ler(d, ant["createdAt"]) <= JANELA_TAREFA):
                pares.append((t, ant))
    return pares


def tarefa_repetida(t, ant, msgs, d):
    """True se entre as duas tarefas o contato só agradeceu/confirmou e ninguém da equipe escreveu."""
    if msgs is None:  # conversa não lida: só se a tarefa não traz nada de novo
        return not tarefas_limpas.novidades(ant.get("description") or "", t.get("description") or "").strip()
    de, ate = ant["createdAt"], t["createdAt"]
    meio = [m for m in msgs if de < (m.get("createdAt") or "") <= ate]
    if any(d.escrita_por_humano(m) for m in meio):
        return False
    falas = [m for m in meio if m.get("sender") == "CONTACT"]
    return all(m.get("contentType", "CHAT") == "CHAT" and e_fechamento(m.get("content"), d) for m in falas)


def mensagem_repetida(msgs, agora, d):
    """A 2ª de duas mensagens da Annie quase iguais em até 30 min (sem equipe no meio e sem o contato repetir a
    mesma fala antes de cada uma), ou None."""
    recentes = [m for m in msgs if agora - _ler(d, m["createdAt"]) <= RECENTE]
    for j, b in enumerate(recentes):
        if not da_annie(b, d):
            continue
        for i in range(j - 1, -1, -1):
            a = recentes[i]
            if _ler(d, b["createdAt"]) - _ler(d, a["createdAt"]) > JANELA_MSG or d.escrita_por_humano(a):
                break
            if da_annie(a, d) and parecidas(a["content"], b["content"], d):
                antes_a = [m for m in recentes[:i] if m.get("sender") == "CONTACT"][-1:]
                antes_b = [m for m in recentes[i + 1:j] if m.get("sender") == "CONTACT"][-1:]
                if antes_a and antes_b and normal(antes_a[0].get("content"), d) == normal(
                        antes_b[0].get("content"), d):
                    break  # o contato mandou a mesma coisa de novo: responder igual não é defeito
                if retomou_pergunta(recentes[i + 1:j], d):
                    break
                return b
    return None


def retomou_pergunta(meio, d):
    """O contato fez uma pergunta no meio e a Annie respondeu à parte antes de repetir a dela (Heloíse, 07/12:
    "posso mandar áudio?" → "Pode mandar áudio, sim" → a mesma pergunta de antes). Retomar a pergunta pendente
    depois de responder a dúvida não é defeito."""
    for k, m in enumerate(meio):
        if m.get("sender") == "CONTACT" and "?" in (m.get("content") or ""):
            if any(da_annie(r, d) for r in meio[k + 1:]):
                return True
    return False


def _texto_agendado(p):
    return p.get("content") or " ".join(x.get("texto") or "" for x in p.get("mensagens") or [])


def agendamentos_repetidos(pendentes, enviadas, agora, d):
    """Pendentes a cancelar: igual a outra pendente do mesmo contato (fica a que sai primeiro) ou a uma mensagem
    que já saiu para ele nas últimas 12 h. `enviadas`: contatoId -> mensagens da conversa já lidas nesta volta."""
    cancelar, por_contato = [], {}
    for p in sorted(pendentes, key=lambda p: p.get("scheduledAt") or ""):
        if p.get("status", "PENDING") != "PENDING" or not p.get("contactId"):
            continue
        txt = _texto_agendado(p)
        chave = ("gatilho", p.get("gatilhoId") or (p.get("gatilho") or {}).get("id"), normal(txt, d)) \
            if p.get("kind") == "AI_TRIGGER" else ("texto", normal(txt, d))
        vistos = por_contato.setdefault(p["contactId"], [])
        if (chave[0] == "texto" and len(chave[1]) >= MIN_TEXTO and any(c[0] == "texto" and parecidas(c[1], chave[1], d)
                                                                       for c in vistos)) or \
                (chave[0] == "gatilho" and chave[1] and chave in vistos):
            cancelar.append((p, "igual a outra agendada"))
            continue
        vistos.append(chave)
        if p.get("kind") != "AI_TRIGGER":
            for m in enviadas.get(p["contactId"], []):
                if (m.get("sender") != "CONTACT" and agora - _ler(d, m["createdAt"]) <= JANELA_ENVIADA
                        and parecidas(m.get("content"), txt, d)):
                    cancelar.append((p, "igual a uma que já saiu"))
                    break
    return cancelar


# ---------------------------------------------------------------- estado
def _arquivo():
    pasta = os.environ.get("ESTADO_DIR") or os.path.expanduser("~/despachante/estado")
    return os.path.join(pasta, "annie_repete.json")


def ler_estado():
    try:
        with open(_arquivo(), encoding="utf-8") as f:
            e = json.load(f)
    except (OSError, ValueError):
        e = {}
    e.setdefault("pausas", {})
    e.setdefault("avisos", {})
    return e


def gravar_estado(e, agora):
    limite = (agora - timedelta(days=7)).isoformat()
    e["avisos"] = {k: v for k, v in e["avisos"].items() if v >= limite}
    try:
        os.makedirs(os.path.dirname(_arquivo()), exist_ok=True)
        tmp = _arquivo() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(e, f)
        os.replace(tmp, _arquivo())
    except OSError:
        pass


# ---------------------------------------------------------------- ações
def _tel(t):
    m = RE_TEL_CONTATO.search(t.get("description") or "")
    return re.sub(r"\D", "", m.group(1)) if m else ""


def _contato(zaia, tel):
    if not tel:
        return None
    r = zaia.chamar("buscar_contatos", query=tel, limit=5) or {}
    return next((c for c in r.get("contatos", []) if re.sub(r"\D", "", c.get("phone") or "") == tel), None)


def pausar(zaia, cid, tel, est, agora, d):
    """Põe Bloquear IA no contato. False se já estava bloqueado (por alguém ou pelo fechador); None fora da VPS."""
    if cid in est["pausas"]:
        return False
    if not (os.environ.get("ESTADO_DIR") or os.environ.get("PLANTAO_LOCAL") == "vps"):
        return None  # reserva do GitHub: sem estado guardado, a etiqueta não sairia sozinha depois das 4 h
    c = _contato(zaia, tel)
    if c and {e.get("id") for e in c.get("labels") or []} & BLOQUEIOS:
        return False
    if not d.DRY_RUN:
        zaia.chamar("adicionar_etiqueta_contato", contatoId=cid, etiquetaId=ETIQUETA)
    est["pausas"][cid] = (agora + PAUSA).isoformat()
    return True


def soltar_vencidas(zaia, est, agora, d):
    for cid, ate in list(est["pausas"].items()):
        if ate <= agora.isoformat():
            if not d.DRY_RUN:
                try:
                    zaia.chamar("remover_etiqueta_contato", contatoId=cid, etiquetaId=ETIQUETA)
                except Exception as erro:
                    d.log(f"annie repete: etiqueta não saiu ({type(erro).__name__})")
                    continue
            del est["pausas"][cid]
            d.log("annie repete: pausa de 4 h terminou, IA de volta no contato")


def ia_depois(zaia, conversa_id, desde, agora, d):
    """Respostas da IA da Za.Ia (execuções do roteiro) nesta conversa depois de `desde`. O fechador e os outros
    envios do despachante não entram: só o que a própria Za.Ia processou."""
    fmt = "%Y-%m-%dT%H:%M:%S.000Z"
    ini = desde.astimezone(d.timezone.utc).strftime(fmt)
    r = zaia.chamar("listar_atendimentos_ia", conversaId=conversa_id, limit=20, periodo={
        "inicio": ini, "fim": agora.astimezone(d.timezone.utc).strftime(fmt)}) or {}
    return [a for a in r.get("atendimentos", []) if (a.get("data") or "") > ini]


def conferir_pausa(zaia, conversa_id, cid, tel, nome, est, agora, d):
    """A pausa segurou? Em 07/12 (Heloíse) a IA da Za.Ia respondeu 6 vezes em 13 min depois da etiqueta e a etiqueta
    sumiu do contato. Se a IA respondeu depois da pausa, avisa a equipe uma vez, dizendo se a etiqueta ainda está lá.
    Não põe a etiqueta de volta: se alguém da equipe tirou, foi para a Annie voltar."""
    ate = est["pausas"][cid]
    chave = f"furou:{cid}:{ate}"
    inicio = datetime.fromisoformat(ate) - PAUSA + FOLGA_PAUSA
    if chave in est["avisos"] or agora < inicio:
        return 0
    try:
        execs = ia_depois(zaia, conversa_id, inicio, agora, d)
    except Exception as erro:
        d.log(f"annie repete: respostas da IA depois da pausa não lidas ({type(erro).__name__})")
        return 0
    if not execs:
        return 0
    c = _contato(zaia, tel)
    tem = bool(c and ETIQUETA in {e.get("id") for e in c.get("labels") or []})
    est["avisos"][chave] = agora.isoformat()
    if not tem:
        del est["pausas"][cid]  # a etiqueta já não é nossa para tirar depois das 4 h
    motivo = ("a etiqueta Bloquear IA está no contato, mas a Za.Ia não parou" if tem else
              "a etiqueta Bloquear IA saiu do contato antes da hora")
    avisar(zaia, nome, tel, f"⚠️ A pausa não segurou: a IA da Za.Ia respondeu {len(execs)} vez(es) depois dela "
                            f"({motivo}). Confira a conversa e, se precisar, responda à mão.", None, d)
    d.log(f"annie repete: pausa não segurou ({len(execs)} resposta(s) da IA; etiqueta "
          f"{'no contato' if tem else 'saiu'})")
    return 1


def avisar(zaia, nome, tel, o_que, pausou, d):
    final = f"final {tel[-4:]}" if tel else "sem telefone"
    fim = {True: "\nIA pausada nesta conversa por 4 h (etiqueta Bloquear IA). Se o contato escrever, responda à mão.",
           False: "\nA IA já estava desligada para este contato.", None: ""}[pausou]
    txt = f"{MARCA_AVISO} — {(nome or 'Contato').strip()} ({final})*\n{o_que}{fim}"
    if d.DRY_RUN:
        d.log("[simulação] avisaria a Annie repetindo no grupo")
        return
    zaia.chamar("enviar_mensagem_grupo", assinatura="ia", grupoId=d.GRUPO, texto=txt)


def rodada(zaia, conversas, tarefas, pendentes, agora, contagem, d):
    if os.environ.get("ANNIE_REPETE") == "0":
        return
    if _estado["ultima"] and agora - _estado["ultima"] < INTERVALO:
        return
    _estado["ultima"] = agora
    est = ler_estado()
    soltar_vencidas(zaia, est, agora, d)
    lidas, enviadas, feitos = 0, {}, 0

    # 1. tarefa reaberta pelo passo final
    for t, ant in pares_de_tarefas(tarefas, agora, d):
        tel = _tel(t)
        msgs = None
        if tel and lidas < MAX_LEITURAS:
            conv, msgs = conversas.de(tel)
            lidas += 1
            msgs = msgs if conv else None
            if msgs is not None:
                enviadas[t["contatoId"]] = msgs
        if not tarefa_repetida(t, ant, msgs, d):
            continue
        if not d.DRY_RUN:
            zaia.chamar("atualizar_tarefa", tarefaId=t["id"],
                        campos={"titulo": f"{MARCA_TAREFA}{ant['id']}) · {t.get('title') or ''}"[:200]})
            zaia.chamar("completar_tarefa", tarefaId=t["id"])
        t["completedAt"] = agora.isoformat()  # a limpeza das tarefas, que roda depois, já não mexe nela
        feitos += 1
        pausou = pausar(zaia, t["contatoId"], tel, est, agora, d)
        chave = f"tarefa:{t['id']}"
        if chave not in est["avisos"]:
            est["avisos"][chave] = agora.isoformat()
            nome = (RE_NOME_CONTATO.search(t.get("description") or "") or [None, ""])[1]
            avisar(zaia, nome, tel, f"Abriu de novo a tarefa depois de um \"ok\"/agradecimento: {t['id']} foi "
                                    f"concluída como repetida de {ant['id']}.", pausou, d)
        d.log("annie repete: tarefa repetida concluída" + (", IA pausada" if pausou else ""))

    # 2. mesma mensagem duas vezes (conversas com movimento recente)
    fmt = "%Y-%m-%dT%H:%M:%S.000Z"
    lista = zaia.chamar("listar_conversas", limit=50, periodo={
        "inicio": (agora - JANELA_MSG).astimezone(d.timezone.utc).strftime(fmt),
        "fim": agora.astimezone(d.timezone.utc).strftime(fmt)}) or {}
    for at in lista.get("atendimentos", []):
        conv = at.get("conversa") or {}
        tel = re.sub(r"\D", "", at.get("phone") or "")
        cid = (at.get("contact") or {}).get("id")
        if (cid in est["pausas"] and conv.get("id") and tel
                and _estado["visto"].get(cid) != at.get("lastMessageAt")):
            _estado["visto"][cid] = at.get("lastMessageAt")
            feitos += conferir_pausa(zaia, conv["id"], cid, tel, (at.get("contact") or {}).get("name")
                                     or at.get("name"), est, agora, d)
            continue
        if (not conv.get("id") or not cid or not tel or tel in d.EQUIPE or lidas >= MAX_LEITURAS
                or conv.get("status") not in ("OPEN", "ASSIGNED") or cid in est["pausas"]
                or _estado["visto"].get(cid) == at.get("lastMessageAt")):
            continue
        _estado["visto"][cid] = at.get("lastMessageAt")
        if cid not in enviadas:
            lidas += 1
            enviadas[cid] = conversas.de(tel)[1]
        b = mensagem_repetida(enviadas[cid], agora, d)
        chave = f"msg:{cid}:{b['createdAt'] if b else ''}"
        if not b or chave in est["avisos"]:
            continue
        est["avisos"][chave] = agora.isoformat()
        pausou = pausar(zaia, cid, tel, est, agora, d)
        feitos += 1
        avisar(zaia, (at.get("contact") or {}).get("name") or at.get("name"), tel,
               "Mandou de novo a mesma mensagem ao contato em poucos minutos.", pausou, d)
        d.log("annie repete: mensagem repetida na conversa" + (", IA pausada" if pausou else ""))

    # 3. agendamento repetido
    for p, motivo in agendamentos_repetidos(pendentes, enviadas, agora, d):
        if not d.DRY_RUN:
            falhas = est.setdefault("falhas_cancelar", {})
            if falhas.get(str(p["id"]), 0) >= 2:
                continue  # já tentou 2 vezes (em geral já foi enviado ou cancelado por fora): não insiste a cada volta
            try:
                zaia.chamar("cancelar_agendamento", agendamentoId=p["id"])
            except Exception as erro:
                falhas[str(p["id"])] = falhas.get(str(p["id"]), 0) + 1
                d.log(f"annie repete: agendamento não cancelado ({type(erro).__name__}: {str(erro)[:120]})")
                continue
        p["status"] = "CANCELLED"
        feitos += 1
        d.log(f"annie repete: mensagem agendada cancelada ({motivo})")
        chave = f"agendamento:{p['id']}"
        if chave not in est["avisos"]:
            est["avisos"][chave] = agora.isoformat()
            c = p.get("contact") or {}
            avisar(zaia, c.get("name"), re.sub(r"\D", "", c.get("phone") or ""),
                   f"Cancelei uma mensagem agendada repetida ({motivo}).", None, d)

    if feitos:
        contagem["annie_repete"] = contagem.get("annie_repete", 0) + feitos
    if not d.DRY_RUN:
        gravar_estado(est, agora)
