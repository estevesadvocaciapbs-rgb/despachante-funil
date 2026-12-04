"""Encaminhar ao advogado a mídia de uma conversa de cliente (04/12/2026, pedido do Dr. Lucas).

Caso de 04/12: o Dr. Lucas pediu ao Secretário "manda o áudio do <cliente> aqui pra mim" e ele respondeu que não
conseguia. Duas causas: o Secretário não tinha nenhuma ferramenta de encaminhar arquivo (só lia a transcrição), e a
API da Za.Ia não deixa baixar a mídia (o mediaUrl da mensagem, /api/conexao/media/..., pede o login do painel e dá
401 com o token da API).

Caminho: a integração do Google Drive da Za.Ia guarda TODA mídia do WhatsApp em "Mídias - Whatsapp" › telefone (o
áudio vem com a hora exata no nome) ou ela já foi movida para a pasta do cliente em Processos. A ponte do Google
(ação midia_da_mensagem, versão 14) acha o arquivo pela hora da mensagem e devolve em base64; daqui ele sobe para a
Za.Ia (preparar_upload_midia + PUT) e sai por enviar_midia, como a voz da Annie (voz.py).

Regras que ficam no CÓDIGO:
- O destino é sempre o privado de quem pediu, um dos advogados (o modelo não escolhe o número). Nunca cliente, nunca
  grupo: telefone fora da lista dos advogados levanta erro antes de qualquer envio.
- O envio passa pelo MCP.chamar da Za.Ia, isto é, pela guarda de envio (guarda_envio.filtrar).
- Antes do arquivo vai uma linha com o nome do cliente, a data e, no áudio, a transcrição da Za.Ia.
- Log sem nome, telefone ou conteúdo (o repositório é público).
"""

import base64
import json
import os
import re
import urllib.request
from datetime import datetime, timedelta, timezone

BRT = timezone(timedelta(hours=-3))
LIMITE = 5 * 1024 * 1024          # limite de envio de mídia da Za.Ia
MAX_POR_PEDIDO = 5
TIPOS = {"PTT": "audio", "AUDIO": "audio", "IMAGE": "image", "STICKER": "image", "VIDEO": "video",
         "DOCUMENT": "document"}
NOMES = {"audio": "Áudio", "image": "Imagem", "video": "Vídeo", "document": "Documento"}
EXT = {"audio/ogg": ".ogg", "audio/mpeg": ".mp3", "audio/mp4": ".m4a", "audio/aac": ".aac", "image/jpeg": ".jpg",
       "image/png": ".png", "image/webp": ".webp", "video/mp4": ".mp4", "application/pdf": ".pdf"}
UA = "despachante-funil/2.0 (+https://github.com/estevesadvocaciapbs-rgb/despachante-funil)"


def _ler_iso(t):
    return datetime.fromisoformat(str(t).replace("Z", "+00:00"))


def registrar(m, tel, nome, guardadas):
    """Mensagem com mídia de uma conversa: guarda o que é preciso para achar o arquivo e devolve o midia_id que o
    modelo usa (sem telefone). Mensagem sem mídia: None."""
    tipo = TIPOS.get(m.get("contentType") or "")
    if not tipo or not tel:
        return None
    mid = "midia-" + (re.sub(r"\D", "", str(m.get("id") or "")) or re.sub(r"\D", "", m.get("createdAt") or ""))
    guardadas[mid] = {"tel": tel, "nome": nome or "", "t": m.get("createdAt"), "tipo": tipo,
                      "conteudo": (m.get("content") or "").strip(), "de_cliente": m.get("sender") == "CONTACT"}
    return mid


def baixar(midia, chamar_ponte):
    """{'nome','mime','dados'} | {'grande': bytes} | None (não achou)."""
    r = chamar_ponte({"acao": "midia_da_mensagem", "tel": midia["tel"], "t": midia["t"], "tipo": midia["tipo"]})
    if not r.get("achou"):
        return None
    if r.get("grande"):
        return {"grande": int(r.get("tamanho") or 0)}
    dados = base64.b64decode(r["base64"])
    return {"nome": r.get("nome") or "", "mime": (r.get("mime") or "application/octet-stream").split(";")[0].strip(),
            "dados": dados}


def _apelido(nome):
    p = re.sub(r"[^A-Za-z0-9]+", "-", (nome or "cliente").split(" ")[0]
               .encode("ascii", "ignore").decode()).strip("-").lower()
    return p or "cliente"


def nome_arquivo(midia, arq):
    """Nome para o WhatsApp: o do documento (o cliente deu esse nome) ou tipo-cliente-ddmm-hhmm.ext."""
    if midia["tipo"] == "document" and midia["conteudo"] and "." in midia["conteudo"][-6:]:
        return midia["conteudo"][:120]
    q = _ler_iso(midia["t"]).astimezone(BRT)
    ext = EXT.get(arq["mime"]) or os.path.splitext(arq["nome"].split(";")[0])[1][:6] or ""
    return f"{midia['tipo']}-{_apelido(midia['nome'])}-{q:%d%m-%H%M}{ext}"


