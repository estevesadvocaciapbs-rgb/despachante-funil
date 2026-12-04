"""Lista de documentos depois da reunião (pendência 57, pedido do Dr. Lucas, 02/12/2026).

1. O gravador do escritório transcreve a reunião com cliente e manda só o TEXTO ao transcritor do VPS, que o guarda
   em ~/transcritor/dados/reunioes/ (nunca o áudio). Vão junto o nome do cliente (pasta ou o que o advogado digitou,
   se ainda é lead), a área, quem gravou e os nomes dos arquivos que o cliente já entregou (Docs de Prova).
2. Aqui, a cada plantão, o Opus (a IA com mais senso crítico; LISTA_MODELO troca) lê a conversa com a base de
   conhecimento do escritório (conhecimento/documentos_por_caso.md + provas_teses.json, o mesmo relatório do DJEN que
   o fechador usa) e monta o que o cliente ainda precisa mandar, separando o imprescindível do recomendável, sem pedir
   o que veio pelo contrato do ZapSign (CPF, RG, foto do documento) nem o que já está na pasta.
3. A lista vai ao privado do advogado que gravou, em conversa normal, sem código (03/12, pedido do Dr. Lucas): vira um
   plano do Secretário com IA (secretario_ia.py) com a mensagem ao cliente e a nota no contato. Ele responde do jeito
   dele ("pode mandar", "tira o 3", "acrescenta o extrato do banco") e o Secretário executa ou refaz. Nada vai ao
   cliente sem o sim. Se o advogado já tiver outro plano esperando, a lista espera a vez.
   Com o Secretário fora do ar, volta o formato antigo (item D: OK D7 / CLIENTE D7: texto / NÃO D7, pela secretaria).
4. Lista enviada vira nota no contato da Za.Ia ("DOCUMENTOS PEDIDOS"), visível para a Annie, e é a lista que a
   cobrança de documentos (rotina Pós-reunião, M1 a M6) passa a cobrar.

Celular do cliente: o contato da Za.Ia com todas as palavras do nome, ou a pessoa do EasyJur; com dúvida (nenhum ou
mais de um), a lista vai sem celular e o advogado manda pelo painel. Gravação de quem não recebe a secretaria (ex.:
Dra. Diva) vai ao privado do Dr. Lucas.
Só roda onde a pasta existe (o VPS); na reserva do GitHub não faz nada. O texto da reunião é apagado assim que a
lista sai; fica só um registro sem texto por 30 dias. O log não leva nome nem telefone (repositório público).
"""

import json
import os
import re
from datetime import datetime, timedelta, timezone

BRT = timezone(timedelta(hours=-3))
PASTA = os.environ.get("REUNIOES_DIR") or os.path.expanduser("~/transcritor/dados/reunioes")
MODELO = os.environ.get("LISTA_MODELO", "claude-opus-5-5")
ESFORCO = os.environ.get("LISTA_ESFORCO", "high")
PLANO_VALE = timedelta(days=3)          # a lista espera o sim do advogado por 3 dias
AQUI = os.path.dirname(os.path.abspath(__file__))
GRUPOS_TESE = {  # só para o provas_teses.json antigo, sem o campo "area" (o novo, de 03/12, traz a área em cada tese)
    "PREV": {"bpc", "incapacidade", "rural", "pensao", "salario_maternidade", "auxilio_acidente", "aposentadoria",
             "revisao"},
    "CIVEL": {"juros", "rmc", "descontos", "negativacao", "consumo", "aereo", "plano_saude"},
}
INICIO = "📋 *Documentos da reunião"     # a secretaria reconhece por este começo (itens D)
POR_RODADA = 3
DESISTIR = timedelta(hours=6)           # IA ou WhatsApp fora do ar por 6 h: avisa o Dr. Lucas e desiste
GUARDAR_REGISTRO = timedelta(days=30)
MAX_ITENS = 12
LIMITE_TEXTO = 180000                   # caracteres da transcrição que vão à IA (uma reunião de 2 h cabe)
NOTA = "📋 DOCUMENTOS PEDIDOS"

ESQUEMA = {
    "type": "object",
    "properties": {
        "e_reuniao_de_caso": {"type": "boolean"},
        "assunto": {"type": "string"},
        "tese_principal": {"type": "string"},
        "teses_secundarias": {"type": "array", "items": {"type": "string"}},
        "documentos": {"type": "array", "items": {
            "type": "object",
            "properties": {"documento": {"type": "string"}, "detalhe": {"type": "string"},
                           "para_provar": {"type": "string"},
                           "prioridade": {"type": "string", "enum": ["imprescindivel", "recomendavel"]}},
            "required": ["documento", "detalhe", "para_provar", "prioridade"], "additionalProperties": False}},
        "para_o_advogado": {"type": "string"},
    },
    "required": ["e_reuniao_de_caso", "assunto", "tese_principal", "teses_secundarias", "documentos",
                 "para_o_advogado"],
    "additionalProperties": False,
}

