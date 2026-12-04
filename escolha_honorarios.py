"""Contratos do cível esperando o advogado escolher a forma de honorários (Dr. Lucas, 03/12/2026).

O fechador, quando o cliente do cível aceita a proposta e manda os dados, não gera o kit sozinho: guarda aqui o que
colheu e manda ao advogado a ficha com as formas de honorários. O advogado responde no privado do jeito que quiser
(uma das opções ou outra forma) e o Secretário com IA (secretario_ia.py) propõe "gerar o contrato no ZapSign com estes
honorários e mandar o link ao cliente". Só sai depois do "sim" dele.

Fica no estado local do plantão (ESTADO_DIR), nunca no repositório (tem nome e endereço do cliente).
"""

import json
import os
from datetime import datetime, timedelta, timezone

VALE = timedelta(days=15)  # passado disso o pedido some da lista (o cliente pode ter desistido)


def _arquivo():
    p = os.environ.get("ESTADO_DIR") or os.path.expanduser("~/despachante/estado")
    os.makedirs(p, exist_ok=True)
    return os.path.join(p, "contratos_escolha.json")


def ler(agora=None):
    try:
        with open(_arquivo(), encoding="utf-8") as f:
            dados = json.load(f)
    except (OSError, ValueError):
        dados = {}
    agora = agora or datetime.now(timezone.utc)
    return {k: v for k, v in dados.items()
            if agora - datetime.fromisoformat(v["criado"]) <= VALE}


def _gravar(dados):
    tmp = _arquivo() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False)
    os.replace(tmp, _arquivo())


def guardar(tel, adv, area, rotulo, campos, kit_env, agora):
    """Guarda (ou atualiza) o pedido do cliente e devolve o id que o advogado e o secretário usam (contrato-N)."""
    dados = ler(agora)
    for k, v in dados.items():
        if v["tel"] == tel:
            cid = k
            break
    else:
        n = 1 + max([int(k.split("-")[1]) for k in dados] + [0])
        cid = f"contrato-{n}"
    dados[cid] = {"tel": tel, "adv": adv, "area": area, "rotulo": rotulo, "campos": campos, "kit_env": kit_env,
                  "criado": agora.isoformat()}
    _gravar(dados)
    return cid


def tirar(cid):
    dados = ler()
    if dados.pop(cid, None) is not None:
        _gravar(dados)
