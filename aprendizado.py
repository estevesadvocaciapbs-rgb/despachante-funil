"""Auto-aprimoramento do Secretário (pedido do Dr. Lucas, 04/12/2026).

"Ele deve se auto-aprimorar e melhorar sua base de conhecimentos ... até a gente conseguir reduzir para a utilização
de um modelo mais barato." Três peças, todas no CÓDIGO (o modelo só escreve as regras na revisão da noite):

1. DIÁRIO: cada correção do advogado, plano recusado, erro de validação, falha técnica e lançamento que o robô
   não confirmou vira um registro curto (mascarado, sem telefone/CPF), em e["diario"]. "sim" de primeira também,
   para medir o acerto.
2. REVISÃO DA NOITE (19h, uma chamada ao modelo do financeiro, só se houve problema no dia): lê o diário do dia e as
   lições que já existem e devolve regras GERAIS novas, as que fundir e as que apagar. O código aplica com teto
   (5 novas por dia, 60 no total) e o relatório das 19h mostra o que mudou. Vale para TODO o Secretário
   (privado, grupo Financeiro, grupo AUTOMAÇÃO), não só para o financeiro.
3. ALUNO-SOMBRA (só no financeiro, que roda no modelo caro): logo depois de o modelo caro propor um lançamento,
   o modelo barato recebe o mesmo pedido, com as mesmas instruções e lições, consulta o EasyJur só para ler e
   propõe o dele, sem gravar nada. Quando o advogado dá o "sim" sem corrigir, o código compara os dois planos
   (operação, números, valor, datas, forma, advogado). Com 30 comparações e 90% de acerto nas últimas 30, o
   financeiro passa SOZINHO para o modelo barato (e o relatório avisa). Se no modelo barato vierem 3 problemas
   nos últimos 10 lançamentos, volta para o caro (e avisa).
"""

import json
import re
from datetime import timedelta

DIARIO_MAX = 300
LICOES_MAX = 60
NOVAS_POR_DIA = 5
SOMBRA_MIN = 30           # comparações antes de pensar em trocar
SOMBRA_TAXA = 0.90        # acerto do modelo barato nas últimas SOMBRA_MIN
VOLTA_JANELA = 10         # no modelo barato: olha os últimos 10 lançamentos ...
VOLTA_PROBLEMAS = 3       # ... e volta para o caro com 3 problemas
CONTEXTO_MAX = 24000
PROBLEMAS = ("corrigido", "recusado", "erro_validacao", "falha", "robo_nao_confirmou", "lancamento_recusado")
CAMPOS_PLANO = ("tipo", "operacao", "receita_id", "despesa_id", "cliente_pessoa_id", "processo_id", "favorecido_id",
                "valor", "pago_em", "forma", "advogado", "plano_receita", "tipo_processo", "parcelas", "vencimento",
                "contato_id", "agenda_id", "o_que", "op")


def _dia(agora):
    import secretario_ia as sec
    return agora.astimezone(sec.BRT).strftime("%Y-%m-%d")


def registrar(e, agora, tipo, area, texto="", detalhe=""):
    """Um registro no diário. area: financeiro ou geral. Texto/detalhe passam pela máscara e são cortados."""
    import secretario_ia as sec
    d = e.setdefault("diario", [])
    d.append({"em": sec.iso(agora), "dia": _dia(agora), "tipo": tipo, "area": area,
              "texto": sec.mascarar(str(texto or ""))[:600], "detalhe": sec.mascarar(str(detalhe or ""))[:600]})
    del d[:-DIARIO_MAX]


def area_do_plano(plano):
    return "financeiro" if any(a.get("tipo") == "lancamento" for a in (plano or {}).get("acoes") or []) else "geral"


# ------------------------------------------------------------------ comparação de planos (aluno-sombra)
def _normal(v):
    """Número vira texto único (137, 137.0, "137,00" e "137" são iguais); texto, minúsculo e sem espaço sobrando."""
    if not isinstance(v, bool):
        try:
            n = float(str(v).replace(",", ".")) if isinstance(v, str) else float(v)
            return str(int(n)) if n == int(n) else f"{n:.2f}"
        except (TypeError, ValueError):
            pass
    return re.sub(r"\s+", " ", str(v)).strip().lower()


def assinatura(acoes):
    """O que importa num plano, sem texto livre (descrição, rateio, mensagem)."""
    itens = []
    for a in acoes or []:
        itens.append(tuple((k, _normal(a[k])) for k in CAMPOS_PLANO if a.get(k) not in (None, "", [], {})))
    return sorted(itens)


def iguais(a, b):
    return assinatura(a) == assinatura(b)