INSTRUCOES = """Você ajuda o escritório Esteves Advocacia depois das reuniões com clientes. Recebe a transcrição \
automática de uma reunião entre advogado e cliente (pode ter erros de transcrição e nomes trocados) e os nomes dos \
arquivos que o cliente já entregou. Monte a lista de documentos que o CLIENTE ainda precisa mandar ao escritório \
para o caso discutido andar. Pense como um advogado experiente: entenda primeiro o caso (o que o cliente contou, \
o que vai ser pedido, o que a outra parte pode negar) e só então escolha os documentos, usando a BASE DO ESCRITÓRIO \
que vem abaixo (documentos por tipo de caso e o que ganhou e perdeu casos parecidos na Justiça).

Regras:
- Só documentos que a conversa mostra serem necessários: os que o advogado pediu na reunião e os que provam fatos \
concretos do caso. Se o advogado disse que algum não precisa, ou que o escritório mesmo consegue, não inclua.
- prioridade: "imprescindivel" (sem ele a ação fica comprometida) ou "recomendavel" (fortalece a prova). O que o \
advogado pediu na reunião é imprescindível. Primeiro os imprescindíveis.
- para_provar: para o advogado, até 8 palavras, o fato que o documento prova (ex.: "depósitos do FGTS faltando").
- Não peça CPF, RG, carteira de identidade nem foto do documento: vêm pelo contrato assinado no ZapSign.
- Não peça o que já está entre os arquivos entregues (compare pelo sentido do nome do arquivo).
- Um documento por item, em linguagem simples para o cliente. "detalhe" é curto e só quando ajuda (período, de \
quem, onde conseguir), com até 10 palavras e letra minúscula no começo; senão "". No máximo 12 itens, do mais importante ao menos importante.
- Nunca invente fato do caso. Não escreva nome de pessoa, CPF, telefone nem valores nos itens.
- e_reuniao_de_caso = false (e documentos vazio) quando não for reunião sobre um caso de cliente: teste, conversa \
interna da equipe, ligação que caiu, assunto que não pede documento.
- assunto: o tipo de caso em poucas palavras, sem nomes (ex.: "rescisão indireta", "aposentadoria por idade").
- tese_principal: a chave (o que vem em "chave:" no título) da tese da BASE em que o caso mais se encaixa; \
teses_secundarias: outras chaves que também se aplicam (no máximo 3). Use as TESES JÁ APONTADAS, se vierem, como \
ponto de partida, mas corrija se a reunião mostrar outra coisa. Sem tese que se encaixe: "" e [].
- LISTA BÁSICA JÁ PEDIDA: se vier, ela saiu depois do contrato, pela tese. Monte então só a lista COMPLEMENTAR: \
nunca repita um documento dela (nem com outro nome); inclua só o que a reunião mostrou que ainda falta além dela. Se \
nada faltar, documentos vazio.
- para_o_advogado: até 35 palavras com o que o advogado deve saber antes de enviar: prova importante que o cliente \
disse não ter (e a alternativa), risco que a base mostra para esse tipo de caso, dúvida da transcrição; ou "".
"""


def _arq_teses():
    p = os.environ.get("ESTADO_DIR") or os.path.expanduser("~/despachante/estado")
    os.makedirs(p, exist_ok=True)
    return os.path.join(p, "teses_do_caso.json")


def ler_teses(tel=None):
    """Área e teses de cada caso, por celular: {tel: {area, principal, secundarias, origem, quando}}.
    Quem grava: o fechador (no começo do atendimento) e esta lista (depois da reunião)."""
    try:
        with open(_arq_teses(), encoding="utf-8") as f:
            dados = json.load(f)
    except (OSError, ValueError):
        dados = {}
    return dados.get(tel) if tel else dados


def gravar_teses(tel, area, principal, secundarias, origem, agora):
    if not tel or not (area or principal):
        return
    dados = ler_teses()
    limite = (agora - timedelta(days=365)).isoformat()
    dados = {k: v for k, v in dados.items() if (v.get("quando") or "") >= limite}
    dados[tel] = {"area": area or (dados.get(tel) or {}).get("area", ""), "principal": principal or "",
                  "secundarias": list(secundarias or [])[:3], "origem": origem, "quando": agora.isoformat()}
    tmp = _arq_teses() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False)
    os.replace(tmp, _arq_teses())


def chaves_de_tese():
    try:
        with open(os.path.join(AQUI, "provas_teses.json"), encoding="utf-8") as f:
            return {k: (v.get("tese") or k) for k, v in json.load(f).items()}
    except (OSError, ValueError):
        return {}


def triagem_do_lead(zaia, r, contato, d, agora):
    """Lead sem pasta: a área (e a tese, se já apontada) vêm da triagem da Annie, que já escolheu o roteiro.
    1) o registro de teses (fechador ou lista anterior); 2) o briefing da Za.Ia (tarefa ou grupo Firma 2026)."""
    tel = (contato or {}).get("tel")
    salvo = ler_teses(tel) if tel else None
    if salvo and salvo.get("area"):
        return {"area": salvo["area"], "principal": salvo.get("principal", ""),
                "secundarias": salvo.get("secundarias", []), "triagem": ""}
    try:
        grupo = zaia.chamar("ler_grupo", grupoId=d.GRUPO, limit=80) or {}
        tarefas = (zaia.chamar("listar_tarefas", limit=100) or {}).get("tarefas", [])
        leads = d.leads_recentes(grupo, tarefas, agora, janela_h=24 * 30)
    except Exception as erro:
        _log(d, f"triagem do lead não lida ({type(erro).__name__})")
        return None
    palavras = [w for w in _palavras(r.get("cliente"), d) if w not in FORA_DO_NOME]
    achados = [x for x in leads if tel and x.get("tel") == tel]
    if not achados and len(palavras) >= 2:
        achados = [x for x in leads if _bate(palavras, x.get("nome"), d)]
    if len(achados) != 1:
        return None
    texto = achados[0].get("texto") or ""
    area = d.classificar(texto)[0] or ""
    principal, secundarias = teses_marcadas(texto)
    linha = re.search(r"(?:ÁREA|AREA|Área|Area)\s*:\s*([^\n*]+)", texto)
    return {"area": area if area != "vd" else "familia", "principal": principal, "secundarias": secundarias,
            "triagem": mascarar(linha.group(1).strip()) if linha else ""}


