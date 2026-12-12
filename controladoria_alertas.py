"""Controladoria, itens 4, 5 e 6 (pedido do Dr. Lucas em 27/11/2026, feitos em 03/12). Sem IA.

4. Confirmação de protocolo: prazo (agenda PRAZO) concluído no EasyJur vira aviso ao responsável, UMA vez só por
   prazo, quando nada confirma o protocolo. Confirma (pedido do Dr. Lucas, 04/12: petição simples quase nunca vai ao
   Drive): (a) MOVIMENTAÇÃO do processo no EasyJur, que é onde chegam o push do PJe e as publicações: andamento com
   "peti", "juntad" ou "protocol" no texto (Juntada de petição, de manifestação, de recurso, petição protocolada...)
   desde o cadastro do prazo. Despacho, decisão, publicação ou certidão NÃO confirmam (Dr. Lucas, 04/12: podem não
   ter nada a ver com o cumprimento do prazo); (b) arquivo novo na pasta do cliente no Drive; (c) arquivo novo
   no GED (do processo ou do próprio prazo). Prazo sem processo vinculado: usa o número de processo da descrição
   ou os processos ativos do cliente (até 3).
   "Arquivo novo" = criado ou editado desde o cadastro do prazo, em qualquer subpasta da pasta do cliente, fora de
   "Docs de Prova" (lá ficam os documentos que o cliente manda). Quem olha o Drive é a ponte do Google Agenda
   (ação "arquivos_desde", versão 3; desde a versão 4 a pasta é achada também pela busca tolerante do Painel,
   inclusive na pasta OC: 22 de 22 clientes testados em 03/12, eram 12). Sem a ponte nova o prazo fica "não conferido": não vai aviso a ninguém (para
   não avisar à toa) e o relatório da semana mostra quantos ficaram sem conferir.
5. Publicação parada: publicação pendente no EasyJur (sem LIDA) e sem prazo cadastrado há mais de 24 h vira alerta
   ao responsável; com mais de 48 h vai também ao Dr. Lucas. A data de cadastro do EasyJur vem sem hora, então a
   conta começa no fim do dia do cadastro (garante as 24 h e as 48 h). Cópias da mesma publicação (mesmo processo
   e mesmo dia de disponibilização) contam uma vez; se uma delas foi lida ou ganhou prazo, a família sai da lista.
   Responsável = dono do nome monitorado (Dra. Danielle, Dra. Fernanda); nome sem dono vai ao Dr. Lucas.
   Desde 04/12 também sai do aviso a publicação tratada direto no EasyJur: PRAZO ou TAREFA ligado a ela, ou no mesmo
   processo cadastrado depois dela (só quando o processo tem uma publicação parada). Ver separar_tratadas (5b);
   essa reação vai também para a base de decisões, com canal "easyjur" (5c, D70).
   Os itens 4 e 5 vão JUNTOS: uma mensagem por pessoa por dia útil, entre 15h e 18h de Belém, só se houver algo.
   Desde 12/12 (pedido do Dr. Lucas: "virou ruído") ele NÃO recebe mais o bloco "paradas há mais de 48 h" nem as
   pendências de quem não tem WhatsApp: tudo isso vai para o Painel de Gestão, aba Controladoria
   (controladoria_painel.py), junto com o quadro de prazos e todos os vencidos em aberto. No WhatsApp dele fica só o
   protocolo a confirmar dos prazos em que ele mesmo é o responsável. A mensagem das advogadas ganhou blocos
   numerados, com o que é e o que fazer (12/12).
6. Resumo da semana, sexta entre 16h e 19h: prazos cumpridos (e quantos depois do fatal), vencidos em aberto, sem
   responsável, publicações paradas e protocolo sem peça. Desde 12/12 vai só para o painel (parte "semana").

Toda mensagem começa com "📌 *Controladoria" e sai com a assinatura das outras automáticas (assinatura="ia").
Antes de enviar, confere no privado se a de hoje (ou o aviso daquele prazo) já foi.
Gasto no EasyJur: cerca de 3 listagens por dia + 2 consultas ao GED por prazo concluído sem arquivo no Drive;
o relatório da sexta, mais 4 a 6 listagens. Repositório PÚBLICO: o log leva só contagens.
"""
import json
import os
import re
from datetime import date, datetime, timedelta, timezone

import controladoria
import matinal
import secretaria
from retorno import ADVOGADOS

BRT = timezone(timedelta(hours=-3))
LUCAS = 344268
NOMES_MONITORADOS = {"17065673": 344269, "17161964": 344269, "26088398": 378457}   # idNome → advogada (audiencias.py)
HORA_ALERTA = (15, 18)
HORA_SEMANA = (16, 19)
INICIO_DIA = "📌 *Controladoria · pendências"
INICIO_SEMANA = "📌 *Controladoria · semana"
INICIO_ACOMP = "📌 *Controladoria · acompanhamento"
DIA_CONFERENCIA = date(2026, 12, 4)   # conferência do 1º envio ao Dr. Lucas (pedido de 03/12), 16h30–19h
DIA_AJUSTE = date(2026, 12, 11)       # balanço de 1 semana com as perguntas de ajuste, 17h–19h
HORA_CONFERENCIA = (16, 19)
HORA_AJUSTE = (17, 19)
JANELA_PUB = 30            # dias de disponibilização olhados (Dr. Lucas, 03/12: o pendente com mais de 30 dias foi
                           # marcado como lido em lote, 206 publicações, e o acervo antigo não entra no aviso)
