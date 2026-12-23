"""Respostas da Dra. Danielle à revisão dos blocos do montador (D60, 03/12/2026).

Uma tarefa local do PC manda ao privado dela até 3 mensagens "📚 Bloco N" (uma rodada). Ela responde do jeito dela
("1 ok", "no 2 troca X por Y", "o 3 não usa", ou áudio). Este módulo:
- acha a rodada aberta lendo a própria conversa (último lote de "📚 Bloco" das últimas 72 h; mensagens a menos de
  2 h umas das outras são da mesma rodada; "Rodada N" no texto dá o número);
- reconhece as respostas dela a essa rodada e liga cada trecho ao número do bloco (sem saber, "bloco": null);
- o porteiro grava tudo em revisao_blocos.json no ramo "sinal" (reconstruído da conversa a cada volta, então não
  repete nem perde resposta); o secretário com IA não trata essas mensagens como pedido e responde só "📚 Anotado".
Dr. Lucas (D135, 23/12/2026): sem resposta dela em 72 h úteis, a rotina manda os mesmos blocos ao privado dele; a resposta vai
para revisao_blocos_lucas.json. Com ele só vale mensagem que cita o número e decide ("2 ok"), para não engolir pedido comum.
O ramo "sinal" é público: CPF e telefone saem mascarados (os blocos não têm dado de cliente, regra da ficha).
"""
import json
import re
import unicodedata
from datetime import datetime, timedelta

ARQUIVO = "revisao_blocos.json"
ARQUIVO_LUCAS = "revisao_blocos_lucas.json"
JANELA = timedelta(days=10)          # a rodada fica aberta até o fim do prazo do Dr. Lucas (com fim de semana e feriado)
SOLTA = timedelta(hours=72)          # depois disso só vale resposta que cita o número e decide
RE_DECIDE = re.compile(r"\b(ok|okay|pode|podem|aprov\w*|usa|usar|nao usa|troca\w*|muda\w*|tira\w*|inclu\w*|corrig\w*|descart\w*|certo|sim)\b")
MESMA_RODADA = timedelta(hours=2)
RE_ENVIO = re.compile(r"📚\s*\*?\s*bloco\s*(\d+)", re.I)
RE_RODADA = re.compile(r"\brodada\s*(?:n[º°o.]?\s*)?(\d+)", re.I)
RE_CPF = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
RE_TEL = re.compile(r"\+?\b\d{12,13}\b|\(?\b\d{2}\)?\s?9?\d{4}[-\s]\d{4}\b")
# "bloco 2", ou um número logo no começo de um trecho: "1 ok", "no 2 troca", "o 3 não usa", "2) pode", "3: ok"
RE_REF = re.compile(r"\bbloco\s*(\d)\b|(?:^|\n|[;.!?]\s+|,\s+|\be\s+)(?:(?:n[oa]|o|a|do|da|item)\s+)?(\d)"
                    r"(?=\s*(?:[-:)–]|ok\b|pode\b|t[aá]\b|est[aá]\b|n[aã]o\b|sim\b|troca|muda|tira|usa|$|\s+[a-zà-ú]))",
                    re.I)


def _ler_iso(t):
    return datetime.fromisoformat(str(t).replace("Z", "+00:00"))


def _norm(t):
    t = unicodedata.normalize("NFD", t or "")
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower()


def _sem_assinatura(t):
    return re.sub(r"^\s*\*[^*\n]{1,40}\*\s*:[ \t]*\n?", "", t or "")


def _enviada(m):
    return m.get("sender") != "CONTACT" and RE_ENVIO.search(_sem_assinatura(m.get("content")) or "")


def rodada_aberta(msgs, agora):
    """{'rodada', 'inicio', 'ultimo_envio', 'blocos'} do último lote de "📚 Bloco" dos últimos 10 dias, ou None."""
    envios = sorted((m for m in msgs if _enviada(m) and agora - _ler_iso(m["createdAt"]) <= JANELA),
                    key=lambda m: m["createdAt"])
    if not envios:
        return None
    lote = [envios[-1]]
    for m in reversed(envios[:-1]):
        if _ler_iso(lote[0]["createdAt"]) - _ler_iso(m["createdAt"]) > MESMA_RODADA:
            break
        lote.insert(0, m)
    blocos = sorted({int(RE_ENVIO.search(_sem_assinatura(m["content"])).group(1)) for m in lote})
    num = next((int(r.group(1)) for m in lote for r in [RE_RODADA.search(m.get("content") or "")] if r), None)
    return {"rodada": num if num is not None else lote[0]["createdAt"], "inicio": _ler_iso(lote[0]["createdAt"]),
            "ultimo_envio": _ler_iso(lote[-1]["createdAt"]), "blocos": blocos}


