"""Lista de documentos depois da reunião (pendência 57, pedido do Dr. Lucas, 02/12/2026).

1. O gravador do escritório transcreve a reunião com cliente e manda só o TEXTO ao transcritor do VPS, que o guarda
   em ~/transcritor/dados/reunioes/ (nunca o áudio). Vão junto o nome do cliente (pasta ou o que o advogado digitou,
   se ainda é lead), a área, quem gravou e os nomes dos arquivos que o cliente já entregou (Docs de Prova).
2. Aqui, a cada plantão, a IA barata (Haiku) lê a conversa e monta os documentos que o cliente ainda precisa mandar,
   sem pedir o que veio pelo contrato do ZapSign (CPF, RG, foto do documento) nem o que já está na pasta.
3. A lista vai ao privado do advogado que gravou, como item D (D1, D2...). Nada vai ao cliente sem resposta:
     OK D7               -> envia a lista ao cliente, assinada pelo advogado (a secretaria executa)
     CLIENTE D7: texto   -> envia o texto do advogado no lugar
     NÃO D7              -> descarta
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
MODELO = "claude-haiku-5-5"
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
        "documentos": {"type": "array", "items": {
            "type": "object",
            "properties": {"documento": {"type": "string"}, "detalhe": {"type": "string"}},
            "required": ["documento", "detalhe"], "additionalProperties": False}},
        "para_o_advogado": {"type": "string"},
    },
    "required": ["e_reuniao_de_caso", "assunto", "documentos", "para_o_advogado"],
    "additionalProperties": False,
}

INSTRUCOES = """Você ajuda o escritório Esteves Advocacia depois das reuniões com clientes. Recebe a transcrição \
automática de uma reunião entre advogado e cliente (pode ter erros de transcrição e nomes trocados) e os nomes dos \
arquivos que o cliente já entregou. Monte a lista de documentos que o CLIENTE ainda precisa mandar ao escritório \
para o caso discutido andar.

Regras:
- Só documentos que a conversa mostra serem necessários: os que o advogado pediu na reunião e os indispensáveis \
para o tipo de caso discutido. Se o advogado disse que algum não precisa, ou que o escritório mesmo consegue, \
não inclua.
- Não peça CPF, RG, carteira de identidade nem foto do documento: vêm pelo contrato assinado no ZapSign.
- Não peça o que já está entre os arquivos entregues (compare pelo sentido do nome do arquivo).
- Um documento por item, em linguagem simples para o cliente. "detalhe" é curto e só quando ajuda (período, de \
quem, onde conseguir), com até 10 palavras e letra minúscula no começo; senão "". No máximo 12 itens, do mais importante ao menos importante.
- Nunca invente fato do caso. Não escreva nome de pessoa, CPF, telefone nem valores nos itens.
- e_reuniao_de_caso = false (e documentos vazio) quando não for reunião sobre um caso de cliente: teste, conversa \
interna da equipe, ligação que caiu, assunto que não pede documento.
- assunto: o tipo de caso em poucas palavras, sem nomes (ex.: "rescisão indireta", "aposentadoria por idade").
- para_o_advogado: uma frase de até 25 palavras com o que o advogado deve conferir antes de enviar (documento que talvez não \
exista, dúvida da transcrição), ou "".
"""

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


# ---------------------------------------------------------------- IA
def montar(r, cliente=None):
    """Chama o Claude e devolve o dict do ESQUEMA."""
    if cliente is None:
        import anthropic
        cliente = anthropic.Anthropic(max_retries=3)
    docs = r.get("docs") or []
    entregues = "\n".join(f"- {x}" for x in docs[:200]) or "(nenhum arquivo na pasta)"
    corpo = (f"ÁREA (pasta do cliente): {r.get('area') or 'não informada'}\n"
             f"{'O cliente ainda é lead (contrato talvez não assinado).' if r.get('lead') else ''}\n"
             f"ARQUIVOS QUE O CLIENTE JÁ ENTREGOU:\n{entregues}\n\n"
             f"TRANSCRIÇÃO DA REUNIÃO:\n{mascarar(r.get('texto') or '')[:LIMITE_TEXTO]}")
    resp = cliente.messages.create(
        model=MODELO,
        max_tokens=4000,
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": ESQUEMA}},
        system=[{"type": "text", "text": INSTRUCOES}],
        messages=[{"role": "user", "content": corpo}],
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError("o modelo recusou")
    if resp.stop_reason == "max_tokens":
        raise RuntimeError("resposta cortada")
    res = json.loads(next(b.text for b in resp.content if b.type == "text"))
    res["documentos"] = [x for x in res.get("documentos") or [] if (x.get("documento") or "").strip()][:MAX_ITENS]
    return res


# ---------------------------------------------------------------- textos
def texto_cliente(nome, documentos):
    itens = []
    for i, x in enumerate(documentos, 1):
        det = " ".join(mascarar(x.get("detalhe") or "").split())
        if re.search(r"\[(?:CPF|telefone|e-mail)\]", det):
            det = ""  # detalhe com dado pessoal não vai ao cliente
        if det[:1].isupper() and not det[1:2].isupper():
            det = det[0].lower() + det[1:]
        doc = " ".join(mascarar(x["documento"]).split()).rstrip(".")
        itens.append(f"{i}) {doc}" + (f" ({det.rstrip('.')})" if det else ""))
    pn = primeiro_nome(nome)
    return (f"Olá{', ' + pn if pn else ''}! Como conversamos na reunião, para darmos andamento ao seu caso "
            "precisamos destes documentos:\n" + "\n".join(itens) +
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


def mensagem_sem_lista(r, gravou):
    extra = f" (gravada por {gravou})" if gravou else ""
    return (f"{INICIO}* — {titulo(r.get('cliente'))}, {quando_texto(r)}{extra}\n"
            "Li a transcrição e não vi documentos a pedir ao cliente. Se faltar algo, peça pelo painel da Za.Ia.")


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
def processar(zaia, r, d, ej_fn=None, cliente_ia=None):
    """Monta e manda ao advogado. Devolve o registro (sem texto)."""
    adv, gravou = advogado_de(r.get("advogado"), d)
    res = montar(r, cliente_ia)
    if not res.get("e_reuniao_de_caso") or not res["documentos"]:
        msg, n, tel = mensagem_sem_lista(r, gravou), None, None
    else:
        tel = telefone_do_cliente(zaia, r.get("cliente"), d, ej_fn)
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
            info = processar(zaia, r, d, ej_fn)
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
        if d.DRY_RUN:
            continue
        registrar(nome, info)
        os.remove(caminho)  # o texto da reunião não fica no VPS
        contagem["listas_documentos"] = contagem.get("listas_documentos", 0) + 1
        _log(d, f"lista {info['item'] or 'vazia'} enviada a {info['advogado']}"
                f" ({info['itens']} itens, {'com' if info['com_celular'] else 'sem'} celular)")