def cabecalho(midia, marca, por=None, recado=""):
    """por: quem pediu, quando o arquivo vai a OUTRA advogada (04/12); recado: o que ele pediu para dizer junto."""
    q = _ler_iso(midia["t"]).astimezone(BRT)
    quem = f"*{midia['nome']}*" if midia["nome"] else "o cliente"
    de = "de" if midia["de_cliente"] else "enviado pelo escritório a"
    linha = f"{marca} 📎 {NOMES[midia['tipo']]} {de} {quem}, {q:%d/%m às %H:%M}"
    linha += f", encaminhado por *{por}*:" if por else ":"
    if recado:
        linha += f"\n💬 _{recado.strip()[:500]}_"
    if midia["tipo"] == "audio":
        linha += f"\n_Transcrição:_ {midia['conteudo']}" if midia["conteudo"] else "\n_(sem transcrição da Za.Ia)_"
    elif midia["conteudo"]:
        linha += f"\n_{midia['conteudo'][:300]}_"
    return linha


def _subir(zaia, nome, mime, dados, put=None):
    prep = zaia.chamar("preparar_upload_midia", nomeArquivo=nome, mimetype=mime, tamanhoBytes=len(dados)) or {}
    if put:
        put(prep["uploadUrl"], dados, mime)
    else:
        req = urllib.request.Request(prep["uploadUrl"], data=dados, method="PUT",
                                     headers={"Content-Type": mime, "User-Agent": UA})
        with urllib.request.urlopen(req, timeout=90) as r:
            r.read()
    return prep["uploadKey"]


def encaminhar(zaia, destino, advogados, midias, chamar_ponte, marca="🧭", put=None, log=print, por=None, recado=""):
    """Manda cada mídia ao privado `destino` (tem de ser um dos telefones em `advogados`). Devolve uma frase por mídia
    para o modelo contar ao advogado."""
    if destino not in advogados:
        raise ValueError("encaminhar mídia só vai ao privado de um advogado do escritório")
    saida = []
    for midia in midias[:MAX_POR_PEDIDO]:
        rotulo = f"{NOMES[midia['tipo']].lower()} de {midia['t'][:16]}"
        try:
            arq = baixar(midia, chamar_ponte)
        except Exception as erro:
            log(f"encaminhar mídia: ponte falhou ({type(erro).__name__})")
            saida.append(f"{rotulo}: não consegui buscar no Google Drive agora; tente de novo daqui a pouco")
            continue
        if not arq:
            saida.append(f"{rotulo}: o arquivo não está no Google Drive da Za.Ia (pode ter sido apagado na limpeza "
                         "de Mídias ou não ter sido salvo); só tenho a transcrição")
            continue
        if arq.get("grande"):
            saida.append(f"{rotulo}: o arquivo tem {arq['grande'] / 1048576:.1f} MB, acima do limite de 5 MB da Za.Ia; "
                         "está no Google Drive do escritório, em Mídias - Whatsapp ou na pasta do cliente")
            continue
        mime = arq["mime"]
        if midia["tipo"] == "audio" and mime == "audio/ogg":
            mime = "audio/ogg; codecs=opus"   # chega como mensagem de voz (testado na voz da Annie, 28/11)
        nome = nome_arquivo(midia, arq)
        zaia.chamar("enviar_mensagem", numero=destino, texto=cabecalho(midia, marca, por, recado), assinatura="ia")
        recado = ""   # o recado vai uma vez só, no primeiro arquivo
        chave = _subir(zaia, nome, mime, arq["dados"], put)
        r = zaia.chamar("enviar_midia", numero=destino, uploadKey=chave, nomeArquivo=nome, mimetype=mime,
                        assinatura="ia") or {}
        if isinstance(r, dict) and (r.get("bloqueado") or r.get("adiado")):
            saida.append(f"{rotulo}: a guarda de envio segurou o arquivo")
            continue
        log(f"encaminhar mídia: {midia['tipo']} enviado ({len(arq['dados']) // 1024} KB)")
        saida.append(f"{rotulo}: encaminhado")
    return saida


if __name__ == "__main__":
    # Teste à mão no VPS: python vps/com_segredos.py encaminhar_midia.py <tel_cliente> <hora ISO> <tipo>
    import sys
    import agenda_google
    r = agenda_google._chamar({"acao": "midia_da_mensagem", "tel": sys.argv[1], "t": sys.argv[2],
                               "tipo": sys.argv[3] if len(sys.argv) > 3 else ""}, timeout=120)
    print(json.dumps({k: (v if k != "base64" else f"{len(v)} caracteres") for k, v in r.items()
                      if k != "nome"}, ensure_ascii=False))
