"""Financeiro de cada advogado no aplicativo (pedido do Dr. Lucas em 23/12/2026). Sem IA.

- montar(): roda a cada 30 min dentro do app_itens.py. Separa, por advogado, o que já está no painel (receitas pagas e
  repasses) e as parcelas em aberto. NÃO chama o EasyJur. Uma linha por advogado em app_itens (tipo "financeiro"); o banco
  só entrega a cada um a sua, e todas ao gestor.
- python financeiro_advogado.py: roda uma vez por noite (21h20 de Belém, cron do VPS), separado do painel_easyjur.py, que
  sozinho já usa quase todo o teto de 80 chamadas por hora. Lê as parcelas em aberto e de qual advogado é cada receita
  (cerca de 25 chamadas ao EasyJur), e as contas do escritório a pagar, que só o gestor vê. O resultado fica no banco, em app_fin_abertas.

De quem é a receita: o advogado cadastrado nela no EasyJur. Enquanto essa lista não chega, vale o responsável pelo item de
agenda mais recente do cliente, e o aplicativo avisa que é provisório. Receita sem dono não aparece para ninguém: vai só a
quantidade ao gestor. Repositório PÚBLICO: o log leva só contagens.
"""
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone

from distribuicoes import ADVOGADOS

ESTADO = "app_fin_abertas"
POR_ID = {str(i): nome for nome, i in ADVOGADOS.items()}
# nome no cadastro de quem recebe o repasse: o primeiro nome sozinho não basta (há homônimos)
SOBRENOMES = {"danielle": {"martins", "esteves"}, "lucas": {"martins", "seoane"}, "fernanda": {"mesquita"}, "diva": {"brito"}}
MESES = 12
NOMES_POR_NOITE = 30           # cliente ainda sem nome conhecido custa uma chamada; o resto fica para a noite seguinte


def quem_recebe(nome):
    p = re.findall(r"[a-zà-ú]+", str(nome or "").lower())
    return p[0] if len(p) > 1 and SOBRENOMES.get(p[0], set()) & set(p[1:]) else None


def _dia(t):
    m = re.match(r"\d{4}-\d{2}-\d{2}", str(t or ""))
    return m.group() if m and m.group() > "2000" else ""


def _meses(hoje):
    saida, m = [], hoje.replace(day=1)
    for _ in range(MESES):
        saida.insert(0, m.isoformat()[:7])
        m = (m - timedelta(days=1)).replace(day=1)
    return saida


def montar(painel, donos_cliente, abertas, hoje):
    """{advogado: dados da aba Financeiro}. painel: partes "financeiro", "rentab" e "rendCaso" de app_painel."""
    fin, abertas = painel.get("financeiro") or {}, abertas or {}
    nomes = {str(l[1]): l[0] for p in ("rendCaso", "rentab") for l in painel.get(p) or [] if len(l) > 1}
    nomes.update(abertas.get("nomes") or {})
    oficiais, h, meses = abertas.get("donos") or {}, hoje.isoformat(), _meses(hoje)
    de = meses[0] + "-01"

    def dono(receita, cliente):
        if oficiais:   # lista do EasyJur completa: o que não está nela não tem advogado cadastrado
            return oficiais.get(str(receita))
        return POR_ID.get(str(donos_cliente.get(str(cliente)) or ""))
    d = {a: {"em": fin.get("em") or "", "abertas_em": abertas.get("em") or "", "provisorio": not oficiais, "sem_dono": 0,
             "meses": {m: [0, 0] for m in meses}, "receber": [], "recebidos": [], "fazer": [], "feitos": [], "parcelas": []}
         for a in ADVOGADOS}
    cliente_da, sem = {}, 0
    for r in fin.get("receitas") or []:
        if len(r) > 4:
            cliente_da[str(r[4])] = str(r[1])
        if not str(r[3]).startswith("1.") or not de <= str(r[0]) <= h:      # 1. = honorários; o resto é dinheiro de cliente
            continue
        a = dono(r[4] if len(r) > 4 else "", r[1])
        if a:
            d[a]["meses"][str(r[0])[:7]][0] += float(r[2] or 0)
        else:
            sem += 1
    for r in fin.get("repasses") or []:
        r = list(r) + [""] * (8 - len(r))        # o 8º é o número do repasse no EasyJur, para a baixa
        dia, valor, para, pago = _dia(r[0]), round(float(r[1] or 0), 2), quem_recebe(r[3]), str(r[4]).lower().startswith("p")
        cli = str(r[5] or "")
        cli = cli if cli not in ("", "0") else cliente_da.get(str(r[6]), "")
        item = {"dia": dia, "valor": valor, "cliente": nomes.get(cli, "")}
        if r[7] and not pago:
            item["id"] = str(r[7])
        if pago and dia < de:
            continue
        if para:
            d[para]["recebidos" if pago else "receber"].append(item)
            if pago and dia[:7] in d[para]["meses"]:
                d[para]["meses"][dia[:7]][1] += valor
        origem = dono(r[6], cli)
        if origem and origem != para:
            d[origem]["feitos" if pago else "fazer"].append(dict(item, para=" ".join(str(r[3]).split()[:2]).title()))
    for x in abertas.get("abertas") or []:
        a = oficiais.get(str(x["id"]))
        if a:
            d[a]["parcelas"].append(dict({k: x.get(k) for k in ("cliente", "valor", "dia", "parcela", "descricao")}, id=str(x["id"])))
        else:
            sem += 1
    for a in d.values():
        a["meses"] = [[m, round(v[0], 2), round(v[1], 2)] for m, v in a["meses"].items()]
        for k in ("receber", "fazer", "parcelas"):
            a[k].sort(key=lambda i: i["dia"])
        for k in ("recebidos", "feitos"):
            a[k].sort(key=lambda i: i["dia"], reverse=True)
    for a in d.values():       # sugestões de nome na hora de criar uma receita: só os clientes da pessoa
        a["clientes"] = []
    for cli, i in donos_cliente.items():
        if POR_ID.get(str(i)) and nomes.get(str(cli)):
            d[POR_ID[str(i)]]["clientes"].append([str(cli), nomes[str(cli)]])
    for a in d.values():
        a["clientes"].sort(key=lambda c: c[1])
    d["lucas"]["sem_dono"] = sem       # só o gestor fica sabendo que há receita sem advogado
    return d


