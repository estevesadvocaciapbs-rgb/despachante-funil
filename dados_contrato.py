"""Dados do contrato colhidos pela Annie ao marcar a reunião (pendência 5 de reuniao-e-contrato, 03/12/2026).

A Annie (Za.Ia, Recepção, QUARTA VERIFICAÇÃO, e FAQ "Dados do contrato") confirma o horário e, na mesma mensagem,
abre a coleta com a frase MARCA e pergunta, uma por vez, os 5 dados que podem ir pelo chat (decisão de 28/11):
nome completo, estado civil, profissão, endereço com CEP e e-mail. CPF, RG e foto do documento nunca: vão pelo link
do ZapSign.

Este módulo só lê e grava (sem IA e sem mensagem ao cliente):
1. acha na conversa a MARCA e, depois dela, cada pergunta da Annie e a resposta da pessoa (as mensagens dela até a
   próxima do escritório);
2. quando a coleta termina (todos os dados, recusa, ou 12 h sem resposta), grava a nota "📝 DADOS DO CONTRATO" no
   contato (visível para a Annie, que assim não pergunta de novo) e o registro `dados_contrato.json` no VPS, que o
   fechador lê (`completar`) antes de perguntar os dados do contrato.
CPF e RG que a pessoa mandar por conta própria são apagados antes de gravar.
"""
import json
import os
import re
from datetime import datetime, timedelta, timezone

MARCA = "deixar o seu contrato adiantado"
FIM = "Já deixei anotado para o seu contrato"
RECUSA = "vê isso com você na reunião"
CAMPOS = ["nome_completo", "estado_civil", "profissao", "endereco", "email"]
# chave -> trecho que identifica a pergunta da Annie (os textos são os mesmos do fechador.DADOS_CONTRATO)
PERGUNTAS = [
    ("nome_completo", re.compile(r"nome completo", re.I)),
    ("estado_civil", re.compile(r"estado civil", re.I)),
    ("profissao", re.compile(r"profiss[aã]o", re.I)),
    ("endereco", re.compile(r"endere[cç]o completo|\bCEP\b", re.I)),
    ("email", re.compile(r"e-?mail", re.I)),
]
ESPERA = timedelta(hours=12)       # coleta parada há 12 h: grava o que tiver
JANELA = timedelta(days=10)        # só olha coletas abertas nos últimos 10 dias
RE_CPF = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
RE_RG = re.compile(r"\b(?:rg|identidade)\b[^\n]{0,20}?\d[\d.\-/ ]{4,}", re.I)
RE_SEM_EMAIL = re.compile(r"\bn[aã]o\s+(tenho|uso|possuo)\b|\bsem e-?mail\b", re.I)
TITULO = "📝 DADOS DO CONTRATO (colhidos pela Annie ao marcar a reunião)"


