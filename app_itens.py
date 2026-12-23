"""Aplicativo do advogado, fase 2 (23/12/2026): prazos, publicações, clientes e parcelas de cada um no banco. Sem IA.

Roda no cron do VPS (rotina.sh app-itens app_itens.py). Troca o retrato inteiro de cada tipo em app_itens (Supabase):
- agenda, publicacao, protocolo e parado: lidos da planilha do painel pela Ponte (ação "app_ler"). NÃO chama o EasyJur:
  a planilha já é abastecida por painel_easyjur.py e controladoria_painel.py. Sem dono conhecido, vai para o Dr. Lucas.
- resposta: contatos com a etiqueta PENDÊNCIA de cada advogado na Za.Ia. Só relê a conversa que mudou.
- parcela (--parcelas, segunda-feira cedo): atrasadas do EasyJur, SÓ para o Dr. Lucas. O aplicativo mostra; nada é
  enviado a cliente.
- fonte: de quando são os dados do EasyJur, para o aplicativo avisar quando estiverem velhos.

Fonte que falha não apaga o que já estava no banco. Repositório PÚBLICO: o log leva só contagens.
"""
import os
import re
import sys
import urllib.parse
from datetime import datetime, timedelta, timezone

from distribuicoes import ADVOGADOS

BRT = timezone(timedelta(hours=-3))
POR_ID = {str(i): nome for nome, i in ADVOGADOS.items()}   # id do EasyJur -> chave
ETIQUETAS = {"PENDÊNCIA DANI": "danielle", "PENDÊNCIA FERNANDA": "fernanda", "PENDÊNCIA LUCAS": "lucas"}
GESTOR = "lucas"
TODOS = ("danielle", "fernanda", "diva", "lucas")
LOTE = 300


def _log(msg):
    print(f"[app-itens] {msg}", flush=True)


def dono_por_nome(nome):
    """Primeiro nome, com ou sem Dr./Dra. Devolve None para nome desconhecido (vai ao gestor)."""
    n = re.sub(r"^\s*dra?\.?\s+", "", str(nome or "").lower()).split()
    return n[0] if n and n[0] in TODOS else None


def dono(id_adv, nome=""):
    """O id manda: há homônimo entre os usuários do EasyJur. O nome só vale quando não há id."""
    i = str(id_adv or "").strip()
    return POR_ID.get(i) if i else dono_por_nome(nome)


def _dia(txt):
    m = re.match(r"\d{4}-\d{2}-\d{2}", str(txt or ""))
    return m.group() if m and m.group() > "2000" else None


def _quando(dia, hora=""):
    if not dia:
        return None
    h = re.match(r"(\d{1,2}):(\d{2})", str(hora or ""))
    return f"{dia}T{int(h.group(1)):02d}:{h.group(2)}:00-03:00" if h else f"{dia}T00:00:00-03:00"


def _item(adv, tipo, chave, dados, quando=None):
    return {"advogado": adv or GESTOR, "tipo": tipo, "chave": str(chave), "quando": quando,
            "dados": dict(dados, sem_dono=True) if not adv else dados}


def itens_da_planilha(p):
    """{tipo: [linhas]} a partir da resposta da Ponte."""
    agenda, vistos = [], set()
    # "abertos" traz todos os tipos; "prazos" (janela de 7 dias) cobre a planilha antiga, sem advogado nos abertos
    for a in list(p.get("abertos") or []) + list(p.get("prazos") or []):
        i = str(a.get("id") or "")
        if not i or i in vistos or str(a.get("status") or "A") in ("C", "S"):
            continue
        if "id_advogado" not in a and not a.get("advogado"):
            continue
        vistos.add(i)
        d = _dia(a.get("data"))
        agenda.append(_item(dono(a.get("id_advogado"), a.get("advogado")), "agenda", i, {
            "tipo": a.get("tipo") or "PRAZO", "cliente": a.get("nome_cliente") or "", "processo": a.get("processo") or "",
            "descricao": a.get("descricao") or "", "data": d, "fatal": _dia(a.get("fatal")) or d,
            "hora": str(a.get("hora_inicio") or "")[:5], "responsavel": a.get("advogado") or ""}, _quando(_dia(a.get("fatal")) or d, a.get("hora_inicio"))))
    pubs = [_item(dono_por_nome(x.get("responsavel")), "publicacao", f"{x.get('processo')}|{x.get('cadastro')}|{n}", {
        k: x.get(k) or "" for k in ("processo", "partes", "vara", "cadastro", "dias")}, _quando(_dia(x.get("cadastro"))))
        for n, x in enumerate(p.get("publicacoes") or [])]
    prots = [_item(dono_por_nome(x.get("responsavel")), "protocolo", x.get("id") or n, {
        k: x.get(k) or "" for k in ("cliente", "processo", "o_que_fazer", "concluido", "situacao")},
        _quando(_dia(x.get("concluido")))) for n, x in enumerate(p.get("protocolo") or [])]
    donos = p.get("donos") or {}
    par = [_item(POR_ID.get(str(donos.get(str(x.get("id"))) or "")), "parado", x.get("id"), {
        k: x.get(k) if x.get(k) is not None else "" for k in ("cliente", "area", "ultima", "dias", "situacao", "proximo")},
        _quando(_dia(x.get("ultima")))) for x in p.get("parados") or [] if x.get("id")]
    return {"agenda": agenda, "publicacao": pubs, "protocolo": prots, "parado": par}


