"""Banco privado do escritório no Supabase (ligado em 28/11/2026, projeto escritorio, São Paulo).

Usa a API REST do próprio Supabase (PostgREST), só com a biblioteca padrão do Python.
- SUPABASE_URL: https://<projeto>.supabase.co
- SUPABASE_CHAVE_SERVICO: chave secreta (sb_secret_..., ou a antiga service_role) (segredo; só no VPS, em segredos.json; nunca no código nem no log)
Sem as duas variáveis (ou nos 10 min depois de uma falha), disponivel() é False e quem chama segue sem o banco.
O ramo "sinal" continua: ele é público de propósito, só com horários, e as rotinas da nuvem leem ali.
Tabelas em vps/supabase/schema.sql. Privacidade: o log leva só o nome da tabela e o código HTTP.
"""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request


PAUSA_FALHA_S = 10 * 60   # depois de uma falha, 10 min sem tentar (o plantão não fica esperando o banco)
_falhou = {"em": 0.0}
_batida = {"dia": None}


def disponivel():
    if time.time() - _falhou["em"] < PAUSA_FALHA_S:
        return False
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
        with abrir(req, timeout=8) as r:
            bruto = r.read().decode() or "null"
            return json.loads(bruto)
    except urllib.error.HTTPError as e:
        _falhou["em"] = time.time()
        raise RuntimeError(f"Supabase: HTTP {e.code} em {caminho.split('?')[0]}") from None
    except (urllib.error.URLError, OSError, ValueError) as e:
        _falhou["em"] = time.time()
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


def evento_seguro(tipo, detalhe=None, log=print):
    """Grava o evento se o banco estiver ligado; falha do banco nunca derruba o plantão."""
    if not disponivel():
        return False
    try:
        evento(tipo, detalhe)
        return True
    except RuntimeError as erro:
        log(f"banco: evento não gravado ({erro})")
        return False


def batimento(agora, origem, log=print):
    """Uma vez por dia grava estado 'plantao' (data e origem). Mantém o banco grátis acordado (ele pausa
    depois de 7 dias sem uso) e mostra quem está de plantão. Sem dado de cliente."""
    dia = agora.date().isoformat()
    if _batida["dia"] == dia or not disponivel():
        return False
    try:
        gravar_estado("plantao", {"dia": dia, "origem": origem, "hora": agora.isoformat(timespec="seconds")})
        _batida["dia"] = dia
        return True
    except RuntimeError as erro:
        log(f"banco: batimento não gravado ({erro})")
        return False


def nao_contatar(telefone, zaia_id=None, log=print):
    """Espelho da etiqueta 🔕 Não contatar na tabela contatos (só telefone, id da Za.Ia e a marca)."""
    if not disponivel() or not telefone:
        return False
    try:
        _req("POST", "contatos?on_conflict=telefone",
             {"telefone": telefone, "zaia_id": zaia_id, "nao_contatar": True},
             {"Prefer": "resolution=merge-duplicates,return=minimal"})
        return True
    except RuntimeError as erro:
        log(f"banco: não contatar não espelhado ({erro})")
        return False
