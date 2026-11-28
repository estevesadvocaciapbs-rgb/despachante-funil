"""Banco privado do escritório no Supabase (preparado em 28/11/2026; ligado quando o Dr. Lucas criar o projeto).

Usa a API REST do próprio Supabase (PostgREST), só com a biblioteca padrão do Python.
- SUPABASE_URL: https://<projeto>.supabase.co
- SUPABASE_CHAVE_SERVICO: chave secreta (sb_secret_..., ou a antiga service_role) (segredo; só no VPS, em segredos.json; nunca no código nem no log)
Sem as duas variáveis, disponivel() é False e quem chama segue como hoje (ramo sinal).
Tabelas em vps/supabase/schema.sql. Privacidade: o log leva só o nome da tabela e o código HTTP.
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request


def disponivel():
    return bool(os.environ.get("SUPABASE_URL") and os.environ.get("SUPABASE_CHAVE_SERVICO"))


def _req(metodo, caminho, corpo=None, extra=None, abrir=urllib.request.urlopen):
    chave = os.environ["SUPABASE_CHAVE_SERVICO"]
    cab = {"apikey": chave, "Content-Type": "application/json"}
    if chave.startswith("eyJ"):  # chave antiga (JWT service_role); a nova sb_secret_ vai só no apikey
        cab["Authorization"] = f"Bearer {chave}"
    cab.update(extra or {})
    url = os.environ["SUPABASE_URL"].rstrip("/") + "/rest/v1/" + caminho
    dados = json.dumps(corpo).encode() if corpo is not None else None
    req = urllib.request.Request(url, data=dados, headers=cab, method=metodo)
    try:
        with abrir(req, timeout=30) as r:
            bruto = r.read().decode() or "null"
            return json.loads(bruto)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Supabase: HTTP {e.code} em {caminho.split('?')[0]}") from None
    except (urllib.error.URLError, OSError) as e:
        raise RuntimeError(f"Supabase: sem conexão ({type(e).__name__})") from None


def ler_estado(chave, padrao=None, abrir=urllib.request.urlopen):
    r = _req("GET", "estado?select=valor&chave=eq." + urllib.parse.quote(chave), abrir=abrir)
    return r[0]["valor"] if r else padrao


def gravar_estado(chave, valor, abrir=urllib.request.urlopen):
    _req("POST", "estado", {"chave": chave, "valor": valor},
         {"Prefer": "resolution=merge-duplicates,return=minimal"}, abrir=abrir)


def evento(tipo, detalhe=None, abrir=urllib.request.urlopen):
    """Trilha das automações, sem conteúdo de conversa."""
    _req("POST", "eventos", {"tipo": tipo, "detalhe": detalhe or {}}, {"Prefer": "return=minimal"}, abrir=abrir)
