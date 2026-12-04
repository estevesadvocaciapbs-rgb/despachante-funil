"""Voz da Annie: texto -> mensagem de voz do WhatsApp (Gemini TTS) enviada pela Za.Ia (pedido de 28/11/2026).

Para quem gosta de conversar por áudio ou tem dificuldade de ler. A Za.Ia cobra R$ 180/mês pelo add-on de voz;
aqui a voz sai do Gemini (centavos por áudio) e vai pela própria Za.Ia como mensagem de voz (PTT), assinada pela
Annie. Testado em 28/11: um .ogg/opus enviado por enviar_midia chega como áudio normal, com o microfone verde.

Peças:
- prefere_audio(msgs): o cliente mandou 2 ou mais áudios nas últimas mensagens dele, ou disse que não sabe ler
  ou que prefere áudio. A Za.Ia já transcreve os áudios que chegam (content da mensagem PTT).
- falavel(texto): tira o que não se fala (asteriscos, emojis, assinatura "*Annie*:", links, listas).
- sintetizar(texto): Gemini TTS -> WAV 24 kHz mono. Tenta o formato novo (interactions) e, se não der, o antigo
  (generateContent), porque a API do Google mudou em 2026.
- para_ogg(wav): ffmpeg -> OGG/Opus mono 48 kHz, o formato da mensagem de voz do WhatsApp.
- enviar(zaia, numero, texto): junta tudo; devolve False (sem levantar erro) se faltar chave ou ffmpeg, para o
  chamador seguir só com o texto.

Chave: GEMINI_API_KEY (segredo do GitHub, levado ao VPS pelo workflow "Segredos para o VPS"). Nunca no chat.
Voz: VOZ_ANNIE (padrão abaixo, até o Dr. Lucas escolher pelas amostras).
Repositório PÚBLICO: o log leva só contagens e tamanhos, nunca o texto.
"""
import base64
import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request

MODELO = os.environ.get("VOZ_MODELO", "gemini-3.8-flash-tts")
MODELO_ANTIGO = "gemini-2.5-flash-preview-tts"
VOZ = os.environ.get("VOZ_ANNIE", "Achernar")  # voz 2, escolhida pelo Dr. Lucas em 28/11
# Fala um pouco mais rápida (pedido de 28/11; a Laura usa 1,25x). O ffmpeg acelera sem mudar o tom da voz.
VELOCIDADE = float(os.environ.get("VOZ_VELOCIDADE", "1.25"))  # 1,25x escolhida pelo Dr. Lucas em 28/11
ESTILO = ("calorosa, calma e acolhedora, falando devagar e com clareza, como uma atendente de escritório "
          "conversando com um cliente no WhatsApp, em português do Brasil")
BASE = "https://generativelanguage.googleapis.com/v1beta"
UA = "despachante-funil/2.0 (+https://github.com/estevesadvocaciapbs-rgb/despachante-funil)"
MAX_CARACTERES = 1500  # uns 90 s de fala; texto maior é cortado na última frase inteira
MIN_AUDIOS = 2
JANELA_CLIENTE = 6

RE_NAO_LE = re.compile(
    r"n[aã]o sei (ler|escrever)|n[aã]o consigo (ler|escrever)|dificuldade (de|pra|para) (ler|escrever)|"
    r"analfabet|prefiro [aá]udio|(manda|mande|pode mandar|me manda)( um| em)? [aá]udio|"
    r"fala (por|em) [aá]udio|n[aã]o enxergo|vista (ruim|fraca)", re.I)
RE_ESCRITO = re.compile(
    r"(prefiro|pode ser|melhor|s[oó]|somente|apenas)( que)?( me)?( responda| mande| manda)?( por| em)? "
    r"(escrit|texto|mensagem escrita|digitad)|n[aã]o (precisa|precisa mandar|manda|mande)( de| mais)? [aá]udio|"
    r"n[aã]o (consigo|posso|d[aá] pra) (ouvir|escutar)|sem [aá]udio|por escrito", re.I)
RE_EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿️‍]")
# Oferta feita uma vez, logo depois do 1º áudio (pedido do Dr. Lucas em 28/11: a Annie pergunta se a pessoa prefere
# áudio ou escrito). É frase-marca: com ela na conversa, a oferta não se repete.
AVISO = "Se preferir que eu responda só por escrito, é só me dizer"
TEXTO_AVISO = f"Te mandei também em áudio, para ficar mais fácil. {AVISO}."