def despesas(ej, hoje=None):
    """Contas do escritório atrasadas e a pagar em 90 dias. Só o gestor vê. Repasse não entra: está na outra lista."""
    import recebimentos as r
    from painel_easyjur import PLANOS_REPASSE, _texto
    linhas, nomes = [], {}
    for x in r.despesas_em_aberto(ej, (hoje or date.today()) + timedelta(days=90)).values():
        plano = x.get("tipo_despesa") or x.get("plano_contas") or {}
        plano = plano if isinstance(plano, dict) else {"id": plano}
        num, texto = str(x.get("id_plano_contas") or plano.get("id") or ""), _texto(plano.get("descricao"))
        if num in {str(p) for p in PLANOS_REPASSE} or texto.startswith("3.4.0") or x.get("id_receita_comissao"):
            continue
        f = x.get("id_fornecedor")
        if f and f not in nomes and len(nomes) < NOMES_POR_NOITE:
            nomes[f] = _texto(((ej.chamar("get_pessoa", pessoa_id=int(f)) or {}).get("data") or {}).get("nome"))
        linhas.append({"id": str(x["id"]), "favorecido": nomes.get(f) or "", "valor": float((x.get("valores") or {}).get("valor") or 0),
                       "dia": _dia((x.get("datas") or {}).get("vencimento")), "plano": texto,
                       "descricao": _texto(x.get("descricao") or x.get("observacao"))[:120]})
    return linhas


def coletar(ej, conhecidos, antes=None, agora=None):
    """Parcelas em aberto e o advogado de cada receita. conhecidos: {id do cliente: nome}, para gastar menos chamadas."""
    import recebimentos as r
    from painel_easyjur import _texto, _todas
    longe = date(2100, 1, 1)
    abertas = r.receitas_em_aberto(ej, longe)
    donos = {}
    for nome, i in ADVOGADOS.items():
        for st in ("P", "A"):
            for x in _todas(ej, "list_receitas", status=st, id_advogado=i):
                donos[str(x["id"])] = nome
    if abertas and not donos:
        raise RuntimeError("nenhuma receita veio com advogado")      # não troca a lista boa por uma vazia
    nomes = dict((antes or {}).get("nomes") or {}, **{str(k): v for k, v in conhecidos.items() if v})
    linhas, novos = [], 0
    for x in abertas.values():
        if not str((x.get("tipo_receita") or {}).get("descricao") or "1.").strip().startswith("1."):
            continue
        c = str(x.get("id_cliente") or x.get("id_pagador") or "")
        if c and c != "0" and c not in nomes and novos < NOMES_POR_NOITE:
            novos += 1
            nomes[c] = _texto(((ej.chamar("get_pessoa", pessoa_id=int(c)) or {}).get("data") or {}).get("nome"))
        n, de = x.get("parcela"), x.get("parcelas")
        linhas.append({"id": x["id"], "cliente": nomes.get(c, "") or (f"Cliente nº {c} do EasyJur" if c not in ("", "0") else "Sem cliente no cadastro"), "valor": float((x.get("valores") or {}).get("valor") or 0),
                       "dia": _dia((x.get("datas") or {}).get("vencimento")), "parcela": f"{n}/{de}" if n and de else "",
                       "descricao": _texto(r.especificacao(x))[:120]})
    return {"em": agora or "", "abertas": linhas, "donos": donos, "nomes": nomes, "despesas": despesas(ej)}


def main():
    import banco
    import despachante
    if not banco.disponivel():
        print("financeiro por advogado: banco não configurado", flush=True)
        return 0
    painel = banco._req("GET", "app_painel?select=parte,dados&parte=in.(rentab,rendCaso)") or []
    conhecidos = {str(l[1]): l[0] for p in painel for l in p["dados"] if len(l) > 1 and l[0]}
    ej = despachante.MCP(despachante.EASYJUR_URL, os.environ.get("EASYJUR_TOKEN"), "EasyJur")
    try:
        v = coletar(ej, conhecidos, banco.ler_estado(ESTADO), datetime.now(timezone(timedelta(hours=-3))).strftime("%Y-%m-%d %H:%M"))
    except Exception as erro:  # noqa: BLE001 — sem dado de cliente no log; fica valendo a última lista boa
        cota = isinstance(erro, despachante.OrcamentoEasyJur) or "429" in str(erro)
        print("financeiro por advogado: " + ("sem cota no EasyJur, tento amanhã" if cota else f"falhou: {type(erro).__name__}"), flush=True)
        return 0 if cota else 1
    banco.gravar_estado(ESTADO, v)
    print(f"financeiro por advogado: {len(v['abertas'])} parcela(s) em aberto, {len(v['donos'])} receita(s) com advogado", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
