"""Aplicativo do advogado (23/12/2026): o Secretário mexendo nas telas do aplicativo, e "atualizar" pedido na tela.

1. Secretário (ferramenta tela_do_aplicativo e ação "aplicativo", só com o "sim"): devolver cliente à lista A responder,
   tirar cliente da lista, marcar avisos e decidir caso. Cada um mexe só no que é seu; caso de outra área, só o gestor.
2. Pedidos da tela (app_pedidos, linha própria do plantão, a cada 5 s):
   atualizar -> relê a planilha do painel e as conversas dos clientes DA PESSOA, e escreve as propostas que faltam
   preparar  -> acha o contato e sugere mensagens a um cliente (app_mensagens.py)
   retirar   -> tira o cliente da lista sem enviar nada (já resolvido, ou não precisa de providência); repor -> desfaz
  voltar    -> desfaz o "Não precisa responder" que a própria pessoa tocou
A lista A responder nasce da etiqueta PENDÊNCIA na Za.Ia: devolver é pôr a etiqueta E gravar o item na hora.
Repositório PÚBLICO: o log leva só contagens e situações.
"""
import os
import threading
import time
import urllib.parse
import uuid
from datetime import datetime, timedelta, timezone

INTERVALO_S = 5
PRESO = timedelta(minutes=6)
DESCANSO = timedelta(seconds=60)       # dois "atualizar" seguidos leem a Za.Ia uma vez só
DESFAZER = timedelta(days=1)
GESTOR = "lucas"
MOTIVOS = ("resolvido", "sem_providencia")
O_QUE = ("voltar_cliente", "tirar_cliente", "avisos_lidos", "avisos_resolvidos", "avisos_reabrir", "decidir_caso")
DECISOES = {"seguir": "Seguir com o caso", "reuniao": "Marcar reunião", "nao": "Não seguir", "arquivar": "Tirar da lista (já resolvido)"}
FUNDO = "(secretario,sistema,marketing,resumo)"
_estado = {"thread": None}
MINIMO = {"Prefer": "return=minimal"}


def _log(msg):
    print(f"[app-tela] {msg}", flush=True)


def _banco():
    import banco
    if not banco.disponivel():
        raise RuntimeError("o banco do aplicativo está fora do ar")
    return banco


def _agora():
    return datetime.now(timezone.utc)


# ------------------------------------------------------------------ lista "A responder"
def devolver(banco, zaia, adv, tel, nome, contato_id, agora=None):
    """Põe o cliente na lista A responder do advogado, já com a última fala dele. Devolve False se não há conversa."""
    import app_itens
    from copia_zaia import mascarar_cpf
    from pendencias_rede import EQUIPE
    from secretario_ia import ADVS
    if tel in EQUIPE:
        raise RuntimeError("esse contato é da equipe, não entra na lista de clientes")
    conv = (zaia.chamar("buscar_conversa_por_telefone", telefone=tel) or {}).get("conversa") or {}
    if not conv.get("id") or not conv.get("lastMessageAt"):
        return False
    msgs = (zaia.chamar("ler_conversa", conversaId=conv["id"]) or {}).get("messages") or []
    zaia.chamar("adicionar_etiqueta_contato", contatoId=contato_id, etiquetaNome=ADVS[adv]["etiqueta"])
    agora = agora or _agora()
    dados = {"nome": " ".join(str(nome or "Sem nome").split())[:60], "telefone": tel, "mexeu": conv["lastMessageAt"],
             "texto": "", "desde": None, "respondido": False, "voltou": agora.isoformat()}
    dados.update(app_itens.situacao_conversa(msgs, mascarar_cpf))
    banco._req("POST", "app_itens?on_conflict=advogado,tipo,chave",
               {"advogado": adv, "tipo": "resposta", "chave": tel, "dados": dados, "atualizado_em": agora.isoformat(),
                "quando": dados["desde"] or conv["lastMessageAt"]},
               {"Prefer": "resolution=merge-duplicates,return=minimal"})
    return True


def tirar(banco, zaia, adv, tel):
    import secretaria
    from secretario_ia import ADVS
    secretaria.tirar_etiqueta(zaia, tel, ADVS[adv]["etiqueta"])
    banco._req("DELETE", f"app_itens?advogado=eq.{adv}&tipo=in.(resposta,rascunho)&chave=eq.{tel}", None, MINIMO)


# ------------------------------------------------------------------ o Secretário
def _casos(banco, adv):
    dono = "" if adv == GESTOR else f"&advogado=eq.{adv}"
    return banco._req("GET", "app_itens?select=advogado,chave,dados&tipo=eq.caso" + dono) or []


