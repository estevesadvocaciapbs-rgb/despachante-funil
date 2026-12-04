"""Análise da documentação na agenda do EasyJur depois do contrato assinado (Dr. Lucas, reunião de 04/12/2026).

Até 04/12 a lista de documentos e o plano do caso ficavam só no WhatsApp do advogado e se perdiam. Agora:

1. Contrato assinado no ZapSign (o ficha_cliente já lê a lista a cada 30 min e a deixa em ficha_cliente._estado["docs"]):
   aqui se monta, com a IA (o mesmo modelo e a mesma base da lista da reunião, lista_documentos), a LISTA BÁSICA de
   documentos pela tese do caso (imprescindíveis e recomendáveis), conferida com os nomes dos arquivos que já estão em
   Docs de Prova, e as dúvidas da IA.
2. Cria no EasyJur uma TAREFA para o advogado responsável no DIA ÚTIL SEGUINTE à assinatura, com a descrição começando
   por "Analisar documentação - <cliente>" (a API da agenda não tem título: a 1ª linha da descrição faz esse papel) e,
   bem explicado, o briefing, a análise prévia do que chegou, a lista pedida, o que falta, as dúvidas e os próximos
   passos. Quem abre a agenda entende o caso sem o WhatsApp.
   A descrição NUNCA traz o nome "Revisão da documentação": esse é o nome da tarefa final da rotina Pós-reunião (D85),
   que a Etapa G procura para criar o card do Trello e que o resgate.py usa para acordá-la.
3. No WhatsApp vai só um aviso breve ("Coloquei na sua agenda de amanhã a análise da documentação de Fulano"). Com o
   Secretário com IA no ar, a lista básica fica como plano dele: só vai ao cliente com o "pode mandar" do advogado
   (regra 1), e o que for enviado vira a nota "📋 DOCUMENTOS PEDIDOS" que a cobrança (Pós-reunião, M4 a M6) usa.
4. A lista básica fica guardada (estado/lista_basica.json, por celular, 60 dias) para a lista COMPLEMENTAR da reunião
   (lista_documentos) pedir só o que faltar, e para ela comentar na mesma agenda.
5. Trabalhista (decisão de 04/12): o aviso sugere a reunião complementar da advogada com o cliente; o Secretário agenda
   se o advogado disser dia e hora. Nada vai ao cliente sozinho.

Advogado responsável: o do último ATENDIMENTO do cliente no EasyJur (quem atendeu, como na D85 sem resposta no grupo);
sem atendimento, o da área (trabalhista e previdenciário: Dra. Danielle; cível e tributário: Dr. Lucas; família e
criminal: Dra. Fernanda). Se o grupo escolher outro (nota ⚖️), ele muda o responsável na própria agenda.
Só contratos assinados depois de NO_AR (sem fila antiga). Desligar: segredo ANALISE_DOCUMENTACAO=0.
O log não leva nome nem telefone (repositório público); o estado guarda celular, nome e itens só no VPS.
"""
import json
import os
import re
from datetime import datetime, timedelta, timezone

BRT = timezone(timedelta(hours=-3))
NO_AR = datetime(2026, 12, 4, 21, 0, tzinfo=timezone.utc)     # 18h de Belém de 04/12/2026
POR_RODADA = 2
TENTAR_POR = timedelta(days=2)
GUARDAR = timedelta(days=60)
PLANO_VALE = timedelta(days=3)
MAX_DESCRICAO = 7000
ESPERA_MOTIVO = timedelta(hours=3)   # sem o "por que fechou" do fechador no grupo, espera até 3 h depois da assinatura
LIMITE_CONVERSA = 30000
MSGS_CONVERSA = 80
TITULO = "Analisar documentação"
_estado = {"visto": None}
_mem = {}

ADV_AREA = {"trabalhista": "danielle", "previdenciario": "danielle", "civel": "lucas", "tributario": "lucas",
            "familia": "fernanda", "criminal": "fernanda"}
RE_AREA_KIT = [("previdenciario", r"previd|inss|bpc|loas"), ("trabalhista", r"trabalh|reclamant"),
               ("criminal", r"crimin|penal"), ("tributario", r"tribut"), ("familia", r"famil"),
               ("civel", r"civel|consum|geral")]