def _log(msg):
    print(f"[voz] {msg}", flush=True)


def prefere_audio(msgs):
    """True quando a Annie deve falar por áudio.
    Vale o último pedido claro do cliente ("prefiro escrito" desliga; "não sei ler", "manda áudio" liga). Sem pedido,
    liga quando ele mandou 2+ áudios nas últimas mensagens dele."""
    todas = [m for m in msgs if m.get("sender") == "CONTACT"]
    pedido = None
    for m in todas:
        txt = m.get("content") or ""
        if RE_ESCRITO.search(txt):
            pedido = False
        elif RE_NAO_LE.search(txt):
            pedido = True
    if pedido is not None:
        return pedido
    audios = sum(1 for m in todas[-JANELA_CLIENTE:] if m.get("contentType") in ("PTT", "AUDIO"))
    return audios >= MIN_AUDIOS


def ja_ofereceu(msgs):
    return any(AVISO in (m.get("content") or "") for m in msgs if m.get("sender") != "CONTACT")


def falavel(texto):
    t = re.sub(r"^\s*\*[^*\n]{1,40}\*:\s*", "", texto or "")      # "*Annie*:" / "*Dra. Danielle Esteves*:"
    t = re.sub(r"https?://\S+", "o link que te mandei por escrito", t)
    t = t.replace("*", "").replace("_", " ").replace("~", "")
    t = RE_EMOJI.sub("", t)
    t = re.sub(r"^\s*(?:\d+[.)]|[-•])\s*", "", t, flags=re.M)     # marcadores de lista
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\s*\n+\s*", "\n", t).strip()
    if len(t) > MAX_CARACTERES:
        corte = t[:MAX_CARACTERES]
        fim = max(corte.rfind("."), corte.rfind("?"), corte.rfind("!"))
        t = corte[:fim + 1] if fim > 200 else corte
    return t


