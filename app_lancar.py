"""Aplicativo do advogado (23/12/2026): baixas, receitas e despesas pedidas na aba Financeiro. Sem IA.

O aplicativo só grava o pedido em app_lancamentos; a regra do banco garante que cada um dá baixa só no que está na lista dele,
cria receita só em nome próprio, e que despesa é só do gestor. Aqui, numa linha própria do plantão, a cada 10 s:
1. confere o lançamento no EasyJur como ele está agora (já pago, cancelado ou com outro valor: não lança e diz por quê);
2. usa o mesmo caminho do Secretário (financeiro_ia.publicar): receita entra na hora pela API; repasse, despesa e honorário de
   êxito vão ao robô, que grava pela tela. Tudo fica registrado no grupo Financeiro, como já era;
3. acompanha a confirmação do robô e mostra na tela.
Travas: o valor da baixa vem da lista do servidor, nunca do aparelho; um pedido é reservado antes de executar; sem cota no
EasyJur ele espera e tenta de novo; depois de começar a gravar, NUNCA repete sozinho: na dúvida diz "nao_confirmado".
Repositório PÚBLICO: o log leva só contagens e situações.
"""
import os
import re
import threading
import time
import urllib.parse
from datetime import datetime, timedelta, timezone

INTERVALO_S = 10
SEM_COTA, TROPECO = timedelta(minutes=30), timedelta(minutes=5)
DESISTE_TROPECO = timedelta(hours=12)       # EasyJur fora do ar; sem cota espera até 30 dias
DESISTE_COTA = timedelta(days=30)
PRESO, ROBO_MAX = timedelta(minutes=10), timedelta(days=7)
VER_ROBO = timedelta(minutes=2)
LISTAS = {"baixa_receita": ("financeiro", ("parcelas",)), "baixa_repasse": ("financeiro", ("receber", "fazer")), "baixa_despesa": ("despesa", ())}
ESPERA_COTA = "Está guardado. Entra sozinho quando a cota do EasyJur renovar."
_estado = {"thread": None, "robo": None, "e": {}}


class Recusa(Exception):
    """Não dá para lançar; a frase vai para a pessoa."""


def _log(msg):
    print(f"[app-lancar] {msg}", flush=True)


def _agora():
    return datetime.now(timezone.utc)


def _iso(t):
    return t.astimezone(timezone.utc).isoformat()


def _mudar(banco, o, de, para, motivo=None, **mais):
    r = banco._req("PATCH", f"app_lancamentos?id=eq.{o['id']}&situacao=eq.{de}",
                   dict({"situacao": para, "motivo": motivo, "atualizado_em": _iso(_agora())}, **mais),
                   {"Prefer": "return=representation"})
    return bool(r)


def sem_cota(erro):
    return type(erro).__name__ == "OrcamentoEasyJur" or "limite de consultas" in str(erro)


def _item(banco, o):
    """O lançamento como está na lista do servidor. O valor da baixa sai daqui."""
    tipo, listas = LISTAS[o["operacao"]]
    if tipo == "despesa":
        r = banco._req("GET", f"app_itens?select=dados&tipo=eq.despesa&chave=eq.{o['alvo']}") or []
        return r[0]["dados"] if r else None
    linhas = banco._req("GET", "app_itens?select=advogado,dados&tipo=eq.financeiro") or []
    linhas.sort(key=lambda l: l["advogado"] != o["advogado"])
    return next((i for l in linhas for k in listas for i in l["dados"].get(k) or [] if str(i.get("id")) == o["alvo"]), None)


def _pessoa(s, fin, nome):
    """Número do cadastro de quem tem exatamente este nome, ou None. Dois cadastros iguais: para e pergunta."""
    certos = [p for p in fin._lista(s.ej("list_pessoas", nome=nome, page_size=50)) if fin._sem_acento(p.get("nome")) == fin._sem_acento(nome)]
    if len(certos) > 1:
        raise Recusa(f"Há {len(certos)} cadastros com este nome no EasyJur. Peça ao Secretário, que pergunta qual é o certo.")
    return int(certos[0]["id"]) if certos else None


