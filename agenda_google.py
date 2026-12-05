"""Cliente da ponte com o Google Agenda (Apps Script na conta do escritório).

Precisa dos segredos GOOGLE_AGENDA_URL (endereço do App da Web) e
GOOGLE_AGENDA_CHAVE (chave gerada pela função configurar() do script).
Sem eles, as funções devolvem None e o resto do despachante segue normalmente.
"""

import json
import os
import urllib.error
import urllib.request


def configurado():
    return bool(os.environ.get("GOOGLE_AGENDA_URL") and os.environ.get("GOOGLE_AGENDA_CHAVE"))


def _chamar(corpo, timeout=60, url=None):
    corpo = dict(corpo, chave=os.environ.get("GOOGLE_AGENDA_CHAVE"))
    req = urllib.request.Request(url or os.environ["GOOGLE_AGENDA_URL"], data=json.dumps(corpo).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    # O Apps Script responde com um redirecionamento (302) para o resultado; o urllib segue sozinho.
    with urllib.request.urlopen(req, timeout=timeout) as r:
        resp = json.loads(r.read().decode("utf-8", "replace") or "{}")
    if not resp.get("ok"):
        raise RuntimeError(f"Google Agenda recusou: {str(resp.get('erro'))[:150]}")
    return resp


def criar_reuniao(titulo, nome, inicio, fim, descricao, convidado=None):
    """Cria (ou reaproveita) o evento com Meet. Devolve {'id','link','aberta','ja_existia'} ou None."""
    if not configurado():
        return None
    return _chamar({"acao": "criar", "titulo": titulo, "nome": nome,
                    "inicio": inicio.strftime("%Y-%m-%dT%H:%M:00"), "fim": fim.strftime("%Y-%m-%dT%H:%M:00"),
                    "descricao": descricao, "convidado": convidado or ""})


def procurar_pasta(nome, area=None):
    """Pastas Processos › ÁREA › Nome com todas as palavras de `nome`: [{'id','caminho'}] ou None sem ponte."""
    if not configurado():
        return None
    return _chamar({"acao": "procurar_pasta", "nome": nome, "area": area or ""}, timeout=120).get("candidatos", [])


def guardar_arquivos(tel, de, ate, nome, area=None, escolha=None, criar=False, nome_pasta="", pasta_id="",
                     caminho="", audios=None, ptts=None, docs_cli=None, docs_esc=None):
    """Move os arquivos do telefone (Mídias - Whatsapp, criados entre de e ate) para Docs de Prova do cliente.
    Com pasta_id, usa essa pasta sem procurar (o despachante já escolheu)."""
    if not configurado():
        return None
    from datetime import timezone
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    de, ate = de.astimezone(timezone.utc), ate.astimezone(timezone.utc)
    corpo = {"acao": "guardar", "tel": tel, "de": de.strftime(fmt), "ate": ate.strftime(fmt), "nome": nome,
             "area": area or "", "escolha": escolha or 0, "criar": bool(criar), "nome_pasta": nome_pasta,
             "pasta_id": pasta_id, "caminho": caminho}
    if audios is not None:   # ponte v7: hora dos áudios encaminhados (prova) e dos gravados pelo cliente
        corpo.update(audios=list(audios), ptts=list(ptts or []))
    if docs_esc is not None:   # ponte v9: hora das mídias do cliente e do escritório (o do escritório não vai)
        corpo.update(docs_cli=list(docs_cli or []), docs_esc=list(docs_esc))
    return _chamar(corpo, timeout=180)


def listar_docs(pasta_id):
    """Arquivos em Docs de Prova da pasta (fora os de "A conferir"): {'nome_pasta', 'arquivos': [...]}."""
    return _chamar({"acao": "listar_docs", "pasta_id": pasta_id}, timeout=120)


def conferir(pasta_id, itens):
    """Move [{'id', 'motivo'}] para Docs de Prova › A conferir, com o motivo na descrição do arquivo."""
    return _chamar({"acao": "conferir", "pasta_id": pasta_id, "itens": itens}, timeout=180)


def juntar_pastas(de_id, para_id):
    """Ponte v5: leva tudo de uma pasta de cliente para outra (mesmas subpastas); a origem vazia vai para a lixeira."""
    return _chamar({"acao": "juntar", "de_id": de_id, "para_id": para_id}, timeout=300)


def renomear_pasta(pasta_id, nome):
    return _chamar({"acao": "renomear", "pasta_id": pasta_id, "nome": nome}, timeout=60)


def marcar_telefone(pasta_id, tel):
    """Ponte v6: grava "WhatsApp: <tel>" na descrição da pasta do cliente (sem repetir)."""
    return _chamar({"acao": "marcar_telefone", "pasta_id": pasta_id, "tel": tel}, timeout=60)


def pastas_do_telefone(tel):
    """Ponte v6: pastas de cliente (em Processos) com o telefone na descrição. Ponte antiga: lista vazia."""
    return _chamar({"acao": "pasta_do_telefone", "tel": tel}, timeout=120).get("pastas") or []


def arquivos_desde(nome, desde):
    """Arquivos criados ou editados desde `desde` (date/datetime) nas pastas do cliente, fora de Docs de Prova:
    {'pastas': n, 'arquivos': [{'nome','criado','mexido'}]}. None sem ponte. Ponte da versão 3 (03/12) em diante;
    antes dela o Google responde "ação desconhecida" e sai RuntimeError."""
    if not configurado():
        return None
    return _chamar({"acao": "arquivos_desde", "nome": nome, "desde": desde.isoformat()}, timeout=180)


def versao():
    """Versão da ponte (1 antes de 28/11: sem pasta_id, listar_docs nem conferir)."""
    return int(_chamar({"acao": "teste"}, timeout=60).get("versao") or 1)


def testar():
    return _chamar({"acao": "teste"}, timeout=30) if configurado() else None


def distribuicoes(dias=5):
    """E-mails de distribuição do PJe no Gmail do escritório, pela "Ponte Gmail - distribuicoes" (script separado,
    segredo GOOGLE_GMAIL_URL; usa a mesma chave da ponte da Agenda). [{'id','texto'}] ou None sem ponte."""
    url = os.environ.get("GOOGLE_GMAIL_URL")
    if not (url and os.environ.get("GOOGLE_AGENDA_CHAVE")):
        return None
    return _chamar({"acao": "distribuicoes", "dias": dias}, timeout=120, url=url).get("mensagens", [])

def emails_asaas(dias=3):
    """E-mails do Asaas (cobrança paga) no Gmail do escritório, pela mesma Ponte Gmail (ação 'asaas', 03/12).
    [{'id','quando','assunto','texto'}] ou None sem ponte. Ponte antiga (sem a ação) levanta RuntimeError."""
    url = os.environ.get("GOOGLE_GMAIL_URL")
    if not (url and os.environ.get("GOOGLE_AGENDA_CHAVE")):
        return None
    return _chamar({"acao": "asaas", "dias": dias}, timeout=120, url=url).get("mensagens", [])


def push_eventos(dias=3):
    """E-mails Push do PJe com evento de audiência, pela Ponte Gmail (ação 'push_eventos', 05/12, plano da
    distribuição). [{'id','quando','assunto','texto'}] ou None sem ponte. Ponte antiga levanta RuntimeError."""
    url = os.environ.get("GOOGLE_GMAIL_URL")
    if not (url and os.environ.get("GOOGLE_AGENDA_CHAVE")):
        return None
    return _chamar({"acao": "push_eventos", "dias": dias}, timeout=120, url=url).get("mensagens", [])