JANELA_PROT = 7            # prazos concluídos nos últimos 7 dias
FOLGA_PROT = 1             # o aviso de protocolo só sai a partir do dia seguinte à conclusão
MAX_LINHAS = 20
MARCA_PZ = re.compile(r"🔖 PZ-(\d+)")

_estado = {"dia": None, "semana": None}
_mem = {}


def _log(msg):
    print(f"[{datetime.now(BRT):%d/%m %H:%M:%S}] controladoria (alertas): {msg}", flush=True)


_texto, _data = controladoria._texto, controladoria._data


# ---------------------------------------------------------------- estado (avisos de protocolo já dados)
def _arquivo():
    pasta = os.environ.get("ESTADO_DIR") or (os.path.expanduser("~/despachante/estado")
                                             if os.environ.get("PLANTAO_LOCAL") == "vps" else "")
    return os.path.join(pasta, "controladoria_alertas.json") if pasta else ""


def ler_estado():
    try:
        import banco
        if banco.disponivel():
            e = banco.ler_estado("controladoria_alertas")
            if e is not None:
                return dict({"protocolo": {}}, **e)
    except Exception:
        pass
    arq = _arquivo()
    if arq and os.path.exists(arq):
        try:
            with open(arq, encoding="utf-8") as f:
                return dict({"protocolo": {}}, **json.load(f))
        except (OSError, ValueError):
            pass
    return dict({"protocolo": {}}, **json.loads(json.dumps(_mem)))


def gravar_estado(e, hoje):
    corte = (hoje - timedelta(days=60)).isoformat()
    e["protocolo"] = {k: v for k, v in e.get("protocolo", {}).items() if v >= corte}
    e["easyjur_reg"] = {k: v for k, v in e.get("easyjur_reg", {}).items() if v >= corte}
    _mem.clear()
    _mem.update(json.loads(json.dumps(e)))
    try:
        import banco
        if banco.disponivel():
            banco.gravar_estado("controladoria_alertas", e)
    except Exception:
        pass
    arq = _arquivo()
    if arq:
        os.makedirs(os.path.dirname(arq), exist_ok=True)
        with open(arq + ".tmp", "w", encoding="utf-8") as f:
            json.dump(e, f, ensure_ascii=False)
        os.replace(arq + ".tmp", arq)


def mensagens_do_privado(zaia, tel):
    conv = (zaia.chamar("buscar_conversa_por_telefone", telefone=tel) or {}).get("conversa")
    if not conv:
        return []
    # expandir: a seção dentro da "🌇 *Seu fim de dia" também conta como já enviada (matinal.py, D78)
    return matinal.expandir([m for m in (zaia.chamar("ler_conversa", conversaId=conv["id"]) or {}).get("messages", [])
                             if m.get("sender") != "CONTACT"])


def ja_enviado(msgs, inicio, hoje):
    return any(secretaria.sem_assinatura(m.get("content")).startswith(inicio)
               and secretaria.ler_iso(m["createdAt"]).astimezone(BRT).date() == hoje for m in msgs)


def prazos_ja_avisados(msgs):
    return {x for m in msgs for x in MARCA_PZ.findall(m.get("content") or "")}


# ---------------------------------------------------------------- 5. publicações paradas
def dono(pub):
    return NOMES_MONITORADOS.get(str(pub.get("idNome") or ""), LUCAS)


def publicacoes_da_janela(ej, hoje):
    itens = []
    for pagina in range(1, 11):
        r = ej.chamar("list_publicacoes", data_disponibilizacao_inicio=(hoje - timedelta(days=JANELA_PUB)).isoformat(),
                      data_disponibilizacao_fim=hoje.isoformat(), page=pagina, page_size=100) or {}
        itens += r.get("data") or []
        if pagina >= int((r.get("meta") or {}).get("total_pages") or 1):
            break
    return itens


def publicacoes_paradas(pubs, hoje):
    """[{'pub','dono','dias'}]: famílias (processo + dia) todas pendentes, sem prazo, cadastradas há 2+ dias
    (= mais de 24 h contadas do fim do dia do cadastro). 'dias' 3+ = mais de 48 h."""
    familias = {}
    for p in pubs:
        chave = (str(p.get("numProcesso") or p.get("codPublicacao")), str(p.get("dataDisponibilizacao"))[:10])
        familias.setdefault(chave, []).append(p)
    paradas = []
    for membros in familias.values():
        if any(p.get("status") != "A" or p.get("lida") or int(p.get("prazo_cadastrado") or 0) for p in membros):
            continue
        matriz = next((p for p in membros if not p.get("codPublicacaoVinculada")), membros[0])
        cad = _data(matriz.get("dataCadastro") or matriz.get("dataDisponibilizacao"))
        if not cad:
            continue
        dias = (hoje - cad).days
        if dias >= 2:
            paradas.append({"pub": matriz, "dono": dono(matriz), "dias": dias})
    paradas.sort(key=lambda x: (-x["dias"], str(x["pub"].get("numProcesso"))))
    return paradas


# ---------------------------------------------------------------- 5b. tratamento feito direto no EasyJur (04/12)
# Pedido do Dr. Lucas (04/12/2026): a Dra. Danielle não usa LIDA nem PRAZO pelo WhatsApp; abre a publicação no
# EasyJur e marca o prazo lá. Fórmula ("tratada em algum canal"), da mais forte para a mais fraca:
#   1. a publicação (ou uma cópia) está lida, descartada ou com prazo_cadastrado no EasyJur (já era assim; o LIDA,
#      OK e PRAZO do WhatsApp também caem aqui, porque marcam a publicação no EasyJur);
#   2. há PRAZO ou TAREFA ligado à publicação (codigo_publicacao), em aberto ou concluído;
#   3. há PRAZO ou TAREFA no MESMO processo cadastrado no dia da disponibilização ou depois, e o processo não tem
#      outra publicação parada na janela (com duas paradas não dá para saber qual foi tratada: as duas avisam).
# NÃO contam (podem esconder prazo real): andamento (a maioria chega sozinha do tribunal), arquivo no GED ou no
# Drive (pode ser documento do cliente), audiência cadastrada pelo robô (audiencias.py), etapa de workflow e
# agenda cancelada. Consulta que falha = sem sinal = continua no aviso. Na dúvida, avisa.
TIPOS_TRATAMENTO = ("PRAZO", "TAREFA")
INICIO_REG_EASYJUR = date(2026, 12, 4)   # base de decisões: tratamento pelo EasyJur conta a partir daqui (D70)


