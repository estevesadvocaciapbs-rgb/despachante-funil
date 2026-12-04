"""Rede de segurança das pendências do fim do dia (04/12/2026, sem IA).

As pendências da Dra. Danielle (17h30), da Dra. Fernanda (17h40) e do Dr. Lucas (17h30) são rotinas na nuvem do
Claude. Em 04/12 as três pararam no primeiro segundo (limite de uso de 5 horas do Claude estourado) e ninguém
recebeu nada, nem o "nenhuma pendência hoje". O Dr. Lucas: "a pendência é muito importante ao final do dia" e
"ainda que não houvesse nenhuma pendência, eu sempre recebia mensagem".

Aqui, nos dias úteis a partir das 18h45 (Belém), o plantão confere no privado de cada advogado se o relatório do
dia chegou (solto, dentro da mensagem única "🌇 *Seu fim de dia" ou o "nenhuma pendência"). Se não chegou, manda
a versão simples, montada pela etiqueta PENDÊNCIA de cada um na Za.Ia (nome e final do telefone), ou "nenhum
contato com a etiqueta hoje", e avisa o Dr. Lucas no privado. A mensagem tem o mesmo título do relatório, então
conta como entregue: não repete, nem depois de reiniciar o plantão. Falhou? Tenta na volta seguinte, até 21h.

Privacidade: repositório público; o log só leva contagens. Nome e telefone só vão no privado do advogado.
"""

import re
from datetime import datetime, time, timedelta, timezone

BRT = timezone(timedelta(hours=-3))
INICIO, FIM = time(18, 45), time(21, 0)
LUCAS_TEL = "5524992432455"
FINAIS = {"claude-etiqueta-5", "claude-etiqueta-11"}  # Finalizado, CANCELADO
EQUIPE = {"5594992048054", "5594991742534", "5524992432455", "5594996689159", "5594991142432"}
MAX_LINHAS = 25
ROTINAS = [
    {"quem": "Dra. Danielle", "tel": "5594992048054", "titulo": "PENDÊNCIAS DANI", "etiqueta": "PENDÊNCIA DANI",
     "achar": ("PENDÊNCIAS DANI", "Varredura 17h30")},
    {"quem": "Dra. Fernanda", "tel": "5594991742534", "titulo": "PENDÊNCIAS FERNANDA",
     "etiqueta": "PENDÊNCIA FERNANDA", "achar": ("PENDÊNCIAS FERNANDA",)},
    {"quem": "Dr. Lucas", "tel": LUCAS_TEL, "titulo": "PENDÊNCIAS DR. LUCAS", "etiqueta": "PENDÊNCIA LUCAS",
     "achar": ("PENDÊNCIAS DR. LUCAS",)},
]

_estado = {"dia": None, "feitos": set()}


def _log(msg):
    print(f"[pendências-rede] {msg}", flush=True)


def _digitos(s):
    return "".join(ch for ch in str(s or "") if ch.isdigit())


def chegou_hoje(msgs, rotina, hoje):
    """O relatório de hoje (ou o "nenhuma pendência") já está no privado? Só conta mensagem nossa, não do advogado."""
    for m in msgs:
        if m.get("sender") == "CONTACT":
            continue
        try:
            quando = datetime.fromisoformat(str(m.get("createdAt")).replace("Z", "+00:00")).astimezone(BRT).date()
        except ValueError:
            continue
        if quando == hoje and any(t in (m.get("content") or "") for t in rotina["achar"]):
            return True
    return False


