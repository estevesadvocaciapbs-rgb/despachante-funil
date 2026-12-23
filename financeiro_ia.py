"""Financeiro do secretário com IA, sem códigos (pedido do Dr. Lucas, 02/12/2026, D54).

O advogado pede em linguagem natural (texto, áudio ou foto do comprovante no privado) ou escreve no grupo
"Financeiro Escritório". O secretário consulta o EasyJur e PROPÕE o lançamento em português claro
("Deixa eu ver se entendi: vou lançar a entrada de R$ 500,00 da Maria, paga hoje por Pix, conta Nubank. Posso?").
Com o "sim" (no privado, do próprio advogado; no grupo, de qualquer dos três), o CÓDIGO:
- numera o lançamento por dentro (F do dia; o advogado nunca vê nem digita código);
- publica no grupo a aprovação "✅ F[n] lançamento aprovado por ..." com as linhas 🤖 no formato fixo que o robô
  do EasyJur já lê (robo-easyjur/fichas.py) — o robô continua sendo quem grava no EasyJur;
- acompanha o "🧾 F[n] de dd/mm" do robô e avisa quem pediu, em texto corrido.
Desde 02/12 (noite, pedido do Dr. Lucas "faz os dois"):
- receita (com cliente novo) e baixa de receita que não são de processo são gravadas JÁ, pela API do EasyJur
  (a API não é barrada pelo IP; só o login na tela é), com a mesma marca "[F.. de dd/mm #n robo]" que o robô usa,
  e o próprio secretário publica o "🧾" no grupo. Se algo falhar, tudo volta para o robô (que não duplica pela marca);
- o que precisa da tela (despesa, baixa de despesa, cancelar, repasse, aba do processo, receita de processo) segue
  com o robô, e o secretário chama o robô na hora (workflow_dispatch) quando houver ROBO_DISPARO_TOKEN no servidor.

Regras que ficam no CÓDIGO (não no prompt):
- só ids (cliente, receita, despesa, processo, favorecido) que vieram de uma consulta ao EasyJur nesta conversa;
- valor positivo, datas válidas, pagamento não no futuro, forma conhecida, plano de receita da tabela;
- repasse só na receita (nunca despesa avulsa) e só para Dra. Danielle, Dr. Lucas ou Dra. Fernanda;
- caso da Dra. Fernanda exige o rateio escrito (regra de 15/11, skill easyjur-assistente);
- baixa de receita com valor diferente da parcela consultada não passa;
- repasse não se cancela para recriar: mudar valor = ação repasse com o valor novo (o robô edita o existente, 04/12).
Nada de dado de cliente em log.
"""

import json
import os
import re
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone

BRT = timezone(timedelta(hours=-3))
GRUPO = "claude-grupo-18"                      # "Financeiro Escritório" (os três advogados)
TITULO_COMPROVANTE = "🧾 *COMPROVANTE DE CLIENTE"
INTERVALO_ACOMPANHAR = timedelta(minutes=2)
AVISO_SEM_ROBO = timedelta(hours=3)            # sem 🧾 nesse tempo (horário do robô): avisa quem pediu
JANELA_ABERTOS = timedelta(days=7)
ADV_EJ = {"lucas": 344268, "danielle": 344269, "fernanda": 378457, "diva": 372515}
NOME_ADV = {"lucas": "Dr. Lucas", "danielle": "Dra. Danielle", "fernanda": "Dra. Fernanda", "diva": "Dra. Diva"}
PLANOS_RECEITA = {"pro_labore": ("363", "Honorários iniciais (pró-labore)"), "exito": ("3", "Êxito"),
                  "por_ato": ("295", "Por ato"), "honorarios_gerais": ("8957", "Honorários (geral)")}
FORMAS = {"pix": "Pix", "boleto": "Boleto", "ted": "TED", "transferencia": "Transferência", "deposito": "Depósito",
          "dinheiro": "Dinheiro", "cartao_credito": "Cartão de crédito", "cartao_debito": "Cartão de débito",
          "debito_automatico": "Débito automático", "cheque": "Cheque"}
TIPOS_PROCESSO = {"acordo": "acordo", "alvara": "alvará", "sentenca": "pagamento de sentença", "rpv": "RPV",
                  "precatorio": "precatório", "sucumbencia": "honorários de sucumbência"}
OPERACOES = ("receita", "baixa_receita", "repasse", "despesa_nova", "baixa_despesa", "processo", "cancelar_despesa",
            "cancelar_receita")  # cancelar_receita: 18/12, pela API (status C, sem apagar)
# gravação direta pela API (o mesmo que robo-easyjur/robo.py executar_api faz)
NUBANK = 675802211
FORMA_EJ = {"pix": "PI", "boleto": "BO", "ted": "TD", "transferencia": "TD", "deposito": "DP", "dinheiro": "DI",
            "cartao_credito": "CC", "cartao_debito": "CD", "debito_automatico": "DA", "cheque": "CH"}
PLANO_EXITO = 3
RE_DE_PROCESSO = re.compile(r"acordo|alvar|senten|\brpv\b|precat|sucumb|exito")
ROBO_REPO = "estevesadvocaciapbs-rgb/robo-easyjur"
ROBO_DISPARO_INTERVALO = timedelta(minutes=3)
RE_ID = re.compile(r'"(?:id|id_\w+|\w+_id)"\s*:\s*"?(\d{2,})')
RE_F = re.compile(r"\bF(\d{1,3})\b")
RE_PARECE_COMPROVANTE = re.compile(r"comprovante|pix|transferencia|deposito|\bted\b|boleto|pagamento|transacao|recibo")

_estado = {"ids": set(), "valor_receita": {}, "acompanhado_em": None}


def norm(t):
    import unicodedata
    t = unicodedata.normalize("NFD", t or "")
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower().strip()


def ler_iso(t):
    return datetime.fromisoformat(str(t).replace("Z", "+00:00"))


def iso(dt):
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def reais(v):
    return "R$ " + f"{float(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def parece_comprovante(m):
    """Foto/PDF no privado que a Za.Ia descreveu como comprovante (o resto segue com as rotinas da nuvem)."""
    t = norm(m.get("content"))
    return bool(m.get("contentType") in ("IMAGE", "DOCUMENT") and RE_PARECE_COMPROVANTE.search(t)
                and re.search(r"r\$\s*\d", t))


# ------------------------------------------------------------------ ids vistos nas consultas
def anotar_ids(resultado):
    """Guarda os ids que o EasyJur devolveu: só eles valem num lançamento (o modelo não inventa número)."""
    texto = resultado if isinstance(resultado, str) else json.dumps(resultado, ensure_ascii=False, default=str)
    _estado["ids"].update(int(x) for x in RE_ID.findall(texto))


def _visto(n):
    return int(n) in _estado["ids"]


def _lista(r):
    if isinstance(r, dict):
        for k in ("data", "items", "receitas", "despesas", "financeiros"):
            if isinstance(r.get(k), list):
                return r[k]
    return r if isinstance(r, list) else []


