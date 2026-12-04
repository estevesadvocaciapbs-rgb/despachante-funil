"""LGPD: lista mensal de quem não virou cliente e está há mais de 180 dias sem conversar (28/11/2026, aula MAI).

A Za.Ia não tem ferramenta para apagar contato pela API, então o código não apaga nada sozinho. Todo dia 1, às 9h
(Belém), manda ao privado do Dr. Lucas quantos contatos passaram do prazo e os mais antigos (até MAX_LISTA), para
apagar no painel da Za.Ia (Contatos › contato › excluir). Fica de fora quem tem etiqueta Cliente, Reclamada ou
OC ADVOGADOS e os números da equipe. A própria mensagem do mês no privado dele marca que já foi (reiniciar o
plantão não repete). Privacidade: o log leva só números.
"""
import time
from datetime import timedelta, timezone

PRAZO = timedelta(days=180)
MAX_LISTA = 40
MARCA = "🗑️ *LGPD: contatos para apagar"
FICAM = ["Cliente", "Reclamada", "OC ADVOGADOS"]
_estado = {"mes": None}


def _itens(r):
    return (r or {}).get("conversas") or (r or {}).get("atendimentos") or []


def vencidos(zaia, agora, d):
    """[(ultimo_contato, nome, telefone)] de quem passou do prazo, do mais antigo ao mais novo."""
    ultimo, nomes, guardar = {}, {}, set()
    for et in FICAM:  # a lista de conversas não traz as etiquetas: busca quem tem cada uma
        for off in range(0, 3000, 100):
            cs = (zaia.chamar("listar_contatos", etiqueta=et, limit=100, offset=off) or {}).get("contatos") or []
            guardar |= {(c.get("phone") or "").strip() for c in cs}
            if len(cs) < 100:
                break
    equipe = d.EQUIPE | {a["tel"] for a in d.ADVOGADOS}
    for off in range(0, 5000, 100):
        itens = _itens(zaia.chamar("listar_conversas", limit=100, offset=off))
        for it in itens:
            conv = it.get("conversa") or it
            contato = it.get("contact") or conv.get("contact") or {}
            tel = (it.get("phone") or contato.get("phone") or "").strip()
            quando = conv.get("lastMessageAt") or conv.get("updatedAt")
            if not tel or tel in equipe or not quando:
                continue
            if quando > ultimo.get(tel, ""):
                ultimo[tel] = quando
                nomes[tel] = contato.get("name") or ""
        if len(itens) < 100:
            break
        time.sleep(1.5)  # cota de leitura da Za.Ia: 60 por minuto, dividida com o resto do plantão
    limite = agora - PRAZO
    fora = [(d.ler_iso(q), nomes[t], t) for t, q in ultimo.items() if t not in guardar and d.ler_iso(q) < limite]
    return sorted(fora)


def texto(fora, agora, d):
    linhas = [f"{MARCA} ({agora.astimezone(d.BRT):%m/%Y})*",
              f"{len(fora)} contato(s) não viraram cliente e estão há mais de 180 dias sem conversar. A LGPD pede "
              "que esses dados não fiquem guardados sem motivo. A Za.Ia não deixa apagar pelo código; os mais "
              "antigos estão abaixo para apagar no painel (Contatos › contato › excluir):"]
    for q, nome, tel in fora[:MAX_LISTA]:
        linhas.append(f"• {nome or 'sem nome'} ({tel}), último contato {q.astimezone(d.BRT):%d/%m/%Y}")
    if len(fora) > MAX_LISTA:
        linhas.append(f"…e mais {len(fora) - MAX_LISTA}; os próximos vêm no mês que vem.")
    linhas.append("Se algum deles for cliente, ponha a etiqueta Cliente que ele sai da lista.")
    return "\n".join(linhas)


def rodada(zaia, conversas, agora, contagem, d):
    local = agora.astimezone(d.BRT)
    mes = f"{local:%m/%Y}"
    if local.day != 1 or local.hour < 9 or _estado["mes"] == mes:
        return
    _estado["mes"] = mes
    _, msgs = conversas.de(d.LUCAS["tel"])
    if any(MARCA in (m.get("content") or "") and f"({mes})" in (m.get("content") or "") for m in msgs):
        return
    fora = vencidos(zaia, agora, d)
    contagem["lgpd_vencidos"] = len(fora)
    d.log(f"LGPD: {len(fora)} contato(s) passaram de 180 dias")
    if not fora or d.DRY_RUN:
        return
    zaia.chamar("enviar_mensagem", assinatura="ia", numero=d.LUCAS["tel"], texto=texto(fora, agora, d))