def _agenda_humana(a):
    return (str(a.get("tipo") or "").upper() in TIPOS_TRATAMENTO and a.get("status") != "S"
            and not int(a.get("id_principal") or 0)
            and "automaticamente" not in secretaria.norm(_texto(a.get("descricao"))))


def _agendas(ej, **filtro):
    try:
        r = ej.chamar("list_agenda", page_size=50, **filtro) or {}
    except Exception as erro:
        if type(erro).__name__ == "OrcamentoEasyJur":
            raise
        return []   # consulta falhou: sem sinal, a publicação continua no aviso
    return [a for a in r.get("data") or [] if _agenda_humana(a)]


def _num(pub):
    return re.sub(r"\D", "", str(pub.get("numProcesso") or ""))


def sinal_easyjur(ej, pub, unica_do_processo):
    """Agenda (PRAZO/TAREFA) que mostra que a publicação foi tratada no EasyJur, ou None."""
    cod = str(pub.get("codPublicacao") or "")
    ags = _agendas(ej, cod_publicacao=cod) if cod else []
    if not ags and unica_do_processo and _num(pub):
        disp = _data(pub.get("dataDisponibilizacao") or pub.get("dataCadastro"))
        if disp:
            ags = [a for a in _agendas(ej, n_processo=str(pub["numProcesso"]), data_cadastro_inicio=disp.isoformat())
                   if (_data(a.get("data_cadastro")) or date.min) >= disp]
    ags.sort(key=lambda a: (str(a.get("tipo")).upper() != "PRAZO", str(a.get("data_cadastro") or "")))
    return ags[0] if ags else None


def separar_tratadas(ej, paradas):
    """(ainda paradas, tratadas no EasyJur [(x, agenda)]). Só tira do aviso o que tem sinal claro."""
    por_proc = {}
    for x in paradas:
        if _num(x["pub"]):
            por_proc[_num(x["pub"])] = por_proc.get(_num(x["pub"]), 0) + 1
    restam, tratadas = [], []
    for x in paradas:
        ag = sinal_easyjur(ej, x["pub"], por_proc.get(_num(x["pub"])) == 1)
        (tratadas.append((x, ag)) if ag else restam.append(x))
    return restam, tratadas


# ---------------------------------------------------------------- 5c. reação vinda do EasyJur na base de decisões (D70)
def sugestoes_do_resumo(msgs_por_adv):
    """{código da publicação: (adv_id, nº do item, item, hora do resumo)} dos resumos das 7h30 lidos no privado."""
    mapa = {}
    for adv_id, msgs in msgs_por_adv.items():
        for m in msgs:
            corpo = secretaria.sem_assinatura(m.get("content"))
            if m.get("sender") == "CONTACT" or not corpo.startswith("*Bom dia, Dra.") or "🔖" not in corpo:
                continue
            quando = secretaria.ler_iso(m["createdAt"])
            for num, it in secretaria.itens_do_resumo(corpo).items():
                if it["ref"][0] == "P":
                    mapa[str(it["ref"][1])] = (adv_id, num, it, quando)   # em ordem: fica o resumo mais novo
    return mapa


def reacao_easyjur(it, membros, agenda):
    """(reação, extras) no mesmo vocabulário do WhatsApp (controladoria_decisoes.REACOES)."""
    sugerido = (it.get("workflow") or (None,))[0]
    if agenda and str(agenda.get("tipo")).upper() == "TAREFA":
        return "tarefa", {"resultado": "easyjur", "id_processo": agenda.get("processo")}
    if agenda:
        wf = int(agenda.get("subtipo") or 0) or None
        extra = {"resultado": "easyjur", "id_processo": agenda.get("processo"),
                 "fatal": _data(agenda.get("data_fim")), "interno": _data(agenda.get("data"))}
        if wf and wf == sugerido:
            return "aceitou", extra
        if wf:
            return "trocou", dict(extra, escolhido=wf)
        return "prazo_manual", extra
    if any(int(p.get("prazo_cadastrado") or 0) for p in membros):
        return "prazo_manual", {"resultado": "easyjur"}
    return ("so_ciencia" if it.get("sugestao") == "so_ciencia" else "lida"), {"resultado": "easyjur"}


def _familias(pubs):
    familias = {}
    for p in pubs:
        chave = (str(p.get("numProcesso") or p.get("codPublicacao")), str(p.get("dataDisponibilizacao"))[:10])
        familias.setdefault(chave, []).append(p)
    return familias