def _compacto(item):
    """Item do EasyJur só com os campos simples (objeto vira o nome), sem vazio, textos curtos."""
    saida = {}
    for k, v in (item or {}).items():
        if v in (None, "", [], {}) or k in ("cpf", "cnpj", "rg", "agencia", "conta"):
            continue
        if isinstance(v, dict):
            rotulo = v.get("nome") or v.get("descricao") or v.get("name")
            if not rotulo:  # "datas": {"vencimento": ...}, "valores": {"valor": 89}: sobe os campos simples
                for k2, v2 in v.items():
                    if v2 not in (None, "", [], {}) and not isinstance(v2, (dict, list)):
                        saida[k2 if k2 not in saida else f"{k}_{k2}"] = v2
                continue
            v = rotulo
        elif isinstance(v, list):
            continue
        if isinstance(v, str):
            v = re.sub(r"<[^>]+>", " ", v)[:140]
        saida[k] = v
    return saida


def _valor(item):
    for fonte in (item, item.get("valores") if isinstance(item.get("valores"), dict) else {}):
        for k in ("valor", "valor_parcela", "valor_total"):
            try:
                return round(float(str(fonte[k]).replace(",", ".")), 2)
            except (KeyError, TypeError, ValueError):
                continue
    return None


# ------------------------------------------------------------------ consultas
def f_receitas_do_cliente(s, adv, a):
    args = {"id_cliente": int(a["pessoa_id"]), "page_size": 50, "ordenar_por": "data_vencimento"}
    sit = a.get("situacao") or "abertas"
    saida = []
    for st in {"abertas": ("A", "V"), "pagas": ("P",), "todas": (None,)}[sit]:
        r = _lista(s.ej("list_receitas", **(dict(args, status=st) if st else args)))
        for i in r:
            c = _compacto(i)
            if c.get("id") and _valor(i) is not None:
                _estado["valor_receita"][int(c["id"])] = _valor(i)
            if c not in saida:
                saida.append(c)
    return saida[:40] or "nenhuma receita nessa situação para esse cliente"


def f_despesas(s, adv, a):
    args = {"page_size": 40}
    for k_in, k_out in (("cliente_id", "id_cliente"), ("favorecido_id", "id_fornecedor")):
        if a.get(k_in):
            args[k_out] = int(a[k_in])
    if a.get("de"):
        args["data_vencimento_inicio"] = _data_iso(a["de"])
        args["data_vencimento_fim"] = _data_iso(a.get("ate") or a["de"])
    if a.get("so_repasses"):
        args["despesa_comissao"] = "sim"
    if a.get("situacao") in ("A", "P"):
        args["status"] = a["situacao"]
    if len(args) == 1:
        return "diga o cliente, o favorecido ou o período (de/ate)"
    return [_compacto(i) for i in _lista(s.ej("list_despesas", **args))][:40] or "nenhuma despesa encontrada"


def f_financeiro_do_processo(s, adv, a):
    r = _lista(s.ej("list_processo_financeiros", processo_id=int(a["processo_id"]), page_size=50))
    return [_compacto(i) for i in r][:40] or "nada lançado na aba Financeiro desse processo"


# ------------------------------------------------------------------ validação e descrição do lançamento
def _data_iso(t):
    t = str(t).strip()
    m = re.match(r"^(\d{2})/(\d{2})/(\d{4})$", t)
    if m:
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    datetime.strptime(t, "%Y-%m-%d")
    return t


def _data(t):
    return datetime.strptime(_data_iso(t), "%Y-%m-%d").date()


def _br(t):
    return f"{_data(t):%d/%m/%Y}"


MARCA_LEAD = "(lead - completar nome)"


def nome_cliente(a):
    """Nome do cadastro. Lead que só deu o primeiro nome (caso do F3 de 02/12: consulta paga de um "João" que a Dra.
    Fernanda atendeu) entra com o nome que se sabe + a marca de completar, em vez de travar ou inventar sobrenome."""
    nome = re.sub(r"\s+", " ", a.get("cliente_nome_completo") or "").strip()
    if a.get("cliente_nome_incompleto") and len(nome.split()) < 2 and MARCA_LEAD not in nome:
        nome = f"{nome} {MARCA_LEAD}"
    return nome


def _limpo(t, n=120):
    return re.sub(r"\s+", " ", str(t or "").replace("·", "-").replace("🤖", "")).strip()[:n]


def validar(a, plano_acoes=()):
    op = a.get("operacao")
    if op not in OPERACOES:
        raise ValueError(f"operacao inválida: {op}")
    hoje = (_estado.get("agora") or datetime.now(timezone.utc)).astimezone(BRT).date()
    if op in ("receita", "repasse", "despesa_nova", "processo") and (not a.get("valor") or float(a["valor"]) <= 0):
        raise ValueError("falta o valor (maior que zero)")
    if a.get("pago_em"):
        if _data(a["pago_em"]) > hoje:
            raise ValueError("data de pagamento no futuro: só se lança o que já entrou ou saiu do banco")
        if a.get("forma") not in FORMAS:
            raise ValueError("pagamento sem a forma (pix, boleto, ted...)")
    for k in ("vencimento",):
        if a.get(k):
            _data(a[k])
    for k in ("receita_id", "despesa_id", "processo_id", "favorecido_id", "cliente_pessoa_id"):
        if a.get(k) and not _visto(a[k]):
            raise ValueError(f"{k} {a[k]} não veio de uma consulta ao EasyJur: consulte antes (não invente número)")
    if op == "receita":
        if a.get("plano_receita") not in PLANOS_RECEITA:
            raise ValueError("plano_receita inválido (pro_labore, exito, por_ato ou honorarios_gerais)")
        if not a.get("vencimento"):
            raise ValueError("falta o vencimento (para receita paga, o dia do pagamento)")
        if not (a.get("cliente_pessoa_id") or (a.get("cliente_novo") and len(nome_cliente(a).split()) >= 2)):
            raise ValueError("falta o cliente: cliente_pessoa_id da consulta, ou cliente_novo com o nome completo "
                             "(lead de quem só se sabe o primeiro nome: procure na Za.Ia e, se não achar, "
                             "cliente_nome_incompleto=true; nunca invente sobrenome)")
        if (a.get("advogado") or "") not in ADV_EJ:
            raise ValueError("falta o advogado do caso (lucas, danielle, fernanda ou diva)")
        if a.get("parcelas") and not 1 <= int(a["parcelas"]) <= 120:
            raise ValueError("parcelas inválidas")
        if a["advogado"] == "fernanda" and not (a.get("rateio") or "").strip():
            raise ValueError("caso da Dra. Fernanda: escreva o rateio (70/30, 50/50 ou o que o advogado disse); "
                             "se a área não tiver regra, pergunte antes")
    elif op == "baixa_receita":
        if not a.get("receita_id") or not a.get("pago_em"):
            raise ValueError("baixa precisa da receita_id (consultada) e de pago_em")
        esperado = _estado["valor_receita"].get(int(a["receita_id"]))
        if a.get("valor") and esperado is not None and abs(float(a["valor"]) - esperado) > 0.01:
            raise ValueError(f"o valor pago ({reais(a['valor'])}) é diferente da parcela ({reais(esperado)}): não dá "
                             "baixa; diga a diferença ao advogado e pergunte como lançar")
    elif op == "repasse":
        if a.get("advogado") not in ("lucas", "danielle", "fernanda"):
            raise ValueError("repasse pelo robô só para danielle, lucas ou fernanda; outro associado: diga que é pela tela")
        tem_receita = any(x.get("operacao") == "receita" for x in plano_acoes)
        if not a.get("receita_id") and not tem_receita:
            raise ValueError("repasse vai DENTRO da receita: falta receita_id (consultada) ou a receita no mesmo plano")
        if not (a.get("rateio") or "").strip():
            raise ValueError("escreva o rateio do repasse (ex.: 70% Dra. Fernanda / 30% Dra. Danielle)")
    elif op == "despesa_nova":
        if not (a.get("favorecido_id") or (a.get("favorecido_novo")
                                           and len(re.sub(r"\W", "", a.get("favorecido_nome") or "")) >= 3)):
            raise ValueError("falta o favorecido: favorecido_id da consulta, ou favorecido_novo=true com o nome "
                             "(o robô cadastra; CPF/CNPJ não é preciso)")
        if not re.match(r"^\d+(\.\d+){1,3}$", str(a.get("plano_despesa") or "")):
            raise ValueError("plano_despesa precisa do código (ex.: 3.2.03)")
        if str(a["plano_despesa"]).startswith("3.4.0"):
            raise ValueError("repasse de honorários vai na receita (operacao repasse), nunca como despesa avulsa")
        if not a.get("vencimento") or (a.get("advogado") or "") not in ADV_EJ:
            raise ValueError("despesa nova precisa de vencimento e do advogado responsável")
    elif op == "baixa_despesa":
        if not a.get("despesa_id") or not a.get("pago_em"):
            raise ValueError("baixa de despesa precisa da despesa_id (consultada) e de pago_em")
        if not a.get("valor") and re.search(r"r\$\s*\d|\bpag[oa]u?\s+\d", norm(a.get("descricao"))):
            # 09/12 (salário pago em parte): o robô só baixa pelo campo valor; sem ele, baixa o valor cheio da despesa
            raise ValueError("a descrição cita um valor pago: ponha esse valor no campo 'valor' da baixa (o que saiu "
                             "do banco), senão o EasyJur baixa o valor cheio da despesa")
    elif op == "processo":
        if not a.get("processo_id") or a.get("tipo_processo") not in TIPOS_PROCESSO or not a.get("vencimento"):
            raise ValueError("aba do processo precisa de processo_id (consultado), tipo_processo e vencimento")
    elif op == "cancelar_receita":
        if not a.get("receita_id"):
            raise ValueError("falta a receita_id (consultada)")
    elif op == "cancelar_despesa":
        if not a.get("despesa_id"):
            raise ValueError("falta a despesa_id (consultada)")
        if any(x.get("operacao") == "repasse" for x in plano_acoes):  # caso Valterson, 04/12
            raise ValueError("para mudar o valor de um repasse, proponha só a ação repasse com o valor novo total "
                             "(o robô corrige o repasse que já existe); não cancele o repasse para recriar")