# ------------------------------------------------------------------ modelo do financeiro (caro ou barato)
def financeiro_barato(e):
    return bool(e.get("fin_barato"))


def marcar_plano(plano, fin, modelo, contexto, sistema, corrigido):
    plano["modelo"] = modelo
    plano["corrigido"] = bool(corrigido)
    if fin and contexto:
        plano["_sombra"] = {"contexto": contexto[:CONTEXTO_MAX], "sistema_ok": bool(sistema)}


def agendar_sombra(e, chave, plano):
    """O aluno-sombra roda na volta seguinte (depois de a resposta sair), com o EasyJur ainda igual."""
    if plano.get("_sombra") and not financeiro_barato(e):
        e.setdefault("sombras", []).append({"chave": chave, "plano_id": plano["id"], "adv": plano.get("pedido_de"),
                                            "canal": plano.get("canal") or "privado",
                                            "contexto": plano["_sombra"]["contexto"]})
        del e["sombras"][:-5]
    plano.pop("_sombra", None)


def rodar_sombras(s, cliente, e, agora):
    import secretario_ia as sec
    pend = e.get("sombras") or []
    while pend:
        x = pend.pop(0)
        plano = e["planos"].get(x["chave"])
        if not plano or plano.get("id") != x["plano_id"]:
            continue  # já aprovado/corrigido antes da sombra: sem referência limpa
        try:
            acoes = sec.conversa_sombra(s, cliente, x["adv"], x["canal"], x["contexto"], e, agora)
        except Exception as erro:
            sec._log(f"aluno-sombra falhou: {type(erro).__name__}: {str(erro)[:120]}")
            continue
        plano["sombra"] = assinatura(acoes) if acoes is not None else "sem plano"


def resultado_aprovado(e, plano, agora):
    """Chamado no "sim": registra o acerto e, se houve sombra, o placar do modelo barato."""
    area = area_do_plano(plano)
    if plano.get("corrigido"):
        return
    registrar(e, agora, "acerto", area, detalhe=plano.get("modelo") or "")
    if area != "financeiro":
        return
    if "sombra" in plano:
        ok = plano["sombra"] != "sem plano" and plano["sombra"] == assinatura(plano.get("acoes"))
        placar = e.setdefault("sombra_placar", [])
        placar.append({"dia": _dia(agora), "ok": ok})
        del placar[:-100]
        if not ok:
            registrar(e, agora, "sombra_errou", area, detalhe="o modelo barato proporia outro lançamento")
    e.setdefault("fin_historico", []).append({"dia": _dia(agora), "problema": False,
                                              "barato": financeiro_barato(e)})
    del e["fin_historico"][:-50]


def problema_financeiro(e, agora):
    e.setdefault("fin_historico", []).append({"dia": _dia(agora), "problema": True, "barato": financeiro_barato(e)})
    del e["fin_historico"][:-50]


def decidir_modelo(e, agora):
    """Troca o modelo do financeiro pelos números (só o código decide). Devolve a frase para o relatório, ou ''."""
    import secretario_ia as sec
    if not financeiro_barato(e):
        placar = (e.get("sombra_placar") or [])[-SOMBRA_MIN:]
        if len(placar) >= SOMBRA_MIN:
            taxa = sum(p["ok"] for p in placar) / len(placar)
            if taxa >= SOMBRA_TAXA:
                e["fin_barato"] = sec.iso(agora)
                e["fin_historico"] = []
                return (f"💰 O modelo barato acertou {taxa:.0%} dos últimos {len(placar)} lançamentos no teste-sombra: "
                        f"o financeiro passa a rodar nele ({sec.MODELO}). Se ele errar, volto sozinho para o "
                        f"{sec.MODELO_FIN}.")
        return ""
    hist = [h for h in (e.get("fin_historico") or []) if h.get("barato")][-VOLTA_JANELA:]
    ruins = sum(h["problema"] for h in hist)
    if ruins >= VOLTA_PROBLEMAS:
        e["fin_barato"] = ""
        e["sombra_placar"] = []
        e["fin_historico"] = []
        return (f"↩️ No modelo barato vieram {ruins} problemas nos últimos {len(hist)} lançamentos: o financeiro voltou "
                f"para o {sec.MODELO_FIN} e o teste-sombra recomeça do zero.")
    return ""


def placar_texto(e):
    import secretario_ia as sec
    if financeiro_barato(e):
        hist = [h for h in (e.get("fin_historico") or []) if h.get("barato")]
        return f"Financeiro no modelo barato ({sec.MODELO}) desde {e['fin_barato'][:10]}: {len(hist)} lançamento(s)."
    placar = (e.get("sombra_placar") or [])[-SOMBRA_MIN:]
    if not placar:
        return ""
    ok = sum(p["ok"] for p in placar)
    return (f"Teste-sombra do modelo barato no financeiro: {ok}/{len(placar)} iguais "
            f"(troca com {SOMBRA_MIN} e {SOMBRA_TAXA:.0%}).")


