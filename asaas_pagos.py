"""Cobrança paga no Asaas → aviso 🧾 no grupo Financeiro, sem IA (Dr. Lucas, 03/12/2026).

O escritório cobra clientes pela conta Asaas própria (não pela integração paga do EasyJur). Desde 03/12 cada
cliente do Asaas tem ligado o e-mail "para mim" de pagamento confirmado. A Ponte Gmail (ação 'asaas') devolve esses
e-mails e aqui sai o mesmo aviso "🧾 *COMPROVANTE DE CLIENTE" do comprovante de WhatsApp: o secretário confere o
cadastro e as receitas e propõe a baixa, que só é lançada com o "sim" de um advogado.

DUPLICIDADE: o mesmo pagamento costuma chegar duas vezes (e-mail do Asaas e foto do comprovante no WhatsApp, caso do
um cliente em 03/12). `mesmo_pagamento` procura no grupo, nas últimas 72 h, um aviso ou ficha com o mesmo valor e o
mesmo primeiro nome; achou, não avisa de novo. comprovantes.py usa a mesma conferência no sentido contrário.

Privacidade: o log não leva nome nem valor.
"""

import re
from datetime import datetime, timedelta, timezone

COMECO = datetime(2026, 12, 3, 21, 0, tzinfo=timezone.utc)  # só pagamentos a partir da entrada no ar
INTERVALO = timedelta(minutes=10)
JANELA_DUPLICIDADE = timedelta(hours=72)
GRUPO_FINANCEIRO = "claude-grupo-18"
TITULO = "🧾 *COMPROVANTE DE CLIENTE"
RE_PAGO = re.compile(r"confirmad|recebid|foi paga|pagamento (?:aprovado|realizado|efetuado)")
RE_NAO = re.compile(r"visualiz|transferencia|nota fiscal|vence hoje|vencid|atraso|estornad|cancelad|removid")
RE_VALOR = re.compile(r"R\$\s*([\d.]+,\d{2})")
RE_DATA = re.compile(r"\b(\d{2}/\d{2}/\d{4})\b")
RE_NOME_ASSUNTO = re.compile(r"\bde\s+(.+?)(?:\s+(?:em|no valor|-|–|—)\s|\s*$)", re.I)
RE_NOME_TEXTO = re.compile(r"(?:cliente|pagador|nome)\s*:?\s*\n?\s*([A-ZÀ-Ú][^\n|]{2,80})", re.I)
_estado = {"ultima": None, "avisados": set(), "falhou": False}


def _log(msg):
    print(f"[{datetime.now(timezone(timedelta(hours=-3))):%d/%m %H:%M:%S}] asaas: {msg}", flush=True)


def _sem_acento(t):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", t or "") if unicodedata.category(c) != "Mn").lower()


def ler_email(assunto, texto):
    """{'nome','valor','data'} de um e-mail de cobrança paga do Asaas, ou None se não for de pagamento recebido."""
    a, t = _sem_acento(assunto), _sem_acento(texto)
    if not RE_PAGO.search(a + " " + t[:1500]) or RE_NAO.search(a):
        return None
    valor = RE_VALOR.search(assunto) or RE_VALOR.search(texto or "")
    if not valor:
        return None
    nome = RE_NOME_ASSUNTO.search(assunto or "")
    nome = nome.group(1).strip(" .") if nome else ""
    if not nome or RE_VALOR.search(nome):
        m = RE_NOME_TEXTO.search(texto or "")
        nome = m.group(1).strip(" .") if m else ""
    data = RE_DATA.search(assunto or "") or RE_DATA.search(texto or "")
    return {"nome": re.sub(r"\s+", " ", nome)[:80], "valor": valor.group(1), "data": data.group(1) if data else ""}


def primeiro_nome(nome):
    p = re.findall(r"[a-z]{3,}", _sem_acento(nome))
    return p[0] if p else ""