def _pagamento(a):
    if a.get("pago_em"):
        return f"já pago em {_br(a['pago_em'])} por {FORMAS[a['forma']]}, conta Nubank"
    falta = "a receber" if a.get("operacao") in ("receita", "processo") else "a pagar"
    return falta + (f", vencimento {_br(a['vencimento'])}" if a.get("vencimento") else "")


def descrever(a):
    op = a["operacao"]
    quem = nome_cliente(a) or "cliente"
    if op == "receita":
        n = int(a.get("parcelas") or 1)
        valor = (f"{n} parcelas de *{reais(a['valor'])}*" if n > 1 else f"*{reais(a['valor'])}*")
        venc = f", 1º vencimento {_br(a['vencimento'])}" if n > 1 else ""
        pag = _pagamento(a) if a.get("pago_em") else f"a receber{venc or ', vencimento ' + _br(a['vencimento'])}"
        texto = (f"Lançar receita de {valor} de *{quem}*{' (cliente novo, cadastro junto)' if a.get('cliente_novo') else ''}"
                 f": {pag} · {PLANOS_RECEITA[a['plano_receita']][1]} · {NOME_ADV[a['advogado']]}")
        if a.get("rateio"):
            texto += f" · rateio {a['rateio']}"
    elif op == "baixa_receita":
        v = a.get("valor") or _estado["valor_receita"].get(int(a["receita_id"]))
        texto = (f"Dar baixa na parcela{' de *' + reais(v) + '*' if v else ''} de *{quem}* "
                 f"(receita nº {a['receita_id']}): {_pagamento(a)}")
    elif op == "repasse":
        alvo = f"receita nº {a['receita_id']}" if a.get("receita_id") else "receita acima"
        texto = (f"Repasse de *{reais(a['valor'])}* a {NOME_ADV[a['advogado']]}, dentro da {alvo} (se já houver repasse "
                 f"dele nessa parcela, só o valor é corrigido), "
                 f"{'já pago em ' + _br(a['pago_em']) + ' por ' + FORMAS[a['forma']] if a.get('pago_em') else 'a pagar'}"
                 f" · rateio {a['rateio']}")
    elif op == "despesa_nova":
        novo = " (fornecedor novo, cadastro junto)" if a.get("favorecido_novo") and not a.get("favorecido_id") else ""
        texto = (f"Lançar despesa de *{reais(a['valor'])}* para *{a.get('favorecido_nome') or 'favorecido'}*{novo} "
                 f"(plano {a['plano_despesa']}): {_pagamento(a)}")
    elif op == "baixa_despesa":
        texto = (f"Dar baixa na despesa nº {a['despesa_id']}"
                 f"{' de ' + (a.get('favorecido_nome') or '') if a.get('favorecido_nome') else ''}"
                 f"{' pelo valor pago de *' + reais(a['valor']) + '*' if a.get('valor') else ''}: {_pagamento(a)}")
    elif op == "processo":
        texto = (f"Pôr na aba Financeiro do processo ({TIPOS_PROCESSO[a['tipo_processo']]}): *{reais(a['valor'])}*, "
                 f"{_pagamento(a) if a.get('pago_em') else 'vencimento ' + _br(a['vencimento'])}")
    elif op == "cancelar_receita":
        texto = f"Cancelar (sem apagar) a receita nº {a['receita_id']} de *{quem}*"
    else:
        texto = f"Cancelar (sem apagar) a despesa nº {a['despesa_id']}"
    if a.get("descricao"):
        texto += f" · \"{_limpo(a['descricao'], 160)}\""
    return texto


# ------------------------------------------------------------------ linhas 🤖 (formato do robô do EasyJur)
def _pago(a):
    return [f"pago {_br(a['pago_em'])}", FORMAS[a["forma"]]] if a.get("pago_em") else ["a pagar"]


def _itens(acoes):
    """[(tipo, ação)] na ordem das linhas 🤖: cliente novo, receitas, depois o resto (a ordem dá o "#n" da marca)."""
    itens = []
    for a in acoes:
        if a["operacao"] == "receita" and a.get("cliente_novo"):
            itens.append(("cliente", a))
        if a["operacao"] == "despesa_nova" and _fornecedor_novo(a):
            itens.append(("fornecedor", a))  # 03/12 (Renê Júnior): o robô cadastra o favorecido e lança a despesa
        itens.append((a["operacao"], a))
    ordem = {"cliente": 0, "fornecedor": 0, "receita": 1}
    return sorted(itens, key=lambda x: ordem.get(x[0], 2))


def _fornecedor_novo(a):
    return bool(a.get("favorecido_novo") and not a.get("favorecido_id"))