def registrar_reacoes_easyjur(ej, pubs, tratadas, msgs_por_adv, estado, agora, ja_decididas=None):
    """Anota UMA vez cada publicação (cadastrada desde 04/12) tratada pelo EasyJur sem reação dela pelo WhatsApp:
    as lidas/com prazo no EasyJur e as 'tratadas' achadas por separar_tratadas. Devolve quantas anotou.
    Só códigos internos e datas (a trava controladoria_decisoes.seguro confere antes de gravar)."""
    import controladoria_decisoes as cd
    feitos = estado.setdefault("easyjur_reg", {})
    if ja_decididas is None:
        try:
            local = agora.astimezone(BRT)
            ja_decididas = {str(r.get("cod_pub")) for m in {f"{local:%Y-%m}", cd.mes_anterior(local)}
                            for r in cd.ler_mes(m) if r.get("cod_pub")}
        except Exception as erro:
            _log(f"base de decisões não lida ({type(erro).__name__}): reações do EasyJur ficam para a próxima")
            return 0
    ja_decididas = set(ja_decididas) | {str(r.get("cod_pub")) for r in cd._pendentes if r.get("cod_pub")}
    agenda_de = {str(x["pub"].get("codPublicacao")): ag for x, ag in tratadas}
    sugestoes = sugestoes_do_resumo(msgs_por_adv)
    regs = []
    for membros in _familias(pubs).values():
        cods = {str(p.get("codPublicacao")) for p in membros}
        if cods & ja_decididas or cods & set(feitos):
            continue
        cad = _data(membros[0].get("dataCadastro") or membros[0].get("dataDisponibilizacao"))
        if not cad or cad < INICIO_REG_EASYJUR:
            continue
        matriz = next((p for p in membros if not p.get("codPublicacaoVinculada")), membros[0])
        agenda = next((agenda_de[c] for c in cods if c in agenda_de), None)
        marcada = any(p.get("status") != "A" or p.get("lida") or int(p.get("prazo_cadastrado") or 0) for p in membros)
        if not agenda and not marcada:
            continue   # ainda sem tratamento (ou não chegou às 24 h: é olhada quando virar parada)
        if marcada and not agenda:
            agenda = sinal_easyjur(ej, matriz, False)   # só a agenda ligada à publicação, para saber o workflow
        cod = next((c for c in sorted(cods) if c in sugestoes), str(matriz.get("codPublicacao")))
        adv_id, num, it, quando = sugestoes.get(cod) or (dono(matriz), None, {"ref": ("P", cod), "workflow": None},
                                                         None)
        if adv_id not in ADVOGADOS or adv_id == LUCAS:   # D67: publicações do Dr. Lucas e da Dra. Diva ficam fora
            continue
        reacao, extra = reacao_easyjur(it, membros, agenda)
        regs.append(cd.registro(ADVOGADOS[adv_id], num, it, reacao, agora, quando, canal="easyjur", **extra))
        for c in cods:
            feitos[c] = agora.astimezone(BRT).date().isoformat()
    if regs:
        cd.anotar(regs, _log)
    return len(regs)


def linha_pub(x):
    p = x["pub"]
    cad = _data(p.get("dataCadastro") or p.get("dataDisponibilizacao"))
    onde = _texto(p.get("varaDescricao") or p.get("orgao"))[:60]
    onde = controladoria.nome_proprio(onde) if onde == onde.upper() else onde
    partes = [n.strip() for n, _ in secretaria.RE_PARTE_PUB.findall(p.get("conteudoPublicacao") or "")][:2]
    quem = f" ({controladoria.nome_proprio(' x '.join(partes))})" if partes else ""
    proc = f"processo {p['numProcesso']}" if p.get("numProcesso") else "publicação sem número de processo"
    return (f"• {proc[0].upper() + proc[1:]}{quem}" + (f", {onde}" if onde else "")
            + f": publicação de {cad:%d/%m}, parada há {x['dias']} dias.")


# ---------------------------------------------------------------- 4. confirmação de protocolo
def prazos_concluidos(ej, inicio, fim):
    itens = []
    for pagina in range(1, 11):
        r = ej.chamar("list_agenda", tipo="PRAZO", status="C", data_conclusao_inicio=inicio.isoformat(),
                      data_conclusao_fim=fim.isoformat(), page=pagina, page_size=100) or {}
        itens += r.get("data") or []
        if pagina >= int((r.get("meta") or {}).get("total_pages") or 1):
            break
    # etapas de workflow ficam de fora: conta o prazo principal
    return [i for i in itens if not int(i.get("id_principal") or 0)]


def _quando_arquivo(a):
    for k in ("created_at", "data_cadastro", "dataCadastro", "data", "criado", "updated_at"):
        d = _data(a.get(k))
        if d:
            return d
    return None


def ged_tem_arquivo(ej, modulo, id_modulo, desde):
    if not id_modulo:
        return False
    try:
        arqs = (ej.chamar("list_ged", modulo=modulo, id_modulo=int(id_modulo), page_size=50) or {}).get("data") or []
    except Exception as erro:
        if type(erro).__name__ == "OrcamentoEasyJur":
            raise
        return False
    return any((_quando_arquivo(a) or desde) >= desde for a in arqs)


RE_CNJ = re.compile(r"\b\d{7}-?\d{2}\.?\d{4}\.?\d\.?\d{2}\.?\d{4}\b")
# só o que confirma ENVIO de peça; busca do EasyJur no texto do andamento, sem acento e sem maiúsculas
MOV_PROTOCOLO = ("peti", "juntad", "protocol")


def processos_do_prazo(ej, item):
    """Ids dos processos a conferir: o vinculado; senão o número na descrição; senão os ativos do cliente (até 3)."""
    if int(item.get("processo") or 0):
        return [int(item["processo"])]
    ids = []
    for num in RE_CNJ.findall(str(item.get("descricao") or ""))[:2]:
        r = (ej.chamar("list_processos", numero=num, buscar_processos=3, page_size=2) or {}).get("data") or []
        ids += [p.get("id_processo") or p.get("id") for p in r]
    if not ids and int(item.get("cliente") or 0):
        r = (ej.chamar("list_processos", id_cliente=int(item["cliente"]), status="1", page_size=3) or {}).get("data") or []
        ids += [p.get("id_processo") or p.get("id") for p in r]
    return [int(i) for i in dict.fromkeys(ids) if i][:3]