def mesmo_pagamento(msgs, nome, valor, agora):
    """Aviso ou ficha no grupo (72 h) com o mesmo valor e o mesmo primeiro nome: é o mesmo pagamento."""
    pn = primeiro_nome(nome)
    v = valor if valor.startswith("R$") else f"R$ {valor}"
    v = re.sub(r"\s+", " ", v)
    for m in msgs:
        quando = m.get("createdAt")
        try:
            if quando and agora - datetime.fromisoformat(quando.replace("Z", "+00:00")) > JANELA_DUPLICIDADE:
                continue
        except ValueError:
            pass
        txt = re.sub(r"R\$\s+", "R$ ", m.get("content") or "")
        if v in txt and pn and pn in _sem_acento(txt):
            return m
    return None


def marca(email_id):
    return "#asaas-" + re.sub(r"\W", "", email_id or "")[-8:]


def rodada(zaia, buscar_emails, agora, contagem, d, acordar_financeiro=None):
    if _estado["ultima"] and agora - _estado["ultima"] < INTERVALO:
        return
    _estado["ultima"] = agora
    try:
        emails = buscar_emails(3)
    except RuntimeError as erro:  # ponte ainda sem a ação 'asaas': avisa uma vez no log e segue
        if not _estado["falhou"]:
            _log(f"ponte Gmail sem a leitura do Asaas ainda ({str(erro)[:60]})")
            _estado["falhou"] = True
        return
    if not emails:
        return
    achados = []
    for e in emails:
        if e.get("id") in _estado["avisados"]:
            continue
        try:
            recebido = datetime.fromtimestamp(int(e.get("quando") or 0) / 1000, timezone.utc)
        except (TypeError, ValueError):
            recebido = agora
        if recebido < COMECO:
            _estado["avisados"].add(e.get("id"))
            continue
        dados = ler_email(e.get("assunto") or "", e.get("texto") or "")
        if not dados:
            _estado["avisados"].add(e.get("id"))
            continue
        achados.append((e, dados, recebido))
    if not achados:
        return
    grupo = (zaia.chamar("ler_grupo", grupoId=GRUPO_FINANCEIRO, limit=100) or {}).get("mensagens", [])
    ja = "\n".join(x.get("content") or "" for x in grupo)
    novos = 0
    for e, dados, recebido in achados:
        if marca(e.get("id")) in ja:
            _estado["avisados"].add(e.get("id"))
            continue
        igual = mesmo_pagamento(grupo, dados["nome"], dados["valor"], agora)
        if igual:
            _log("pagamento do Asaas já avisado no grupo (mesmo valor e nome): não repete")
            contagem["asaas_duplicado"] = contagem.get("asaas_duplicado", 0) + 1
            _estado["avisados"].add(e.get("id"))
            continue
        hora = recebido.astimezone(d.BRT)
        texto = (f"{TITULO} — {dados['nome'] or 'cliente do Asaas'} (Asaas)*\n"
                 f"O Asaas avisou por e-mail em {hora:%d/%m} às {hora:%H}h{hora:%M}: cobrança paga de "
                 f"*R$ {dados['valor']}*" + (f", pagamento em {dados['data']}" if dados["data"] else "") + ".\n"
                 "⏳ Vou conferir o cadastro e as receitas dele no EasyJur e publico aqui qual parcela bate com o "
                 "valor, para o OK de um advogado antes de lançar. Se o mesmo pagamento chegar também por "
                 f"comprovante no WhatsApp, não abro outro aviso. {marca(e.get('id'))}")
        contagem["asaas_pagos"] = contagem.get("asaas_pagos", 0) + 1
        if d.DRY_RUN:
            _log("[simulação] avisaria cobrança paga do Asaas no grupo do financeiro")
            continue
        zaia.chamar("enviar_mensagem_grupo", assinatura="ia", grupoId=GRUPO_FINANCEIRO, texto=texto)
        _estado["avisados"].add(e.get("id"))
        grupo.append({"content": texto, "createdAt": agora.astimezone(timezone.utc).isoformat()})
        novos += 1
    if novos:
        _log(f"{novos} cobrança(s) paga(s) do Asaas avisada(s) no grupo do financeiro")
        if acordar_financeiro:
            acordar_financeiro()
