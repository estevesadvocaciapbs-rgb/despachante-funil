"""Aplicativo do advogado: aba "Casos para decidir" (23/12/2026). Sem IA.

O fechador continua dono da regra. Aqui ficam só as duas pontas com o aplicativo:
- manter/fechar: o caso que espera decisão (parecer no grupo, ou contrato já assinado) aparece em app_itens (tipo "caso")
  com o mesmo texto que foi ao grupo Firma 2026, e sai de lá quando é decidido em qualquer lugar;
- decisao/concluir: o que o advogado tocou no aplicativo (app_decisoes) vale como o "OK V1234" do grupo.
Travas:
- A decisão carrega a "base" (etapa + hora) que o advogado viu. Decisão de uma etapa nunca vale para a seguinte.
- Tributário (so_decide): só vale a do Dr. Lucas, igual ao grupo.
- Banco fora do ar não atrapalha o fechador: segue tudo pelo grupo.
Pedir documento não passa por aqui: é um envio assinado comum (app_envios, app_ordens.py).
Repositório PÚBLICO: o log leva só contagens.
"""
import os
import re
from datetime import timedelta

ACOES = {"parecer": {"seguir": "OK", "reuniao": "REUNIAO", "nao": "NAO"}, "analise": {"seguir": "OK", "nao": "NAO"}}
ABERTAS = ("pendente", "fazendo")
JANELA = timedelta(days=7)     # = fechador.JANELA: depois disso o fechador não acompanha mais o lead
GUARDA = timedelta(days=30)
TITULOS = (("Sustenta", "sustenta"), ("Frágil", "fragil"), ("Provas", "tem"), ("Falta para ajuizar", "falta"),
           ("Ficha do caso", "ficha"), ("Impacto", "impacto"), ("Recomendação", "recomendacao"),
           ("Recapitulação", "resumo"), ("Briefing da Annie", "briefing"), ("Cliente", None), ("Área", None))
RE_TITULO = re.compile(r"^\*(" + "|".join(t for t, _ in TITULOS) + r")[^*\n]*:\*\s*(.*)$")
_r = {"itens": None, "dec": None, "vivos": set()}


def _log(msg):
    print(f"[app-casos] {msg}", flush=True)


def ligado(d):
    if getattr(d, "DRY_RUN", False) or os.environ.get("APP_CASOS", "1") == "0":
        return False
    import banco
    return banco.disponivel()


def comecar():
    """Início da rodada do fechador: esquece o que leu na anterior."""
    _r.update(itens=None, dec=None, vivos=set())


def _seguro(f):
    """Falha daqui nunca derruba nem repete uma ação do fechador."""
    def g(*a, **k):
        try:
            return f(*a, **k)
        except Exception as erro:  # noqa: BLE001
            _log(f"{f.__name__} falhou: {type(erro).__name__}: {str(erro)[:100]}")
            return None
    return g


def _itens():
    import banco
    if _r["itens"] is None:
        ls = banco._req("GET", "app_itens?select=advogado,chave,dados,quando&tipo=eq.caso") or []
        _r["itens"] = {l["chave"]: l for l in ls}
    return _r["itens"]


def _decisoes():
    import banco
    if _r["dec"] is None:
        _r["dec"] = banco._req("GET", "app_decisoes?select=*&situacao=in.(pendente,fazendo)&order=criado_em.asc") or []
    return _r["dec"]


def _marcar(o, situacao, resultado=None):
    import banco
    from datetime import datetime, timezone
    banco._req("PATCH", f"app_decisoes?id=eq.{o['id']}&situacao=in.(pendente,fazendo)",
               {"situacao": situacao, "resultado": resultado, "atualizado_em": datetime.now(timezone.utc).isoformat()},
               {"Prefer": "return=minimal"})
    o["situacao"] = situacao


def _apagar(chave):
    import banco
    banco._req("DELETE", f"app_itens?tipo=eq.caso&chave=eq.{chave}", None, {"Prefer": "return=minimal"})
    _itens().pop(chave, None)


def ler_texto(txt):
    """Separa o texto que o fechador manda ao grupo em partes, para o aplicativo mostrar."""
    saida, atual, notas = {}, None, []
    linhas = str(txt or "").split("\n")
    ini = next((i for i, l in enumerate(linhas) if "VIABILIDADE V" in l or "POR QUE FECHOU V" in l), -1)
    for l in linhas[ini + 1:]:
        s = l.strip()
        if s.startswith("👉"):
            break                      # daqui em diante é só "como responder no grupo"
        m = RE_TITULO.match(s)
        if m:
            atual = next(c for t, c in TITULOS if t == m.group(1))
            if atual:
                saida[atual] = m.group(2)
        elif not s:
            atual = None
        elif " · nota " in s and "nota" not in saida:
            n = re.search(r"nota (\d+)/10 · ([^·]+)", s)
            if n:
                saida.update(nota=int(n.group(1)), parecer=n.group(2).strip())
        elif atual:
            saida[atual] = (saida[atual] + "\n" + s).strip()
        else:
            notas.append(s)
    if notas:
        saida["notas"] = "\n".join(notas)
    return saida


def _texto_do_grupo(L, etapa, grupo, privados):
    """A mensagem do caso no grupo (no TESTE FECHADOR ela vai ao privado do Dr. Lucas)."""
    marca = {"parecer": "VIABILIDADE V", "analise": "POR QUE FECHOU V"}[etapa] + L.tel[-4:]
    for lista in [grupo or []] + [m for k, m in (privados or {}).items() if k != "grupo"]:
        for m in reversed(lista):
            t = m.get("content") or ""
            if m.get("sender") != "CONTACT" and marca in t and (etapa == "parecer" or "contrato assinado" in t):
                return t
    return ""


