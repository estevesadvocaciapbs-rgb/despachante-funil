"""Ligação com o ZapSign (24/11/2026): gera o kit trabalhista do reclamante já preenchido e confere a assinatura.

Só usa a biblioteca padrão do Python, para rodar igual no GitHub e, depois da migração, no VPS.
- ZAPSIGN_TOKEN: chave da API (segredo; nunca vai para log).
- ZAPSIGN_AMBIENTE: "sandbox" (sem validade jurídica) ou "producao". Sem ele: produção no plantão do VPS
  (PLANTAO_LOCAL=vps, token de produção desde 28/11) e sandbox no resto (testes).
- ZAPSIGN_MODELO_RECLAMANTE: id do modelo; sem ele, na produção acha pelo nome (NOME_MODELO) na conta e no sandbox
  usa MODELO_TESTE. O id da produção não fica neste repositório público.
Privacidade: o repositório é público. O log leva só o id do documento e o status, nunca nome, CPF ou link.
"""

import json
import os
import re
import urllib.error
import urllib.request
from datetime import date

BASES = {"sandbox": "https://sandbox.api.zapsign.com.br/api/v1",
         "producao": "https://api.zapsign.com.br/api/v1"}
MODELO_TESTE = "08035446-f7c9-4dd1-a502-3b7e00bdf38b"  # "Kit Trabalhista - Empregado/Reclamante" no sandbox
NOME_MODELO = "Kit Trabalhista - Empregado/Reclamante"  # mesmo nome na conta de produção (pasta Trabalhista)
_cache = {}
QTD_SM_TUTELA_PADRAO = "1"  # decisão da usuária em 24/11
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
         "novembro", "dezembro"]
# campos do modelo que a Annie precisa colher; os demais o robô preenche. RG, órgão emissor e CPF o próprio
# cliente preenche no formulário do link (signer_has_incomplete_fields) e tira a foto do documento na assinatura
# (require_document_photo): nada disso passa pelo WhatsApp (decisão do Dr. Lucas, 28/11). No modelo do ZapSign esses
# três campos têm de ficar como campos do formulário do signatário.
OBRIGATORIOS = ["NOME_COMPLETO", "NACIONALIDADE", "ESTADO_CIVIL", "PROFISSAO", "ENDERECO_COMPLETO", "CIDADE", "UF",
                "CEP", "PARTE_CONTRARIA"]
DO_CLIENTE = ["RG", "ORGAO_EMISSOR", "CPF"]  # o cliente preenche no link


class ErroZapSign(Exception):
    pass


def ativo():
    return bool(os.environ.get("ZAPSIGN_TOKEN"))


def ambiente():
    return os.environ.get("ZAPSIGN_AMBIENTE") or ("producao" if os.environ.get("PLANTAO_LOCAL") == "vps" else "sandbox")


def _base():
    return BASES.get(ambiente(), BASES["sandbox"])


def _chamar(metodo, caminho, corpo=None, abrir=urllib.request.urlopen):
    cab = {"Authorization": f"Bearer {os.environ['ZAPSIGN_TOKEN']}", "Content-Type": "application/json"}
    dados = json.dumps(corpo).encode() if corpo is not None else None
    req = urllib.request.Request(_base() + caminho, data=dados, headers=cab, method=metodo)
    try:
        with abrir(req, timeout=60) as r:
            return json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        raise ErroZapSign(f"HTTP {e.code} em {caminho.split('/')[1]}") from None
    except (urllib.error.URLError, OSError) as e:
        raise ErroZapSign(f"sem conexão ({type(e).__name__})") from None


def data_extenso(d):
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def _so_digitos(s):
    return re.sub(r"\D", "", s or "")


def faltando(cliente, exigir=None):
    """Campos obrigatórios que a Annie ainda não colheu."""
    return [c for c in (OBRIGATORIOS if exigir is None else exigir) if not str(cliente.get(c) or "").strip()]


def modelo(abrir=urllib.request.urlopen):
    """Id do kit do reclamante: do ambiente, do modelo de teste ou achado pelo nome na conta de produção."""
    if os.environ.get("ZAPSIGN_MODELO_RECLAMANTE"):
        return os.environ["ZAPSIGN_MODELO_RECLAMANTE"]
    if ambiente() != "producao":
        return MODELO_TESTE
    if "modelo" not in _cache:
        caminho = "/templates/"
        while caminho and "modelo" not in _cache:
            r = _chamar("GET", caminho, None, abrir)
            for t in r.get("results") or []:
                if (t.get("name") or "").strip() == NOME_MODELO and t.get("active", True) and t.get("token"):
                    _cache["modelo"] = t["token"]
                    break
            prox = r.get("next") or ""
            caminho = prox[prox.index("/templates/"):] if "/templates/" in prox else ""
        if "modelo" not in _cache:
            raise ErroZapSign("modelo do reclamante não achado na conta")
    return _cache["modelo"]