RETIRADOS = "app_retirados"              # {id do cliente ou c<telefone>: quem tirou da lista, por quê e o que estava lá}
DESCANSA = timedelta(days=30)            # "não precisa de providência" volta a aparecer depois disso, se continuar parado


def fora(retirados, chave, ultima, agora):
    """Cliente tirado da lista Sem movimento: volta se houver ação nova e ele parar de novo, ou depois do descanso."""
    r = retirados.get(str(chave))
    return bool(r) and r.get("ultima") == ultima and (
        r.get("motivo") == "resolvido" or agora - datetime.fromisoformat(r["em"]) < DESCANSA)


def respostas(zaia, antigos, so=None):
    """Clientes com etiqueta PENDÊNCIA (so = só os deste advogado). antigos: {(advogado, chave): dados}, para não reler conversa parada."""
    from copia_zaia import mascarar_cpf
    from pendencias_rede import EQUIPE, FINAIS, _digitos
    saida, lidas = [], 0
    for etiqueta, adv in ETIQUETAS.items():
        if so and adv != so:
            continue
        r = zaia.chamar("listar_contatos", etiqueta=etiqueta, limit=100) or {}
        for c in r.get("contatos") or []:
            tel = _digitos(c.get("phone"))
            rotulos = {l.get("id") for l in c.get("labels") or [] if isinstance(l, dict)}
            if not tel or tel in EQUIPE or len(tel) > 13 or tel.startswith("120363") or rotulos & FINAIS:
                continue
            conv = (zaia.chamar("buscar_conversa_por_telefone", telefone=tel) or {}).get("conversa") or {}
            mexeu, velho = conv.get("lastMessageAt"), antigos.get((adv, tel)) or {}
            if velho and velho.get("mexeu") == mexeu:
                dados = velho
            else:
                dados = {"nome": " ".join(str(c.get("name") or "Sem nome").split())[:60], "telefone": tel, "mexeu": mexeu,
                         "texto": "", "desde": None, "respondido": False}
                if conv.get("id"):
                    msgs = (zaia.chamar("ler_conversa", conversaId=conv["id"]) or {}).get("messages") or []
                    lidas += 1
                    dados.update(situacao_conversa(msgs, mascarar_cpf))
            saida.append(_item(adv, "resposta", tel, dados, dados.get("desde") or mexeu))
    return saida, lidas


def situacao_conversa(msgs, mascarar):
    """Última fala do cliente, desde quando ele espera e se alguém já respondeu depois."""
    msgs = sorted((m for m in msgs if m.get("createdAt")), key=lambda m: m["createdAt"])
    do_cliente = [i for i, m in enumerate(msgs) if m.get("sender") == "CONTACT"]
    if not do_cliente:
        return {}
    ult = do_cliente[-1]
    ini = ult                      # começo do bloco de mensagens seguidas do cliente, sem resposta no meio
    while ini > 0 and msgs[ini - 1].get("sender") == "CONTACT":
        ini -= 1
    falas = [str(m.get("content") or "").strip() or "[áudio ou arquivo]" for m in msgs[ini:ult + 1]]
    return {"texto": mascarar("\n".join(falas)[-600:])[0], "desde": msgs[ini]["createdAt"],
            "respondido": ult < len(msgs) - 1}


def parcelas(ej, hoje):
    import recebimentos as r
    todas = r.receitas_em_aberto(ej, hoje - timedelta(days=1))
    linhas = r.linhas(ej, list(todas.values()), r.advogado_por_receita(ej, hoje - timedelta(days=1)), hoje)
    return [_item(GESTOR, "parcela", x["id"], {"cliente": x["cliente"], "valor": x["valor"], "parcela": x["parcela"],
                                               "descricao": x["espec"], "advogado": x["advogado"], "atraso": x["atraso"],
                                               "vencimento": x["venc"].isoformat()}, _quando(x["venc"].isoformat()))
            for x in linhas if x["atraso"] > 0]