def ver(s, adv, a):
    """O que está agora nas telas do aplicativo desta pessoa. Telefone só pelo final."""
    b = _banco()
    av = b._req("GET", f"app_avisos?select=id,titulo,assunto,urgente,criado_em&advogado=eq.{adv}&lido_em=is.null"
                       f"&resolvido_em=is.null&assunto=not.in.{FUNDO}&order=id.desc&limit=40") or []
    itens = b._req("GET", f"app_itens?select=tipo,chave,dados&advogado=eq.{adv}&tipo=in.(resposta,agenda,publicacao,parado)") or []
    de = lambda t: [i for i in itens if i["tipo"] == t]
    return {"clientes_a_responder": [{"nome": i["dados"].get("nome"), "final_telefone": i["chave"][-4:],
                                      "ja_respondido": bool(i["dados"].get("respondido"))} for i in de("resposta")],
            "casos_para_decidir": [{"caso_final": c["chave"][-4:], "nome": c["dados"].get("nome"), "area": c["dados"].get("area"),
                                    "contrato_assinado": c["dados"].get("etapa") == "analise", "advogado": c["advogado"],
                                    "passou_de_7_dias": bool(c["dados"].get("vencido"))} for c in _casos(b, adv)],
            "avisos_nao_lidos": av,
            "quantidades": {"prazos": len(de("agenda")), "publicacoes_paradas": len(de("publicacao")), "clientes_sem_movimento": len(de("parado"))}}


def _efeito(d, decisao):
    antes = d.get("etapa") == "parecer"
    return {"seguir": "o cliente recebe a proposta de contrato" if antes else "o cliente é avisado de que o escritório vai seguir com a ação",
            "reuniao": "o cliente recebe os horários para marcar a reunião",
            "nao": "o cliente recebe um encerramento cordial, sem o motivo" if antes else
                   "o cliente é avisado de que o escritório não vai seguir; cancelar o contrato no ZapSign e no EasyJur continua manual",
            "arquivar": "ninguém recebe mensagem"}[decisao]


def validar(s, acao, adv):
    from secretario_ia import contato_info
    o = acao.get("tela_o_que")
    if o not in O_QUE:
        raise ValueError("tela_o_que deve ser um destes: " + ", ".join(O_QUE))
    b = _banco()
    if o in ("voltar_cliente", "tirar_cliente"):
        c = contato_info(s, acao.get("contato_id"))
        acao["_tel"], acao["_nome"] = c["tel"], c.get("nome") or "o cliente"
        esta = b._req("GET", f"app_itens?select=chave&advogado=eq.{adv}&tipo=eq.resposta&chave=eq.{c['tel']}")
        if o == "tirar_cliente" and not esta:
            raise ValueError("esse cliente não está na lista A responder dele")
    elif o == "decidir_caso":
        final = str(acao.get("caso_final") or "")
        achados = [c for c in _casos(b, adv) if len(final) == 4 and c["chave"].endswith(final)]
        if len(achados) != 1:
            raise ValueError("caso não encontrado: veja caso_final em tela_do_aplicativo")
        d, dec = achados[0]["dados"], acao.get("decisao")
        if dec not in DECISOES:
            raise ValueError("decisao deve ser seguir, reuniao, nao ou arquivar")
        if (dec == "arquivar") != bool(d.get("vencido")):
            raise ValueError("este caso passou de 7 dias: só cabe arquivar" if d.get("vencido") else
                             "arquivar só vale para caso que passou de 7 dias")
        if dec == "reuniao" and d.get("etapa") != "parecer":
            raise ValueError("o contrato já foi assinado; reunião só antes da assinatura")
        if dec == "nao" and not str(acao.get("motivo") or "").strip():
            raise ValueError("pergunte o motivo (fica só no escritório)")
        acao["_tel"], acao["_base"], acao["_nome"], acao["_efeito"] = achados[0]["chave"], d["base"], d.get("nome"), _efeito(d, dec)
    else:
        reabrir = o == "avisos_reabrir"
        ids = [int(x) for x in acao.get("aviso_ids") or []]
        filtro = f"&id=in.({','.join(map(str, ids))})" if ids else ""
        if reabrir and not ids:
            raise ValueError("diga quais avisos reabrir (aviso_ids)")
        if not ids:
            filtro = f"&lido_em=is.null&resolvido_em=is.null&assunto=not.in.{FUNDO}"
        # fica com os que existem AGORA: aviso que chegar entre o plano e o "sim" não é marcado sem ele ver
        ls = b._req("GET", f"app_avisos?select=id,titulo&advogado=eq.{adv}{filtro}&limit=300") or []
        if not ls or (ids and len(ls) != len(set(ids))):
            raise ValueError("não achei esses avisos na conta dele" if ids else "não há aviso por ler")
        acao["_ids"], acao["_titulos"] = [l["id"] for l in ls], [l["titulo"] for l in ls[:5]]