def _linha(tipo, a):
    if tipo == "fornecedor":
        return ["FORNECEDOR", f"nome {_limpo(a['favorecido_nome'])}"]
    if tipo == "cliente":
        return ["CLIENTE", f"nome {_limpo(nome_cliente(a))}"]
    if tipo == "receita":
        p = ["RECEITA", f"cliente {'novo' if a.get('cliente_novo') else int(a['cliente_pessoa_id'])}",
             reais(a["valor"]), f"venc {_br(a['vencimento'])}"] + _pago(a)
        if int(a.get("parcelas") or 1) > 1:
            p.append(f"parcelas {int(a['parcelas'])}")
        return p + [f"plano {PLANOS_RECEITA[a['plano_receita']][0]}", f"advogado {ADV_EJ[a['advogado']]}",
                    f"processo {int(a['processo_id']) if a.get('processo_id') else '-'}", f"desc {_desc_receita(a)}"]
    if tipo == "baixa_receita":
        return ["BAIXA", f"receita {int(a['receita_id'])}"] + _pago(a)
    if tipo == "repasse":
        alvo = f"receita {int(a['receita_id'])}" if a.get("receita_id") else "receita lançada acima"
        return ["REPASSE", alvo, f"advogado {ADV_EJ[a['advogado']]}", reais(a["valor"])] + _pago(a)
    if tipo == "despesa_nova":
        return (["NOVA", f"favorecido {'novo' if _fornecedor_novo(a) else int(a['favorecido_id'])}", f"plano {a['plano_despesa']}",
                 reais(a["valor"]), f"venc {_br(a['vencimento'])}"] + _pago(a)
                + [f"responsavel {ADV_EJ[a['advogado']]}",
                   f"cliente {int(a['cliente_pessoa_id']) if a.get('cliente_pessoa_id') else '-'}",
                   f"desc {_limpo(a.get('descricao') or 'Despesa do escritório')}"])
    if tipo == "baixa_despesa":  # 09/12: valor pago (quando difere do da despesa) e descrição do PRÓPRIO item
        return (["BAIXA", f"despesa {int(a['despesa_id'])}"] + ([reais(a["valor"])] if a.get("valor") else [])
                + _pago(a) + ([f"desc {_limpo(a['descricao'])}"] if a.get("descricao") else []))
    if tipo == "processo":
        return (["PROCESSO", f"processo {int(a['processo_id'])}", f"tipo {a['tipo_processo']}",
                 reais(a["valor"]), f"venc {_br(a['vencimento'])}"] + _pago(a)
                + [f"desc {_limpo(a.get('descricao') or TIPOS_PROCESSO[a['tipo_processo']])}"])
    if tipo == "cancelar_receita":
        return ["CANCELAR", f"receita {int(a['receita_id'])}"]
    return ["CANCELAR", f"despesa {int(a['despesa_id'])}"]


def _desc_receita(a):
    return _limpo((a.get("descricao") or "Honorários") + ("; rateio " + a["rateio"] if a.get("rateio") else ""))


def fichas(acoes, n, itens=None):
    return [f"🤖 F{n} · " + " · ".join(_linha(tipo, a)) for tipo, a in (itens or _itens(acoes))]


# ------------------------------------------------------------------ gravação direta pela API (sem esperar o robô)
class ParaORobo(Exception):
    """Não dá (ou não convém) gravar pela API: a operação vai para o robô, sem gravar nada aqui."""


def _sem_acento(t):
    import unicodedata
    t = unicodedata.normalize("NFD", t or "")
    return " ".join("".join(c for c in t if unicodedata.category(c) != "Mn").lower().split())


def _dados(r):
    d = (r or {}).get("data", r) if isinstance(r, dict) else r
    if isinstance(d, list):
        d = d[0] if d else {}
    return d if isinstance(d, dict) else {}


def _receita_de_processo(a):
    return a.get("plano_receita") == "exito" or bool(RE_DE_PROCESSO.search(norm(a.get("descricao"))))


def _conferir_parcelas(s, receitas, valor):
    """Cada parcela gravada tem de ter o valor pedido; se não tiver, acerta e confere de novo (nunca publica o
    "🧾" com valor errado)."""
    def v(r):
        return float((r.get("valores") or {}).get("valor") or 0)
    erradas = [r for r in receitas if abs(v(r) - valor) > 0.02]
    for r in erradas:
        s.ej("update_receita", receita_id=int(r["id"]), valor=valor)
    for r in erradas:
        if abs(v(_dados(s.ej("get_receita", receita_id=int(r["id"])))) - valor) > 0.02:
            raise RuntimeError(f"a parcela nº {r['id']} não ficou com {reais(valor)}")


def _receitas_com_marca(s, cliente, marca, agora):
    """A lista não traz a observação: abre as receitas do cliente cadastradas nos últimos 10 dias."""
    ini = (agora.astimezone(BRT).date() - timedelta(days=10)).isoformat()
    achadas = []
    for r in _lista(s.ej("list_receitas", id_cliente=int(cliente), data_cadastro_inicio=ini, page_size=100)):
        if r.get("status") == "C" or not r.get("id"):
            continue
        det = _dados(s.ej("get_receita", receita_id=int(r["id"])))
        if marca in (det.get("observacao") or ""):
            achadas.append(det)
    return achadas


def _gravar_cliente(s, a, ctx):
    nome = nome_cliente(a)
    alvo = _sem_acento(nome)
    achados = [p for p in _lista(s.ej("list_pessoas", nome=nome, page_size=50)) if _sem_acento(p.get("nome")) == alvo]
    if len(achados) > 1:
        raise RuntimeError(f"há {len(achados)} cadastros com esse nome no EasyJur; diga qual é o certo")
    if achados:
        ctx["cliente"] = int(achados[0]["id"])
        return f"cliente já cadastrado (nº {ctx['cliente']})"
    novo = _dados(s.ej("create_pessoa", nome=nome, fisica_juridica="F", tipos=["cliente"])).get("id")
    if not novo:
        raise RuntimeError("o cadastro do cliente não voltou com número")
    ctx["cliente"] = int(novo)
    return f"cliente cadastrado (nº {novo})"


def _gravar_receita(s, a, ctx, marca, aprovado_por, agora):
    if _receita_de_processo(a):
        raise ParaORobo("receita de processo também vai para a aba Financeiro do processo (tela)")
    cliente = ctx.get("cliente") if a.get("cliente_novo") else int(a["cliente_pessoa_id"])
    if not cliente:
        raise RuntimeError("cliente novo sem cadastro")
    ja = _receitas_com_marca(s, cliente, marca, agora)
    if not ja:
        venc = _data_iso(a["vencimento"])
        args = {"id_cliente": int(cliente), "id_advogado": ADV_EJ[a["advogado"]],
                "tipo_receita": int(PLANOS_RECEITA[a["plano_receita"]][0]), "tipo_valor": "F",
                # o EasyJur DIVIDE o valor pelas parcelas; aqui "valor" é o de CADA parcela (caso F41/F43/F46, 03/12)
                "valor": round(float(a["valor"]) * int(a.get("parcelas") or 1), 2), "data_vencimento": venc, "data_competencia": venc, "aprovado": "sim",
                "id_banco": NUBANK, "forma_pagamento": FORMA_EJ.get(a.get("forma") or ""),
                "observacao": f"{_desc_receita(a)} (lançado pelo Secretário, aprovado por "
                              f"{NOME_ADV.get(aprovado_por, aprovado_por)}) {marca}"}
        if a.get("processo_id"):
            args["id_processo"] = int(a["processo_id"])
        if int(a.get("parcelas") or 1) > 1:
            args["parcelas"] = int(a["parcelas"])
        if a.get("pago_em"):
            pago = _data_iso(a["pago_em"])
            args.update(status="P", data_pagamento=pago, data_credito=pago)
        else:
            args["status"] = "A"
        s.ej("create_receita", **{k: v for k, v in args.items() if v is not None})
        time.sleep(2)
        ja = _receitas_com_marca(s, cliente, marca, agora)
        if not ja:
            raise RuntimeError("a receita não apareceu no EasyJur depois de gravar")
    _conferir_parcelas(s, ja, float(a["valor"]))
    rid = min(int(r["id"]) for r in ja)
    ctx.setdefault("receita", rid)
    frase = f"receita nº {rid} de {reais(a['valor'])}"
    if int(a.get("parcelas") or 1) > 1:
        frase += f" em {int(a['parcelas'])} parcelas (1ª venc. {_br(a['vencimento'])[:5]})"
    return frase + (f", PAGA em {_br(a['pago_em'])[:5]}" if a.get("pago_em")
                    else f", em aberto, venc. {_br(a['vencimento'])[:5]}")