def contatos_da_etiqueta(zaia, etiqueta):
    saida, off = [], 0
    for _ in range(10):
        r = zaia.chamar("listar_contatos", etiqueta=etiqueta, limit=100, offset=off) or {}
        itens = r.get("contatos") or []
        saida += itens
        off += 100
        if len(itens) < 100 or off >= (r.get("total") or 0):
            break
    limpos, vistos = [], set()
    for c in saida:
        tel = _digitos(c.get("phone"))
        rotulos = {l.get("id") for l in c.get("labels") or [] if isinstance(l, dict)}
        if not tel or tel in EQUIPE or len(tel) > 13 or tel.startswith("120363") or rotulos & FINAIS or tel in vistos:
            continue
        vistos.add(tel)
        limpos.append({"nome": " ".join(str(c.get("name") or "Sem nome").split())[:40], "final": tel[-4:]})
    return sorted(limpos, key=lambda c: c["nome"].lower())


def texto(rotina, contatos, hoje):
    data = f"{hoje:%d/%m/%Y}"
    despedida = "Bom fim de semana!" if hoje.weekday() == 4 else "Bom fim de expediente!"
    if not contatos:
        return (f"✅ *{rotina['titulo']} — {data}*\nNenhum contato com a etiqueta {rotina['etiqueta']} hoje. "
                f"{despedida}")
    linhas = [f"• {c['nome']} (final {c['final']})" for c in contatos[:MAX_LINHAS]]
    if len(contatos) > MAX_LINHAS:
        linhas.append(f"…e mais {len(contatos) - MAX_LINHAS}.")
    n = len(contatos)
    return (f"📋 *{rotina['titulo']} — {data}* (versão simples)\n"
            f"O resumo detalhado de hoje não ficou pronto por uma falha técnica, então mando a lista da etiqueta "
            f"{rotina['etiqueta']} na Za.Ia: {n} contato{'s' if n != 1 else ''} esperando retorno.\n\n"
            + "\n".join(linhas) +
            f"\n\nAmanhã o resumo com o contexto de cada um volta no horário de sempre. {despedida}")


def rodada(zaia, agora=None, contagem=None, conversas=None):
    agora = agora or datetime.now(timezone.utc)
    contagem = contagem if contagem is not None else {}
    local = agora.astimezone(BRT)
    hoje = local.date()
    if local.weekday() >= 5 or not (INICIO <= local.time() < FIM):
        return None
    if _estado["dia"] != hoje:
        _estado.update(dia=hoje, feitos=set())
    if len(_estado["feitos"]) == len(ROTINAS):
        return None
    mandadas = []
    for r in ROTINAS:
        if r["tel"] in _estado["feitos"]:
            continue
        try:
            if conversas is not None:
                conv, msgs = conversas.de(r["tel"])
            else:
                conv = (zaia.chamar("buscar_conversa_por_telefone", telefone=r["tel"]) or {}).get("conversa")
                msgs = (zaia.chamar("ler_conversa", conversaId=conv["id"]) or {}).get("messages", []) if conv else []
            if chegou_hoje(msgs, r, hoje):
                _estado["feitos"].add(r["tel"])
                continue
            contatos = contatos_da_etiqueta(zaia, r["etiqueta"])
            zaia.chamar("enviar_mensagem", assinatura="ia", numero=r["tel"], texto=texto(r, contatos, hoje))
            _estado["feitos"].add(r["tel"])
            mandadas.append(r["quem"])
        except Exception as erro:  # tenta de novo na próxima volta, até as 21h
            _log(f"conferência falhou ({type(erro).__name__}); tento na próxima volta")
    if mandadas:
        contagem["pendencias_rede"] = len(mandadas)
        _log(f"{len(mandadas)} versão(ões) simples mandada(s): a rotina com IA não entregou")
        try:
            zaia.chamar("enviar_mensagem", assinatura="ia", numero=LUCAS_TEL, texto=(
                "⚠️ As pendências de hoje não saíram pela rotina com IA para: " + ", ".join(mandadas) + ". "
                "Para ninguém ficar sem nada, mandei a versão simples, com a lista da etiqueta de pendência de cada um. "
                "Costuma ser o limite de uso do Claude estourado no fim da tarde."))
        except Exception as erro:
            _log(f"aviso ao Dr. Lucas não saiu ({type(erro).__name__})")
    return mandadas