def _post(url, corpo, chave):
    req = urllib.request.Request(url, data=json.dumps(corpo).encode(), method="POST", headers={
        "Content-Type": "application/json", "x-goog-api-key": chave, "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


def _achar_audio(o):
    """Primeiro base64 de áudio na resposta (formato novo: content[].type=audio .data; antigo: inlineData.data)."""
    if isinstance(o, dict):
        if o.get("type") == "audio" and isinstance(o.get("data"), str):
            return o["data"], o.get("mime_type") or o.get("mimeType") or "audio/wav"
        if isinstance(o.get("inlineData"), dict) and o["inlineData"].get("data"):
            return o["inlineData"]["data"], o["inlineData"].get("mimeType") or "audio/l16"
        for v in o.values():
            achado = _achar_audio(v)
            if achado:
                return achado
    elif isinstance(o, list):
        for v in o:
            achado = _achar_audio(v)
            if achado:
                return achado
    return None


def sintetizar(texto, voz=None, estilo=None, chave=None):
    """Devolve (bytes, formato): formato 'wav' (com cabeçalho) ou 'l16' (PCM cru 24 kHz mono 16 bits)."""
    chave = chave or os.environ.get("GEMINI_API_KEY")
    if not chave:
        raise RuntimeError("sem GEMINI_API_KEY")
    voz, estilo = voz or VOZ, estilo or ESTILO
    erros = []
    try:
        r = _post(f"{BASE}/interactions", {
            "model": MODELO,
            "input": [{"type": "user_input", "content": [{
                "type": "text", "text": texto,
                "annotations": [{"type": "speech_metadata", "style": estilo}]}]}],
            "response_format": {"type": "audio"},
            "generation_config": {"speech_config": [{"voice": voz}]},
        }, chave)
        achado = _achar_audio(r.get("steps") or r)
        if achado:
            dado, mime = achado
            return base64.b64decode(dado), ("l16" if "l16" in mime or "pcm" in mime else "wav")
        erros.append("interactions sem áudio")
    except urllib.error.HTTPError as e:
        erros.append(f"interactions HTTP {e.code}")
    # formato antigo (generateContent), caso o novo não esteja liberado para a chave
    r = _post(f"{BASE}/models/{MODELO_ANTIGO}:generateContent", {
        "contents": [{"parts": [{"text": f"Fale de forma {estilo}: {texto}"}]}],
        "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {
            "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voz}}}},
    }, chave)
    achado = _achar_audio(r)
    if not achado:
        raise RuntimeError("Gemini não devolveu áudio (" + "; ".join(erros) + ")")
    dado, mime = achado
    return base64.b64decode(dado), ("wav" if "wav" in mime else "l16")


def ffmpeg():
    achado = shutil.which("ffmpeg")
    if achado:
        return achado
    import glob
    local = os.environ.get("LOCALAPPDATA", "")
    achados = glob.glob(os.path.join(local, "Microsoft", "WinGet", "Packages", "Gyan.FFmpeg*", "*", "bin", "ffmpeg.exe"))
    if achados:
        return achados[0]
    try:  # no VPS (sem sudo para apt): ffmpeg do pacote imageio-ffmpeg, instalado no venv em 28/11 (tem libopus)
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def para_ogg(audio, formato="wav", velocidade=None):
    velocidade = VELOCIDADE if velocidade is None else velocidade
    exe = ffmpeg()
    if not exe:
        raise RuntimeError("sem ffmpeg")
    entrada = ["-f", "s16le", "-ar", "24000", "-ac", "1"] if formato == "l16" else []
    filtro = ["-filter:a", f"atempo={velocidade:.2f}"] if abs(velocidade - 1) > 0.01 else []
    p = subprocess.run([exe, "-hide_banner", "-loglevel", "error", *entrada, "-i", "pipe:0", *filtro, "-ac", "1",
                        "-ar", "48000", "-c:a", "libopus", "-b:a", "32k", "-application", "voip", "-f", "ogg",
                        "pipe:1"], input=audio, capture_output=True, timeout=120)
    if p.returncode != 0 or not p.stdout:
        raise RuntimeError(f"ffmpeg falhou ({p.returncode})")
    return p.stdout


def disponivel():
    return bool(os.environ.get("GEMINI_API_KEY")) and bool(ffmpeg())


def gerar_ogg(texto, voz=None, estilo=None, velocidade=None):
    audio, formato = sintetizar(falavel(texto), voz, estilo)
    return para_ogg(audio, formato, velocidade)


def enviar(zaia, numero, texto, assinatura="ia", guarda="janela", voz=None):
    """Gera e manda a mensagem de voz. True se entrou na fila; False se não deu (o chamador segue com o texto)."""
    if not disponivel():
        return False
    try:
        ogg = gerar_ogg(texto, voz)
        prep = zaia.chamar("preparar_upload_midia", nomeArquivo="annie.ogg", mimetype="audio/ogg; codecs=opus",
                           tamanhoBytes=len(ogg)) or {}
        req = urllib.request.Request(prep["uploadUrl"], data=ogg, method="PUT", headers={
            "Content-Type": "audio/ogg; codecs=opus", "User-Agent": UA})
        with urllib.request.urlopen(req, timeout=60) as r:
            r.read()
        zaia.chamar("enviar_midia", _guarda=guarda, assinatura=assinatura, numero=numero,
                    uploadKey=prep["uploadKey"], nomeArquivo="annie.ogg", mimetype="audio/ogg; codecs=opus")
        _log(f"áudio enviado ({len(ogg) // 1024} KB)")
        return True
    except Exception as erro:  # a voz nunca derruba o atendimento: o texto sai de qualquer jeito
        _log(f"áudio não saiu: {type(erro).__name__}: {str(erro)[:120]}")
        return False


if __name__ == "__main__":
    # Amostras para o Dr. Lucas escolher a voz: python voz.py amostras <pasta>
    import sys
    if len(sys.argv) >= 3 and sys.argv[1] == "amostras":
        frase = ("Oi, tudo bem? Aqui é a Annie, do escritório Esteves Advocacia. Recebi o seu áudio e já entendi a sua "
                 "situação. Vou te fazer algumas perguntas rápidas, uma de cada vez, para a doutora Danielle analisar "
                 "o seu caso. Pode me responder por áudio mesmo, do jeito que for mais fácil para você.")
        os.makedirs(sys.argv[2], exist_ok=True)
        for v in sys.argv[3:] or ["Sulafat", "Achernar", "Vindemiatrix", "Aoede", "Leda", "Kore"]:
            try:
                with open(os.path.join(sys.argv[2], f"voz-{v}.ogg"), "wb") as f:
                    f.write(gerar_ogg(frase, voz=v))
                print("ok", v)
            except Exception as erro:
                print("falhou", v, type(erro).__name__, str(erro)[:200])
