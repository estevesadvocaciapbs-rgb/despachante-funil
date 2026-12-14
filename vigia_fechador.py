"""Vigia do fechador de previdenciário e cível, sem Claude (14/12/2026, D119).

Substitui a tarefa do PC "vigia-fechador-areas". Uma vez por dia, a partir das 8h (Belém), procura nos 2 logs de
plantão mais recentes linhas do fechador prev/cível com erro e, só se houver, avisa no grupo AUTOMAÇÃO.
Os logs do despachante só têm códigos (sem nome, telefone ou CPF); mesmo assim, cada linha vai cortada.
Desliga sozinho depois de FIM. Desligar antes: VIGIA_FECHADOR=0.
"""

import glob
import os
import re
from datetime import date, datetime, time, timedelta, timezone

BRT = timezone(timedelta(hours=-3))
GRUPO = "claude-grupo-17"
FIM = date(2026, 12, 31)
RE_AREA = re.compile(r"previd|civel|cível", re.I)
RE_ERRO = re.compile(r"erro|error|traceback|exception|falh", re.I)
_mem = {"dia": None}


def achar_erros(pasta=None):
    pasta = pasta or os.path.expanduser("~/despachante/logs")
    arquivos = sorted(glob.glob(os.path.join(pasta, "plantao-*.log")), key=os.path.getmtime, reverse=True)[:2]
    achados = []
    for arq in arquivos:
        try:
            with open(arq, encoding="utf-8", errors="replace") as f:
                for linha in f:
                    if RE_AREA.search(linha) and RE_ERRO.search(linha):
                        achados.append(linha.strip()[:160])
        except OSError:
            continue
    return achados


def _arq_dia():
    p = os.environ.get("ESTADO_DIR") or (os.path.expanduser("~/despachante/estado")
                                         if os.environ.get("PLANTAO_LOCAL") == "vps" else "")
    return os.path.join(p, "vigia_fechador_dia.txt") if p else ""


def _ja_rodou(marca, dia):
    try:
        with open(marca, encoding="utf-8") as f:
            return f.read().strip() == dia.isoformat()
    except OSError:
        return False


def rodada(zaia, agora=None, log=print, pasta=None):
    agora = (agora or datetime.now(timezone.utc)).astimezone(BRT)
    if os.environ.get("VIGIA_FECHADOR", "1") == "0" or agora.date() > FIM or agora.time() < time(8, 0):
        return None
    marca = _arq_dia()
    if _mem["dia"] == agora.date() or _ja_rodou(marca, agora.date()):
        return None  # 14/12: o plantão reinicia o Python a cada volta; o "uma vez por dia" fica num arquivo
    _mem["dia"] = agora.date()
    if marca:
        try:
            with open(marca, "w", encoding="utf-8") as f:
                f.write(agora.date().isoformat())
        except OSError:
            pass
    erros = achar_erros(pasta)
    log(f"vigia do fechador: {len(erros)} linhas de erro")
    if not erros:
        return False
    texto = (f"🔎 *Fechador prev/cível*: {len(erros)} erro(s) nas últimas 24 h. Últimos:\n"
             + "\n".join(f"• {e}" for e in erros[-5:]))
    zaia.chamar("enviar_mensagem_grupo", assinatura="ia", grupoId=GRUPO, texto=texto)
    return True