def _gravar_baixa(s, a):
    rid = int(a["receita_id"])
    r = _dados(s.ej("get_receita", receita_id=rid))
    if not r:
        raise RuntimeError(f"receita nº {rid} não encontrada")
    if r.get("status") == "P":
        return f"receita nº {rid} já constava PAGA"
    plano = r.get("tipo_receita") or r.get("plano_contas") or {}
    plano = plano.get("id") if isinstance(plano, dict) else plano
    if str(plano or "") == str(PLANO_EXITO) or RE_DE_PROCESSO.search(norm(f"{r.get('descricao')} {r.get('observacao')}")):
        raise ParaORobo("baixa de receita de processo também vai para a aba Financeiro do processo (tela)")
    if abs(float(_valor(r) or 0) - float(_estado["valor_receita"].get(rid, _valor(r) or 0))) > 0.01:
        raise RuntimeError(f"o valor da receita nº {rid} mudou desde a consulta")
    pago = _data_iso(a["pago_em"])
    s.ej("update_receita", receita_id=rid, status="P", data_pagamento=pago, data_credito=pago, aprovado="sim",
         id_banco=NUBANK, forma_pagamento=FORMA_EJ.get(a.get("forma") or ""))
    time.sleep(2)
    if _dados(s.ej("get_receita", receita_id=rid)).get("status") != "P":
        raise RuntimeError("a baixa da receita não ficou gravada")
    return f"receita nº {rid} baixada como PAGA em {_br(a['pago_em'])[:5]}"


def _cancelar_receita(s, a):
    rid = int(a["receita_id"])
    r = _dados(s.ej("get_receita", receita_id=rid))
    if not r:
        raise RuntimeError(f"receita nº {rid} não encontrada")
    if r.get("status") == "C":
        return f"receita nº {rid} já constava cancelada"
    if r.get("status") == "P":
        raise RuntimeError(f"a receita nº {rid} já está PAGA: não cancelo; confira com o advogado")
    s.ej("update_receita", receita_id=rid, status="C")
    time.sleep(2)
    if _dados(s.ej("get_receita", receita_id=rid)).get("status") != "C":
        raise RuntimeError("o cancelamento da receita não ficou gravado")
    return f"receita nº {rid} cancelada (sem apagar)"


def gravar_direto(s, itens, chave, aprovado_por, agora):
    """Grava pela API o que não precisa da tela. Devolve (frases do que foi gravado, itens que ficam com o robô).
    Qualquer falha sobe: quem chama manda TUDO ao robô (a marca "[F.. #n robo]" evita lançar duas vezes)."""
    api = [(i, tipo, a) for i, (tipo, a) in enumerate(itens, 1) if tipo in ("cliente", "receita", "baixa_receita", "cancelar_receita")]
    if any(tipo == "receita" and _receita_de_processo(a) for _, tipo, a in api):
        raise ParaORobo("receita de processo também vai para a aba Financeiro do processo (tela)")
    ctx, frases, receitas = {}, [], []
    for i, tipo, a in api:
        if tipo == "cliente":
            frases.append(_gravar_cliente(s, a, ctx))
        elif tipo == "receita":
            ctx.pop("receita", None)
            frases.append(_gravar_receita(s, a, ctx, f"[{chave} #{i} robo]", aprovado_por, agora))
            receitas.append(ctx["receita"])
        elif tipo == "cancelar_receita":
            frases.append(_cancelar_receita(s, a))
        else:
            frases.append(_gravar_baixa(s, a))
    sobra = []
    for tipo, a in itens:
        if tipo in ("cliente", "receita", "baixa_receita", "cancelar_receita"):
            continue
        if tipo == "repasse" and not a.get("receita_id"):
            if not receitas:
                raise ParaORobo("repasse sem a receita")
            a = dict(a, receita_id=receitas[0])  # "receita lançada acima" = a 1ª receita deste lançamento
        sobra.append((tipo, a))
    return frases, sobra


