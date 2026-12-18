"""Trava entre o plantão do VPS e a reserva do GitHub (28/11). Rodar: python teste_trava.py (não usa a rede)."""
import base64
import json
from datetime import datetime, timedelta, timezone

import os
os.environ.setdefault("GH_TOKEN", "teste")  # o teste simula a API; sem token o trava lê o ramo público (18/12)
import trava

T0 = datetime(2026, 11, 28, 15, 0, tzinfo=timezone.utc)
ponto = {"hora": None, "falhar": False, "chamadas": 0}


def api_falsa(metodo, caminho, corpo=None):
    ponto["chamadas"] += 1
    if ponto["falhar"]:
        raise OSError("sem rede")
    if caminho == "git/trees":
        ponto["hora"] = json.loads(corpo["tree"][0]["content"])["vps"]
        return {"sha": "a"}
    if caminho == "git/commits":
        assert corpo["parents"] == []  # o ramo não acumula histórico
        return {"sha": "b"}
    if caminho.startswith("git/refs"):
        return {}
    if caminho.startswith("contents/"):
        if ponto["hora"] is None:
            import urllib.error
            raise urllib.error.HTTPError(caminho, 404, "nao achou", {}, None)
        return {"content": base64.b64encode(json.dumps({"vps": ponto["hora"]}).encode()).decode()}
    raise AssertionError(caminho)


trava._api = api_falsa
logs = []

assert trava.vps_vivo(T0) is False                      # sem ponto ainda: o GitHub faz plantão
assert trava.ponto_em_dia(logs.append, T0) is True      # o VPS bate o ponto e roda
assert trava.vps_vivo(T0 + timedelta(minutes=9)) is True
assert trava.vps_vivo(T0 + timedelta(minutes=11)) is False

n = ponto["chamadas"]
assert trava.ponto_em_dia(logs.append, T0 + timedelta(minutes=1)) is True
assert ponto["chamadas"] == n                           # só bate de 3 em 3 min

ponto["falhar"] = True                                  # a rede caiu
assert trava.ponto_em_dia(logs.append, T0 + timedelta(minutes=4)) is True
assert trava.ponto_em_dia(logs.append, T0 + timedelta(minutes=7)) is False  # 7 min sem ponto: pausa
assert any("pausa" in m for m in logs)
assert trava.vps_vivo(T0 + timedelta(minutes=7)) is False  # a consulta falhou: o GitHub segue de plantão

ponto["falhar"] = False
assert trava.ponto_em_dia(logs.append, T0 + timedelta(minutes=10)) is True
assert any("retomadas" in m for m in logs)
print("ok — trava entre VPS e GitHub")