ESQUEMA = {
    "type": "object",
    "properties": {
        "briefing": {"type": "string"},
        "tese_principal": {"type": "string"},
        "teses_secundarias": {"type": "array", "items": {"type": "string"}},
        "analise_recebidos": {"type": "string"},
        "documentos": {"type": "array", "items": {
            "type": "object",
            "properties": {"documento": {"type": "string"}, "detalhe": {"type": "string"},
                           "para_provar": {"type": "string"},
                           "prioridade": {"type": "string", "enum": ["imprescindivel", "recomendavel"]},
                           "situacao": {"type": "string", "enum": ["falta", "recebido", "conferir"]}},
            "required": ["documento", "detalhe", "para_provar", "prioridade", "situacao"],
            "additionalProperties": False}},
        "duvidas": {"type": "array", "items": {"type": "string"}},
        "motivos_fechamento": {"type": "string"},
        "combinado_com_cliente": {"type": "array", "items": {"type": "string"}},
        "pontos_de_atencao": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["briefing", "tese_principal", "teses_secundarias", "analise_recebidos", "documentos", "duvidas",
                 "motivos_fechamento", "combinado_com_cliente", "pontos_de_atencao"],
    "additionalProperties": False,
}

INSTRUCOES = """Você ajuda o escritório Esteves Advocacia logo depois que um cliente ASSINA o contrato. Recebe o \
briefing da triagem (o que o cliente contou à assistente virtual), a área, as teses já apontadas, as mensagens do \
fechamento no grupo da equipe (parecer do analista e "por que fechou", quando houver), a conversa do escritório com o \
cliente no WhatsApp e os NOMES dos arquivos que o cliente já mandou (não o conteúdo). Resuma para o advogado tudo o \
que ele precisa saber do caso e Monte a LISTA BÁSICA de documentos que o cliente precisa mandar \
para o caso andar, pela tese do caso, usando a BASE DO ESCRITÓRIO abaixo (documentos por tipo de caso e o que ganhou \
e perdeu casos parecidos na Justiça). Depois haverá uma reunião com o advogado e uma lista complementar: aqui vai só \
o que a tese exige e o briefing mostra.

Regras:
- briefing: até 90 palavras, para o advogado que vai abrir a agenda: quem é o caso (sem nome, CPF, telefone nem \
endereço), o que aconteceu, o que o cliente quer, prazos ou riscos citados. Só o que está no briefing; nunca invente.
- tese_principal / teses_secundarias: chaves da BASE ("chave:" no título); use as TESES JÁ APONTADAS como ponto de \
partida e corrija se o briefing mostrar outra coisa. Sem tese que se encaixe: "" e [].
- documentos: no máximo 12, um por item, linguagem simples para o cliente, do mais importante ao menos importante. \
prioridade "imprescindivel" (sem ele a ação fica comprometida) ou "recomendavel" (fortalece a prova). para_provar: até \
8 palavras, o fato que prova. detalhe: até 10 palavras, letra minúscula no começo, ou "".
- situacao: "recebido" se um arquivo entregue claramente é esse documento (pelo sentido do nome); "conferir" se talvez \
seja (nome vago, como "IMG_123" ou "documento"); "falta" se não há arquivo para ele.
- Não peça CPF, RG, carteira de identidade nem foto do documento: vêm pelo contrato assinado no ZapSign.
- analise_recebidos: até 60 palavras sobre os arquivos que já chegaram: o que parecem ser, o que não parece servir ao \
caso, o que precisa ser aberto para conferir. Deixe claro que a análise é só pelos nomes. Sem arquivos: "".
- duvidas: até 4 perguntas curtas que o advogado precisa esclarecer com o cliente (fatos que faltam no briefing, \
prova que o cliente talvez não tenha, risco que a base mostra). Nunca invente fato. Sem dúvidas: [].
- motivos_fechamento: até 80 palavras, por que o escritório aceitou o caso: nota e decisão do parecer, o que sustenta \
a tese, provas que o cliente diz ter, tirados do grupo, da conversa e do briefing. Sem essas fontes, diga só o que o \
briefing mostra e que o parecer não foi achado.
- combinado_com_cliente: até 6 itens curtos com o que o ESCRITÓRIO (Annie, fechador ou advogado) disse ou prometeu ao \
cliente na conversa: honorários como foram ditos, o que vai ser pedido, próximos passos, prazos, reunião, documentos \
pedidos. Só o que está escrito nas mensagens do escritório; nada de promessa que não aparece. Nada combinado: [].
- pontos_de_atencao: até 5 itens curtos: alertas do parecer (prescrição, urgência, outro advogado, prova frágil), \
contradições entre briefing e conversa, expectativa do cliente acima do que foi combinado, risco que a base mostra.
- Em todos os campos: sem nome, CPF, telefone, e-mail nem endereço de ninguém; não copie diagnóstico ou doença.
"""


# ---------------------------------------------------------------- estado
def _pasta_estado():
    return os.environ.get("ESTADO_DIR") or (os.path.expanduser("~/despachante/estado")
                                            if os.environ.get("PLANTAO_LOCAL") == "vps" else "")


def _arquivo(nome):
    p = _pasta_estado()
    return os.path.join(p, nome) if p else ""


def _ler(nome, vazio):
    arq = _arquivo(nome)
    if arq and os.path.exists(arq):
        try:
            with open(arq, encoding="utf-8") as f:
                return dict(vazio, **json.load(f))
        except (OSError, ValueError):
            pass
    return dict(vazio, **json.loads(json.dumps(_mem.get(nome) or {})))


def _gravar(nome, e):
    _mem[nome] = json.loads(json.dumps(e))
    arq = _arquivo(nome)
    if arq:
        os.makedirs(os.path.dirname(arq), exist_ok=True)
        with open(arq + ".tmp", "w", encoding="utf-8") as f:
            json.dump(e, f, ensure_ascii=False)
        os.replace(arq + ".tmp", arq)


def ler_estado():
    return _ler("analise_documentacao.json", {"feitos": [], "pendentes": {}})


def gravar_estado(e):
    e["feitos"] = e["feitos"][-400:]
    _gravar("analise_documentacao.json", e)


def ler_basica(tel):
    """A lista básica do contrato deste celular (para a lista complementar da reunião), ou None."""
    if not tel:
        return None
    x = _ler("lista_basica.json", {}).get(tel)
    if not x:
        return None
    try:
        if datetime.now(timezone.utc) - datetime.fromisoformat(x["quando"]) > GUARDAR:
            return None
    except (KeyError, ValueError):
        return None
    return x


def gravar_basica(tel, info, agora):
    todos = _ler("lista_basica.json", {})
    for k in [k for k, v in todos.items() if agora - datetime.fromisoformat(v.get("quando", agora.isoformat())) > GUARDAR]:
        todos.pop(k)
    todos[tel] = dict(info, quando=agora.isoformat())
    _gravar("lista_basica.json", todos)


# ---------------------------------------------------------------- dados do contrato
def assinado_em(doc):
    """Quando o cliente assinou (signers[].signed_at; senão a última atualização do documento)."""
    for s in doc.get("signers") or []:
        if s.get("status") == "signed" and s.get("signed_at"):
            v = s["signed_at"]
            break
    else:
        v = doc.get("last_update_at") or doc.get("created_at") or ""
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00")[:32])
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def area_do_kit(nome_doc, d):
    t = d.sem_acento(nome_doc or "").lower()
    return next((a for a, rx in RE_AREA_KIT if re.search(rx, t)), "")


def area_normal(area, d):
    a = d.sem_acento(area or "").lower()
    for chave, rx in RE_AREA_KIT + [("familia", r"\bvd\b")]:
        if re.search(rx, a):
            return chave
    return ""


def proximo_dia_util(ej, dia):
    import secretaria
    x = dia + timedelta(days=1)
    for _ in range(15):
        if x.weekday() < 5 and not secretaria.e_feriado(ej, x):
            return x
        x += timedelta(days=1)
    return x


def advogado_do_caso(ej, pessoa_id, area, d):
    """(chave em secretario_ia.ADVS ou 'diva', id no EasyJur). Último atendimento do cliente; senão pela área."""
    import secretario_ia as s
    if pessoa_id:
        try:
            itens = (ej.chamar("list_agenda", cliente=int(pessoa_id), tipo="ATENDIMENTO", ordenacao="1",
                               page_size=20) or {}).get("data") or []
            itens = sorted(itens, key=lambda i: str(i.get("data") or ""), reverse=True)
            por_id = {v: k for k, v in s.EQUIPE_EASYJUR.items() if k != "thalyta"}
            for i in itens:
                k = por_id.get(int(i.get("id_advogado") or 0))
                if k:
                    return k, s.EQUIPE_EASYJUR[k]
        except Exception as erro:
            d.log(f"análise da documentação: atendimento não lido ({type(erro).__name__})")
    k = ADV_AREA.get(area, "danielle")
    return k, s.EQUIPE_EASYJUR[k]


# ---------------------------------------------------------------- IA
def montar(info, cliente=None):
    import lista_documentos as ld
    if cliente is None:
        import anthropic
        cliente = anthropic.Anthropic(max_retries=3)
    arquivos = "\n".join(f"- {x}" for x in (info.get("arquivos") or [])[:200]) or "(nenhum arquivo na pasta ainda)"
    previas = ", ".join(x for x in [info.get("tese_previa")] + list(info.get("teses_previas") or []) if x)
    corpo = (f"ÁREA: {info.get('area') or 'não informada'} (kit assinado: {info.get('kit') or '?'})\n"
             + (f"TESES JÁ APONTADAS: {previas}\n" if previas else "")
             + f"BRIEFING DA TRIAGEM:\n{ld.mascarar(info.get('briefing') or '(sem briefing achado)')[:20000]}\n\n"
             f"FECHAMENTO NO GRUPO DA EQUIPE (parecer e por que fechou):\n"
             f"{ld.mascarar(info.get('grupo') or '(nada achado no grupo)')[:20000]}\n\n"
             f"CONVERSA DO ESCRITÓRIO COM O CLIENTE (mais recentes por último):\n"
             f"{ld.mascarar(info.get('conversa') or '(conversa não lida)')[:LIMITE_CONVERSA]}\n\n"
             f"ARQUIVOS QUE O CLIENTE JÁ MANDOU (Docs de Prova):\n{arquivos}")
    resp = cliente.messages.create(
        model=ld.MODELO, max_tokens=12000,
        output_config={"effort": ld.ESFORCO, "format": {"type": "json_schema", "schema": ESQUEMA}},
        system=[{"type": "text", "text": INSTRUCOES},
                {"type": "text", "text": "BASE DO ESCRITÓRIO\n\n" + ld.conhecimento(info.get("area"))}],
        messages=[{"role": "user", "content": corpo}])
    if resp.stop_reason in ("refusal", "max_tokens"):
        raise RuntimeError(f"resposta da IA: {resp.stop_reason}")
    res = json.loads(next(b.text for b in resp.content if b.type == "text"))
    docs = [x for x in res.get("documentos") or [] if (x.get("documento") or "").strip()]
    docs.sort(key=lambda x: x.get("prioridade") == "recomendavel")
    res["documentos"] = docs[:ld.MAX_ITENS]
    validas = ld.chaves_de_tese()
    res["tese_principal"] = res.get("tese_principal") if res.get("tese_principal") in validas else ""
    res["teses_secundarias"] = [x for x in res.get("teses_secundarias") or []
                                if x in validas and x != res["tese_principal"]][:3]
    res["duvidas"] = [x for x in res.get("duvidas") or [] if x.strip()][:4]
    res["combinado_com_cliente"] = [x for x in res.get("combinado_com_cliente") or [] if x.strip()][:6]
    res["pontos_de_atencao"] = [x for x in res.get("pontos_de_atencao") or [] if x.strip()][:5]
    return res


# ---------------------------------------------------------------- textos
SITUACAO = {"recebido": "✅ já chegou (conferir o arquivo)", "conferir": "🔍 talvez já tenha chegado: abrir e conferir",
            "falta": "❌ falta"}


def _linha_doc(i, x, mascarar):
    det = " ".join(mascarar(x.get("detalhe") or "").split()).rstrip(".")
    prova = " ".join(mascarar(x.get("para_provar") or "").split()).rstrip(".")
    return (f"{i}) {' '.join(mascarar(x['documento']).split()).rstrip('.')}" + (f" ({det})" if det else "")
            + (f". Prova: {prova}" if prova else "") + f". {SITUACAO.get(x.get('situacao'), '❌ falta')}")


def descricao_agenda(nome, info, res, adv_nome, quando_assinou, trabalhista):
    """Texto da agenda: 1ª linha = título. Quem abrir entende o caso sem o WhatsApp."""
    import lista_documentos as ld
    m = ld.mascarar
    nomes = ld.chaves_de_tese()
    docs = res["documentos"]
    prim = [x for x in docs if x.get("prioridade") != "recomendavel"]
    extra = [x for x in docs if x.get("prioridade") == "recomendavel"]
    falta = [x for x in docs if x.get("situacao") != "recebido"]
    def itens(lista, vazio):
        return [f"- {' '.join(m(x).split())}" for x in lista or []] or [vazio]

    L = [f"{TITULO} - {nome}", "",
         f"Contrato assinado em {quando_assinou:%d/%m/%Y às %Hh%M} ({info.get('kit') or 'kit do ZapSign'}). "
         f"Área: {info.get('area_rotulo') or info.get('area') or 'não identificada'}. Responsável: {adv_nome}.",
         "", "1. BRIEFING DO CASO", " ".join(m(res.get("briefing") or "Sem briefing da triagem achado.").split()),
         "", "2. POR QUE O CONTRATO FOI FECHADO",
         " ".join(m(res.get("motivos_fechamento") or "Parecer do fechamento não achado.").split()),
         "", "3. TESE (base do DJEN)"]
    if res.get("tese_principal"):
        L.append(f"Principal: {nomes.get(res['tese_principal'], res['tese_principal'])}")
        if res.get("teses_secundarias"):
            L.append("Secundárias: " + "; ".join(nomes.get(x, x) for x in res["teses_secundarias"]))
    else:
        L.append("Nenhuma tese da base se encaixou com segurança: definir na análise.")
    L += ["", "4. O QUE FOI COMBINADO COM O CLIENTE (pela conversa)"]
    L += itens(res.get("combinado_com_cliente"), "Nada específico achado na conversa: conferir.")
    L += ["", "5. PONTOS DE ATENÇÃO"] + itens(res.get("pontos_de_atencao"), "Nenhum apontado.")
    L += ["", "6. ANÁLISE PRÉVIA DO QUE JÁ CHEGOU (pela IA, só pelos nomes dos arquivos em Docs de Prova)",
          " ".join(m(res.get("analise_recebidos") or "").split())
          or ("Nenhum arquivo do cliente na pasta até agora." if not info.get("arquivos") else "Sem observações."),
          "", "7. DOCUMENTOS PEDIDOS: LISTA BÁSICA PELA TESE"]
    if prim:
        L += ["Imprescindíveis:"] + [_linha_doc(i, x, m) for i, x in enumerate(prim, 1)]
    if extra:
        L += ["Recomendáveis:"] + [_linha_doc(i, x, m) for i, x in enumerate(extra, len(prim) + 1)]
    if not docs:
        L.append("A IA não apontou documento além do contrato: conferir.")
    L += ["", "8. O QUE FALTA"]
    L.append("; ".join(" ".join(m(x["documento"]).split()).rstrip(".") for x in falta) + "."
             if falta else "Pela lista básica, nada (conferir os arquivos).")
    L += ["", "9. DÚVIDAS DA IA"] + itens(res.get("duvidas"), "Nenhuma.")
    L += ["", "10. PRÓXIMOS PASSOS",
          "- A lista básica só vai ao cliente com o OK do advogado: responda ao Secretário no WhatsApp (\"pode "
          "mandar\", \"tira o 3\"). Enviada, vira a nota DOCUMENTOS PEDIDOS no contato e a cobrança segue por ela."]
    if trabalhista:
        L.append("- Marcar a reunião complementar com o cliente (decisão de 04/12). Gravada, chega a lista "
                 "complementar, só com o que faltar, e ela é comentada nesta agenda.")
    else:
        L.append("- Se houver reunião com o cliente e ela for gravada, a lista complementar (só o que faltar) é "
                 "comentada nesta agenda.")
    L += ["- Documentação completa: a rotina Pós-reunião confere e abre a tarefa de revisão final (D85).", "",
          "Gerado automaticamente pela IA a partir do briefing, do fechamento no grupo, da conversa com o cliente e da "
          "pasta do cliente. Conferir antes de usar."]
    return "\n".join(L)[:MAX_DESCRICAO]


def aviso_breve(adv, nome, dia, hoje, n_faltam, com_plano, trabalhista, sem_contato):
    import secretario_ia as s
    trat = "o senhor" if adv == "lucas" else "a senhora"
    quando = "para amanhã" if dia == hoje + timedelta(days=1) else f"para {s_dia(dia)}"
    t = (f"{s.MARCA} {s.ADVS[adv]['nome']}, *{nome}* assinou o contrato. Coloquei na sua agenda do EasyJur, {quando}, "
         "a análise da documentação, com o caso, o porquê do fechamento, o que foi combinado com o cliente, o que já "
         "chegou, a lista básica de documentos e as minhas dúvidas.")
    if com_plano:
        t += (f" A lista básica ({n_faltam} documento{'s' if n_faltam != 1 else ''}) está pronta para ir ao cliente: "
              f"se {trat} quiser, é só dizer *pode mandar*.")
    elif sem_contato:
        t += " Não achei o WhatsApp do cliente com certeza: a lista está na agenda para mandar pelo painel."
    if trabalhista:
        t += " Sugiro também marcar a reunião complementar com ele; me diga o dia e a hora que eu agendo."
    return t


DIAS = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")


def s_dia(dia):
    return f"{DIAS[dia.weekday()]}, {dia:%d/%m}"


def plano_basico(nome, res, contato, adv, agora):
    import lista_documentos as ld
    import secretario_ia as s
    faltam = [x for x in res["documentos"] if x.get("situacao") != "recebido"]
    texto = ld.texto_cliente(nome, faltam, abertura=ld.ABERTURA_BASICA)
    return {"criado": agora.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
            "vale_ate": (agora + PLANO_VALE).astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
            "origem": "lista_documentos", "cliente": nome,
            "contatos": {contato["id"]: {"tel": contato["tel"], "nome": contato["nome"]}},
            "acoes": [{"tipo": "mensagem_cliente", "contato_id": contato["id"], "texto": texto},
                      {"tipo": "nota", "contato_id": contato["id"],
                       "texto": ld.texto_nota(texto, s.ADVS[adv], agora, "lista básica do contrato")}]}


# ---------------------------------------------------------------- um contrato
def contato_zaia(zaia, tels):
    for tel in tels:
        cs = (zaia.chamar("buscar_contatos", query=tel, limit=5) or {}).get("contatos", [])
        c = [x for x in cs if re.sub(r"\D", "", x.get("phone") or "") == tel]
        if len(c) == 1 and c[0].get("id"):
            return {"id": c[0]["id"], "tel": tel, "nome": c[0].get("name") or ""}
    return None


def contexto_do_caso(zaia, tels, d, agora):
    """Briefing da Annie, mensagens do fechamento no grupo (parecer e "por que fechou") e a conversa com o cliente.
    Devolve {'briefing', 'grupo', 'motivo', 'conversa'}; o que não for lido fica vazio."""
    import fechador
    out = {"briefing": "", "grupo": "", "motivo": False, "conversa": ""}
    try:
        grupo = zaia.chamar("ler_grupo", grupoId=d.GRUPO, limit=100) or {}
        tarefas = (zaia.chamar("listar_tarefas", limit=100) or {}).get("tarefas", [])
        leads = d.leads_recentes(grupo, tarefas, agora, janela_h=24 * 60)
        achado = next((x for x in leads if x.get("tel") in tels), None)
        out["briefing"] = (achado or {}).get("texto") or ""
        do_caso = [m.get("content") or "" for m in grupo.get("mensagens", [])
                   if m.get("sender") == "AGENT" and any(f"({t})" in (m.get("content") or "") for t in tels)
                   and not d.eh_briefing(m.get("content") or "")]   # o briefing já vai à parte
        out["grupo"] = "\n\n---\n\n".join(do_caso[-6:])
        out["motivo"] = any(fechador.MARCA_MOTIVO in x for x in do_caso)
    except Exception as erro:
        d.log(f"análise da documentação: grupo não lido ({type(erro).__name__})")
    try:
        conv = (zaia.chamar("buscar_conversa_por_telefone", telefone=tels[0]) or {}).get("conversa") or {}
        msgs = (zaia.chamar("ler_conversa", conversaId=conv["id"]) or {}).get("messages", []) if conv.get("id") else []
        msgs = sorted(msgs, key=lambda m: m.get("createdAt") or "")[-MSGS_CONVERSA:]
        out["conversa"] = "\n".join(
            f"[{'Cliente' if m.get('sender') == 'CONTACT' else 'Escritório'}] {' '.join((m.get('content') or '').split())}"
            for m in msgs if (m.get("content") or "").strip())
    except Exception as erro:
        d.log(f"análise da documentação: conversa não lida ({type(erro).__name__})")
    return out


def preparar(zaia, ej, doc, d, agora):
    """Junta o que a IA precisa. Sem efeito colateral."""
    import ficha_cliente as fc
    import lista_documentos as ld
    import pasta_cliente as pc
    dados = fc.dados_do_contrato(doc, d)
    if not dados or not dados["nome"] or not dados["tels"]:
        return None
    nome = ld.titulo(dados["nome"]) if dados["nome"].isupper() else dados["nome"]
    tels = dados["tels"]
    salvo = next((ld.ler_teses(t) for t in tels if ld.ler_teses(t)), None) or {}
    ctx = contexto_do_caso(zaia, tels, d, agora)
    briefing = ctx["briefing"]
    area = (area_normal(salvo.get("area"), d) or (area_normal(d.classificar(briefing)[0] or "", d) if briefing else "")
            or area_do_kit(doc.get("name"), d))
    if not salvo.get("principal") and briefing:
        p, s_ = ld.teses_marcadas(briefing)
        salvo = dict(salvo, principal=p, secundarias=s_)
    arquivos = []
    pastas = pc.ler_estado()["pastas"]
    pasta = next((pastas[t] for t in tels if pastas.get(t)), None)
    if pasta and pasta.get("id"):
        try:
            import agenda_google
            arquivos = [a.get("nome") if isinstance(a, dict) else str(a)
                        for a in (agenda_google.listar_docs(pasta["id"]) or {}).get("arquivos") or []]
        except Exception as erro:
            d.log(f"análise da documentação: pasta não lida ({type(erro).__name__})")
    pessoa, _ = fc.achar_pessoa(dados, d)
    return {"nome": nome, "tels": tels, "area": area, "kit": doc.get("name") or "",
            "area_rotulo": {"previdenciario": "Previdenciário", "trabalhista": "Trabalhista", "civel": "Cível",
                            "tributario": "Tributário", "familia": "Família", "criminal": "Criminal"}.get(area, ""),
            "briefing": briefing, "grupo": ctx["grupo"], "conversa": ctx["conversa"], "motivo": ctx["motivo"],
            "tese_previa": salvo.get("principal", ""),
            "teses_previas": salvo.get("secundarias", []), "arquivos": [a for a in arquivos if a],
            "pessoa_id": (pessoa or {}).get("id")}


def processar(zaia, ej, doc, d, agora, cliente_ia=None):
    """Cria a agenda e avisa. Devolve {'agenda', 'adv', 'aviso'} (sem nome) ou None se não há o que fazer."""
    import lista_documentos as ld
    quando = assinado_em(doc) or agora
    info = preparar(zaia, ej, doc, d, agora)
    if not info:
        return None
    if not info["motivo"] and agora - quando < ESPERA_MOTIVO:
        return "esperar"   # o fechador costuma pôr o "por que fechou" no grupo minutos depois da assinatura
    ja = (ej.chamar("list_agenda", tipo="TAREFA", descricao=f"{TITULO} - {info['nome']}",
                    data_cadastro_inicio=(agora - timedelta(days=10)).astimezone(BRT).date().isoformat(),
                    page_size=5) or {}).get("data") or []
    if ja:   # já criada (estado perdido ou 2º kit do mesmo cliente): não repete
        d.log("análise da documentação: agenda já existia")
        return None
    res = montar(info, cliente_ia)
    adv, adv_id = advogado_do_caso(ej, info["pessoa_id"], info["area"], d)
    dia = proximo_dia_util(ej, quando.astimezone(BRT).date())
    import secretario_ia as s
    adv_nome = s.ADVS[adv]["nome"] if adv in s.ADVS else "Dra. Diva"
    trabalhista = info["area"] == "trabalhista"
    desc = descricao_agenda(info["nome"], info, res, adv_nome, quando.astimezone(BRT), trabalhista)
    contato = contato_zaia(zaia, info["tels"])
    if d.DRY_RUN:
        d.log("análise da documentação: simulação (agenda não criada)")
        return {"agenda": None, "adv": adv, "aviso": "simulação", "desc": desc}
    args = {"tipo": "TAREFA", "id_advogado": adv_id, "data": dia.isoformat(), "data_fim": dia.isoformat(),
            "descricao": desc}
    if info["pessoa_id"]:
        args["cliente"] = int(info["pessoa_id"])
    try:
        r = ej.chamar("create_agenda", **args) or {}
    except Exception as erro:
        if "cliente" not in args or "422" not in str(erro):
            raise
        args.pop("cliente")
        r = ej.chamar("create_agenda", **args) or {}
    agenda_id = ((r.get("data") or {}) if isinstance(r, dict) else {}).get("id")
    if contato:
        gravar_basica(contato["tel"], {"itens": [{"documento": x["documento"], "prioridade": x["prioridade"],
                                                  "situacao": x["situacao"]} for x in res["documentos"]],
                                       "agenda": agenda_id, "adv": adv}, agora)
        try:
            ld.gravar_teses(contato["tel"], info["area"], res.get("tese_principal"), res.get("teses_secundarias"),
                            "analise_documentacao", agora)
        except OSError:
            pass
    faltam = [x for x in res["documentos"] if x.get("situacao") != "recebido"]
    aviso_adv = adv if adv in s.ADVS else "lucas"   # agenda da Dra. Diva: aviso ao Dr. Lucas (como as gravações)
    hoje = agora.astimezone(BRT).date()
    pendente = {"adv": aviso_adv, "nome": info["nome"], "dia": dia.isoformat(), "hoje": hoje.isoformat(),
                "trabalhista": trabalhista, "contato": contato,
                "plano": plano_basico(info["nome"], res, contato, aviso_adv, agora) if contato and faltam else None,
                "n": len(faltam), "agenda": agenda_id}
    return {"agenda": agenda_id, "adv": adv, "pendente": pendente}


def avisar(zaia, p, agora, d):
    """Aviso breve ao advogado; com o Secretário no ar, a lista básica vira plano dele. False = ele está com outro
    plano esperando (tenta de novo na próxima rodada, por até 2 dias)."""
    import lista_documentos as ld
    import secretario_ia as s
    sec = ld.secretario_no_ar()
    dia, hoje = datetime.fromisoformat(p["dia"]).date(), datetime.fromisoformat(p["hoje"]).date()
    com_plano = bool(sec and p.get("plano"))
    texto = aviso_breve(p["adv"], p["nome"], dia, hoje, p["n"], com_plano, p["trabalhista"], not p.get("contato"))
    if not com_plano:
        zaia.chamar("enviar_mensagem", assinatura="ia", numero=s.ADVS[p["adv"]]["tel"], texto=texto[:4000])
        return True
    with sec._trava:
        e = sec.ler_estado()
        atual = e["planos"].get(p["adv"])
        if atual and agora < ld._limite(sec, atual):
            return False
        e["seq"] += 1
        e["planos"][p["adv"]] = dict(p["plano"], id=e["seq"])
        zaia.chamar("enviar_mensagem", assinatura="ia", numero=s.ADVS[p["adv"]]["tel"], texto=texto[:4000])
        sec.gravar_estado(e)
    return True


# ---------------------------------------------------------------- rodada
def rodada(zaia, agora, contagem, d, cliente_ia=None):
    if (os.environ.get("ANALISE_DOCUMENTACAO", "1") == "0" or not os.environ.get("ANTHROPIC_API_KEY")
            or not _pasta_estado()):
        return   # só no VPS (estado em disco): na reserva do GitHub repetiria a agenda a cada plantão
    import ficha_cliente as fc
    e = ler_estado()
    mudou = False
    for tok, p in list(e["pendentes"].items()):          # avisos que esperavam o advogado terminar outro assunto
        try:
            if avisar(zaia, p, agora, d) or agora - datetime.fromisoformat(p["desde"]) > TENTAR_POR:
                e["pendentes"].pop(tok)
                mudou = True
        except Exception as erro:
            d.log(f"análise da documentação: aviso falhou ({type(erro).__name__})")
    docs = fc._estado.get("docs")
    if docs is None or fc._estado.get("docs_em") == _estado["visto"]:
        if mudou:
            gravar_estado(e)
        return
    _estado["visto"] = fc._estado.get("docs_em")
    import pasta_cliente as pc
    import zapsign as zs
    ej = pc._easyjur(d)
    feitos = 0
    for x in docs:
        tok = x.get("token")
        if not tok or tok in e["feitos"] or feitos >= POR_RODADA:
            continue
        try:
            doc = zs._chamar("GET", f"/docs/{tok}/") or {}
        except Exception as erro:
            d.log(f"análise da documentação: contrato não lido ({type(erro).__name__})")
            continue
        quando = assinado_em(doc)
        if not quando or quando < NO_AR or not fc.signatario_cliente(doc, d):
            e["feitos"].append(tok)
            mudou = True
            continue
        feitos += 1
        try:
            r = processar(zaia, ej, doc, d, agora, cliente_ia)
        except Exception as erro:
            if type(erro).__name__ == "OrcamentoEasyJur":
                raise
            d.log(f"análise da documentação: falhou ({type(erro).__name__}: {str(erro)[:100]}); tenta de novo")
            continue
        if r == "esperar":
            continue
        if d.DRY_RUN:
            continue
        e["feitos"].append(tok)
        mudou = True
        if not r:
            continue
        contagem["analises_documentacao"] = contagem.get("analises_documentacao", 0) + 1
        d.log(f"análise da documentação: agenda {r['agenda']} criada para {r['adv']}")
        p = dict(r["pendente"], desde=agora.isoformat())
        try:
            if not avisar(zaia, p, agora, d):
                e["pendentes"][tok] = p
        except Exception as erro:
            d.log(f"análise da documentação: aviso falhou ({type(erro).__name__}); tenta de novo")
            e["pendentes"][tok] = p
    if mudou:
        gravar_estado(e)