def _iso(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def do_escritorio(m):
    return m.get("sender") != "CONTACT"


def limpar(txt):
    """Tira CPF e RG (nunca entram pelo chat, LGPD 28/11) e espaços sobrando."""
    txt = RE_RG.sub("[RG no link do contrato]", txt or "")
    txt = RE_CPF.sub("[CPF no link do contrato]", txt)
    return re.sub(r"\s+", " ", txt).strip()


def coleta(msgs):
    """Lê a coleta mais recente da conversa. Devolve None (sem coleta) ou
    {"inicio", "ultima", "campos": {chave: resposta}, "pendente": chave|None, "fim": bool, "recusou": bool}."""
    ini = None
    for i, m in enumerate(msgs):
        if do_escritorio(m) and MARCA in (m.get("content") or ""):
            ini = i
    if ini is None:
        return None
    campos, pendente, fim, recusou = {}, None, False, False
    for m in msgs[ini:]:
        t = m.get("content") or ""
        if do_escritorio(m):
            if FIM in t:
                fim = True
            if RECUSA in t:
                recusou = fim = True
                if pendente:  # a última "resposta" foi a recusa, não o dado
                    campos.pop(pendente, None)
            # a pergunta da vez é a última do texto (a mensagem da MARCA traz a confirmação antes)
            achadas = [(p.search(t).start(), k) for k, p in PERGUNTAS if "?" in t and p.search(t)]
            if achadas and not fim:
                pendente = max(achadas)[1]
            elif "?" in t or fim:
                pendente = None  # pergunta de outro assunto (lembrete, remarcação): a resposta não é dado
            continue
        if pendente and t.strip():
            resp = limpar(t)
            if pendente == "email" and "@" not in resp and RE_SEM_EMAIL.search(resp):
                resp = "não tem"
            campos[pendente] = (campos.get(pendente, "") + " " + resp).strip()[:300]
    return {"inicio": msgs[ini]["createdAt"], "ultima": msgs[-1]["createdAt"], "campos": campos,
            "pendente": pendente, "fim": fim, "recusou": recusou}


def pronta(c, agora):
    """A coleta acabou: a Annie fechou, a pessoa recusou, deu todos os dados ou parou há ESPERA."""
    if not c:
        return False
    if c["fim"] or all(c["campos"].get(k) for k in CAMPOS):
        return True
    return bool(c["campos"]) and agora - _iso(c["ultima"]) >= ESPERA


def texto_nota(c):
    v = lambda k: c["campos"].get(k) or "-"
    return (f"{TITULO}\nNome completo: {v('nome_completo')}\nEstado civil: {v('estado_civil')}\n"
            f"Profissão: {v('profissao')}\nEndereço: {v('endereco')}\nE-mail: {v('email')}\n"
            + ("A pessoa preferiu passar o resto na reunião.\n" if c["recusou"] else "")
            + "CPF, RG e foto do documento: o cliente preenche e tira no link do ZapSign (nunca pelo chat).")


# ---------------------------------------------------------------- registro no VPS (o fechador lê)
def _arq():
    p = os.environ.get("ESTADO_DIR") or os.path.expanduser("~/despachante/estado")
    os.makedirs(p, exist_ok=True)
    return os.path.join(p, "dados_contrato.json")


def ler(tel=None):
    try:
        with open(_arq(), encoding="utf-8") as f:
            dados = json.load(f)
    except (OSError, ValueError):
        dados = {}
    return dados.get(tel) if tel else dados


def gravar(tel, campos, inicio, agora):
    dados = ler()
    limite = (agora - timedelta(days=180)).isoformat()  # LGPD: some junto com o lead que não fechou (180 dias)
    dados = {k: v for k, v in dados.items() if (v.get("quando") or "") >= limite}
    dados[tel] = {"campos": {k: campos.get(k, "") for k in CAMPOS}, "inicio": inicio, "quando": agora.isoformat()}
    tmp = _arq() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False)
    os.replace(tmp, _arq())


def completar(r, tel):
    """Para o fechador: preenche em r os dados do contrato que a Annie já colheu (o que r já tem fica)."""
    reg = ler(tel) or {}
    for k, v in (reg.get("campos") or {}).items():
        if v and not (r.get(k) or "").strip():
            r[k] = v  # "não tem" no e-mail conta como respondido; o kit só usa e-mail com @
    return r


# ---------------------------------------------------------------- rodada do plantão
def rodada(zaia, conversas, leads, agora, contagem, d):
    agora = agora.astimezone(timezone.utc)
    for lead in leads:
        tel = lead.get("tel")
        if not tel:
            continue
        conv, msgs = conversas.de(tel)
        c = coleta(msgs) if conv else None
        if not c or agora - _iso(c["inicio"]) > JANELA or not pronta(c, agora):
            continue
        reg = ler(tel) or {}
        if reg.get("inicio") == c["inicio"]:
            continue  # esta coleta já foi gravada
        if not c["campos"]:
            gravar(tel, {}, c["inicio"], agora)  # recusou de cara: marca para não olhar de novo
            continue
        if getattr(d, "DRY_RUN", False):
            d.log(f"[simulação] dados do contrato de {tel[-4:]} gravados")
            continue
        zaia.chamar("salvar_nota_contato", contatoId=conv["contact"]["id"], conteudo=texto_nota(c)[:4900],
                    visivelIa=True)
        gravar(tel, c["campos"], c["inicio"], agora)
        contagem["dados_contrato"] = contagem.get("dados_contrato", 0) + 1
        d.log(f"dados do contrato colhidos pela Annie gravados ({len(c['campos'])} de 5)")
