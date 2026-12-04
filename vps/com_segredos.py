"""Carrega os segredos do VPS (segredos.json, fora do repositório) e roda o comando pedido com eles no ambiente.
Uso: python vps/com_segredos.py despachante.py --vigia"""
import json
import os
import sys

ARQUIVO = os.path.expanduser("~/despachante/segredos.json")
with open(ARQUIVO, encoding="utf-8") as f:
    os.environ.update({k: v for k, v in json.load(f).items() if v})
os.execv(sys.executable, [sys.executable] + sys.argv[1:])