def _texto(m):
    return (m.get("content") or "").strip()


def _referencias(texto, blocos):
    """[(bloco, trecho)] pelos números citados; [] se não cita nenhum bloco da rodada."""
    achados = [(int(r.group(1) or r.group(2)), r.start()) for r in RE_REF.finditer(texto)]
    achados = [(b, i) for b, i in achados if b in blocos]
    if not achados:
        return []
    saida = []
    for k, (b, i) in enumerate(achados):
        inicio = 0 if k == 0 else i
        fim = achados[k + 1][1] if k + 1 < len(achados) else len(texto)
        trecho = texto[inicio:fim].strip(" \n;,.")
        if saida and saida[-1][0] == b:
            saida[-1] = (b, saida[-1][1] + " " + trecho)
        else:
            saida.append((b, trecho))
    return saida


def respostas(msgs, agora, estrito=False):
    """Respostas da Dra. Danielle à rodada aberta: (rodada, [{'bloco','texto','quando','msg_id'}])."""
    r = rodada_aberta(msgs, agora)
    if not r:
        return None, []
    ordem = sorted(msgs, key=lambda m: m["createdAt"])
    saida = []
    logo_depois = True  # as primeiras mensagens dela depois do último bloco, antes de outro aviso do escritório
    for m in ordem:
        q = _ler_iso(m["createdAt"])
        if q <= r["inicio"] or q > r["inicio"] + JANELA:
            continue
        if m.get("sender") != "CONTACT":
            if q > r["ultimo_envio"] and not _enviada(m):
                logo_depois = False  # outro aviso, ou o "📚 Anotado": daí em diante só vale quem citar o bloco
            continue
        texto = _texto(m)
        if not texto:
            continue
        refs = _referencias(texto, r["blocos"])
        if estrito or q > r["inicio"] + SOLTA:
            refs = [(b, t) for b, t in refs if RE_DECIDE.search(_norm(t))]
        if refs:
            saida += [{"bloco": b, "texto": t, "quando": m["createdAt"], "msg_id": m.get("id")} for b, t in refs]
        elif q > r["ultimo_envio"] and logo_depois and not estrito and q <= r["inicio"] + SOLTA:
            respondidos = {x["bloco"] for x in saida}
            faltam = [b for b in r["blocos"] if b not in respondidos]
            bloco = faltam[0] if len(r["blocos"]) == 1 or (len(faltam) == 1 and respondidos) else None
            saida.append({"bloco": bloco, "texto": texto, "quando": m["createdAt"], "msg_id": m.get("id")})
    for x in saida:
        x["texto"] = RE_TEL.sub("[telefone]", RE_CPF.sub("[CPF]", x["texto"]))[:2000]
    return r, saida


def e_resposta(m, msgs, agora, estrito=False):
    """A mensagem da Dra. Danielle responde à revisão de blocos aberta? (o secretário não a trata como pedido)"""
    if m.get("sender") != "CONTACT":
        return False
    _, rs = respostas(msgs, agora, estrito)
    return any(x["msg_id"] == m.get("id") for x in rs)


def conteudo(msgs, agora, estrito=False):
    """Texto do revisao_blocos.json, ou None sem rodada aberta."""
    r, rs = respostas(msgs, agora, estrito)
    if not r:
        return None
    return json.dumps({"rodada": r["rodada"], "blocos": r["blocos"],
                       "enviada_em": r["inicio"].strftime("%Y-%m-%dT%H:%M:%SZ"),
                       "respostas": [{k: x[k] for k in ("bloco", "texto", "quando")} for x in rs]},
                      ensure_ascii=False, sort_keys=True)


_gravado = {"conteudo": None, "lucas": None}


def olhar(msgs, agora, gravar_no_ramo, log, lucas=False):
    """Chamado pelo porteiro com as mensagens do privado da Dra. Danielle (ou do Dr. Lucas). Grava só quando muda."""
    k = "lucas" if lucas else "conteudo"
    c = conteudo(msgs, agora, lucas)
    if c is None or c == _gravado[k]:
        return False
    dados = json.loads(c)
    dados["atualizado_em"] = agora.strftime("%Y-%m-%dT%H:%M:%SZ")
    if gravar_no_ramo(ARQUIVO_LUCAS if lucas else ARQUIVO, json.dumps(dados, ensure_ascii=False, indent=1) + "\n",
                      f"revisão de blocos: rodada {dados['rodada']}, {len(dados['respostas'])} resposta(s)"):
        _gravado[k] = c
        log(f"revisão de blocos: rodada {dados['rodada']} com {len(dados['respostas'])} resposta(s) gravada")
        return True
    return False