def criar_kit(cliente, tel, ref, hoje=None, abrir=urllib.request.urlopen, exigir=None):
    """Cria o kit no ZapSign. cliente: dict com os campos do modelo; tel: 55DDDNÚMERO; ref: id nosso (external_id).
    exigir: campos sem os quais não cria (padrão OBRIGATORIOS); campo vazio não vai no data e o próprio cliente
    preenche no link (signer_has_incomplete_fields). Devolve {"doc": token do documento, "link": link de assinatura
    do cliente, "signatario": token do signatário}. O ZapSign não envia nada: o link sai pela Za.Ia (Annie)."""
    falta = faltando(cliente, exigir)
    if falta:
        raise ErroZapSign("faltam campos: " + ", ".join(falta))
    tel = _so_digitos(tel)
    numero = tel[2:] if tel.startswith("55") and len(tel) >= 12 else tel
    campos = dict(cliente)
    campos.setdefault("QTD_SM_TUTELA", QTD_SM_TUTELA_PADRAO)
    campos["TELEFONE_CLIENTE"] = f"({numero[:2]}) {numero[2:]}" if len(numero) >= 10 else numero
    campos["EMAIL_CLIENTE"] = (campos.get("EMAIL_CLIENTE") or "").strip() or "não informado"
    campos["DATA"] = data_extenso(hoje or date.today())
    corpo = {
        "template_id": modelo(abrir),
        "signer_name": campos["NOME_COMPLETO"].strip(),
        "signer_phone_country": "55",
        "signer_phone_number": numero,
        "send_automatic_email": False,
        "send_automatic_whatsapp": False,
        "lang": "pt-br",
        "external_id": str(ref),
        "signer_has_incomplete_fields": True,
        "data": [{"de": "{{%s}}" % k, "para": str(v).strip()} for k, v in campos.items() if str(v or "").strip()],
    }
    r = _chamar("POST", "/models/create-doc/", corpo, abrir)
    signatarios = r.get("signers") or []
    if not r.get("token") or not signatarios or not signatarios[0].get("sign_url") or not signatarios[0].get("token"):
        raise ErroZapSign("resposta sem documento ou sem link")
    # foto do RG ou da CNH na hora de assinar (selfie só se ZAPSIGN_SELFIE=1); fica no relatório da assinatura
    _chamar("POST", f"/signers/{signatarios[0]['token']}/", {
        "require_document_photo": True, "require_selfie_photo": os.environ.get("ZAPSIGN_SELFIE") == "1"}, abrir)
    return {"doc": r["token"], "link": signatarios[0]["sign_url"], "signatario": signatarios[0]["token"]}


def situacao(doc, abrir=urllib.request.urlopen):
    """'pending', 'signed' ou 'refused' (como o ZapSign devolve), mais o link do PDF assinado quando houver."""
    r = _chamar("GET", f"/docs/{doc}/", None, abrir)
    return {"status": r.get("status"), "pdf": r.get("signed_file")}


def pdf_assinado(external_id, signatario=None, abrir=urllib.request.urlopen, paginas=2):
    """PDF assinado (bytes) do kit criado com este external_id, achado nas últimas páginas da lista (o ZapSign lista
    do mais antigo ao mais novo) e conferido pelo signatário do link. O link do PDF é temporário e nunca vai a log."""
    primeira = _chamar("GET", "/docs/?page=1", None, abrir) or {}
    por = max(1, len(primeira.get("results") or []))
    total = max(1, -(-(primeira.get("count") or 0) // por))
    docs = []
    for pag in range(max(1, total - paginas + 1), total + 1):
        docs += (primeira if pag == 1 else _chamar("GET", f"/docs/?page={pag}", None, abrir) or {}).get("results") or []
    for x in reversed(docs):
        if x.get("external_id") != external_id or x.get("status") != "signed" or x.get("deleted"):
            continue
        doc = _chamar("GET", f"/docs/{x['token']}/", None, abrir) or {}
        if signatario and not any(s.get("token") == signatario for s in doc.get("signers") or []):
            continue
        if not doc.get("signed_file"):
            raise ErroZapSign("PDF assinado ainda não pronto")
        try:
            with abrir(urllib.request.Request(doc["signed_file"]), timeout=60) as r:
                return r.read()
        except (urllib.error.URLError, OSError) as e:
            raise ErroZapSign(f"PDF não baixado ({type(e).__name__})") from None
    raise ErroZapSign("contrato assinado não achado na lista do ZapSign")


def assinatura(signatario, abrir=urllib.request.urlopen):
    """Situação do signatário: 'new', 'link-opened' ou 'signed' (o fechador confere a assinatura pelo link, 28/11)."""
    return _chamar("GET", f"/signers/{signatario}/", None, abrir).get("status")
