"""Trava entre os plantões (28/11/2026): o VPS é o titular e o GitHub fica de reserva.

O plantão do VPS "bate ponto" a cada 3 min no ramo "plantao" (um commit sem histórico, só com a hora, sem
nenhum dado). O GitHub só faz plantão se o ponto estiver vencido (10 min); se o ponto voltar no meio do
plantão dele, ele encerra e não chama o próximo. O VPS, ao subir, espera o plantão do GitHub terminar, e
para as rodadas se não conseguir bater o ponto por 7 min (assim o GitHub assume sem os dois rodarem juntos).

Rodar no GitHub:  python3 trava.py --conferir   (escreve vps=sim ou vps=nao, para o $GITHUB_OUTPUT)
"""
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

REPO_PADRAO = "estevesadvocaciapbs-rgb/despachante-funil"
RAMO = "plantao"
ARQUIVO = "plantao.json"
MARCA_ASSUMIU = ".vps_assumiu"        # o GitHub encerrou porque o VPS voltou: não chamar o próximo plantão
INTERVALO_PONTO = timedelta(minutes=3)
VALIDADE = timedelta(minutes=10)      # ponto mais velho que isso = VPS fora, o GitHub assume
PAUSA_SEM_PONTO = timedelta(minutes=7)
ESPERA_GITHUB_MAX = timedelta(minutes=12)

_estado = {"ultimo_ok": None, "ultima_tentativa": None, "avisou_pausa": False}


def local():
    """Onde este plantão roda: 'vps', 'github' ou 'local' (teste no PC)."""
    return os.environ.get("PLANTAO_LOCAL") or ("github" if os.environ.get("GITHUB_ACTIONS") else "local")


def _api(metodo, caminho, corpo=None):
    repo = os.environ.get("GITHUB_REPOSITORY") or REPO_PADRAO
    cab = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
           "User-Agent": "despachante-funil"}
    if os.environ.get("GH_TOKEN"):
        cab["Authorization"] = f"Bearer {os.environ['GH_TOKEN']}"
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/{caminho}", method=metodo,
                                 data=json.dumps(corpo).encode() if corpo is not None else None, headers=cab)
    with urllib.request.urlopen(req, timeout=30) as r:
        bruto = r.read().decode()
        return json.loads(bruto) if bruto.strip() else {}


def _agora():
    return datetime.now(timezone.utc).replace(microsecond=0)


def bater_ponto(agora=None):
    """Grava a hora do ponto no ramo 'plantao' (commit sem pai, o ramo não acumula histórico)."""
    agora = agora or _agora()
    conteudo = json.dumps({"vps": agora.isoformat().replace("+00:00", "Z")}) + "\n"
    import git_ramo
    if git_ramo.disponivel():  # no VPS: pela chave de implantação, sem token
        return git_ramo.gravar(RAMO, ARQUIVO, conteudo, "ponto do plantão do VPS", historico=False)
    arvore = _api("POST", "git/trees", {"tree": [{"path": ARQUIVO, "mode": "100644", "type": "blob",
                                                  "content": conteudo}]})
    commit = _api("POST", "git/commits", {"message": "ponto do plantão do VPS", "tree": arvore["sha"],
                                          "parents": []})
    try:
        _api("PATCH", f"git/refs/heads/{RAMO}", {"sha": commit["sha"], "force": True})
    except urllib.error.HTTPError as e:
        if e.code not in (404, 422):
            raise
        _api("POST", "git/refs", {"ref": f"refs/heads/{RAMO}", "sha": commit["sha"]})
    return True