RE_MARCA_TESES = re.compile(r"🎯\s*TESES DO CASO[^\n]*", re.I)


def teses_marcadas(texto):
    """A linha que a skill roteiro-atendimento (e o fechador) escreve no briefing do lead na Za.Ia:
    "🎯 TESES DO CASO: principal=rescisao_indireta; secundarias=horas_extras_jornada, assedio_moral"."""
    m = RE_MARCA_TESES.search(texto or "")
    if not m:
        return "", []
    validas = chaves_de_tese()
    p = re.search(r"principal\s*[=:]\s*([a-z0-9_]+)", m.group(0))
    sec = re.search(r"secund[aá]rias\s*[=:]\s*([a-z0-9_, ]+)", m.group(0))
    principal = p.group(1) if p and p.group(1) in validas else ""
    outras = [x.strip() for x in (sec.group(1).split(",") if sec else []) if x.strip() in validas]
    return principal, [x for x in outras if x != principal][:3]


def d_sem_acento(t):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def conhecimento(area):
    """A base do escritório para a IA: documentos por tipo de caso + provas do DJEN das teses da área."""
    partes = []
    try:
        with open(os.path.join(AQUI, "conhecimento", "documentos_por_caso.md"), encoding="utf-8") as f:
            partes.append(f.read())
    except OSError:
        pass
    try:
        with open(os.path.join(AQUI, "provas_teses.json"), encoding="utf-8") as f:
            teses = json.load(f)
    except (OSError, ValueError):
        teses = {}
    a = d_sem_acento((area or "").upper())
    if not a.strip():
        alvo = "nenhuma"                            # sem área (nem pasta nem triagem): só a base em texto
    elif "PREV" in a or "INSS" in a:
        alvo = "previdenciario"
    elif re.search(r"CIVEL|CONSUM|BANC", a):
        alvo = "civel"
    elif "TRIB" in a:
        alvo = "tributario"
    elif "TRAB" in a:
        alvo = "trabalhista"
    else:
        alvo = "nenhuma"                            # família, criminal: só a base em texto, sem teses do DJEN
    todos = set().union(*GRUPOS_TESE.values())
    for chave, t in teses.items():
        if alvo:
            area_tese = t.get("area") or (  # arquivo antigo, sem o campo: pela chave (GRUPOS_TESE)
                "previdenciario" if chave in GRUPOS_TESE["PREV"] else "civel" if chave in todos else "trabalhista")
            if area_tese != alvo:
                continue
        linhas = [f"### {t.get('tese') or chave} (chave: {chave})"]
        for titulo_, k in (("Requisitos", "requisitos"), ("Documentos para ajuizar", "documentos_para_ajuizar"),
                           ("Provas que ganharam", "provas_que_ganharam"), ("O que derrubou", "o_que_derrubou")):
            if isinstance(t.get(k), list) and t[k]:
                linhas.append(f"{titulo_}:\n" + "\n".join(f"- {i}" for i in t[k][:8]))
        partes.append("\n".join(linhas))
    if len(partes) > 1:
        partes.insert(1, "## Relatório do DJEN por tese (casos julgados)")
    return "\n\n".join(partes)

RE_CPF = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
RE_TEL = re.compile(r"(?:\+?55\s?)?\(?\b\d{2}\)?\s?9?\d{4}[-\s]?\d{4}\b")
RE_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")
FORA_DO_NOME = {"cliente", "lead", "dra", "dr", "fernanda", "lucas", "danielle", "dani", "diva", "trabalhista",
                "previdenciario", "civel", "familia", "criminal", "consumidor", "tributario"}


def _log(d, msg):
    d.log(f"lista de documentos: {msg}")


def mascarar(txt):
    return RE_TEL.sub("[telefone]", RE_CPF.sub("[CPF]", RE_EMAIL.sub("[e-mail]", txt or "")))


def nome_limpo(nome, d):
    """'Maria Souza - Trabalhista' -> 'maria souza'."""
    n = d.sem_acento(re.sub(r"\s+-\s+.*$", "", nome or "")).lower()
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", n).split())


def titulo(nome):
    return " ".join(w.capitalize() if len(w) > 2 else w for w in re.sub(r"\s+-\s+.*$", "", nome or "").split())


def primeiro_nome(nome):
    p = titulo(nome).split()
    return p[0] if p else ""


