"""Economia da API do EasyJur, fase 1 (18/12/2026, aprovada pelo Dr. Lucas).

A cota é de 20.000 chamadas por mês (~650 por dia) e o gasto estava em ~1.400 por dia. Aqui ficam três coisas
que valem para TODO programa que usa despachante.MCP no EasyJur (plantão e rotinas do VPS):

1. Contador do dia por módulo, em disco, somando entre os reinícios do plantão e as rotinas
   (estado/easyjur_uso_dia.json, guarda 14 dias). Só nomes de arquivo e números, nada de cliente.
2. Cache compartilhado das leituras que se repetem (estado/easyjur_cache.json):
   - get_pessoa e list_pessoas por telefone/ids/cpf/cnpj/email: 7 dias (telefone de cliente muda pouco);
   - list_processos: 12 horas (a lista de processos ativos é lida uma vez e serve ao dia todo);
   - list_agenda: 30 minutos (a mesma agenda do dia era pedida por três módulos em ritmos diferentes).
   Qualquer gravação no EasyJur apaga o cache do que ela pode ter mudado (pessoa, agenda, processo).
   get_agenda, receitas, despesas e publicações NÃO entram: são lidas para conferir gravação e prazo.
3. Erro não se repete: uma leitura que falhou (mesmo módulo, mesma pergunta) fica 1 hora sem ser refeita.

Só liga no VPS (PLANTAO_LOCAL=vps) ou com ESTADO_DIR; nos testes e no PC fica desligado (sem pasta de estado).
"""

import hashlib
import json
import os
import time
from datetime import datetime, timedelta, timezone

BRT = timezone(timedelta(hours=-3))
TTL = {  # segundos
    "get_pessoa": 7 * 86400,
    "list_pessoas": 7 * 86400,
    "list_processos": 12 * 3600,
    "list_agenda": 30 * 60,
}
PESSOAS_FILTROS_ESTAVEIS = ("telefone", "ids", "cpf", "cnpj", "email")
INVALIDA = {  # gravação -> leituras que deixam de valer
    "update_pessoa": ("get_pessoa", "list_pessoas"),
    "create_pessoa": ("get_pessoa", "list_pessoas"),
    "create_agenda": ("list_agenda",),
    "update_agenda": ("list_agenda",),
    "create_comentario_agenda": ("list_agenda",),
    "create_processo": ("list_processos",),
    "update_processo": ("list_processos",),
    "create_processo_parte": ("list_processos",),
}
PAUSA_ERRO = 3600
MAX_ITENS = 3000
_mem = {"cache": None, "lido_em": 0.0}


def pasta():
    return os.environ.get("ESTADO_DIR") or (os.path.expanduser("~/despachante/estado")
                                            if os.environ.get("PLANTAO_LOCAL") == "vps" else "")


def ligado():
    return bool(pasta()) and os.environ.get("EASYJUR_CACHE", "1").strip() != "0"


def _ler_json(nome, padrao):
    try:
        with open(os.path.join(pasta(), nome), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return padrao


def _gravar_json(nome, dados):
    caminho = os.path.join(pasta(), nome)
    tmp = f"{caminho}.{os.getpid()}.tmp"
    try:
        os.makedirs(pasta(), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(dados, f, ensure_ascii=False)
        os.replace(tmp, caminho)
    except OSError:
        pass


# ------------------------------------------------------------------ 1. contador do dia
def contar(modulo, agora=None):
    if not ligado():
        return
    dia = (agora or datetime.now(BRT)).astimezone(BRT).date().isoformat()
    uso = _ler_json("easyjur_uso_dia.json", {})
    d = uso.setdefault(dia, {})
    d[modulo] = d.get(modulo, 0) + 1
    d["_total"] = d.get("_total", 0) + 1
    for velho in sorted(uso)[:-14]:
        uso.pop(velho, None)
    _gravar_json("easyjur_uso_dia.json", uso)


def uso_do_dia(dia=None):
    dia = dia or datetime.now(BRT).date().isoformat()
    return _ler_json("easyjur_uso_dia.json", {}).get(dia, {})


# ------------------------------------------------------------------ 2. cache das leituras
def _cacheavel(ferramenta, args):
    if ferramenta not in TTL:
        return False
    if ferramenta == "list_pessoas":
        return any(args.get(k) for k in PESSOAS_FILTROS_ESTAVEIS)
    return True


def chave(ferramenta, args):
    bruto = json.dumps([ferramenta, args], sort_keys=True, ensure_ascii=False, default=str)
    return ferramenta + ":" + hashlib.sha1(bruto.encode()).hexdigest()[:20]


def _cache():
    if _mem["cache"] is None or time.time() - _mem["lido_em"] > 20:  # outros processos também gravam
        _mem["cache"] = _ler_json("easyjur_cache.json", {})
        _mem["lido_em"] = time.time()
    return _mem["cache"]


def ler(ferramenta, args):
    """Resposta guardada ainda válida, ou None."""
    if not ligado() or not _cacheavel(ferramenta, args):
        return None
    item = _cache().get(chave(ferramenta, args))
    if item and time.time() - item["em"] < TTL[ferramenta]:
        return item["r"]
    return None


def guardar(ferramenta, args, resposta):
    if not ligado() or not _cacheavel(ferramenta, args) or not isinstance(resposta, (dict, list)):
        return
    c = _ler_json("easyjur_cache.json", {})
    agora = time.time()
    c = {k: v for k, v in c.items() if agora - v.get("em", 0) < TTL.get(k.split(":")[0], 0)}
    c[chave(ferramenta, args)] = {"em": agora, "r": resposta}
    if len(c) > MAX_ITENS:
        for k in sorted(c, key=lambda k: c[k]["em"])[:len(c) - MAX_ITENS]:
            c.pop(k)
    _gravar_json("easyjur_cache.json", c)
    _mem["cache"], _mem["lido_em"] = c, agora


def invalidar(ferramenta):
    """Gravação feita: apaga o cache das leituras que ela pode ter mudado."""
    alvos = INVALIDA.get(ferramenta)
    if not ligado() or not alvos:
        return
    c = _ler_json("easyjur_cache.json", {})
    novo = {k: v for k, v in c.items() if k.split(":")[0] not in alvos}
    if len(novo) != len(c):
        _gravar_json("easyjur_cache.json", novo)
    _mem["cache"], _mem["lido_em"] = novo, time.time()


# ------------------------------------------------------------------ 3. erro não se repete
def bloqueado(modulo, ferramenta, args):
    if not ligado() or not ferramenta.startswith(("list_", "get_")):
        return None
    k = modulo + "|" + chave(ferramenta, args)
    ate = _ler_json("easyjur_erros.json", {}).get(k)  # em disco: vale também depois do reinício do plantão
    if ate and time.time() < ate:
        return datetime.fromtimestamp(ate, BRT)
    return None


def falhou(modulo, ferramenta, args):
    if ligado() and ferramenta.startswith(("list_", "get_")):
        agora = time.time()
        e = {k: v for k, v in _ler_json("easyjur_erros.json", {}).items() if v > agora}
        e[modulo + "|" + chave(ferramenta, args)] = agora + PAUSA_ERRO
        _gravar_json("easyjur_erros.json", e)
