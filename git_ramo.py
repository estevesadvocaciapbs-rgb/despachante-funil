"""Ramos "sinal" e "plantao" pelo git, com a chave de implantação do VPS (28/11/2026).

No VPS não há GH_TOKEN: a chave de implantação (só deste repositório, com escrita) fica em
~/despachante/chaves/deploy_ed25519 e o caminho vem em RAMO_GIT_CHAVE. Os commits são montados direto
num repositório git "nu" (~/despachante/ramos.git), sem checkout, e enviados por push.
"""
import os
import subprocess

URL = os.environ.get("RAMO_GIT_URL", "git@github.com:estevesadvocaciapbs-rgb/despachante-funil.git")
PASTA = os.path.expanduser(os.environ.get("RAMO_GIT_PASTA", "~/despachante/ramos.git"))
AUTOR = {"GIT_AUTHOR_NAME": "plantao-vps", "GIT_AUTHOR_EMAIL": "plantao-vps@users.noreply.github.com",
         "GIT_COMMITTER_NAME": "plantao-vps", "GIT_COMMITTER_EMAIL": "plantao-vps@users.noreply.github.com"}


def disponivel():
    return bool(os.environ.get("RAMO_GIT_CHAVE")) and not os.environ.get("GH_TOKEN")


def _env(extra=None):
    chave = os.environ.get("RAMO_GIT_CHAVE", "")
    conhecidos = os.path.join(os.path.dirname(chave) or ".", "known_hosts")
    env = dict(os.environ, **AUTOR,
               GIT_SSH_COMMAND=f"ssh -i {chave} -o IdentitiesOnly=yes -o BatchMode=yes "
                               f"-o StrictHostKeyChecking=accept-new -o UserKnownHostsFile={conhecidos}")
    env.update(extra or {})
    return env


def _git(args, entrada=None, extra=None, aceitar_erro=False):
    r = subprocess.run(["git", "--git-dir", PASTA] + args, input=entrada, capture_output=True, text=True,
                       encoding="utf-8", timeout=60, env=_env(extra))
    if r.returncode and not aceitar_erro:
        raise RuntimeError(f"git {args[0]} falhou: {r.stderr.strip()[:200]}")
    return r


def _preparar():
    if not os.path.isdir(PASTA):
        subprocess.run(["git", "init", "-q", "--bare", PASTA], check=True, capture_output=True)


def topo(ramo):
    """sha do último commit do ramo no GitHub (ou None se o ramo não existe)."""
    _preparar()
    r = _git(["fetch", "-q", URL, f"+refs/heads/{ramo}:refs/remotes/o/{ramo}"], aceitar_erro=True)
    if r.returncode:
        if "couldn't find remote ref" in r.stderr:
            return None
        raise RuntimeError(f"git fetch falhou: {r.stderr.strip()[:200]}")
    return _git(["rev-parse", f"refs/remotes/o/{ramo}"]).stdout.strip()


def ler(ramo, arquivo):
    """Conteúdo do arquivo no ramo (ou None)."""
    sha = topo(ramo)
    if not sha:
        return None
    r = _git(["show", f"{sha}:{arquivo}"], aceitar_erro=True)
    return None if r.returncode else r.stdout


def gravar(ramo, arquivo, conteudo, mensagem, historico=True):
    """Grava um arquivo pequeno no ramo. historico=False troca o ramo por um commit sem pai (ponto da trava)."""
    _preparar()
    indice = {"GIT_INDEX_FILE": os.path.join(PASTA, "indice-temp")}
    for _ in range(3):
        pai = topo(ramo) if historico else None
        blob = _git(["hash-object", "-w", "--stdin"], entrada=conteudo).stdout.strip()
        _git(["read-tree", pai] if pai else ["read-tree", "--empty"], extra=indice)
        _git(["update-index", "--add", "--cacheinfo", f"100644,{blob},{arquivo}"], extra=indice)
        arvore = _git(["write-tree"], extra=indice).stdout.strip()
        commit = _git(["commit-tree", arvore, "-m", mensagem] + (["-p", pai] if pai else [])).stdout.strip()
        destino = f"{commit}:refs/heads/{ramo}" if historico else f"+{commit}:refs/heads/{ramo}"
        if _git(["push", "-q", URL, destino], aceitar_erro=True).returncode == 0:
            return True
    raise RuntimeError(f"push no ramo {ramo} recusado 3 vezes")