def trocar(banco, tipo, linhas, agora, so=None):
    """Regrava o tipo inteiro (ou só o de um advogado): primeiro grava os atuais, depois apaga o que não veio nesta rodada."""
    marca = agora.astimezone(timezone.utc).isoformat()
    unicas = {(l["advogado"], l["chave"]): dict(l, atualizado_em=marca) for l in linhas}
    lista = list(unicas.values())
    for i in range(0, len(lista), LOTE):
        banco._req("POST", "app_itens?on_conflict=advogado,tipo,chave", lista[i:i + LOTE],
                   {"Prefer": "resolution=merge-duplicates,return=minimal"})
    banco._req("DELETE", f"app_itens?tipo=eq.{tipo}{f'&advogado=eq.{so}' if so else ''}&atualizado_em=lt.{urllib.parse.quote(marca)}", None,
               {"Prefer": "return=minimal"})
    return len(lista)


def rodada(banco, ponte=None, zaia=None, agora=None, so=None):
    agora = agora or datetime.now(timezone.utc)
    falhas = 0
    if ponte:
        try:
            p = ponte("app_ler")
            tipos, tirados = itens_da_planilha(p), banco.ler_estado(RETIRADOS) or {}
            tipos["parado"] = [l for l in tipos["parado"] if not fora(tirados, l["chave"], l["dados"]["ultima"], agora)]
            conta = {t: trocar(banco, t, l, agora) for t, l in tipos.items()}
            trocar(banco, "fonte", [_item(a, "fonte", "easyjur", {"em": p.get("easyjur_em") or "",
                                    "completa": any("id_advogado" in x for x in p.get("abertos") or [])})
                                    for a in TODOS], agora)
            _log("planilha: " + ", ".join(f"{n} {t}" for t, n in conta.items()))
        except Exception as erro:  # noqa: BLE001 — uma fonte fora não derruba a outra
            falhas += 1
            _log(f"planilha falhou: {type(erro).__name__}: {str(erro)[:150]}")
    if zaia:
        try:
            velhos = banco._req("GET", "app_itens?select=advogado,chave,dados&tipo=eq.resposta") or []
            linhas, lidas = respostas(zaia, {(v["advogado"], v["chave"]): v["dados"] for v in velhos}, so)
            _log(f"clientes a responder: {trocar(banco, 'resposta', linhas, agora, so)} ({lidas} conversa(s) lida(s))")
        except Exception as erro:  # noqa: BLE001
            falhas += 1
            _log(f"Za.Ia falhou: {type(erro).__name__}: {str(erro)[:150]}")
    return falhas


def main(argv):
    import banco
    import despachante
    from conversas_dia import ponte_padrao
    if not banco.disponivel():
        _log("banco não configurado; nada a fazer")
        return 0
    if "--parcelas" in argv:
        ej = despachante.MCP(despachante.EASYJUR_URL, os.environ.get("EASYJUR_TOKEN"), "EasyJur")
        agora = datetime.now(timezone.utc)
        n = trocar(banco, "parcela", parcelas(ej, agora.astimezone(BRT).date()), agora)
        trocar(banco, "fonte_parcela", [_item(GESTOR, "fonte_parcela", "easyjur", {"em": agora.isoformat()})], agora)
        _log(f"parcelas atrasadas: {n}")
        return 0
    zaia = despachante.MCP(despachante.ZAIA_URL, os.environ.get("ZAIA_TOKEN"), "Za.Ia")
    falhas = rodada(banco, ponte_padrao, zaia)
    import painel_dados  # aba Gestão do aplicativo: só o gestor abre; falha aqui não atrapalha o resto
    falhas += painel_dados.main()
    try:   # fase 3: rascunho de resposta para quem espera (só roda com a chave ligada no banco)
        import app_rascunhos
        if os.environ.get("ANTHROPIC_API_KEY"):
            app_rascunhos.rodada(banco, zaia)
    except Exception as erro:  # noqa: BLE001
        _log(f"rascunhos falharam: {type(erro).__name__}")
    if datetime.now(BRT).hour == 19:   # fase 4: comparação do dia entre WhatsApp e aplicativo
        try:
            import app_desvio
            app_desvio.conferir(zaia, app_desvio.telefones(despachante), banco)
        except Exception as erro:  # noqa: BLE001
            _log(f"conferência falhou: {type(erro).__name__}")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