# ---------------------------------------------------------------- quem recebe e qual celular
def advogado_de(nome, d):
    """(advogado da secretaria, nome de quem gravou se não for um deles)."""
    import secretaria
    n = d.sem_acento(nome or "").lower()
    for a in secretaria.ADVOGADAS_RESUMO + [secretaria.DR_LUCAS]:
        if a["chave"] in n or (a["chave"] == "danielle" and re.search(r"\bdani\b", n)):
            return a, ""
    return secretaria.DR_LUCAS, (nome or "advogado sem nome no gravador")


def _palavras(nome, d):
    return [w for w in nome_limpo(nome, d).split() if len(w) > 1]


def _bate(palavras, outro, d):
    tem = f" {nome_limpo(outro, d)} "
    return all(f" {w} " in tem for w in palavras)


def telefone_do_cliente(zaia, nome, d, ej_fn=None):
    """Celular só com certeza: um único contato da Za.Ia (ou pessoa do EasyJur) com todas as palavras do nome."""
    palavras = [w for w in _palavras(nome, d) if w not in FORA_DO_NOME]
    if len(palavras) < 2:
        return None
    import telefones
    achados = set()
    try:
        r = zaia.chamar("buscar_contatos", query=" ".join(palavras[:2]), limit=50) or {}
        for c in r.get("contatos", []):
            tel = telefones.whatsapp(c.get("phone"))
            if tel and _bate(palavras, c.get("name"), d):
                achados.add(tel)
    except Exception as erro:
        _log(d, f"busca na Za.Ia falhou ({type(erro).__name__})")
    if len(achados) == 1:
        return achados.pop()
    if achados or ej_fn is None:
        return None  # mais de um: não arrisca
    try:
        pessoas = (ej_fn().chamar("list_pessoas", nome=" ".join(palavras[:2]), page_size=20) or {}).get("data") or []
        tels = {telefones.do_cadastro(p) for p in pessoas if _bate(palavras, p.get("nome"), d)} - {None}
        return tels.pop() if len(tels) == 1 else None
    except Exception as erro:
        if type(erro).__name__ == "OrcamentoEasyJur":
            raise
        _log(d, f"busca no EasyJur falhou ({type(erro).__name__})")
        return None


def contato_do_cliente(zaia, nome, d, ej_fn=None):
    """{'id', 'tel', 'nome'} do contato da Za.Ia do cliente, só com certeza; senão None."""
    tel = telefone_do_cliente(zaia, nome, d, ej_fn)
    if not tel:
        return None
    try:
        cs = (zaia.chamar("buscar_contatos", query=tel, limit=5) or {}).get("contatos", [])
    except Exception as erro:
        _log(d, f"busca do contato falhou ({type(erro).__name__})")
        return None
    c = [x for x in cs if re.sub(r"\D", "", x.get("phone") or "") == tel]
    if len(c) != 1 or not c[0].get("id"):
        return None
    return {"id": c[0]["id"], "tel": tel, "nome": c[0].get("name") or titulo(nome)}


# ---------------------------------------------------------------- IA
def _basica_texto(r):
    itens = (r.get("lista_basica") or {}).get("itens") or []
    if not itens:
        return ""
    return ("LISTA BÁSICA JÁ PEDIDA (depois do contrato, pela tese; não repita):\n"
            + "\n".join(f"- {mascarar(x.get('documento') or '')}" for x in itens[:20]) + "\n\n")