def movimentacao_confirma(ej, item, desde, conclusao):
    """True se o processo andou de um jeito que confirma o protocolo (ver o item 4 do topo)."""
    try:
        procs = processos_do_prazo(ej, item)
        ate = (conclusao + timedelta(days=90)).isoformat()
        for pid in procs:
            for termo in MOV_PROTOCOLO:
                r = ej.chamar("list_andamentos", id_processo=pid, conteudo=termo, data_inicio=desde.isoformat(),
                              data_fim=ate, page_size=1) or {}
                if r.get("data"):
                    return True
    except Exception as erro:
        if type(erro).__name__ == "OrcamentoEasyJur":
            raise
    return False


def drive_padrao(nome, desde):
    import agenda_google
    return agenda_google.arquivos_desde(nome, desde)


def conferir_protocolo(ej, item, drive):
    """'ok' (tem arquivo novo), 'sem_peca', 'sem_pasta' (não achou a pasta do cliente nem arquivo no GED) ou
    'nao_conferido' (ponte do Drive fora ou desatualizada e nada no GED)."""
    conclusao = _data(item.get("data_conclusao")) or date.today()
    desde = _data(item.get("data_cadastro")) or conclusao - timedelta(days=30)
    desde = max(desde, conclusao - timedelta(days=60))
    if movimentacao_confirma(ej, item, desde, conclusao):
        return "ok"
    nome = _texto(item.get("nome_cliente"))
    resp = None
    if nome:
        try:
            resp = drive(nome, desde)
        except Exception as erro:
            if not _estado.get("ponte_falhou"):
                _log(f"ponte do Drive recusou: {type(erro).__name__} (os prazos ficam sem conferir)")
            _estado["ponte_falhou"] = True
            resp = None
    if resp and resp.get("arquivos"):
        return "ok"
    if ged_tem_arquivo(ej, "agenda", item.get("id"), desde) or ged_tem_arquivo(ej, "processos", item.get("processo"), desde):
        return "ok"
    if resp is None:
        return "nao_conferido" if nome else "sem_pasta"
    return "sem_peca" if resp.get("pastas") else "sem_pasta"


def protocolos_sem_peca(ej, inicio, fim, drive, ja=()):
    """[(item, situação)] dos prazos concluídos entre inicio e fim sem peça; situação 'nao_conferido' também volta."""
    saida = []
    for item in prazos_concluidos(ej, inicio, fim):
        if str(item.get("id")) in ja:
            continue
        s = conferir_protocolo(ej, item, drive)
        if s != "ok":
            saida.append((item, s))
    return saida


def linha_prot(item, situacao):
    """Sem código desde 04/12: quem evita repetir o aviso é o estado (controladoria_alertas no banco/arquivo); a marca
    antiga "🔖 PZ-n" de mensagens já enviadas continua sendo lida."""
    concl = _data(item.get("data_conclusao"))
    cliente = controladoria.nome_proprio(item.get("nome_cliente")) or "Sem cliente vinculado"
    acao, proc = controladoria.assunto(item)
    obs = (" Não achei a pasta do cliente no Drive." if situacao == "sem_pasta" else "")
    return (f"• *{cliente}*: {acao}" + (f" (processo {proc})" if proc else "")
            + ("" if acao.endswith("…") and not proc else ".")
            + f" Concluído em {concl:%d/%m}." + obs)   # o porquê vai uma vez só, no "O que é" do bloco (12/12)


def resp_do_prazo(item):
    return item.get("id_advogado") if item.get("id_advogado") in ADVOGADOS else LUCAS


# ---------------------------------------------------------------- mensagem do dia
def _lista(linhas):
    """Itens numerados (1), 2)...), no máximo MAX_LINHAS; o resto vira "… e mais N"."""
    itens = [ln[2:] if ln.startswith("• ") else ln for ln in linhas]
    extra = len(itens) - MAX_LINHAS
    return ("\n".join(f"{k}) {t}" for k, t in enumerate(itens[:MAX_LINHAS], 1))
            + (f"\n_… e mais {extra}._" if extra > 0 else ""))


def mensagem_dia(adv_id, hoje, pubs, escalonadas, prots, nomes):
    blocos = []
    natural = controladoria.secretario_no_ar()
    if pubs:
        blocos.append(f"⏳ *Publicações sem providência ({len(pubs)})*\n"
                      "_O que é: chegaram há mais de 24 h e seguem sem leitura, prazo ou tarefa no EasyJur._\n"
                      + _lista([linha_pub(x) for x in pubs])
                      + ("\n👉 _O que fazer: me diga o que fazer com cada uma, do seu jeito (por exemplo: \"a do "
                         "processo 0001234 é só ciência\", \"cadastra o prazo de contestação\" ou \"essa não é "
                         "minha\") que eu cuido no EasyJur._" if natural else
                         "\n👉 _O que fazer: responda LIDA ou PRAZO no resumo das 7h30, ou trate na tela de "
                         "Publicações._"))
    if escalonadas:
        por = {}
        for x in escalonadas:
            por.setdefault(x["dono"], []).append(x)
        partes = [f"👤 *{nomes.get(k, 'Sem dono')}*\n" + _lista([linha_pub(x) for x in v])
                  for k, v in sorted(por.items(), key=lambda kv: nomes.get(kv[0], ""))]
        blocos.append("🔺 *Paradas há mais de 48 h* (a responsável já foi avisada)\n" + "\n".join(partes))
    if prots:
        blocos.append(f"📁 *Protocolo a confirmar ({len(prots)})*\n"
                      "_O que é: prazos que você concluiu no EasyJur, mas o processo ainda não mostra juntada da "
                      "peça e não há peça nova na pasta do cliente nem no GED._\n"
                      + _lista([linha_prot(i, s) for i, s in prots])
                      + "\n👉 _O que fazer: se já protocolou, nada; a juntada aparece sozinha quando o tribunal"
                      + " registrar (ou salve a peça na pasta do cliente no Drive)."
                      + (" Se concluiu por engano, me diga que eu reabro." if natural else "")
                      + " Este aviso vem uma vez só._")
    if not blocos:
        return None
    adv = ADVOGADOS[adv_id]
    qtd = "um assunto" if len(blocos) == 1 else f"{len(blocos)} assuntos"
    partes = controladoria.em_partes(f"{INICIO_DIA} de {hoje:%d/%m}*",
                                     f"{adv['nome']}, boa tarde. Ficou pendente com você ({qtd}):", blocos, "")
    return [p.rstrip() for p in partes]


