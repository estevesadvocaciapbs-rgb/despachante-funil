"""Compromisso marcado pelo Secretário também no Google Agenda do advogado que pediu (aprovado pelo Dr. Lucas em
04/12/2026, pedido da Dra. Fernanda). Desde 05/12 só quando o advogado pede: o Secretário com IA pergunta no plano
("Quer que eu coloque também no seu Google Agenda?") e só copia com o "sim"; fichas 🤖 S e AGENDAR não copiam
compromisso novo (não têm como perguntar), mas remarcar/desmarcar de um que já foi copiado atualiza o Google.

Quando o EasyJur grava a agenda (ficha do agenda_robo, vinda do Secretário com IA, do Secretário geral ou do comando
AGENDAR), este módulo pede à "Ponte Google Agenda - despachante" (versão 13, ação `espelhar`) uma cópia do
compromisso na agenda Google do advogado solicitante:
  - modo "direto": grava na agenda do advogado (precisa que ela esteja compartilhada com a conta do escritório com a
    permissão "Fazer alterações nos eventos");
  - modo "convite": grava na agenda do escritório com o advogado como convidado (aparece na agenda dele sem
    permissão nova; o Google manda o e-mail de convite);
  - modo "auto" (padrão): tenta o direto e, sem permissão, cai no convite.
REMARCAR e DESMARCAR mexem na mesma cópia (marca "ej<nº da agenda>" nas propriedades privadas do evento). Não
duplica: a ponte procura a marca antes de criar.

Chave: AGENDA_ADVOGADO=1 liga, 0 desliga (padrão em LIGADO_PADRAO). Modo: AGENDA_ADVOGADO_MODO.
Agenda Google de cada advogado: AGENDA_GOOGLE_EMAILS="lucas=...,fernanda=...,danielle=..." (segredos da VPS);
sem ela, vale o e-mail do membro na Za.Ia quando for Gmail. Nenhum e-mail fica no código (repositório público).
Nada aqui levanta erro: falha vira um aviso curto e o EasyJur segue como está. Log só com códigos.
"""

import os
import re
from datetime import datetime, timedelta

LIGADO_PADRAO = "1"   # ligado em 04/12 depois do teste na ponte v13 (modo convite, sem permissão nova)
MODOS = ("auto", "direto", "convite")
POR_EASYJUR = {344268: "lucas", 344269: "danielle", 378457: "fernanda"}
ZAIA = {"lucas": "claude-usuario-2", "danielle": "claude-usuario-1", "fernanda": "claude-usuario-3"}
RE_AGENDA = re.compile(r"agenda nº (\d+)")
RE_MARCA = re.compile(r"\s*\[[^\]]*#\d+\]\s*|\s*\(criado pelo WhatsApp\)\s*")

_cache = {"zaia": None, "sem_ponte": False}


def ligado():
    return os.environ.get("AGENDA_ADVOGADO", LIGADO_PADRAO).strip() == "1"


def modo():
    m = os.environ.get("AGENDA_ADVOGADO_MODO", "auto").strip().lower()
    return m if m in MODOS else "auto"


def _do_ambiente():
    saida = {}
    for parte in re.split(r"[,;\s]+", os.environ.get("AGENDA_GOOGLE_EMAILS", "")):
        chave, _, email = parte.partition("=")
        if chave and "@" in email:
            saida[chave.strip().lower()] = email.strip()
    return saida


def agenda_de(zaia, chave):
    """E-mail da agenda Google do advogado (chave lucas/danielle/fernanda) ou None."""
    amb = _do_ambiente()
    if chave in amb:
        return amb[chave]
    if zaia is None or chave not in ZAIA:
        return None
    if _cache["zaia"] is None:
        try:
            membros = (zaia.chamar("listar_membros") or {}).get("membros") or []
            _cache["zaia"] = {m.get("id"): (m.get("email") or "").strip() for m in membros}
        except Exception:
            return None
    email = _cache["zaia"].get(ZAIA[chave]) or ""
    return email if email.lower().endswith(("@gmail.com", "@googlemail.com")) else None


def chave_do_advogado(valor):
    """Aceita a chave ('lucas') ou o id do EasyJur (344268)."""
    if isinstance(valor, int) or str(valor).isdigit():
        return POR_EASYJUR.get(int(valor))
    v = str(valor or "").lower()
    return v if v in ZAIA else None


def _chamar(corpo):
    import agenda_google
    if not agenda_google.configurado():
        return None
    return agenda_google._chamar(dict(corpo, acao="espelhar", modo=modo()), timeout=90)


def titulo_de(f):
    desc = RE_MARCA.sub(" ", f.get("desc") or "").strip() or "Compromisso"
    tipo = (f.get("tipo") or "").capitalize()
    from agenda_robo import _sem_acento
    return (desc if not tipo or _sem_acento(tipo) in _sem_acento(desc) else f"{tipo}: {desc}")[:120]


def depois_da_ficha(f, frase, solicitante=None, zaia=None, log=print, google=False):
    """Chamado depois que o agenda_robo gravou a ficha no EasyJur. Devolve um complemento curto para a resposta
    ("" quando desligado ou sem nada a fazer).
    Regra de 05/12 (Dr. Lucas): compromisso NOVO só vai ao Google com google=True, isto é, quando o advogado pediu ou
    disse "sim" à pergunta do plano do Secretário. Remarcar e desmarcar seguem sempre: só mexem se já houver cópia."""
    if not ligado() or _cache["sem_ponte"] or (f.get("op") == "AGENDA" and not google):
        return ""
    chave = chave_do_advogado(solicitante) or chave_do_advogado(f.get("advogado"))
    m = RE_AGENDA.search(frase or "")
    if not chave or not m:
        return ""
    email = agenda_de(zaia, chave)
    if not email:
        log(f"agenda do advogado: {chave} sem agenda Google cadastrada")
        return ""
    corpo = {"calendario": email, "marca": f"ej{m.group(1)}"}
    try:
        if f["op"] == "DESMARCAR":
            corpo["op"] = "cancelar"
        else:
            ini = datetime.combine(f["data"], datetime.strptime(f["hora"], "%H:%M").time())
            fim = datetime.combine(f["data"], datetime.strptime(f.get("fim") or f["hora"], "%H:%M").time())
            if fim <= ini:
                fim = ini + timedelta(minutes=30)
            corpo.update(op="mover" if f["op"] == "REMARCAR" else "criar",
                         inicio=ini.strftime("%Y-%m-%dT%H:%M:00"), fim=fim.strftime("%Y-%m-%dT%H:%M:00"))
            if f["op"] == "AGENDA":
                corpo.update(titulo=titulo_de(f), local=f.get("local") or "",
                             descricao=f"Agenda nº {m.group(1)} do EasyJur, marcada pelo WhatsApp.")
        r = _chamar(corpo)
    except Exception as erro:
        texto = str(erro)
        if "desconhecida" in texto:   # ponte ainda sem a versão 13: não insiste a cada pedido
            _cache["sem_ponte"] = True
            log("agenda do advogado: ponte sem a ação espelhar (precisa da versão 13)")
            return ""
        log(f"agenda do advogado: {chave} falhou ({type(erro).__name__})")
        return " · ⚠️ Google Agenda não atualizado"
    if not r:
        return ""
    log(f"agenda do advogado: {chave} {corpo['op']} {corpo['marca']} -> {r.get('modo') or r.get('feito')}")
    if corpo["op"] == "criar":
        return " · também no seu Google Agenda" + (" (convite)" if r.get("modo") == "convite" else "")
    if r.get("feito") == "nada":
        return ""
    return " · Google Agenda atualizado"