def montar(r, cliente=None):
    """Chama o Claude e devolve o dict do ESQUEMA."""
    if cliente is None:
        import anthropic
        cliente = anthropic.Anthropic(max_retries=3)
    docs = r.get("docs") or []
    entregues = "\n".join(f"- {x}" for x in docs[:200]) or "(nenhum arquivo na pasta)"
    previas = ", ".join(x for x in [r.get("tese_previa")] + list(r.get("teses_previas") or []) if x)
    corpo = (f"ÁREA: {r.get('area') or 'não informada'}\n"
             f"{'TRIAGEM DA ZA.IA (roteiro em que a Annie encaixou o lead): ' + r['triagem'] + chr(10) if r.get('triagem') else ''}"
             f"{'TESES JÁ APONTADAS (fechador ou roteiro): ' + previas + chr(10) if previas else ''}"
             f"{'O cliente ainda é lead (contrato talvez não assinado).' if r.get('lead') else ''}\n"
             f"ARQUIVOS QUE O CLIENTE JÁ ENTREGOU:\n{entregues}\n\n"
             f"{_basica_texto(r)}"
             f"TRANSCRIÇÃO DA REUNIÃO:\n{mascarar(r.get('texto') or '')[:LIMITE_TEXTO]}")
    resp = cliente.messages.create(
        model=MODELO,
        max_tokens=16000,
        output_config={"effort": ESFORCO, "format": {"type": "json_schema", "schema": ESQUEMA}},
        system=[{"type": "text", "text": INSTRUCOES},
                {"type": "text", "text": "BASE DO ESCRITÓRIO\n\n" + conhecimento(r.get("area"))}],
        messages=[{"role": "user", "content": corpo}],
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError("o modelo recusou")
    if resp.stop_reason == "max_tokens":
        raise RuntimeError("resposta cortada")
    res = json.loads(next(b.text for b in resp.content if b.type == "text"))
    docs = [x for x in res.get("documentos") or [] if (x.get("documento") or "").strip()]
    docs.sort(key=lambda x: x.get("prioridade") == "recomendavel")  # estável: imprescindíveis primeiro
    res["documentos"] = docs[:MAX_ITENS]
    validas = chaves_de_tese()
    res["tese_principal"] = res.get("tese_principal") if res.get("tese_principal") in validas else ""
    res["teses_secundarias"] = [x for x in res.get("teses_secundarias") or []
                                if x in validas and x != res["tese_principal"]][:3]
    return res


# ---------------------------------------------------------------- textos
def _item_cliente(i, x):
    det = " ".join(mascarar(x.get("detalhe") or "").split())
    if re.search(r"\[(?:CPF|telefone|e-mail)\]", det):
        det = ""  # detalhe com dado pessoal não vai ao cliente
    if det[:1].isupper() and not det[1:2].isupper():
        det = det[0].lower() + det[1:]
    doc = " ".join(mascarar(x["documento"]).split()).rstrip(".")
    return f"{i}) {doc}" + (f" ({det.rstrip('.')})" if det else "")


ABERTURA_REUNIAO = "Como conversamos na reunião, para darmos andamento ao seu caso precisamos destes documentos:"
ABERTURA_BASICA = "Para começarmos o seu caso, precisamos destes documentos:"
ABERTURA_COMPLEMENTAR = ("Como conversamos na reunião, além dos documentos que já pedimos, precisamos também "
                         "destes:")


def texto_cliente(nome, documentos, abertura=ABERTURA_REUNIAO):
    prim = [x for x in documentos if x.get("prioridade") != "recomendavel"]
    extra = [x for x in documentos if x.get("prioridade") == "recomendavel"]
    if not extra:
        prim = list(documentos)
    itens = [_item_cliente(i, x) for i, x in enumerate(prim, 1)]
    if extra:
        if prim:
            itens.append("Se tiver, também ajudam:")
        itens += [_item_cliente(i, x) for i, x in enumerate(extra, len(prim) + 1)]
    pn = primeiro_nome(nome)
    return (f"Olá{', ' + pn if pn else ''}! {abertura}\n" + "\n".join(itens) +
            "\nPode mandar por aqui mesmo, em foto ou PDF, aos poucos se preferir. Qualquer dúvida, é só responder "
            "esta mensagem.")


def quando_texto(r):
    m = re.match(r"(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2})", r.get("quando") or "")
    return f"{m.group(3)}/{m.group(2)} {m.group(4)}h{m.group(5)}" if m else "data não informada"


def mensagem_advogado(n, r, res, tel, gravou):
    nome = titulo(r.get("cliente"))
    linhas = [f"{INICIO}* — {nome}, {quando_texto(r)}"]
    sub = []
    if r.get("lead"):
        sub.append("ainda é lead")
    if gravou:
        sub.append(f"reunião gravada por {gravou}")
    if sub:
        linhas.append("_" + "; ".join(sub) + "_")
    texto = texto_cliente(nome, res["documentos"]).replace('"', "'")
    assunto = " ".join(mascarar(res.get("assunto") or "").split())
    linhas.append(f"D{n}. *{nome}*" + (f" — {assunto}" if assunto else ""))
    if tel:
        linhas.append(f"   📲 Para o cliente *{primeiro_nome(nome)}* (📞 {tel}):")
    else:
        linhas.append("   📵 Não achei o celular deste cliente com certeza (nenhum ou mais de um contato com o nome). "
                      "Copie o texto e mande pelo painel da Za.Ia:")
    linhas.append(f'   "{texto}"')
    obs = " ".join(mascarar(res.get("para_o_advogado") or "").split())
    if obs:
        linhas.append(f"⚠️ _{obs}_")
    if tel:
        linhas.append(f"_Responda:_ *OK D{n}* envia ao cliente · *CLIENTE D{n}: seu texto* envia o seu texto · "
                      f"*NÃO D{n}* descarta. Sem resposta, nada é enviado.")
    return "\n".join(linhas)


def secretario_no_ar():
    """O módulo do Secretário com IA, se ele está atendendo os privados neste plantão; senão None."""
    try:
        import secretario_ia
        return secretario_ia if secretario_ia.cuida_dos_privados() else None
    except Exception:
        return None


def _quando_fala(r):
    m = re.match(r"(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2})", r.get("quando") or "")
    if not m:
        return "a reunião"
    hoje = datetime.now(BRT).strftime("%Y-%m-%d")
    dia = "de hoje" if f"{m.group(1)}-{m.group(2)}-{m.group(3)}" == hoje else f"de {m.group(3)}/{m.group(2)}"
    return f"a reunião {dia}, às {int(m.group(4))}h{m.group(5) if m.group(5) != '00' else ''}"


def mensagem_natural(r, res, contato, gravou, adv, marca="🧭"):
    """O que o advogado lê no privado: como um assistente de verdade contaria, sem código nenhum."""
    nome = titulo(r.get("cliente"))
    trat = "pelo senhor" if adv["chave"] == "lucas" else "pela senhora"
    assunto = " ".join(mascarar(res.get("assunto") or "").split())
    abre = f"{marca} {adv['nome']}, li {_quando_fala(r)}, com *{nome}*" + (f" ({assunto})" if assunto else "")
    if gravou:
        abre += f", gravada por {gravou}"
    linhas = [abre + "."]
    nomes = chaves_de_tese()
    if res.get("tese_principal") in nomes:
        frase = f"Pelo que conversaram, o caso se encaixa principalmente em *{nomes[res['tese_principal']]}*"
        outras = [nomes[x] for x in res.get("teses_secundarias") or [] if x in nomes]
        linhas.append(frase + (f" (e também: {'; '.join(outras)})" if outras else "") + ".")
    if r.get("lead"):
        linhas.append("_Ainda é lead: talvez o contrato não esteja assinado._")
    comp = bool(r.get("lista_basica"))
    if comp:
        linhas.append("A lista básica foi montada depois do contrato; esta é a *lista complementar*, só com o que a "
                      "reunião mostrou que ainda falta" + (" (anotei também na agenda de análise da documentação)."
                                                          if r.get("_comentou") else "."))
    prim =[x for x in res["documentos"] if x.get("prioridade") != "recomendavel"]
    extra = [x for x in res["documentos"] if x.get("prioridade") == "recomendavel"]

    def item(i, x):
        prova = " ".join(mascarar(x.get("para_provar") or "").split()).rstrip(".")
        return f"{i}. {' '.join(mascarar(x['documento']).split()).rstrip('.')}" + (f" — _{prova}_" if prova else "")
    if prim:
        linhas += ["", "Para o caso andar, ainda falta mandar:"] + [item(i, x) for i, x in enumerate(prim, 1)]
    if extra:
        linhas += ["", "Se tiver, também ajudam:"] + [item(i, x) for i, x in enumerate(extra, len(prim) + 1)]
    obs = " ".join(mascarar(res.get("para_o_advogado") or "").split())
    if obs:
        linhas += ["", f"⚠️ {obs}"]
    texto = texto_cliente(nome, res["documentos"], ABERTURA_COMPLEMENTAR if comp else ABERTURA_REUNIAO)
    if contato:
        linhas += ["", f"Deixei pronta a mensagem para *{primeiro_nome(nome)}*, assinada {trat}:",
                   f"_{texto}_", "",
                   "Posso mandar? Se quiser tirar, acrescentar ou mudar alguma coisa, é só me dizer do seu jeito."]
    else:
        linhas += ["", f"Escrevi a mensagem para o cliente, assinada {trat}:", f"_{texto}_", "",
                   "Só não achei o WhatsApp do cliente com certeza (nenhum contato ou mais de um com esse nome). "
                   "Me diga quem é, do jeito que está na Za.Ia ou o número, que eu preparo o envio."]
    return "\n".join(linhas)


def texto_nota(texto, adv, agora, origem="lista da reunião"):
    itens = "\n".join(l for l in texto.splitlines() if re.match(r"^\s*\d{1,2}\)", l) or l.endswith("ajudam:"))
    return (f"{NOTA} em {agora.astimezone(BRT):%d/%m/%Y} ({origem}, aprovada por {adv['nome']}). "
            f"São estes os documentos que o cliente precisa mandar:\n{itens or texto}")[:4900]


def plano_da_lista(r, res, contato, adv, agora):
    comp = bool(r.get("lista_basica"))
    texto = texto_cliente(titulo(r.get("cliente")), res["documentos"],
                          ABERTURA_COMPLEMENTAR if comp else ABERTURA_REUNIAO)
    return {"criado": agora.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
            "vale_ate": (agora + PLANO_VALE).astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
            "origem": "lista_documentos", "cliente": titulo(r.get("cliente")),
            "contatos": {contato["id"]: {"tel": contato["tel"], "nome": contato["nome"]}},
            "acoes": [{"tipo": "mensagem_cliente", "contato_id": contato["id"], "texto": texto},
                      {"tipo": "nota", "contato_id": contato["id"],
                       "texto": texto_nota(texto, adv, agora, "lista complementar da reunião, soma-se à lista básica"
                                           if comp else "lista da reunião")}]}


def entregar_natural(zaia, sec, r, res, adv, gravou, d, contato, agora):
    """Põe a lista como plano do Secretário e conta ao advogado. False = ele já tem outro plano esperando (tenta depois)."""
    msg = mensagem_natural(r, res, contato, gravou, adv, sec.MARCA)
    with sec._trava:
        e = sec.ler_estado()
        if contato:
            atual = e["planos"].get(adv["chave"])
            if atual and agora < _limite(sec, atual):
                return False
            if not d.DRY_RUN:
                e["seq"] += 1
                e["planos"][adv["chave"]] = dict(plano_da_lista(r, res, contato, adv, agora), id=e["seq"])
        if d.DRY_RUN:
            _log(d, f"simulação: lista em conversa para {adv['chave']} (não enviada)")
            return contato
        zaia.chamar("enviar_mensagem", assinatura="ia", numero=adv["tel"], texto=msg[:4000])
        sec.gravar_estado(e)
    return contato


def _limite(sec, plano):
    if plano.get("vale_ate"):
        return sec.ler_iso(plano["vale_ate"])
    return sec.ler_iso(plano["criado"]) + sec.PLANO_VALE


def retomar_listas(zaia, agora, d):
    """Lista que ficou de lado porque o advogado tratou de outro assunto: volta quando o plano dele se resolve."""
    sec = secretario_no_ar()
    if not sec or d.DRY_RUN:
        return
    with sec._trava:
        e = sec.ler_estado()
        mudou = False
        for adv, fila in list((e.get("planos_espera") or {}).items()):
            fila[:] = [p for p in fila if agora < _limite(sec, p)]
            mudou = True
            atual = e["planos"].get(adv)
            if not fila or (atual and agora < _limite(sec, atual)):
                continue
            plano = fila.pop()
            e["planos"][adv] = plano
            info = sec.ADVS[adv]
            trat = "o senhor" if adv == "lucas" else "a senhora"
            zaia.chamar("enviar_mensagem", assinatura="ia", numero=info["tel"],
                        texto=f"{sec.MARCA} {info['nome']}, voltando "
                              + ("ao contrato pronto no ZapSign" if plano.get("origem") == "contrato_reuniao"
                                 else "à lista de documentos") + f" de *{plano.get('cliente')}*"
                              f" que ficou de lado: ainda quer que eu mande para o cliente? Se {trat} disser sim, "
                              "vai do jeito que mostrei; se quiser mudar algo, é só dizer.")
        if mudou:
            sec.gravar_estado(e)


def mensagem_sem_lista(r, gravou):
    extra = f" (gravada por {gravou})" if gravou else ""
    return (f"{INICIO}* — {titulo(r.get('cliente'))}, {quando_texto(r)}{extra}\n"
            "Li a transcrição e não vi documentos a pedir ao cliente. Se faltar algo, peça pelo painel da Za.Ia.")


def comentar_agenda(ej_fn, r, res, adv, d):
    """Lista complementar também na agenda "Analisar documentação" do contrato (comentário; não dispara e-mail)."""
    linhas = [f"LISTA COMPLEMENTAR proposta pela IA depois da reunião de {quando_texto(r)} (só vai ao cliente com o OK "
              f"de {adv['nome']} no WhatsApp):"]
    for i, x in enumerate(res["documentos"], 1):
        prova = " ".join(mascarar(x.get("para_provar") or "").split()).rstrip(".")
        linhas.append(f"{i}) {' '.join(mascarar(x['documento']).split()).rstrip('.')}"
                      + (" (recomendável)" if x.get("prioridade") == "recomendavel" else "")
                      + (f". Prova: {prova}" if prova else ""))
    obs = " ".join(mascarar(res.get("para_o_advogado") or "").split())
    if obs:
        linhas.append(f"Observação da IA: {obs}")
    try:
        ej_fn().chamar("create_comentario_agenda", id_agenda=int(r["lista_basica"]["agenda"]),
                       comentario="\n".join(linhas)[:4000])
        return True
    except Exception as erro:
        if type(erro).__name__ == "OrcamentoEasyJur":
            raise
        _log(d, f"comentário na agenda falhou ({type(erro).__name__})")
        return False


# ---------------------------------------------------------------- registro (sem texto) e numeração
def _feitas():
    p = os.path.join(PASTA, "feitas")
    os.makedirs(p, exist_ok=True)
    return p


def proximo_numero():
    caminho = os.path.join(_feitas(), "contador.txt")
    try:
        with open(caminho, encoding="utf-8") as f:
            n = int(f.read().strip() or 0) + 1
    except (OSError, ValueError):
        n = 1
    with open(caminho, "w", encoding="utf-8") as f:
        f.write(str(n))
    return n


def registrar(nome_arquivo, info):
    with open(os.path.join(_feitas(), nome_arquivo), "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False)


def limpar_registros(agora):
    p = os.path.join(PASTA, "feitas")
    if not os.path.isdir(p):
        return
    for nome in os.listdir(p):
        c = os.path.join(p, nome)
        if nome.endswith(".json") and agora.timestamp() - os.path.getmtime(c) > GUARDAR_REGISTRO.total_seconds():
            os.remove(c)


# ---------------------------------------------------------------- nota no contato (lista aprovada)
def registrar_aprovada(zaia, tel, texto, adv, agora=None):
    """Chamada pela secretaria quando a lista D sai ao cliente: vira nota no contato (a Annie e a cobrança leem)."""
    agora = agora or datetime.now(timezone.utc)
    cs = (zaia.chamar("buscar_contatos", query=tel, limit=5) or {}).get("contatos", [])
    c = next((x for x in cs if re.sub(r"\D", "", x.get("phone") or "") == tel), None)
    if not c:
        return False
    itens = "\n".join(l for l in texto.splitlines() if re.match(r"^\s*\d{1,2}\)", l))
    zaia.chamar("salvar_nota_contato", contatoId=c["id"], visivelIa=True,
                conteudo=(f"{NOTA} em {agora.astimezone(BRT):%d/%m/%Y} (aprovado por {adv['nome']}). "
                          f"São estes os documentos que o cliente precisa mandar:\n{itens or texto}")[:5000])
    return True


# ---------------------------------------------------------------- rodada
def processar(zaia, r, d, ej_fn=None, cliente_ia=None, agora=None):
    """Monta e manda ao advogado. Devolve o registro (sem texto)."""
    adv, gravou = advogado_de(r.get("advogado"), d)
    agora = agora or datetime.now(timezone.utc)
    contato = r.get("_contato") if "_contato" in r else contato_do_cliente(zaia, r.get("cliente"), d, ej_fn)
    r["_contato"] = contato
    if contato and "lista_basica" not in r:
        try:
            import analise_documentacao
            r["lista_basica"] = analise_documentacao.ler_basica(contato["tel"])
        except Exception:
            r["lista_basica"] = None
    if not r.get("_res"):
        salvo = ler_teses(contato["tel"]) if contato else None
        if r.get("lead") or not r.get("area"):
            tri = triagem_do_lead(zaia, r, contato, d, agora) or {}
            r["area"] = r.get("area") or tri.get("area", "")
            r["triagem"] = tri.get("triagem", "")
            salvo = salvo or tri
        if salvo:
            r["tese_previa"], r["teses_previas"] = salvo.get("principal", ""), salvo.get("secundarias", [])
    res = r.get("_res") or montar(r, cliente_ia)
    if contato and res.get("e_reuniao_de_caso") and not d.DRY_RUN:
        try:
            gravar_teses(contato["tel"], r.get("area", ""), res.get("tese_principal"), res.get("teses_secundarias"),
                         "lista_documentos", agora)
        except OSError as erro:
            _log(d, f"teses não gravadas ({type(erro).__name__})")
    if (res.get("e_reuniao_de_caso") and res["documentos"] and (r.get("lista_basica") or {}).get("agenda")
            and ej_fn is not None and not d.DRY_RUN and not r.get("_comentou")):
        r["_comentou"] = comentar_agenda(ej_fn, r, res, adv, d)
    sec = secretario_no_ar()
    if sec and res.get("e_reuniao_de_caso") and res["documentos"]:
        r["_res"] = res  # se ele estiver com outro plano, a lista espera sem chamar a IA de novo
        contato = entregar_natural(zaia, sec, r, res, adv, gravou, d, contato, agora)
        if contato is False:
            return None
        return {"item": "conversa", "advogado": adv["chave"], "itens": len(res["documentos"]),
                "com_celular": bool(contato), "quando": r.get("quando", "")}
    if not res.get("e_reuniao_de_caso") or not res["documentos"]:
        msg, n, tel = mensagem_sem_lista(r, gravou), None, None
    else:
        tel = (contato or {}).get("tel")
        n = proximo_numero()
        msg = mensagem_advogado(n, r, res, tel, gravou)
    if d.DRY_RUN:
        _log(d, f"simulação: lista {'D' + str(n) if n else 'vazia'} para {adv['chave']} (não enviada)")
    else:
        zaia.chamar("enviar_mensagem", assinatura="ia", numero=adv["tel"], texto=msg)
    return {"item": f"D{n}" if n else "", "advogado": adv["chave"], "itens": len(res["documentos"]),
            "com_celular": bool(tel), "quando": r.get("quando", "")}


def rodada(zaia, agora, contagem, d, ej_fn=None):
    if not os.path.isdir(PASTA) or not os.environ.get("ANTHROPIC_API_KEY"):
        return
    try:
        limpar_registros(agora)
    except OSError:
        pass
    try:
        retomar_listas(zaia, agora, d)
    except Exception as erro:
        _log(d, f"retomar lista falhou ({type(erro).__name__})")
    nomes = sorted(f for f in os.listdir(PASTA) if f.endswith(".json") and not f.startswith("."))
    for nome in nomes[:POR_RODADA]:
        caminho = os.path.join(PASTA, nome)
        idade = timedelta(seconds=agora.timestamp() - os.path.getmtime(caminho))
        try:
            with open(caminho, encoding="utf-8") as f:
                r = json.load(f)
        except (OSError, ValueError):
            _log(d, "arquivo de reunião ilegível: apagado")
            os.remove(caminho)
            continue
        try:
            info = processar(zaia, r, d, ej_fn, agora=agora)
        except Exception as erro:
            if type(erro).__name__ == "OrcamentoEasyJur":
                raise
            _log(d, f"falhou ({type(erro).__name__}: {str(erro)[:120]})")
            if idade > DESISTIR and not d.DRY_RUN:
                import secretaria
                try:
                    zaia.chamar("enviar_mensagem", assinatura="ia", numero=secretaria.DR_LUCAS["tel"],
                                texto=f"⚠️ Não consegui montar a lista de documentos da reunião de "
                                      f"{quando_texto(r)} ({titulo(r.get('cliente'))}) em 6 horas: "
                                      f"{type(erro).__name__}. A transcrição continua na pasta do cliente.")
                except Exception:
                    return
                os.remove(caminho)
            continue
        if info is None:  # o advogado está com outro plano esperando: guarda a lista já pronta e tenta depois
            if "_res" in r and not d.DRY_RUN:
                with open(caminho, "w", encoding="utf-8") as f:
                    json.dump(r, f, ensure_ascii=False)  # inclui o contato achado (fica no VPS, apagado ao sair)
            continue
        if d.DRY_RUN:
            continue
        registrar(nome, info)
        os.remove(caminho)  # o texto da reunião não fica no VPS
        contagem["listas_documentos"] = contagem.get("listas_documentos", 0) + 1
        _log(d, f"lista {info['item'] or 'vazia'} enviada a {info['advogado']}"
                f" ({info['itens']} itens, {'com' if info['com_celular'] else 'sem'} celular)")