def disparar_robo(s, e, agora):
    """Chama o robô do EasyJur na hora (workflow_dispatch), em vez de esperar a rodada de hora em hora.
    Precisa de ROBO_DISPARO_TOKEN no servidor (token só do repositório do robô, permissão Actions)."""
    token = os.environ.get("ROBO_DISPARO_TOKEN")
    if not token:
        return False
    ultimo = e.get("robo_disparado_em")
    if ultimo and agora - ler_iso(ultimo) < ROBO_DISPARO_INTERVALO:
        return True  # já chamado há pouco: a rodada em fila pega este também
    try:  # o robô só roda se despesas.json (ramo sinal) já mostrar a pendência: grava antes de chamar
        import porteiro
        msgs = []
        for g in porteiro.GRUPOS_DESPESAS:
            msgs += (s.zaia.chamar("ler_grupo", grupoId=g, limit=100) or {}).get("mensagens", [])
        if not porteiro.gravar_despesas(msgs, agora):
            return False
    except Exception as erro:
        print(f"[financeiro] despesas.json não gravado: {type(erro).__name__}", flush=True)
        return False
    req = urllib.request.Request(
        f"https://api.github.com/repos/{ROBO_REPO}/actions/workflows/robo.yml/dispatches", method="POST",
        data=json.dumps({"ref": "main", "inputs": {"simulacao": "false"}}).encode(),
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "secretario-escritorio"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            ok = r.status == 204
    except Exception as erro:
        print(f"[financeiro] não consegui chamar o robô: {type(erro).__name__}", flush=True)
        return False
    if ok:
        e["robo_disparado_em"] = iso(agora)
    return ok


# ------------------------------------------------------------------ publicar a aprovação para o robô
def _msgs_grupo(s, limit=150):
    r = s.zaia.chamar("ler_grupo", grupoId=GRUPO, limit=limit) or {}
    return sorted(r.get("mensagens") or r.get("messages") or [], key=lambda m: m.get("createdAt") or "")


def proximo_f(s, e, agora):
    """Maior F do dia (Belém) no grupo e no que este secretário já usou, mais 1."""
    hoje = agora.astimezone(BRT).date()
    maior = e.get("fin_seq", {}).get(str(hoje), 0)
    for m in _msgs_grupo(s):
        if ler_iso(m["createdAt"]).astimezone(BRT).date() == hoje:
            for n in RE_F.findall(m.get("content") or ""):
                maior = max(maior, int(n))
    e.setdefault("fin_seq", {})
    e["fin_seq"] = {str(hoje): maior + 1}
    return maior + 1


RE_APROVADA = re.compile(r"✅\s*\*?F(\d+)\*?\s+(?:despesa|repasse|lan[cç]amento)\b[^\n]{0,40}?aprovad", re.I)
RE_LANCADA = re.compile(r"🧾\s*\*?F(\d+)\*?\s+de\s+(\d{2})/(\d{2})", re.I)
RE_LINHA = re.compile(r"^\s*🤖\s*\*?F(\d+)\*?\s*·\s*(.+?)\s*$", re.M)


def _assinatura(corpo):
    """A linha 🤖 sem o F e sem a descrição: mesma operação, mesmos números, valor e datas."""
    partes = [p.strip() for p in corpo.split("·")]
    return " · ".join(p for p in partes if not p.lower().startswith("desc "))


def aprovados_esperando(msgs, agora):
    """{assinatura: "F4 de 02/12"} das linhas 🤖 aprovadas nos últimos 7 dias que ainda não têm 🧾 (o robô vai lançar)."""
    feitas = {f"F{int(n)} de {d}/{m}" for msg in msgs for n, d, m in RE_LANCADA.findall(msg.get("content") or "")}
    saida = {}
    for msg in msgs:
        texto = msg.get("content") or ""
        if msg.get("sender") == "CONTACT" or agora - ler_iso(msg["createdAt"]) > JANELA_ABERTOS:
            continue
        aprovadas = {int(n) for n in RE_APROVADA.findall(texto)}
        dia = ler_iso(msg["createdAt"]).astimezone(BRT).strftime("%d/%m")
        for n, corpo in RE_LINHA.findall(texto):
            chave = f"F{int(n)} de {dia}"
            if int(n) in aprovadas and chave not in feitas:
                saida.setdefault(_assinatura(corpo), chave)
    return saida


_publicando = threading.Lock()      # 23/12: o aplicativo também publica; um por vez, para dois não pegarem o mesmo F


def publicar(s, acoes, aprovado_por, pedido_de, canal, e, agora, esperar_cota=False):
    with _publicando:
        return _publicar(s, acoes, aprovado_por, pedido_de, canal, e, agora, esperar_cota)


def _publicar(s, acoes, aprovado_por, pedido_de, canal, e, agora, esperar_cota=False):
    """No "sim": grava já pela API o que dá (receita, cliente novo, baixa de receita); o que precisa da tela vai ao
    robô pelo grupo Financeiro (linhas 🤖), e o robô é chamado na hora quando houver o token. Guarda para avisar."""
    # 03/12: o mesmo lançamento aprovado duas vezes (pedido repetido depois de um aviso do robô) lançaria em dobro
    esperando = aprovados_esperando(_msgs_grupo(s), agora)
    itens, repetidos = [], {}
    for tipo, a in _itens(acoes):
        ja = esperando.get(_assinatura(" · ".join(_linha(tipo, a))))
        if ja:
            repetidos.setdefault(ja, []).append(descrever(a) if tipo != "cliente" else "cadastro do cliente")
        else:
            itens.append((tipo, a))
    aviso_rep = "; ".join(f"{k} (já aprovado, esperando o robô): {len(v)} item(ns)" for k, v in repetidos.items())
    if not itens:
        return ("não mandei de novo: isso já foi aprovado e está esperando o robô ("
                + ", ".join(repetidos) + "). Eu aviso quando entrar")
    acoes = [a for a in acoes if any(a is x for _, x in itens)]
    n = proximo_f(s, e, agora)
    chave = f"F{n} de {agora.astimezone(BRT):%d/%m}"
    resumo = [f"• {descrever(a)}" for a in acoes]
    desc = next((_limpo(a["descricao"], 150) for a in acoes
                 if a["operacao"] in ("repasse", "baixa_receita", "baixa_despesa") and a.get("descricao")), "")
    if len(acoes) > 1:
        desc = ""  # 09/12: com vários itens, cada um leva a própria descrição na linha 🤖 (a geral colava em todos)
    pedido = NOME_ADV.get(pedido_de) or "comprovante enviado pelo cliente"
    quem = NOME_ADV.get(aprovado_por, aprovado_por)
    feito, sobra, motivo = [], itens, ""
    if any(tipo in ("cliente", "receita", "baixa_receita", "cancelar_receita") for tipo, _ in itens):
        try:
            feito, sobra = gravar_direto(s, itens, chave, aprovado_por, agora)
        except ParaORobo:
            feito, sobra = [], itens
        except Exception as erro:  # tudo volta para o robô; a marca impede lançar duas vezes
            if esperar_cota and type(erro).__name__ == "OrcamentoEasyJur":
                raise                  # aplicativo: sem cota, o pedido espera na fila dele e nada vai ao grupo
            motivo = str(erro)[:160] if isinstance(erro, RuntimeError) else "o EasyJur não respondeu"
            print(f"[financeiro] {chave}: gravação direta falhou ({type(erro).__name__}); vai para o robô", flush=True)
            feito, sobra = [], itens
    corpo = f"Pedido de: {pedido}\n" + "\n".join(resumo) + (f"\nDescrição: {desc}" if desc else "")
    if not sobra:
        texto = (f"✅ F{n} lançamento aprovado por {quem}\n{corpo}\n"
                 f"🧾 {chave} lançada no EasyJur pelo Secretário — " + "; ".join(feito))
        s.zaia.chamar("enviar_mensagem_grupo", assinatura="ia", grupoId=GRUPO, texto=texto)
        return "lancei agora no EasyJur: " + "; ".join(feito) + (f". Não repeti {aviso_rep}" if aviso_rep else "")
    chamado = disparar_robo(s, e, agora)
    # 18/12: a tela do EasyJur não abre no servidor (só a API); despesa, baixa de despesa, cancelamento, repasse e aba
    # do processo são lançados pela tarefa do Chrome no PC do Dr. Lucas. A mensagem não promete "alguns minutos".
    quando = ("a parte que só dá pela tela do EasyJur é lançada pela tarefa do Chrome no PC do escritório, "
              "na próxima rodada com o PC ligado")
    texto = (f"✅ F{n} lançamento aprovado por {quem} — ⏳ *AINDA NÃO LANÇADO* "
             + ("(a parte da tela) " if feito else "")
             + f"no EasyJur: {quando} e confirma aqui com 🧾 F{n}.\n{corpo}"
             + ("\nJá gravado agora pela API: " + "; ".join(feito) if feito else "")
             + "\n" + "\n".join(fichas(acoes, n, sobra)))
    s.zaia.chamar("enviar_mensagem_grupo", assinatura="ia", grupoId=GRUPO, texto=texto)
    resto = list(dict.fromkeys(descrever(a) for _, a in sobra))
    e.setdefault("fin_abertos", []).append({"chave": chave, "pedido_de": pedido_de, "canal": canal,
                                            "resumo": (resto or [descrever(a) for a in acoes])[:4],
                                            "criado": iso(agora), "avisado": False, "chamado": chamado})
    if feito:
        return (f"lancei agora no EasyJur: {'; '.join(feito)}. O resto vai pelo robô ({quando}; eu aviso quando entrar)"
                + (f". Não repeti {aviso_rep}" if aviso_rep else ""))
    return (f"mandei para o lançamento no EasyJur ({quando}; eu aviso quando entrar)"
            + (f". Não deu para gravar direto ({motivo})" if motivo else "")
            + (f". Não repeti {aviso_rep}" if aviso_rep else ""))


def _horas_do_robo(desde, agora):
    """Tempo dentro do horário do robô (7h às 23h, Belém) entre dois instantes, em passos de 10 min."""
    t, total = desde, timedelta()
    while t < agora:
        if 7 <= t.astimezone(BRT).hour < 23:
            total += min(timedelta(minutes=10), agora - t)
        t += timedelta(minutes=10)
    return total


def acompanhar(s, e, agora):
    """A cada 2 min: quando o robô confirmar (🧾), avisa quem pediu no privado; se demorar, avisa uma vez."""
    abertos = e.get("fin_abertos") or []
    if not abertos:
        return
    ultimo = _estado["acompanhado_em"]
    if ultimo and agora - ultimo < INTERVALO_ACOMPANHAR:
        return
    _estado["acompanhado_em"] = agora
    import secretario_ia as sec
    grupo = "\n".join(m.get("content") or "" for m in _msgs_grupo(s, 100) if m.get("sender") != "CONTACT")
    for ab in list(abertos):
        criado = ler_iso(ab["criado"])
        m = re.search(rf"🧾\s*\*?{re.escape(ab['chave'])}\*?[^\n]*", grupo)
        tel = sec.ADVS.get(ab["pedido_de"] or "", {}).get("tel")
        w = None if m or ab.get("reparo") else re.search(
            rf"⚠️\s*\*?{re.escape(ab['chave'])}\*?\s*[—-]?\s*n[ãa]o\s+lan[cç]ad[ao][^\n]*(?:\n[ \t]*[•\-][^\n]*)*",
            grupo, re.I)
        if w:  # 09/12 (autoaprimoramento): o lançador recusou a ficha -> diário + reparo na próxima volta do grupo
            import aprendizado
            ab["reparo"] = w.group(0)[:900]
            aprendizado.registrar(e, agora, "lancamento_recusado", "financeiro", w.group(0)[:500],
                                  "; ".join(ab["resumo"])[:500])
            aprendizado.problema_financeiro(e, agora)
        if m:
            abertos.remove(ab)
            if ab["canal"] == "privado" and tel:
                extra = m.group(0).split("—", 1)[1].strip() if "—" in m.group(0) else ""
                if "sem lancamento" in norm(m.group(0)):
                    s.enviar_interno(tel, f"{sec.MARCA} ℹ️ Este lançamento foi anulado no grupo e não vai ao EasyJur: "
                                     + "; ".join(ab["resumo"])[:300] + (f"\n_{extra[:200]}_" if extra else ""))
                else:
                    s.enviar_interno(tel, f"{sec.MARCA} ✅ Entrou no EasyJur: " + "; ".join(ab["resumo"])
                                     + (f"\n_{extra[:200]}_" if extra else ""))
            continue
        if agora - criado > JANELA_ABERTOS:
            abertos.remove(ab)
            continue
        if not ab["avisado"] and _horas_do_robo(criado, agora) > AVISO_SEM_ROBO:
            ab["avisado"] = True
            import aprendizado
            aprendizado.registrar(e, agora, "robo_nao_confirmou", "financeiro", "", "; ".join(ab["resumo"])[:500])
            aprendizado.problema_financeiro(e, agora)
            texto = (f"{sec.MARCA} ⏳ O lançamento que você aprovou ainda não entrou no EasyJur ("
                     + "; ".join(ab["resumo"])[:300] + "). O robô segue tentando; se houver erro, o Dr. Lucas é avisado.")
            if tel:
                s.enviar_interno(tel, texto)
            else:
                s.zaia.chamar("enviar_mensagem_grupo", assinatura="ia", grupoId=GRUPO, texto=texto)


# ------------------------------------------------------------------ o grupo Financeiro Escritório
def quem_no_grupo(m):
    if m.get("sender") == "CONTACT":
        n = norm(m.get("senderName"))
        return next((k for k in ("danielle", "fernanda", "lucas") if k in n), None)
    if m.get("sender") == "USER":
        r = re.match(r"^\*dra?\.?\s*(danielle|fernanda|lucas)", norm(m.get("content")))
        return r.group(1) if r else None
    return None


def sem_assinatura(t):
    return re.sub(r"^\s*\*[^*\n]{1,40}\*\s*:[ \t]*\n?", "", t or "", count=1)


def e_aviso_comprovante(m):
    # a Za.Ia grava a mensagem com a assinatura na frente ("*Annie*:\n🧾 ..."): sem tirar, nenhum aviso era
    # reconhecido (aviso do cliente de 03/12 ficou sem conferência)
    return m.get("sender") != "CONTACT" and sem_assinatura(m.get("content") or "").lstrip().startswith(
        TITULO_COMPROVANTE)


def aviso_ja_tratado(m, msgs):
    """Depois do aviso, alguma ficha/resposta do sistema já cita o mesmo cliente: não confere de novo."""
    import asaas_pagos
    titulo = sem_assinatura(m.get("content") or "").lstrip().split("\n", 1)[0]
    nome = re.sub(r"\(.*", "", titulo.split("—", 1)[-1]) if "—" in titulo else ""
    pn = asaas_pagos.primeiro_nome(nome)
    if not pn:
        return False
    depois = [x for x in msgs if (x.get("createdAt") or "") > (m.get("createdAt") or "")
              and x.get("sender") != "CONTACT" and not e_aviso_comprovante(x)]
    return any(pn in asaas_pagos._sem_acento(x.get("content")) for x in depois)


def contexto_grupo(msgs, novas, quem, e, agora, aviso=False):
    import secretario_ia as sec
    a = agora.astimezone(BRT)
    linhas = [f"Agora: {a:%d/%m/%Y %H:%M} (Belém).",
              "CANAL: grupo de WhatsApp \"Financeiro Escritório\" (os três advogados). Aqui você só trata financeiro "
              "e só propõe ações do tipo lancamento. Qualquer um dos três aprova com 'sim'.",
              ("NOVIDADE: aviso automático de COMPROVANTE DE CLIENTE (não é pedido de advogado): confira o cadastro e "
               "as receitas em aberto e proponha a baixa ou a receita. O mesmo pagamento pode chegar duas vezes (e-mail do "
               "Asaas e foto do comprovante no WhatsApp): se a conversa do grupo já tiver aviso, ficha ou baixa do mesmo "
               "cliente com o mesmo valor, ou se a parcela já estiver PAGA no EasyJur, não proponha nada de novo; "
               "responda só que é o mesmo pagamento e cite a ficha ou a receita." if aviso
               else f"Quem escreveu: {sec.ADVS[quem]['nome']} (chave '{quem}')."), ""]
    plano = e["planos"].get("grupo")
    if plano:
        linhas += ["PLANO DO GRUPO ESPERANDO O 'SIM':", sec.render_plano(plano, quem).split("\n\n👉")[0], ""]
    linhas.append("CONVERSA RECENTE NO GRUPO (antigas primeiro):")
    ids = {m.get("id") for m in novas}
    for m in [x for x in msgs if x.get("id") not in ids][-25:]:
        k = quem_no_grupo(m)
        q = ler_iso(m["createdAt"]).astimezone(BRT)
        rot = sec.ADVS[k]["nome"] if k else "SISTEMA"
        linhas.append(f"[{q:%d/%m %H:%M}] {rot}: {sec.mascarar(sem_assinatura(sec.texto_msg(m)))[:600]}")
    linhas += ["", "MENSAGENS NOVAS (responda a estas):"]
    linhas += [f"- {sec.mascarar(sem_assinatura(sec.texto_msg(m)))[:3000]}" for m in novas]
    return "\n".join(linhas)


def rodada_grupo(s, cliente, e, agora):
    """Lê o grupo Financeiro a cada volta e atende os advogados (e os avisos de comprovante de cliente)."""
    import secretario_ia as sec
    msgs = _msgs_grupo(s, 40)
    visto = e.get("visto_grupo")
    if visto is None:
        e["visto_grupo"] = e["grupo_desde"] = iso(agora)
        return
    novas = [m for m in msgs if ler_iso(m["createdAt"]) > ler_iso(visto)]
    dos_adv = [m for m in novas if quem_no_grupo(m)]
    plano = e["planos"].get("grupo")
    if plano and not dos_adv and not plano.get("revisto") and not sec.plano_vencido(plano, agora):
        # Autocorreção (09/12): "sim" já dado depois do plano que ficou sem efeito (ex.: "1. Sim / 2. sim" que o
        # código antigo não reconhecia). Confere uma vez e executa, sem a advogada precisar repetir.
        plano["revisto"] = True
        sims = [m for m in msgs if quem_no_grupo(m) and ler_iso(m["createdAt"]) > ler_iso(plano["criado"])
                and sec.so_sim(sem_assinatura(sec.texto_msg(m)))]
        if sims:
            quem = quem_no_grupo(sims[-1])
            e["planos"].pop("grupo", None)
            sec.aprendizado.resultado_aprovado(e, plano, agora)
            resposta = sec.executar_plano(s, plano.get("pedido_de") or quem, plano, e, agora, aprovado_por=quem)
            if resposta:
                s.zaia.chamar("enviar_mensagem_grupo", assinatura="ia", grupoId=GRUPO, texto=resposta[:4000])
            return
    if dos_adv:
        if agora - ler_iso(dos_adv[-1]["createdAt"]) < sec.ESPERA_RAJADA:
            return
        quem = quem_no_grupo(dos_adv[-1])
        resposta = atender_grupo(s, cliente, quem, msgs, dos_adv, e, agora)
        e["visto_grupo"] = dos_adv[-1]["createdAt"]  # só depois de atender: se falhar, tenta de novo
        if resposta:
            s.zaia.chamar("enviar_mensagem_grupo", assinatura="ia", grupoId=GRUPO, texto=resposta[:4000])
        sec.contar_pedido(e, agora)
        return
    if novas:
        e["visto_grupo"] = max(visto, novas[-1]["createdAt"])
    if reparar(s, cliente, msgs, e, agora):
        return
    # aviso de comprovante de cliente: um por vez, só quando não há plano do grupo esperando o "sim"
    feitos = e.setdefault("avisos_feitos", [])
    desde = ler_iso(e.get("grupo_desde") or visto)
    avisos = [m for m in msgs if e_aviso_comprovante(m) and m.get("id") not in feitos
              and ler_iso(m["createdAt"]) > desde]
    for m in [m for m in avisos if aviso_ja_tratado(m, msgs)]:
        feitos.append(m.get("id"))
        avisos.remove(m)
    if avisos and not e["planos"].get("grupo"):
        m = avisos[0]
        resposta = sec.conversar(s, cliente, "lucas", msgs, [m], e, agora, canal="grupo",
                                 contexto_pronto=contexto_grupo(msgs, [m], "lucas", e, agora, aviso=True))
        feitos.append(m.get("id"))
        del feitos[:-60]
        if resposta:
            s.zaia.chamar("enviar_mensagem_grupo", assinatura="ia", grupoId=GRUPO, texto=resposta[:4000])
        if e["planos"].get("grupo"):
            e["planos"]["grupo"]["pedido_de"] = None  # pedido do cliente: o aviso de "entrou" fica no grupo
        sec.contar_pedido(e, agora)


PEDIDO_REPARO = """[AVISO INTERNO DO LANÇADOR — não é mensagem de advogado]
A ficha {chave} foi aprovada, mas o lançador NÃO lançou.
Motivo do lançador:
{motivo}
O que tinha sido aprovado:
{resumo}

TAREFA (autocorreção): consulte o EasyJur e proponha de novo o MESMO pedido aprovado, corrigido conforme o motivo
(valor pago no campo 'valor' quando difere do valor da despesa; descrição própria de cada item; a despesa ou receita
certa). Não acrescente nada que o advogado não pediu. Comece dizendo, em uma linha, que a ficha anterior não entrou e
por quê. Se não for possível corrigir com segurança, NÃO proponha: explique em tópicos o que falta e como o advogado
deve pedir. Depois, registre com registrar_licao uma regra geral para não repetir o erro."""


def reparar(s, cliente, msgs, e, agora):
    """09/12 (autoaprimoramento): ficha recusada pelo lançador -> fecha a antiga e propõe a corrigida para o 'sim'."""
    import secretario_ia as sec
    if e["planos"].get("grupo"):
        return False
    ab = next((x for x in e.get("fin_abertos") or [] if x.get("reparo") and not x.get("reparo_feito")), None)
    if not ab:
        return False
    ab["reparo_feito"] = True
    quem = ab.get("pedido_de") if ab.get("pedido_de") in sec.ADVS else "lucas"
    s.zaia.chamar("enviar_mensagem_grupo", assinatura="ia", grupoId=GRUPO,
                  texto=f"🧾 {ab['chave']} — sem lançamento: o lançador recusou a ficha.\n"
                        "• Nada foi gravado no EasyJur.\n• Corrijo e proponho de novo logo abaixo.")
    m = {"id": f"reparo-{ab['chave']}", "sender": "AGENT", "createdAt": iso(agora),
         "content": PEDIDO_REPARO.format(chave=ab["chave"], motivo=ab["reparo"], resumo="\n".join(ab["resumo"]))}
    resposta = sec.conversar(s, cliente, quem, msgs, [m], e, agora, canal="grupo",
                             contexto_pronto=contexto_grupo(msgs, [m], quem, e, agora))
    if resposta:
        s.zaia.chamar("enviar_mensagem_grupo", assinatura="ia", grupoId=GRUPO, texto=resposta[:4000])
    if e["planos"].get("grupo"):
        e["planos"]["grupo"]["pedido_de"] = ab.get("pedido_de")
    return True


def atender_grupo(s, cliente, quem, msgs, novas, e, agora):
    import secretario_ia as sec
    texto = "\n".join(sem_assinatura(sec.texto_msg(m)) for m in novas)
    plano = e["planos"].get("grupo")
    if plano and sec.plano_vencido(plano, agora):
        e["planos"].pop("grupo", None)
        plano = None
    if plano and sec.so_sim(texto):
        e["planos"].pop("grupo", None)
        sec.aprendizado.resultado_aprovado(e, plano, agora)
        return sec.executar_plano(s, plano.get("pedido_de") or quem, plano, e, agora, aprovado_por=quem)
    if plano and sec.so_nao(texto):
        e["planos"].pop("grupo", None)
        sec.recusado(e, plano, agora)
        return f"{sec.MARCA} Combinado, não lancei nada."
    if not plano and sec.so_sim(texto) and len(texto) <= 12:
        return None
    if all(sec.ruido(m) for m in novas):
        return None  # "ótimo", "obrigada", figurinha: cortesia solta não ganha resposta (caso de 09/12, 8h51)
    return sec.conversar(s, cliente, quem, msgs, novas, e, agora, canal="grupo",
                         contexto_pronto=contexto_grupo(msgs, novas, quem, e, agora))
