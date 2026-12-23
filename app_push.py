"""Aplicativo do advogado (23/12/2026): notificação no celular (Web Push), sem serviço pago e sem IA.

Roda no cron do VPS a cada 5 min (rotina.sh app-push app_push.py). Olha os avisos novos de app_avisos e manda UMA
notificação por pessoa, com o assunto e a quantidade. Nunca leva nome de cliente nem texto do aviso: aparece na tela
bloqueada. O conteúdo só abre dentro do aplicativo, com login.

Não notifica: conversa do Secretário, avisos do sistema, marketing e resumos. Das 20h às 7h só o urgente.
Ponto de parada em estado 'app_push' (último id tratado). Aparelho que o navegador cancelou (404/410) sai do banco.
Chave própria do escritório: VAPID_PRIVADA (segredos.json do VPS; criar com --criar-chave). Cifra: RFC 8291/8188.
"""
import base64
import json
import os
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

BRT = timezone(timedelta(hours=-3))
SILENCIOSOS = {"secretario", "sistema", "marketing", "resumo"}
NOMES = {"pendencia": ("pendência", "pendências"), "prazo": ("prazo", "prazos"), "audiencia": ("audiência", "audiências"),
         "andamento": ("andamento", "andamentos"), "financeiro": ("aviso financeiro", "avisos financeiros"),
         "documento": ("documento", "documentos"), "atendimento": ("atendimento", "atendimentos"),
         "resumo": ("resumo do dia", "resumos do dia"), "agenda": ("item de agenda", "itens de agenda"), "outros": ("aviso", "avisos")}
JANELA_H = 6
SITE = "https://estevesadvocaciapbs-rgb.github.io"
# só os serviços de notificação dos navegadores: o endereço vem do aparelho, e o servidor não chama outro lugar
SERVICOS = ("fcm.googleapis.com", "web.push.apple.com", "updates.push.services.mozilla.com", ".notify.windows.com",
            ".push.apple.com")


def _log(msg):
    print(f"[app-push] {msg}", flush=True)


def b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def deb64(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _ec():
    from cryptography.hazmat.primitives.asymmetric import ec
    return ec


def chave_privada(txt):
    ec = _ec()
    return ec.derive_private_key(int.from_bytes(deb64(txt), "big"), ec.SECP256R1())


def publica(priv):
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    return priv.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)


def _hkdf(sal, ikm, info, n):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    return HKDF(algorithm=hashes.SHA256(), length=n, salt=sal, info=info).derive(ikm)


def cifrar(texto, p256dh, auth, efemera=None, sal=None):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    ec = _ec()
    efemera, sal = efemera or ec.generate_private_key(ec.SECP256R1()), sal or os.urandom(16)
    dele, nossa = deb64(p256dh), publica(efemera)
    segredo = efemera.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), dele))
    ikm = _hkdf(deb64(auth), segredo, b"WebPush: info\0" + dele + nossa, 32)
    chave = _hkdf(sal, ikm, b"Content-Encoding: aes128gcm\0", 16)
    nonce = _hkdf(sal, ikm, b"Content-Encoding: nonce\0", 12)
    corpo = AESGCM(chave).encrypt(nonce, texto.encode() + b"\x02", None)
    return sal + struct.pack(">IB", 4096, len(nossa)) + nossa + corpo


def assinatura(endereco, priv, agora=None):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    u = urllib.parse.urlsplit(endereco)
    cab = b64(json.dumps({"typ": "JWT", "alg": "ES256"}).encode())
    corpo = b64(json.dumps({"aud": f"{u.scheme}://{u.netloc}", "exp": int(agora or time.time()) + 12 * 3600,
                            "sub": SITE}).encode())
    r, s = decode_dss_signature(priv.sign(f"{cab}.{corpo}".encode(), _ec().ECDSA(hashes.SHA256())))
    return f"vapid t={cab}.{corpo}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}, k={b64(publica(priv))}"


def permitido(endereco):
    u = urllib.parse.urlsplit(str(endereco or ""))
    h = u.hostname or ""
    return u.scheme == "https" and u.port in (None, 443) and any(h == s.lstrip(".") or (s[0] == "." and h.endswith(s))
                                                                for s in SERVICOS)