def descrever(acao):
    o = acao["tela_o_que"]
    if o == "voltar_cliente":
        return f"Devolver *{acao['_nome']}* à lista de clientes a responder, no aplicativo"
    if o == "tirar_cliente":
        return f"Tirar *{acao['_nome']}* da lista de clientes a responder (nada é enviado; volta se escrever de novo)"
    if o == "decidir_caso":
        m = f"\n   • Motivo, só para o escritório: {acao['motivo'].strip()}" if acao["decisao"] == "nao" else ""
        return f"{DECISOES[acao['decisao']]}: *{acao['_nome']}*\n   • Efeito: {acao['_efeito']}{m}"
    n = len(acao["_ids"])
    verbo = {"avisos_lidos": "como lido", "avisos_resolvidos": "como resolvido", "avisos_reabrir": "de novo como em aberto"}[o]
    return (f"Marcar {n} aviso{'s' if n > 1 else ''} {verbo}{'s' if n > 1 and o != 'avisos_reabrir' else ''}:"
            + "".join(f"\n   • {t}" for t in acao["_titulos"]) + (f"\n   • e mais {n - 5}" if n > 5 else ""))


def executar(s, acao, adv):
    b, o = _banco(), acao["tela_o_que"]
    if o == "voltar_cliente":
        if not devolver(b, s.zaia, adv, acao["_tel"], acao["_nome"], acao["contato_id"]):
            raise RuntimeError("esse contato não tem conversa no WhatsApp do escritório")
        _pedir(b, adv)        # a proposta de resposta vem em seguida
        return f"{acao['_nome']} voltou para a lista de clientes a responder"
    if o == "tirar_cliente":
        tirar(b, s.zaia, adv, acao["_tel"])
        return f"{acao['_nome']} saiu da lista de clientes a responder"
    if o == "decidir_caso":
        ainda = [c for c in _casos(b, adv) if c["chave"] == acao["_tel"] and c["dados"].get("base") == acao["_base"]]
        if not ainda:
            raise RuntimeError("o caso mudou ou já foi decidido; nada foi enviado")
        try:
            b._req("POST", "app_decisoes", {"id": str(uuid.uuid4()), "advogado": adv, "chave": acao["_tel"], "base": acao["_base"],
                                            "acao": acao["decisao"], "motivo": (acao.get("motivo") or "").strip()[:500]}, MINIMO)
        except Exception as erro:  # noqa: BLE001
            if "409" in str(erro):
                raise RuntimeError("já existe uma decisão em andamento para esse caso") from None
            raise
        return "decisão registrada; o caso sai da lista em alguns minutos"
    t = _agora().isoformat()
    campos = {"avisos_lidos": {"lido_em": t}, "avisos_resolvidos": {"resolvido_em": t}, "avisos_reabrir": {"lido_em": None, "resolvido_em": None}}[o]
    for i in range(0, len(acao["_ids"]), 100):
        b._req("PATCH", f"app_avisos?advogado=eq.{adv}&id=in.({','.join(map(str, acao['_ids'][i:i + 100]))})", campos, MINIMO)
    return f"{len(acao['_ids'])} aviso(s) atualizado(s) no aplicativo"


# ------------------------------------------------------------------ pedidos da tela
def _pedir(banco, adv):
    try:
        banco._req("POST", "app_pedidos", {"id": str(uuid.uuid4()), "advogado": adv, "tipo": "atualizar"}, MINIMO)
    except Exception as erro:  # noqa: BLE001 — já há um na fila, ou fica para a próxima meia hora
        _log(f"atualização não pedida: {type(erro).__name__}")


def _mudar(banco, p, de, para):
    return bool(banco._req("PATCH", f"app_pedidos?id=eq.{p['id']}&situacao=eq.{de}",
                           {"situacao": para, "atualizado_em": _agora().isoformat()}, {"Prefer": "return=representation"}))


def atualizar(banco, zaia, adv, ponte=None):
    import app_itens
    import app_rascunhos
    falhas = app_itens.rodada(banco, ponte, zaia, so=adv)
    if os.environ.get("ANTHROPIC_API_KEY"):
        app_rascunhos.rodada(banco, zaia, so=adv)
    return not falhas


