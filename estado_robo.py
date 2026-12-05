"""Estado pequeno das rotinas novas (05/12/2026): banco privado (Supabase) → arquivo na VPS → memória.

Mesmo caminho que controladoria_alertas.py e fase_processual.py usam: o VPS e a reserva do GitHub enxergam o mesmo
estado pelo banco; sem banco, vale o arquivo ~/despachante/estado/<chave>.json (fora do clone) e, por fim, a memória.
Privacidade: quem grava aqui guarda só ids do EasyJur, datas e resumos (hash) — nunca nome, telefone ou texto.
"""
import json
import os

_mem = {}


def _arquivo(chave):
    pasta = os.environ.get("ESTADO_DIR") or (os.path.expanduser("~/despachante/estado")
                                             if os.environ.get("PLANTAO_LOCAL") == "vps" else "")
    return os.path.join(pasta, f"{chave}.json") if pasta else ""


def ler(chave, padrao=None):
    try:
        import banco
        if banco.disponivel():
            e = banco.ler_estado(chave)
            if e is not None:
                return e
    except Exception:
        pass
    arq = _arquivo(chave)
    if arq and os.path.exists(arq):
        try:
            with open(arq, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            pass
    return json.loads(json.dumps(_mem.get(chave, padrao if padrao is not None else {})))


def gravar(chave, valor):
    _mem[chave] = json.loads(json.dumps(valor))
    try:
        import banco
        if banco.disponivel():
            banco.gravar_estado(chave, valor)
    except Exception:
        pass
    arq = _arquivo(chave)
    if arq:
        try:
            os.makedirs(os.path.dirname(arq), exist_ok=True)
            with open(arq + ".tmp", "w", encoding="utf-8") as f:
                json.dump(valor, f, ensure_ascii=False)
            os.replace(arq + ".tmp", arq)
        except OSError:
            pass


def desligado_por_arquivo(nome):
    """True se existe o arquivo ~/despachante/estado/<nome> (desligamento sem mexer em segredo)."""
    arq = _arquivo(nome)
    return bool(arq) and os.path.exists(arq[:-5] if arq.endswith(".json") else arq)