def _pedido(L, falta, sem_foto):
    oque = "uma foto do seu RG ou da CNH, frente e verso" if sem_foto else (falta or "").strip().rstrip(".") or "⟨documento⟩"
    return (f"Olá{', ' + L.nome if L.nome else ''}! Para eu continuar a análise do seu caso, preciso que você me mande por "
            f"aqui {oque}. Se tiver dificuldade para conseguir, me avise.")


@_seguro
def decisao(L, etapa, desde):
    """Decisão tomada no aplicativo para esta etapa deste caso, ou None."""
    if not ligado(L.d):
        return None
    for o in _decisoes():
        if o["situacao"] not in ABERTAS or o["chave"] != L.tel or o["base"] != f"{etapa}|{desde}":
            continue
        so = L.c.get("so_decide")
        if o["acao"] not in ACOES[etapa] or (so and o["advogado"] != so.lower()):
            _marcar(o, "recusado", "Esta decisão não vale para este caso.")
            continue
        if o["situacao"] == "pendente":
            _marcar(o, "fazendo")      # antes de agir: se algo falhar no meio, não se diz que nada foi enviado
        return dict(o, ordem=ACOES[etapa][o["acao"]], original=o)
    return None


def quem(o):
    from secretario_ia import ADVS
    return (ADVS.get(o["advogado"]) or {}).get("nome", "O advogado")


def motivo(o):
    m = " ".join(str((o or {}).get("motivo") or "").split())
    return f"\nMotivo (interno): {m}" if m else ""


@_seguro
def concluir(L, o):
    """Caso decidido, aqui ou no grupo: a decisão fica registrada e o caso sai da lista."""
    if not ligado(L.d):
        return
    if o:
        _marcar(o["original"], "feito")
    if L.tel in _itens():
        _apagar(L.tel)


@_seguro
def manter(L, etapa, desde, grupo, privados, sem_foto=False):
    """Caso esperando decisão: põe na lista ou atualiza o que mudou."""
    if not ligado(L.d):
        return
    import banco
    from copia_zaia import mascarar_cpf
    base = f"{etapa}|{desde}"
    _r["vivos"].add((L.tel, base))
    velho = _itens().get(L.tel) or {}
    antes = velho.get("dados") or {}
    partes = antes.get("partes") if antes.get("base") == base else None
    if not partes:
        partes = ler_texto(mascarar_cpf(_texto_do_grupo(L, etapa, grupo, privados))[0])
    conta = {}
    for m in L.msgs:
        if m.get("sender") == "CONTACT" and m.get("contentType") in ("IMAGE", "DOCUMENT", "VIDEO"):
            conta[m["contentType"]] = conta.get(m["contentType"], 0) + 1
    dados = {"base": base, "etapa": etapa, "nome": " ".join(str(L.lead.get("nome") or "Sem nome").split())[:60],
             "telefone": L.tel, "area": L.c["nome"], "desde": desde, "lead_em": L.lead["quando"].isoformat(),
             "assina": L.adv["curto"], "so_decide": bool(L.c.get("so_decide")), "partes": partes, "arquivos": conta,
             "sem_foto": bool(sem_foto), "mexeu": L.conv.get("lastMessageAt") or L.msgs[-1]["createdAt"],
             "pedido": _pedido(L, partes.get("falta"), sem_foto), "teste": bool(L.teste)}
    if dados == antes:
        return
    dono = "lucas" if L.teste else str(L.c["adv"]).lower()
    if velho and velho["advogado"] != dono:
        _apagar(L.tel)
    item = {"advogado": dono, "tipo": "caso", "chave": L.tel, "dados": dados, "quando": desde}
    banco._req("POST", "app_itens?on_conflict=advogado,tipo,chave", item,
               {"Prefer": "resolution=merge-duplicates,return=minimal"})
    _itens()[L.tel] = item


@_seguro
def fechar(d, meus, pulados, agora):
    """Fim da rodada: tira o que já não espera decisão. pulados = leads que falharam agora (não se conclui nada deles)."""
    if not ligado(d):
        return
    import banco
    bases = {t: b for t, b in _r["vivos"]}
    for tel, i in list(_itens().items()):
        if tel in bases or tel in pulados:
            continue
        x = i["dados"]
        idade = agora - d.ler_iso(x["lead_em"])
        arquivar = next((o for o in _decisoes() if o["chave"] == tel and o["acao"] == "arquivar"
                         and o["base"] == x["base"] and o["situacao"] in ABERTAS), None)
        if arquivar and x.get("vencido"):
            _marcar(arquivar, "feito")
            _apagar(tel)
        elif tel in meus or x.get("teste") or idade > GUARDA:
            _apagar(tel)               # decidido no grupo, equipe assumiu, teste acabou
        elif idade > JANELA and not x.get("vencido"):
            i["dados"] = dict(x, vencido=True)   # ninguém decidiu em 7 dias: não some calado
            banco._req("PATCH", f"app_itens?tipo=eq.caso&chave=eq.{tel}", {"dados": i["dados"]}, {"Prefer": "return=minimal"})
    for o in _decisoes():
        if o["chave"] in pulados or bases.get(o["chave"]) == o["base"]:
            continue
        if o["situacao"] == "fazendo":
            _marcar(o, "feito")        # agiu na rodada anterior e só a anotação falhou
        elif o["situacao"] == "pendente":
            _marcar(o, "passou", "O caso já tinha andado quando a decisão chegou. Nada foi enviado por ela.")
