"""Transcreve o áudio de atendimento presencial posto à mão na pasta do cliente (Dr. Lucas, 23/12/2026).

Roda no VPS nos dias úteis às 10h e às 15h de Belém, meia hora antes do Redator, sem depender de computador ligado e
sem Claude (nenhum token). A ponte do Google (v15) lista os áudios de Atendimento e Reuniões que não têm .txt ao lado,
entrega o arquivo em pedaços e grava o texto. A transcrição passa pelo transcritor do escritório (Groq, plano gratuito).
O áudio só existe numa pasta temporária, apagada no fim. Log sem nome de cliente nem de arquivo (repositório PÚBLICO).
Na 3ª falha do mesmo áudio, avisa o Dr. Lucas uma vez e para de tentar.

Rodar: python transcrever_atendimentos.py [--seco]
"""
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

import agenda_google

DESDE = "2026-12-10T03:00:00Z"   # áudio mais antigo não entra
POR_VEZ, TENTATIVAS = 3, 3
LIMITE = 50 * 1024 * 1024        # o que o Google entrega por arquivo
BLOCO, EMENDA = 1200, 3          # 20 min por envio, com 3 s a mais para não cortar palavra
LUCAS_TEL = "5524992432455"
URL = os.environ.get("TRANSCRITOR_URL", "https://189-24-10-128.sslip.io/transcritor")
ENV_TRANSCRITOR = os.path.expanduser("~/transcritor/.env")
INVENTADAS = re.compile(r"(legendas? (pela|por) .*|.*amara\.org.*|inscreva-se.*|obrigad[oa] por assistir.*|\.+|…)", re.I)


def _log(msg):
    print(f"[atendimentos] {msg}", flush=True)


def _arquivo_estado():
    base = os.environ.get("ESTADO_DIR") or os.path.expanduser("~/despachante/estado")
    return os.path.join(base, "transcrever_atendimentos.json")