def rodada_dia(zaia, ej, hoje, drive, enviar=True, agora=None):
    nomes = {k: v["nome"] for k, v in ADVOGADOS.items()}
    pubs = publicacoes_da_janela(ej, hoje)
    # 04/12: tratada direto no EasyJur (prazo/tarefa ligado à publicação ou no processo) sai do aviso
    paradas, tratadas = separar_tratadas(ej, publicacoes_paradas(pubs, hoje))
    estado = ler_estado()
    msgs = {k: mensagens_do_privado(zaia, v["tel"]) for k, v in ADVOGADOS.items()}
    reg_ej = 0
    if enviar:
        try:
            reg_ej = registrar_reacoes_easyjur(ej, pubs, tratadas, msgs, estado,
                                               agora or datetime.now(timezone.utc))
        except Exception as erro:
            if type(erro).__name__ == "OrcamentoEasyJur":
                raise
            _log(f"reações do EasyJur não anotadas: {type(erro).__name__}")
    for x in {x for m in msgs.values() for x in prazos_ja_avisados(m)}:   # aviso dado por outro plantão
        estado["protocolo"].setdefault(x, hoje.isoformat())
    ja = set(estado["protocolo"])
    inicio = hoje - timedelta(days=JANELA_PROT)
    fim = hoje - timedelta(days=FOLGA_PROT)
    todos = protocolos_sem_peca(ej, inicio, fim, drive)   # o painel mostra todos; o WhatsApp, só os não avisados
    prots = [(i, s) for i, s in todos if str(i.get("id")) not in ja]
    nao_conf = sum(1 for _, s in prots if s == "nao_conferido")
    prots = [(i, s) for i, s in prots if s != "nao_conferido"]
    if enviar:
        painel_do_dia(ej, hoje, paradas, todos, nomes)
    enviados = 0
    for adv_id, adv in ADVOGADOS.items():
        if adv_id == LUCAS:   # 12/12: ao Dr. Lucas, só o protocolo dos prazos dele; o resto está no painel
            meus, esc = [], []
            meus_prots = [(i, s) for i, s in prots if i.get("id_advogado") == LUCAS]
        else:
            meus, esc = [x for x in paradas if x["dono"] == adv_id], []
            meus_prots = [(i, s) for i, s in prots if resp_do_prazo(i) == adv_id]
        textos = mensagem_dia(adv_id, hoje, meus, esc, meus_prots, nomes)
        if not textos or not enviar or ja_enviado(msgs[adv_id], INICIO_DIA, hoje):
            continue
        matinal.entregar(zaia, adv["tel"], "Controladoria", textos, agora)   # até 18h10: vai na mensagem das 18h15
        for i, _ in meus_prots:
            estado["protocolo"][str(i.get("id"))] = hoje.isoformat()
        enviados += 1
    hist = estado.setdefault("historico", {})
    if enviados or hoje.isoformat() not in hist:   # outro plantão que só achou "já enviado" não apaga o registro
        hist[hoje.isoformat()] = {
            "enviadas": enviados, "nao_conferido": nao_conf,
            "por": {adv["chave"]: {"pubs": sum(1 for x in paradas if x["dono"] == k),
                                   "prots": sum(1 for i, _ in prots if resp_do_prazo(i) == k)}
                    for k, adv in ADVOGADOS.items()},
            "esc": sum(1 for x in paradas if x["dono"] != LUCAS and x["dias"] >= 3), "tratadas_easyjur": len(tratadas)}
    for d in [d for d in hist if d < (hoje - timedelta(days=30)).isoformat()]:
        del hist[d]
    gravar_estado(estado, hoje)
    _log(f"{enviados} mensagem(ns); publicações paradas {len(paradas)} "
         f"(mais de 48 h {sum(1 for x in paradas if x['dias'] >= 3)}); tratadas no EasyJur {len(tratadas)}; "
         f"reações do EasyJur anotadas {reg_ej}; protocolo sem peça {len(prots)}, não conferido {nao_conf}")
    return enviados


