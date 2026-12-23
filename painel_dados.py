"""Painel de Gestão dentro do aplicativo (23/12/2026): copia da planilha para o banco o que as telas mostram.

A planilha continua sendo montada pelo painel.gs; aqui só se lê (ação "painel_ler" da ponte) e se grava em app_painel,
que só o gestor consegue abrir. Regrava apenas o pedaço que mudou. O log mostra só quantidades. Sem IA, sem EasyJur.
"""
import hashlib
import json
import sys
from datetime import datetime, timezone

ESTADO = "app_painel_marcas"
CABECA = "resumo"          # os valores soltos (contagens, datas, endereço da planilha) vão juntos numa linha


def _marca(v):
    return hashlib.sha256(json.dumps(v, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def partes(dados):
    """Uma linha por lista; o que não é lista nem tabela vai na linha 'resumo'."""
    saida = {k: v for k, v in dados.items() if isinstance(v, (list, dict))}
    saida[CABECA] = {k: v for k, v in dados.items() if k not in saida}
    return saida


def rodada(banco, ponte, agora=None):
    agora = (agora or datetime.now(timezone.utc)).isoformat()
    dados = ponte("painel_ler", parte="dados")["dados"]
    if not dados.get("prazos") and not dados.get("timesheet") and not dados.get("arquivos"):
        raise RuntimeError("planilha veio vazia; mantenho o que já está no aplicativo")
    marcas = banco.ler_estado(ESTADO) or {}
    novas, gravou = dict(marcas), 0

    def grava(parte, valor, marca):
        nonlocal gravou
        banco._req("POST", "app_painel?on_conflict=parte", {"parte": parte, "dados": valor, "em": agora},
                   {"Prefer": "resolution=merge-duplicates,return=minimal"})
        novas[parte] = marca
        gravou += 1

    try:
        for parte, valor in partes(dados).items():
            m = _marca(valor)
            if marcas.get(parte) != m:
                grava(parte, valor, m)
        em = dados.get("djenEm") or ""
        if em and marcas.get("djen") != em:
            t = ponte("painel_ler", parte="djen")
            grava("djen", {"html": t["html"], "em": t["em"]}, em)
        grava("conferido", {"em": agora}, "sempre")   # hora da última conferência, mesmo sem mudança
    finally:
        if novas != marcas:
            banco.gravar_estado(ESTADO, novas)
    return gravou - 1


def main():
    import banco
    from conversas_dia import ponte_padrao
    if not banco.disponivel():
        print("painel no aplicativo: banco não configurado", flush=True)
        return 0
    try:
        print(f"painel no aplicativo: {rodada(banco, ponte_padrao)} parte(s) atualizada(s)", flush=True)
        return 0
    except Exception as erro:  # noqa: BLE001 — sem dado de cliente no log
        print(f"painel no aplicativo falhou: {type(erro).__name__}: {str(erro)[:150]}", flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