# ------------------------------------------------------------------ revisão da noite
ESQUEMA = {
    "type": "object",
    "properties": {
        "novas": {"type": "array", "items": {"type": "string"}},
        "fundir": {"type": "array", "items": {
            "type": "object",
            "properties": {"numeros": {"type": "array", "items": {"type": "integer"}}, "texto": {"type": "string"}},
            "required": ["numeros", "texto"], "additionalProperties": False}},
        "apagar": {"type": "array", "items": {"type": "integer"}},
        "resumo": {"type": "string"},
    },
    "required": ["novas", "fundir", "apagar", "resumo"],
    "additionalProperties": False,
}

PEDIDO_REVISAO = """Você revisa o trabalho do dia do SECRETÁRIO com IA de um escritório de advocacia. Abaixo estão as
LIÇÕES que ele já segue e o DIÁRIO de hoje: correções dos advogados, planos recusados, erros que o programa barrou,
falhas e lançamentos que o robô do EasyJur não confirmou.

Escreva regras GERAIS que evitem repetir cada problema, no estilo das lições (uma frase ou duas, imperativo, sem nome
de cliente, telefone, CPF ou valor de caso concreto). Foque no que o assistente pode fazer diferente: o que consultar
antes, como escolher entre homônimos ou parcelas, o que perguntar, que operação usar. Não repita o que já está nas
lições ou nas instruções fixas; se uma lição existente estiver incompleta, funda-a com a nova (fundir: números das
antigas + texto novo). Apague só lição que o diário mostra estar errada. Se o problema foi do sistema (falha técnica,
robô fora do ar) e não do raciocínio, não crie regra. Máximo de 5 novas. "resumo": uma linha em português sobre o dia.
"""


def revisar(s, cliente, e, agora):
    """19h, uma vez por dia, só se houve problema. Devolve as linhas para o relatório."""
    import secretario_ia as sec
    dia = _dia(agora)
    if e.get("revisao") == dia:
        return []
    e["revisao"] = dia
    hoje = [r for r in e.get("diario") or [] if r["dia"] == dia and r["tipo"] in PROBLEMAS + ("sombra_errou",)]
    if not hoje:
        return []
    licoes = "\n".join(f"{i}. {l}" for i, l in enumerate(e["licoes"], 1)) or "(nenhuma)"
    diario = "\n".join(f"- [{r['area']}] {r['tipo']}: {r['texto']} || {r['detalhe']}" for r in hoje[-40:])
    resp = cliente.messages.create(
        model=sec.MODELO_FIN, max_tokens=4000,
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": ESQUEMA}},
        messages=[{"role": "user", "content": f"{PEDIDO_REVISAO}\nLIÇÕES ATUAIS:\n{licoes}\n\nDIÁRIO DE HOJE:\n{diario}"}])
    sec._registrar_uso(e, resp.usage, True)
    if resp.stop_reason != "end_turn":
        return [f"📚 Revisão do dia não saiu ({resp.stop_reason})."]
    texto = "".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", "") == "text")
    r = json.loads(texto)
    return aplicar(e, r)


def _limpa(t):
    import secretario_ia as sec
    return sec.mascarar(re.sub(r"\s+", " ", str(t or "")).strip())[:300]


def aplicar(e, r):
    """Aplica o que a revisão devolveu, com os tetos. Devolve as linhas do relatório."""
    linhas = []
    n = len(e["licoes"])
    tirar = set()
    for f in r.get("fundir") or []:
        nums = [x for x in f.get("numeros") or [] if 1 <= x <= n and x not in tirar]
        texto = _limpa(f.get("texto"))
        if nums and texto:
            e["licoes"][nums[0] - 1] = texto
            tirar.update(nums[1:])
            linhas.append(f"• (atualizada) {texto}")
    for x in r.get("apagar") or []:
        if 1 <= x <= n:
            tirar.add(x)
            linhas.append(f"• (apagada) {e['licoes'][x - 1][:120]}")
    e["licoes"] = [l for i, l in enumerate(e["licoes"], 1) if i not in tirar]
    for t in (r.get("novas") or [])[:NOVAS_POR_DIA]:
        t = _limpa(t)
        if t and t not in e["licoes"]:
            e["licoes"].append(t)
            linhas.append(f"• {t}")
    del e["licoes"][:-LICOES_MAX]
    cab = [f"📚 *Revisão do dia*: {_limpa(r.get('resumo'))}"] if r.get("resumo") else []
    return cab + linhas if linhas else cab