def painel_do_dia(ej, hoje, paradas, prots, nomes):
    """Controladoria no Painel de Gestão (12/12): prazos (o quadro da manhã, de novo à tarde), todos os vencidos em
    aberto, publicações sem providência e protocolo a confirmar. Falha aqui não trava a rotina."""
    import controladoria_painel as cp
    try:
        por_adv, sem_resp, nomes_pz = controladoria.montar(ej, hoje)
        cp.gravar("prazos", cp.prazos(por_adv, sem_resp, {**nomes_pz, **nomes}))
        cp.gravar("vencidos", cp.vencidos(vencidos_abertos(ej), nomes))
    except Exception as erro:
        if type(erro).__name__ == "OrcamentoEasyJur":
            raise
        _log(f"painel: prazos não lidos ({type(erro).__name__})")
    cp.gravar("publicacoes", cp.publicacoes(paradas, nomes, LUCAS))
    cp.gravar("protocolo", cp.protocolo(prots, nomes))


# ---------------------------------------------------------------- 6. relatório semanal
def vencidos_abertos(ej):
    itens = []
    for pagina in range(1, 6):
        r = ej.chamar("list_agenda", tipo="PRAZO", status="AT", page=pagina, page_size=100) or {}
        itens += r.get("data") or []
        if pagina >= int((r.get("meta") or {}).get("total_pages") or 1):
            break
    return [i for i in itens if not int(i.get("id_principal") or 0)]


def mensagem_semana(hoje, cumpridos, vencidos, sem_resp, paradas, prots, nao_conf, nomes):
    segunda = hoje - timedelta(days=hoje.weekday())
    atraso = sum(1 for i in cumpridos if (_data(i.get("data_conclusao")) or hoje) > (_data(i.get("data_fim")) or hoje))
    por_dono = {}
    for x in paradas:
        por_dono[x["dono"]] = por_dono.get(x["dono"], 0) + 1
    quem = ", ".join(f"{nomes.get(k, '?')} {n}" for k, n in sorted(por_dono.items(), key=lambda kv: -kv[1]))
    def n(qtd, um, varios, zero="nenhum"):
        return f"{zero} {um}" if not qtd else f"*{qtd}* {um if qtd == 1 else varios}"
    frase = [f"Nesta semana foram cumpridos {n(len(cumpridos), 'prazo', 'prazos')}"
             + (f", {atraso} depois da data fatal" if atraso else "") + ".",
             f"Ficaram {n(len(vencidos), 'prazo vencido', 'prazos vencidos')} em aberto e "
             f"{n(len(sem_resp), 'prazo', 'prazos')} sem responsável.",
             f"Há {n(len(paradas), 'publicação parada', 'publicações paradas', 'nenhuma')} há mais de 24 h"
             + (f" ({quem})" if quem else "") + ".",
             f"E {n(len(prots), 'prazo foi concluído', 'prazos foram concluídos')} sem peça nova na pasta do cliente"
             + (f" (outros {nao_conf} não deu para conferir, porque a ponte do Drive está desatualizada)" if nao_conf
                else "") + "."]
    linhas = [f"{INICIO_SEMANA} de {segunda:%d/%m} a {hoje:%d/%m}*", "Dr. Lucas, o resumo da semana da controladoria.",
              "", " ".join(frase)]
    if vencidos:
        linhas += ["", "🔴 *Vencidos em aberto*"] + [
            controladoria.linha(i) + f" Responsável: {nomes.get(i.get('id_advogado'), _texto(i.get('advogado')) or 'ninguém')}."
            for i in sorted(vencidos, key=lambda i: str(i.get("data_fim")))[:8]]
        if len(vencidos) > 8:
            linhas.append(f"_… e mais {len(vencidos) - 8}, que aparecem no quadro de cada manhã._")
    if prots:
        linhas += ["", "📁 *Concluídos sem peça na pasta*"] + [linha_prot(i, s) for i, s in prots[:8]]
    linhas += ["", "_Se quiser que eu dê baixa, mude uma data ou troque o responsável de algum, é só me dizer aqui._"
               if controladoria.secretario_no_ar() else ""]
    return "\n".join(linhas).rstrip()


def rodada_semana(zaia, ej, hoje, drive, enviar=True, agora=None):
    nomes = {k: v["nome"] for k, v in ADVOGADOS.items()}
    segunda = hoje - timedelta(days=hoje.weekday())
    cumpridos = prazos_concluidos(ej, segunda, hoje)
    vencidos = vencidos_abertos(ej)
    sem_resp = [i for i in controladoria.prazos_abertos(ej, hoje) if not i.get("id_advogado")]
    paradas, _ = separar_tratadas(ej, publicacoes_paradas(publicacoes_da_janela(ej, hoje), hoje))
    prots = protocolos_sem_peca(ej, segunda, hoje, drive)
    nao_conf = sum(1 for _, s in prots if s == "nao_conferido")
    prots = [(i, s) for i, s in prots if s != "nao_conferido"]
    texto = mensagem_semana(hoje, cumpridos, vencidos, sem_resp, paradas, prots, nao_conf, nomes)
    enviado = False
    if enviar:   # 12/12: no painel, não mais no WhatsApp do Dr. Lucas
        import controladoria_painel as cp
        atraso = sum(1 for i in cumpridos
                     if (_data(i.get("data_conclusao")) or hoje) > (_data(i.get("data_fim")) or hoje))
        enviado = bool(cp.gravar("semana", [
            ["Semana", f"{segunda:%d/%m} a {hoje:%d/%m}"],
            ["Prazos cumpridos", str(len(cumpridos))],
            ["Cumpridos depois da data fatal", str(atraso)],
            ["Vencidos em aberto", str(len(vencidos))],
            ["Prazos sem responsável", str(len(sem_resp))],
            ["Publicações paradas há mais de 24 h", str(len(paradas))],
            ["Concluídos sem confirmação de protocolo", str(len(prots))],
            ["Não deu para conferir no Drive", str(nao_conf)]]))
    _log(f"resumo da semana {'no painel' if enviado else 'não gravado'}; cumpridos {len(cumpridos)}, vencidos "
         f"{len(vencidos)}, sem responsável {len(sem_resp)}, paradas {len(paradas)}, protocolo sem peça {len(prots)}")
    return texto