def montar(banco, s, fin, o):
    """O pedido no formato do financeiro_ia, já conferido no EasyJur. Devolve (ação, frase se já estava feito)."""
    op = o["operacao"]
    pago = {"pago_em": o["pago_em"], "forma": o["forma"]} if o.get("pago_em") else {}
    if op in LISTAS:
        i = _item(banco, o)
        if not i:
            raise Recusa("Este lançamento já saiu da sua lista. Nada foi feito.")
        receita = op == "baixa_receita"
        r = fin._dados(s.ej("get_receita", receita_id=int(o["alvo"])) if receita else s.ej("get_despesa", despesa_id=int(o["alvo"])))
        st = str(r.get("status") or "").lower()
        if not r or st.startswith("c"):
            raise Recusa("Este lançamento foi cancelado no EasyJur. Nada foi feito.")
        if st.startswith("p"):
            return None, "Já constava como pago no EasyJur."
        agora = fin._valor(r)
        if agora is None or abs(agora - float(i["valor"])) > 0.01:
            raise Recusa("O valor mudou no EasyJur desde a última leitura. Confira lá antes de dar baixa.")
        fin.anotar_ids({"id": int(o["alvo"])})
        if receita:
            fin._estado["valor_receita"][int(o["alvo"])] = agora
            return dict(pago, operacao="baixa_receita", receita_id=int(o["alvo"]), valor=agora, cliente_nome_completo=i.get("cliente") or ""), None
        para = i.get("para") or i.get("favorecido") or ""
        return dict(pago, operacao="baixa_despesa", despesa_id=int(o["alvo"]), valor=agora, favorecido_nome=para,
                    descricao=("Repasse" + (f" a {para}" if para else "") + (f", cliente {i['cliente']}" if i.get("cliente") else "")) if op == "baixa_repasse" else i.get("descricao") or "Despesa do escritório"), None
    nome = " ".join(str(o["nome"]).split())
    num = _pessoa(s, fin, nome)
    if num:
        fin.anotar_ids({"id": num})
    if op == "receita":
        a = dict(pago, operacao="receita", advogado=o["advogado"], valor=float(o["valor"]), vencimento=o["vencimento"], parcelas=int(o["parcelas"] or 1),
                 plano_receita=o["plano"], descricao=o["descricao"] or "Honorários", rateio=o["rateio"] or "", cliente_nome_completo=nome)
        a.update({"cliente_pessoa_id": num} if num else {"cliente_novo": True})
        return a, None
    a = dict(pago, operacao="despesa_nova", advogado=o["advogado"], valor=float(o["valor"]), vencimento=o["vencimento"],
             plano_despesa=o["plano"], descricao=o["descricao"] or "Despesa do escritório", favorecido_nome=nome)
    a.update({"favorecido_id": num} if num else {"favorecido_novo": True})
    return a, None


def executar(banco, s, o, agora):
    """Um pedido já reservado ('fazendo'). Devolve a situação final."""
    import financeiro_ia as fin
    idade = agora - fin.ler_iso(o["criado_em"])

    def fim(situacao, motivo=None, **mais):
        _mudar(banco, o, "fazendo", situacao, motivo, **mais)
        return situacao

    def depois(erro):
        cota = sem_cota(erro)
        if idade > (DESISTE_COTA if cota else DESISTE_TROPECO):
            return fim("recusado", "O EasyJur não respondeu a tempo e nada foi lançado. Faça o pedido de novo.")
        return fim("esperando", ESPERA_COTA if cota else "O EasyJur não respondeu. Tento de novo sozinho.",
                   tentar_em=_iso(agora + (SEM_COTA if cota else TROPECO)))
    pausa = getattr(s.d, "ESTADO_EJ", {}).get("pausado_ate")
    if pausa and agora < pausa:
        return depois(getattr(s.d, "OrcamentoEasyJur", RuntimeError)("limite de consultas"))
    try:       # até aqui nada foi gravado: qualquer falha pode esperar
        a, pronto = montar(banco, s, fin, o)
        if pronto:
            return fim("feito", pronto)
        fin._estado["agora"] = agora
        fin.validar(a)
    except Recusa as r:
        return fim("recusado", str(r))
    except ValueError as erro:
        return fim("recusado", (str(erro)[:1].upper() + str(erro)[1:])[:300])
    except Exception as erro:  # noqa: BLE001
        _log(f"conferência falhou: {type(erro).__name__}")
        return depois(erro)
    e, s.gravou = _estado["e"], False
    antes = len(e.get("fin_abertos") or [])
    try:
        frase = fin.publicar(s, [a], o["advogado"], o["advogado"], "aplicativo", e, agora, esperar_cota=True)
    except Exception as erro:  # noqa: BLE001
        _log(f"lançamento com erro: {type(erro).__name__}")
        if sem_cota(erro) and not s.gravou:
            return depois(erro)
        return fim("nao_confirmado", "Não consegui confirmar se entrou. Confira no EasyJur antes de lançar de novo.")
    abertos = e.get("fin_abertos") or []
    if len(abertos) > antes:
        chave = abertos.pop()["chave"]             # quem acompanha é esta tela, não o WhatsApp
        return fim("robo", "Confirmado por você. O robô grava pela tela do EasyJur.", ficha=chave)
    repetido = re.search(r"F\d+ de \d\d/\d\d", frase) if frase.startswith("não mandei") else None
    if repetido:
        return fim("robo", "Já tinha sido aprovado e está com o robô.", ficha=repetido.group())
    return fim("feito", "Gravado no EasyJur.")