def voltar(banco, zaia, p, agora):
    """Só desfaz o que a própria pessoa dispensou no último dia."""
    corte = urllib.parse.quote((agora - DESFAZER).isoformat())
    if not banco._req("GET", f"app_envios?select=id&advogado=eq.{p['advogado']}&contato=eq.{p['contato']}"
                             f"&situacao=eq.dispensado&criado_em=gt.{corte}&limit=1"):
        return False
    for c in (zaia.chamar("buscar_contatos", query=p["contato"], limit=3) or {}).get("contatos") or []:
        if "".join(x for x in str(c.get("phone") or "") if x.isdigit()) == p["contato"]:
            return devolver(banco, zaia, p["advogado"], p["contato"], c.get("name"), c["id"], agora)
    return False


def retirar(banco, zaia, p, agora):
    """Tira da lista sem enviar nada. c<telefone> = A responder de outra pessoa (gestor); número = Sem movimento."""
    import app_itens
    import app_ordens
    adv, alvo = p["advogado"], p["alvo"]
    tipo, chave = ("resposta", alvo[1:]) if alvo.startswith("c") else ("parado", alvo)
    ls = banco._req("GET", f"app_itens?select=advogado,tipo,chave,dados,quando&tipo=eq.{tipo}&chave=eq.{chave}") or []
    if tipo == "resposta":       # a própria lista usa o "Não precisa responder" (app_ordens.py)
        ls = [l for l in ls if adv == GESTOR and l["advogado"] != adv]
    else:
        ls = [l for l in ls if adv == GESTOR or l["advogado"] == adv]
    if not ls or p.get("motivo") not in MOTIVOS:
        return False
    if tipo == "resposta":
        conv = (zaia.chamar("buscar_conversa_por_telefone", telefone=chave) or {}).get("conversa") or {}
        velhos = [l for l in ls if l["dados"].get("mexeu") != conv.get("lastMessageAt")]
        if velhos:      # o cliente escreveu depois do que estava na tela: mostra a conversa atual e não tira
            msgs = (zaia.chamar("ler_conversa", conversaId=conv["id"]) or {}).get("messages") or [] if conv.get("id") else []
            for l in velhos:
                app_ordens._atualizar_item(banco, {"advogado": l["advogado"], "contato": chave}, conv, msgs)
            return False
    tirados = {k: v for k, v in (banco.ler_estado(app_itens.RETIRADOS) or {}).items()
               if agora - datetime.fromisoformat(v["em"]) < (DESFAZER if k.startswith("c") else timedelta(days=400))}
    tirados[alvo] = {"motivo": p["motivo"], "por": adv, "em": agora.isoformat(), "ultima": ls[0]["dados"].get("ultima"), "linhas": ls}
    banco.gravar_estado(app_itens.RETIRADOS, tirados)
    for l in ls:
        if tipo == "resposta":
            tirar(banco, zaia, l["advogado"], chave)
        else:
            banco._req("DELETE", f"app_itens?advogado=eq.{l['advogado']}&tipo=in.(parado)&chave=eq.{chave}", None, MINIMO)
    return True


def repor(banco, zaia, p, agora):
    import app_itens
    tirados = banco.ler_estado(app_itens.RETIRADOS) or {}
    r = tirados.get(p["alvo"])
    if not r or r["por"] != p["advogado"] or agora - datetime.fromisoformat(r["em"]) > DESFAZER:
        return False
    if p["alvo"].startswith("c"):
        tel = p["alvo"][1:]
        c = next((c for c in (zaia.chamar("buscar_contatos", query=tel, limit=3) or {}).get("contatos") or []
                  if "".join(x for x in str(c.get("phone") or "") if x.isdigit()) == tel), None)
        if not c or not all([devolver(banco, zaia, l["advogado"], tel, c.get("name"), c["id"], agora) for l in r["linhas"]]):
            return False
    else:
        banco._req("POST", "app_itens?on_conflict=advogado,tipo,chave", [dict(l, atualizado_em=agora.isoformat()) for l in r["linhas"]],
                   {"Prefer": "resolution=merge-duplicates,return=minimal"})
    tirados.pop(p["alvo"])
    banco.gravar_estado(app_itens.RETIRADOS, tirados)
    return True