class _SemDesvio(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_abrir = urllib.request.build_opener(_SemDesvio).open


def enviar(aparelho, mensagem, priv, urgente=False, abrir=_abrir):
    """Código HTTP do serviço de notificação do navegador (0 = sem conexão ou aparelho inválido)."""
    if not permitido(aparelho.get("endereco")):
        return 0
    try:
        ch = aparelho["chaves"]
        req = urllib.request.Request(aparelho["endereco"], data=cifrar(json.dumps(mensagem), ch["p256dh"], ch["auth"]),
                                     method="POST", headers={
            "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "TTL": "43200",
            "Urgency": "high" if urgente else "normal", "Authorization": assinatura(aparelho["endereco"], priv)})
        with abrir(req, timeout=10) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:  # noqa: BLE001 — um aparelho com defeito não trava os outros
        return 0


def texto_de(avisos):
    """Título e corpo sem nome de cliente. Vários avisos viram uma notificação só."""
    por = {}
    for a in avisos:
        k = a["assunto"] if a["assunto"] in NOMES else "outros"
        por[k] = por.get(k, 0) + 1
    partes = [f"{n} {NOMES[k][n > 1]}" for k, n in sorted(por.items(), key=lambda x: -x[1])]
    corpo = partes[0] if len(partes) == 1 else ", ".join(partes[:-1]) + " e " + partes[-1]
    urg = sum(bool(a["urgente"]) for a in avisos)
    return {"titulo": "Aviso urgente" if urg else ("Aviso novo" if len(avisos) == 1 else "Avisos novos"), "corpo": corpo,
            "abrir": "#avisos"}


def rodada(banco, priv, agora=None, mandar=enviar):
    agora = agora or datetime.now(timezone.utc)
    antes = banco.ler_estado("app_push")
    if antes is None:   # primeira vez: não notifica o que já estava lá
        ult = banco._req("GET", "app_avisos?select=id&order=id.desc&limit=1") or []
        banco.gravar_estado("app_push", {"ultimo": ult[0]["id"] if ult else 0})
        return 0
    novos = banco._req("GET", "app_avisos?select=id,chave,advogado,assunto,urgente,criado_em,lido_em"
                       f"&id=gt.{int(antes['ultimo'])}&order=id.asc&limit=500") or []
    guardados = antes.get("espera") or []
    if not novos and not guardados:
        return 0
    noite = not 7 <= agora.astimezone(BRT).hour < 20
    espera, por = [], {}
    if guardados and not noite:
        ids = ",".join(str(int(i)) for i in guardados)
        novos = (banco._req("GET", f"app_avisos?select=id,chave,advogado,assunto,urgente,criado_em,lido_em&id=in.({ids})") or []) + novos
    elif guardados:
        espera = list(guardados)
    corte = agora - timedelta(hours=JANELA_H)
    for a in novos:
        velho = a["id"] not in guardados and datetime.fromisoformat(a["criado_em"].replace("Z", "+00:00")) < corte
        mudo = a["assunto"] in SILENCIOSOS and not (a["assunto"] == "resumo" and str(a.get("chave")).startswith("app:"))
        if mudo or a["lido_em"] or velho:
            continue
        if noite and not a["urgente"]:
            espera.append(a["id"])   # sai junto às 7h
            continue
        por.setdefault(a["advogado"], []).append(a)
    ultimo = max([a["id"] for a in novos] + [int(antes["ultimo"])])
    # grava antes de enviar: se cair no meio, perde uma notificação, mas nunca repete a mesma sem parar
    banco.gravar_estado("app_push", {"ultimo": ultimo, "espera": espera[-200:]})
    if not por:
        return 0
    donos = {u["id"]: u["advogado"] for u in banco._req("GET", "app_usuarios?select=id,advogado&ativo=is.true") or []}
    certos = falhas = 0
    for ap in banco._req("GET", "app_aparelhos?select=id,usuario,endereco,chaves") or []:
        avisos = por.get(donos.get(ap["usuario"]))
        if not avisos:
            continue
        cod = mandar(ap, texto_de(avisos), priv, any(a["urgente"] for a in avisos))
        if cod in (404, 410):
            banco._req("DELETE", f"app_aparelhos?id=eq.{int(ap['id'])}", None, {"Prefer": "return=minimal"})
        certos, falhas = certos + (200 <= cod < 300), falhas + (not 200 <= cod < 300)
    if certos or falhas:
        _log(f"{certos} notificação(ões) enviada(s), {falhas} falha(s)")
    return certos


def rodada_casos(banco, priv, agora=None, mandar=enviar):
    """Caso novo na aba "Casos para decidir": avisa o advogado da área e o gestor. Só a quantidade, sem nome."""
    agora = agora or datetime.now(timezone.utc)
    if not 7 <= agora.astimezone(BRT).hour < 20:
        return 0                       # o que chegar à noite sai às 7h
    itens = {f"{i['chave']}|{i['dados'].get('base')}": i["advogado"] for i in
             banco._req("GET", "app_itens?select=advogado,chave,dados&tipo=eq.caso") or []}
    vistos = banco.ler_estado("app_push_casos") or []
    novos = [k for k in itens if k not in vistos]
    if sorted(vistos) != sorted(itens):
        banco.gravar_estado("app_push_casos", list(itens))   # antes de enviar: nunca repete
    if not novos:
        return 0
    us = {u["id"]: u for u in banco._req("GET", "app_usuarios?select=id,advogado,gestor&ativo=is.true") or []}
    certos = 0
    for ap in banco._req("GET", "app_aparelhos?select=id,usuario,endereco,chaves") or []:
        u = us.get(ap["usuario"])
        n = sum(1 for k in novos if u and (u["gestor"] or itens[k] == u["advogado"]))
        if n:
            cod = mandar(ap, {"titulo": "Casos para decidir", "corpo": f"{n} caso{'s' if n > 1 else ''} para decidir",
                              "abrir": "#casos"}, priv, False)
            certos += 200 <= cod < 300
    _log(f"casos para decidir: {certos} notificação(ões)")
    return certos


def criar_chave():
    """Uma vez, no VPS: grava VAPID_PRIVADA em segredos.json e mostra só a parte pública."""
    arq = os.path.expanduser("~/despachante/segredos.json")
    with open(arq, encoding="utf-8") as f:
        d = json.load(f)
    if not d.get("VAPID_PRIVADA"):
        priv = _ec().generate_private_key(_ec().SECP256R1())
        d["VAPID_PRIVADA"] = b64(priv.private_numbers().private_value.to_bytes(32, "big"))
        fd = os.open(arq + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(arq + ".tmp", arq)
    print("chave pública:", b64(publica(chave_privada(d["VAPID_PRIVADA"]))))


def main(argv):
    if "--criar-chave" in argv:
        return criar_chave()
    import banco
    if not (os.environ.get("VAPID_PRIVADA") and banco.disponivel()):
        return
    try:   # fase 4: lembretes agendados e urgente sem abrir; só conecta na Za.Ia se alguém estiver com a chave ligada
        import app_desvio
        if any(c["app"] or c["desde"] for c in app_desvio.config(banco).values()):
            import despachante as d
            zaia, tels = d.MCP(d.ZAIA_URL, os.environ.get("ZAIA_TOKEN"), "Za.Ia"), app_desvio.telefones(d)
            n, u = app_desvio.recolher(zaia, tels, banco), app_desvio.rede(zaia, tels, banco)
            if n or u:
                _log(f"{n} lembrete(s) no aplicativo, {u} urgente(s) no WhatsApp")
    except (Exception, SystemExit) as erro:  # noqa: BLE001 — a notificação sai de qualquer jeito
        _log(f"desvio falhou: {type(erro).__name__}")
    priv = chave_privada(os.environ["VAPID_PRIVADA"])
    rodada(banco, priv)
    rodada_casos(banco, priv)


if __name__ == "__main__":
    main(sys.argv[1:])