# ---------------------------------------------------------------- acompanhamento pedido pelo Dr. Lucas (03/12)
def _linha_dia(d, h):
    por = h.get("por") or {}
    partes = [f"{ADVOGADOS[k]['nome']} {v['pubs']} publ. + {v['prots']} prot."
              for k in ADVOGADOS for v in [por.get(ADVOGADOS[k]["chave"]) or {"pubs": 0, "prots": 0}]]
    return f"• {date.fromisoformat(d):%d/%m}: " + "; ".join(partes) + (f"; {h['esc']} há mais de 48 h" if h.get("esc") else "")


def mensagem_conferencia(hoje, hist):
    h = hist.get(hoje.isoformat())
    if not h:
        return (f"{INICIO_ACOMP} · 1º envio*\n_Dr. Lucas, conferência do 1º dia das pendências._\n\n"
                "⚠️ A rodada das 15h não registrou envio hoje. Vale olhar o log do plantão (\"controladoria (alertas)\").")
    return "\n".join([
        f"{INICIO_ACOMP} · 1º envio*", "_Dr. Lucas, conferência do 1º dia das pendências (15h)._", "",
        f"Mensagens enviadas: *{h.get('enviadas', 0)}*", _linha_dia(hoje.isoformat(), h),
        f"Prazos concluídos sem conferir no Drive: {h.get('nao_conferido', 0)}", "",
        "_Se alguma advogada estranhar o volume ou um aviso de protocolo vier errado, leve o caso a uma conversa com "
        "o Claude (tema controladoria). No dia 11/12 chega o balanço da semana com as perguntas de ajuste._"])


def mensagem_ajuste(hoje, hist):
    dias = sorted(d for d in hist if d <= hoje.isoformat())[-7:]
    linhas = [f"{INICIO_ACOMP} · 1 semana*", "_Dr. Lucas, balanço da 1ª semana das pendências da controladoria._", ""]
    if dias:
        linhas += [_linha_dia(d, hist[d]) for d in dias]
        tot = {k: sum((hist[d].get("por") or {}).get(v["chave"], {}).get("pubs", 0) for d in dias) / len(dias)
               for k, v in ADVOGADOS.items()}
        linhas += ["", "Média de publicações paradas por dia: "
                   + "; ".join(f"{ADVOGADOS[k]['nome']} {v:.1f}" for k, v in tot.items())]
    else:
        linhas.append("⚠️ Não achei registro de envio nesta semana.")
    linhas += ["", "*Para ajustar (responda numa conversa com o Claude, tema controladoria):*",
               "1. O horário das 15h às 18h está bom, ou prefere de manhã?",
               f"2. O limite de {MAX_LINHAS} itens por bloco está bom?",
               "3. O alerta de mais de 48 h para o senhor ajuda ou virou ruído?",
               "4. Algum aviso de protocolo veio errado (peça estava em outro lugar)?"]
    return "\n".join(linhas)


def rodada_acompanhamento(zaia, hoje, local, enviar=True):
    if hoje == DIA_CONFERENCIA and (local.hour, local.minute) >= (HORA_CONFERENCIA[0], 30) \
            and local.hour < HORA_CONFERENCIA[1]:
        qual, texto_fn = "1º envio", mensagem_conferencia
    elif hoje == DIA_AJUSTE and HORA_AJUSTE[0] <= local.hour < HORA_AJUSTE[1]:
        qual, texto_fn = "1 semana", mensagem_ajuste
    else:
        return None
    if _estado.get("acomp") == hoje:
        return None
    _estado["acomp"] = hoje
    tel = ADVOGADOS[LUCAS]["tel"]
    if not enviar or ja_enviado(mensagens_do_privado(zaia, tel), INICIO_ACOMP, hoje):
        return None
    zaia.chamar("enviar_mensagem", assinatura="ia", numero=tel, texto=texto_fn(hoje, ler_estado().get("historico") or {}))
    _log(f"acompanhamento ({qual}) enviado ao Dr. Lucas")
    return qual


# ---------------------------------------------------------------- entrada do plantão
def rodada(zaia, ej_fn, agora=None, contagem=None, drive=None, enviar=True):
    agora = agora or datetime.now(timezone.utc)
    contagem = contagem if contagem is not None else {}
    drive = drive or drive_padrao
    local = agora.astimezone(BRT)
    hoje = local.date()
    if local.weekday() >= 5:
        return None
    _estado["ponte_falhou"] = False
    feito = None
    ej = None
    if HORA_ALERTA[0] <= local.hour < HORA_ALERTA[1] and _estado["dia"] != hoje:
        _estado["dia"] = hoje   # uma tentativa por plantão e por dia, mesmo se falhar (poupa a cota)
        ej = ej_fn()
        if not secretaria.e_feriado(ej, hoje):
            contagem["controladoria_pendencias"] = rodada_dia(zaia, ej, hoje, drive, enviar, agora)
            feito = "dia"
    if local.weekday() == 4 and HORA_SEMANA[0] <= local.hour < HORA_SEMANA[1] and _estado["semana"] != hoje:
        _estado["semana"] = hoje
        ej = ej or ej_fn()
        rodada_semana(zaia, ej, hoje, drive, enviar, agora)   # sexta-feira com feriado também recebe o relatório
        feito = "semana"
    if rodada_acompanhamento(zaia, hoje, local, enviar):
        feito = feito or "acompanhamento"
    return feito