def ultimo_ponto():
    """Hora do último ponto do VPS (ou None se não houver)."""
    if not os.environ.get("GH_TOKEN"):  # 18/12 (pendência 102): sem token a API dá 403 por limite; o ramo é público
        repo = os.environ.get("GITHUB_REPOSITORY") or REPO_PADRAO
        url = f"https://raw.githubusercontent.com/{repo}/{RAMO}/{ARQUIVO}?t={int(_agora().timestamp())}"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "despachante-funil",
                                                                             "Cache-Control": "no-cache"}),
                                        timeout=30) as r:
                valor = json.loads(r.read().decode())["vps"]
            return datetime.fromisoformat(valor.replace("Z", "+00:00"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise
    try:
        d = _api("GET", f"contents/{ARQUIVO}?ref={RAMO}")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    valor = json.loads(base64.b64decode(d["content"]).decode())["vps"]
    return datetime.fromisoformat(valor.replace("Z", "+00:00"))


def vps_vivo(agora=None):
    """O VPS bateu ponto nos últimos 10 min? Se a consulta falhar, responde False (o GitHub segue de plantão)."""
    try:
        ponto = ultimo_ponto()
    except Exception:
        return False
    return ponto is not None and (agora or _agora()) - ponto < VALIDADE


def ponto_em_dia(log, agora=None):
    """No VPS: bate o ponto a cada 3 min. Devolve False se está há 7 min sem conseguir (pausar as rodadas)."""
    agora = agora or _agora()
    tentativa = _estado["ultima_tentativa"]
    if tentativa is None or agora - tentativa >= INTERVALO_PONTO:
        _estado["ultima_tentativa"] = agora
        try:
            bater_ponto(agora)
            if _estado["avisou_pausa"]:
                log("trava: ponto voltou, rodadas retomadas")
            _estado.update(ultimo_ok=agora, avisou_pausa=False)
        except Exception as erro:
            log(f"trava: não consegui bater o ponto ({type(erro).__name__})")
    ok = _estado["ultimo_ok"]
    if ok is None or agora - ok >= PAUSA_SEM_PONTO:
        if not _estado["avisou_pausa"]:
            log("trava: sem ponto há 7 min, rodadas em pausa para o GitHub assumir")
            _estado["avisou_pausa"] = True
        return False
    return True


def plantao_github_ativo():
    """Há plantão do despachante rodando no GitHub? Se a consulta falhar, responde True (por cautela)."""
    try:
        d = _api("GET", "actions/workflows/despachante.yml/runs?status=in_progress&per_page=5")
        return d.get("total_count", 0) > 0
    except Exception:
        return True


def preparar_vps(log):
    """No VPS sem GH_TOKEN, o porteiro lê e grava o ramo "sinal" pelo git (chave de implantação)."""
    import git_ramo
    if not git_ramo.disponivel():
        return False
    import porteiro

    def ler_github(metodo, caminho, corpo=None):
        ref = f"?ref={porteiro.RAMO_SINAL}"
        if metodo == "GET" and caminho.startswith("contents/") and caminho.endswith(ref):
            texto = git_ramo.ler(porteiro.RAMO_SINAL, caminho[len("contents/"):-len(ref)])
            if texto is None:
                raise urllib.error.HTTPError(caminho, 404, "não achou", {}, None)
            return {"content": base64.b64encode(texto.encode()).decode()}
        raise RuntimeError("no VPS o porteiro só lê o ramo sinal")

    def gravar_no_ramo(arquivo, conteudo, mensagem):
        try:
            return git_ramo.gravar(porteiro.RAMO_SINAL, arquivo, conteudo, mensagem)
        except Exception as erro:
            porteiro._log(f"sinal não gravado: {type(erro).__name__}")
            return False

    porteiro._github, porteiro.gravar_no_ramo = ler_github, gravar_no_ramo
    log("trava: sinal e ponto pelo git (chave de implantação do VPS)")
    return True


def esperar_github(log, dormir=time.sleep):
    """No VPS, ao subir: bate o ponto e espera o plantão do GitHub encerrar (ele confere a trava a cada 5 rodadas)."""
    preparar_vps(log)
    inicio = time.monotonic()
    avisou = False
    while time.monotonic() - inicio < ESPERA_GITHUB_MAX.total_seconds():
        ponto_em_dia(log)
        if not plantao_github_ativo():
            if avisou:
                log("trava: o GitHub encerrou, o VPS assume o plantão")
            return True
        if not avisou:
            log("trava: há plantão no GitHub, espero ele ver o ponto do VPS e encerrar")
            avisou = True
        dormir(30)
    log("trava: o GitHub não encerrou em 12 min; o VPS assume assim mesmo")
    return False


def marcar_assumido():
    with open(MARCA_ASSUMIU, "w", encoding="utf-8") as f:
        f.write("o VPS voltou e assumiu o plantão\n")


if __name__ == "__main__":
    if "--conferir" in sys.argv:
        print("vps=sim" if vps_vivo() else "vps=nao")