def rodada(banco, zaia_fn, ponte=None, agora=None, ej=None, tipos="atualizar,voltar,preparar,retirar,repor"):
    agora = agora or _agora()
    if not banco.disponivel():
        return []
    feitos = []
    for p in banco._req("GET", f"app_pedidos?select=*&tipo=in.({tipos})&situacao=in.(pendente,fazendo)&order=criado_em.asc&limit=10") or []:
        if p["situacao"] == "fazendo":     # resto de um plantão que caiu
            if agora - datetime.fromisoformat(p["atualizado_em"].replace("Z", "+00:00")) > PRESO:
                _mudar(banco, p, "fazendo", "falhou")
            continue
        if not _mudar(banco, p, "pendente", "fazendo"):
            continue
        try:
            if p["tipo"] == "voltar":
                certo = voltar(banco, zaia_fn(), p, agora)
            elif p["tipo"] in ("retirar", "repor"):
                certo = (retirar if p["tipo"] == "retirar" else repor)(banco, zaia_fn(), p, agora)
            elif p["tipo"] == "preparar":
                import app_mensagens
                certo = app_mensagens.preparar(banco, zaia_fn(), p, ej, agora=agora)
            else:
                corte = urllib.parse.quote((agora - DESCANSO).isoformat())
                fresco = banco._req("GET", f"app_pedidos?select=id&advogado=eq.{p['advogado']}&tipo=eq.atualizar&situacao=eq.feito"
                                           f"&atualizado_em=gt.{corte}&limit=1")
                certo = bool(fresco) or atualizar(banco, zaia_fn(), p["advogado"], ponte)
        except Exception as erro:  # noqa: BLE001
            _log(f"pedido falhou: {type(erro).__name__}")
            certo = False
        _mudar(banco, p, "fazendo", "feito" if certo else "falhou")
        feitos.append((p["tipo"], certo))
    if feitos:
        _log("pedidos: " + ", ".join(f"{t} {'ok' if c else 'falhou'}" for t, c in feitos))
        corte = urllib.parse.quote((agora - timedelta(days=7)).isoformat())
        banco._req("DELETE", f"app_pedidos?criado_em=lt.{corte}", None, MINIMO)
    return feitos


def _laco(d, tipos):
    import banco
    from conversas_dia import ponte_padrao
    z, x = [None], [None]

    def zaia():
        if z[0] is None or z[0].quebrado:
            z[0] = d.MCP(d.ZAIA_URL, os.environ.get("ZAIA_TOKEN"), "Za.Ia")
        return z[0]

    def ej(f, **a):
        if x[0] is None or x[0].quebrado:
            x[0] = d.MCP(d.EASYJUR_URL, os.environ.get("EASYJUR_TOKEN"), "EasyJur")
        return x[0].chamar(f, **a)
    _log(f"no ar, a cada {INTERVALO_S} s")
    while True:
        try:
            rodada(banco, zaia, ponte_padrao, ej=ej, tipos=tipos)
        except Exception as erro:  # noqa: BLE001 — a linha não pode morrer
            _log(f"volta falhou: {type(erro).__name__}: {str(erro)[:120]}")
        time.sleep(INTERVALO_S)


def iniciar(d):
    if getattr(d, "DRY_RUN", False) or os.environ.get("APP_TELA", "1") == "0":
        return None
    if not (_estado["thread"] and _estado["thread"].is_alive()):
        # "atualizar" leva até 1 min: quem abre uma mensagem não espera por ele
        for tipos in ("atualizar,voltar", "preparar,retirar,repor"):
            _estado["thread"] = threading.Thread(target=_laco, args=(d, tipos), name="app_tela", daemon=True)
            _estado["thread"].start()
    return _estado["thread"]


PLANO = ("aplicativo(tela_o_que voltar_cliente|tirar_cliente (contato_id), avisos_lidos|avisos_resolvidos|avisos_reabrir "
         "(aviso_ids; vazio = todos os não lidos, menos em reabrir), decidir_caso (caso_final, decisao seguir|reuniao|nao|arquivar, "
         "motivo se nao)) [telas do aplicativo do advogado]. ")
INSTRUCOES = """- O APLICATIVO DO ADVOGADO (23/12): Hoje, Avisos, Prazos, Processos, Clientes (Casos para decidir, A responder, Sem
  movimento) e Secretário. Quando ele falar em "lista", "aba", "tela" ou "aplicativo", veja tela_do_aplicativo e use a ação
  aplicativo. "Coloca a Fulana de volta nos clientes", "tirei sem querer", "marquei que não precisava responder": é
  voltar_cliente (ache o contato_id com buscar_contato), NUNCA a etiqueta "Cliente". "Limpa meus avisos": avisos_lidos.
  Tirar cliente da lista Sem movimento, ou da lista de outra advogada: ele toca em Tirar da lista, no próprio cliente.
  "Pode seguir com o caso da Fulana": decidir_caso. Claro ou escuro, notificações e onde recebe avisos: isso ele muda em
  Minha conta (o ícone de pessoa no alto); diga o caminho. Prazo e publicação das telas mudam no EasyJur (prazo, publicacao).
"""