def acompanhar(banco, s, agora):
    """O robô confirma no grupo Financeiro com "🧾 F3 de 04/01"; aqui isso vira "feito" na tela."""
    import financeiro_ia as fin
    presos = banco._req("GET", "app_lancamentos?select=*&situacao=eq.fazendo&atualizado_em=lt." + urllib.parse.quote(_iso(agora - PRESO))) or []
    for o in presos:       # o plantão caiu no meio: não dá para saber se gravou
        _mudar(banco, o, "fazendo", "nao_confirmado", "O servidor reiniciou no meio. Confira no EasyJur antes de lançar de novo.")
    if _estado["robo"] and agora - _estado["robo"] < VER_ROBO:
        return
    _estado["robo"] = agora
    com_robo = banco._req("GET", "app_lancamentos?select=*&situacao=eq.robo") or []
    if not com_robo:
        return
    grupo = "\n".join(m.get("content") or "" for m in fin._msgs_grupo(s) if m.get("sender") != "CONTACT")
    for o in com_robo:
        m = re.search(rf"🧾\s*\*?{re.escape(o['ficha'] or '-')}\*?[^\n]*", grupo)
        if m and "sem lancamento" in fin.norm(m.group()):
            _mudar(banco, o, "robo", "recusado", "O lançamento foi anulado no grupo Financeiro.")
        elif m:
            _mudar(banco, o, "robo", "feito", "Gravado no EasyJur.")
        elif agora - fin.ler_iso(o["atualizado_em"]) > ROBO_MAX:
            _mudar(banco, o, "robo", "nao_confirmado", "O robô não confirmou em 7 dias. Confira no EasyJur.")


def rodada(banco, s, agora=None):
    agora = agora or _agora()
    if not banco.disponivel():
        return []
    feitos = []
    for o in banco._req("GET", "app_lancamentos?select=*&or=(situacao.eq.pendente,and(situacao.eq.esperando,tentar_em.lt."
                        + urllib.parse.quote(_iso(agora)) + "))&order=criado_em.asc&limit=10") or []:
        if _mudar(banco, o, o["situacao"], "fazendo"):
            feitos.append(executar(banco, s, o, agora))
    acompanhar(banco, s, agora)
    if feitos:
        _log("pedidos: " + ", ".join(feitos))
    return feitos


def sistemas(d):
    import secretario_ia

    class S(secretario_ia.Sistemas):
        gravou = False

        def ej(self, ferramenta, **args):
            r = super().ej(ferramenta, **args)
            if ferramenta == "create_receita":     # só isto não pode se repetir: baixa e cadastro se conferem sozinhos
                self.gravou = True
            return r
    return S(d)


def _laco(d):
    import banco
    s = sistemas(d)
    _log(f"no ar, a cada {INTERVALO_S} s")
    while True:
        try:
            rodada(banco, s)
        except Exception as erro:  # noqa: BLE001 — a linha não pode morrer
            _log(f"volta falhou: {type(erro).__name__}: {str(erro)[:120]}")
        time.sleep(INTERVALO_S)


def iniciar(d):
    if getattr(d, "DRY_RUN", False) or os.environ.get("APP_LANCAR", "1") == "0":
        return None
    if _estado["thread"] and _estado["thread"].is_alive():
        return _estado["thread"]
    t = threading.Thread(target=_laco, args=(d,), name="app_lancar", daemon=True)
    t.start()
    _estado["thread"] = t
    return t