def ler_estado():
    try:
        with open(_arquivo_estado(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def gravar_estado(e):
    os.makedirs(os.path.dirname(_arquivo_estado()), exist_ok=True)
    with open(_arquivo_estado() + ".tmp", "w", encoding="utf-8") as f:
        json.dump(e, f)
    os.replace(_arquivo_estado() + ".tmp", _arquivo_estado())


def ident(audio):
    return hashlib.sha1(audio["id"].encode()).hexdigest()[:12]


def token():
    with open(ENV_TRANSCRITOR, encoding="utf-8") as f:
        for linha in f:
            if linha.startswith("TOKEN_GRAVADOR="):
                return linha.split("=", 1)[1].strip().strip('"')
    raise RuntimeError("sem código de acesso do transcritor")


def baixar(audio, destino):
    pos = 0
    with open(destino, "wb") as f:
        while pos < audio["tamanho"]:
            r = agenda_google._chamar({"acao": "ler_audio", "id": audio["id"], "inicio": pos}, timeout=300)
            dados = base64.b64decode(r["base64"])
            if not dados or r["inicio"] != pos:
                raise RuntimeError("pedaço do áudio veio errado")
            f.write(dados)
            pos += len(dados)
    if pos != audio["tamanho"]:
        raise RuntimeError("áudio incompleto")


def _ffmpeg():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def duracao(arquivo):
    r = subprocess.run([_ffmpeg(), "-hide_banner", "-i", arquivo, "-map", "0:a:0", "-f", "null", "-"],
                       capture_output=True, text=True, errors="replace", timeout=900)
    t = re.findall(r"time=(\d+):(\d+):([\d.]+)", r.stderr)
    return int(t[-1][0]) * 3600 + int(t[-1][1]) * 60 + float(t[-1][2]) if t else 0.0


def trecho(arquivo, inicio, saida):
    subprocess.run([_ffmpeg(), "-v", "error", "-y", "-ss", str(inicio), "-t", str(BLOCO + EMENDA), "-i", arquivo,
                    "-map", "0:a:0", "-ac", "1", "-ar", "16000", "-b:a", "32k", saida],
                   check=True, capture_output=True, timeout=900)
    with open(saida, "rb") as f:
        return f.read()


def enviar(mp3, inicio, chave):
    req = urllib.request.Request(f"{URL}/texto?inicio={inicio:.2f}", data=mp3, method="POST",
                                 headers={"Authorization": f"Bearer {chave}", "Content-Type": "audio/mpeg",
                                          "User-Agent": "transcritor-escritorio/1.0"})
    for vez in range(3):
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                return json.load(r).get("segmentos", [])
        except urllib.error.HTTPError as e:
            if e.code not in (502, 504) or vez == 2:
                raise
        except (urllib.error.URLError, TimeoutError):
            if vez == 2:
                raise
        time.sleep(30)


def em_loop(texto):
    """Texto inventado no ruído: uma palavra em mais da metade da fala, ou uma expressão curta repetida em série
    (mesma regra do gravador; visto em 23/12 no teste com áudio real)."""
    p = re.findall(r"\w+", texto.lower())
    if len(p) < 6:
        return False
    if max(p.count(x) for x in set(p)) > len(p) / 2:
        return True
    for n in (2, 3, 4):
        grupos = [tuple(p[i:i + n]) for i in range(len(p) - n + 1)]
        vezes = max(grupos.count(g) for g in set(grupos))
        if vezes >= 3 and vezes * n > len(p) / 2:
            return True
    return False


def juntar(blocos):
    """[(início do bloco, segmentos)] -> falas em ordem, sem o que se repete na emenda e sem o que o Whisper inventa."""
    falas, seguidas = [], 0
    for ini, segs in blocos:
        ultimo = falas[-1] if falas else None
        for s in segs:
            texto = (s.get("texto") or "").strip()
            if s["inicio"] >= ini + BLOCO:
                continue   # é do próximo envio
            if ultimo and s["inicio"] < ini + EMENDA and texto == ultimo["texto"]:
                continue
            if not texto or em_loop(texto) or INVENTADAS.fullmatch(texto) or (s.get("sem_fala", 0) > 0.8 and len(texto) < 40):
                continue
            seguidas = seguidas + 1 if falas and falas[-1]["texto"] == texto else 0
            if seguidas < 2:
                falas.append({"inicio": s["inicio"], "texto": texto})
    return falas


def hora(t):
    return f"{int(t // 3600)}:{int(t // 60 % 60):02d}:{int(t % 60):02d}"


def montar(nome, falas, sha):
    return (f"Transcrição automática (Whisper) de {nome}\nSHA-256 do áudio: {sha}\n\n"
            + "".join(f"[{hora(f['inicio'])}] {f['texto']}\n" for f in falas))


def transcrever(audio):
    if audio["tamanho"] > LIMITE:
        raise RuntimeError("áudio acima de 50 MB")
    chave = token()
    with tempfile.TemporaryDirectory() as pasta:
        arq = os.path.join(pasta, "audio" + os.path.splitext(audio["nome"])[1].lower())
        baixar(audio, arq)
        with open(arq, "rb") as f:
            sha = hashlib.sha256(f.read()).hexdigest()
        total, blocos, ini = duracao(arq), [], 0
        if total < 1:
            raise RuntimeError("não consegui abrir o áudio")
        while ini < total:
            blocos.append((ini, enviar(trecho(arq, ini, os.path.join(pasta, "envio.mp3")), ini, chave)))
            ini += BLOCO
    falas = juntar(blocos)
    if not falas:
        raise RuntimeError("nenhuma fala no áudio")
    agenda_google._chamar({"acao": "gravar_texto", "id": audio["id"], "texto": montar(audio["nome"], falas, sha)},
                          timeout=120)
    return total


def avisar(audio, motivo):
    import despachante
    from funil_semanal import _z
    zaia = despachante.MCP(despachante.ZAIA_URL, os.environ.get("ZAIA_TOKEN"), "Za.Ia")
    _z(zaia, "enviar_mensagem", assinatura="ia", numero=LUCAS_TEL,
       texto=("🎙️ *Áudio de atendimento sem transcrição*\n\n"
              f"• *Arquivo:* {audio['nome']}\n• *Onde está:* https://drive.google.com/file/d/{audio['id']}/view\n"
              f"• *Motivo:* {motivo}\n• *Tentativas:* {TENTATIVAS}, e parei de tentar\n\n"
              "Enquanto não houver o texto na pasta, o Redator não lê esse atendimento."))


def main(argv):
    if not agenda_google.configurado():
        _log("sem a ponte do Google, nada a fazer")
        return
    lista = agenda_google._chamar({"acao": "audios_sem_texto", "desde": DESDE}, timeout=300)["audios"]
    if "--seco" in argv:
        _log(f"{len(lista)} áudio(s) para transcrever")
        return
    estado, feitos = ler_estado(), 0
    for audio in lista:
        k = ident(audio)
        if feitos >= POR_VEZ or estado.get(k, 0) >= TENTATIVAS:
            continue
        feitos += 1
        estado[k] = estado.get(k, 0) + 1
        gravar_estado(estado)
        try:
            total = transcrever(audio)
            _log(f"{k}: transcrito ({total / 60:.0f} min)")
        except Exception as e:
            motivo = str(e) if isinstance(e, RuntimeError) else type(e).__name__
            _log(f"{k}: falhou, tentativa {estado[k]} ({type(e).__name__})")
            if estado[k] >= TENTATIVAS:
                avisar(audio, motivo[:150])
    _log(f"{len(lista)} pendente(s), {feitos} tentado(s)")


if __name__ == "__main__":
    main(sys.argv[1:])
