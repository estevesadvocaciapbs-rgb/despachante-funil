"""Testes do fechador nas outras áreas (previdenciário e cível, D50 de 02/12; tributário, família e criminal, 04/12), sem chamar a API nem a Za.Ia.
Dados fictícios. Rodar: python teste_fechador_areas.py"""
import json
import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

os.environ.setdefault("ZAIA_TOKEN", "x")
os.environ.setdefault("EASYJUR_TOKEN", "x")
os.environ["ANTHROPIC_API_KEY"], os.environ["CRITERIOS_TRIAGEM"] = "teste", "CRITÉRIOS FICTÍCIOS"
os.environ.pop("FECHADOR_AREAS", None)
import analista  # noqa: E402
import despachante as d  # noqa: E402
import fechador as f  # noqa: E402
import fechador_areas as FA  # noqa: E402

TEL = "5594900005678"
T0 = datetime(2026, 12, 7, 13, 0, tzinfo=timezone.utc)  # segunda, 10h BRT
erros = []


def ok(cond, msg):
    if not cond:
        erros.append(msg)
        print("FALHOU:", msg)


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%S.000Z")


class Mundo:
    def __init__(self):
        self.agora = T0
        self.conv = {TEL: [], d.DANIELLE["tel"]: [], d.LUCAS["tel"]: []}
        self.env, self.grupo, self.etiquetas = [], [], set()

    def msg(self, tel, sender, content, seg=0):
        self.conv.setdefault(tel, []).append({"sender": sender, "content": content, "contentType": "TEXT",
                                              "createdAt": iso(self.agora + timedelta(seconds=seg))})

    def chamar(self, fn, **k):
        self.env.append((fn, k))
        if fn == "enviar_mensagem":
            txt = k["texto"] if k["assinatura"] in ("usuario", "nenhuma") else "*Annie*:\n" + k["texto"]
            self.msg(k["numero"], "AGENT" if k["assinatura"] == "ia" else "USER", txt, seg=1)
        elif fn == "enviar_mensagem_grupo":
            self.grupo.append({"sender": "AGENT", "content": k["texto"], "createdAt": iso(self.agora)})
        elif fn == "adicionar_etiqueta_contato":
            self.etiquetas.add(k["etiquetaId"])
        elif fn == "remover_etiqueta_contato":
            self.etiquetas.discard(k["etiquetaId"])
        return {}


class Conversas:
    def __init__(self, w):
        self.w = w

    def de(self, tel):
        labels = [{"id": e, "name": "🤖 FECHAMENTO"} for e in self.w.etiquetas]
        return ({"id": "c-" + tel, "contact": {"id": "k1", "name": "Joana Teste", "labels": labels}},
                sorted(self.w.conv.get(tel, []), key=lambda m: m["createdAt"]))


class Cliente:
    def __init__(self, campos):
        self.campos, self.intencao = {c: "" for c in campos}, "responde"
        self.messages = SimpleNamespace(create=self.create)
        self.parecer = {"decisao": "ACAO_JUDICIAL", "nota": 6, "prova": 2, "solidez": 2, "valor": 1, "risco": 1,
                        "teses": ["perícia social favorável"], "ponto_fragil": "renda no limite",
                        "documentos_tem": "laudos", "documentos_faltam": "CadÚnico", "perguntas_faltantes": [],
                        "recomendacao": "Fechar pelo chat.", "mensagem_ao_cliente": ""}
        self.schemas, self.sistemas = [], []

    def create(self, **k):
        esq = k["output_config"]["format"]["schema"]
        self.schemas.append(esq)
        self.sistemas.append(k["system"][0]["text"])
        props = esq["properties"]
        if "intencao" in props:
            r = {**{c: "" for c in props if c not in ("intencao", "pergunta_do_cliente", "resumo_para_cliente")},
                 **self.campos, "intencao": self.intencao, "pergunta_do_cliente": "",
                 "resumo_para_cliente": "Você pediu o benefício e o INSS negou."}
            r = {c: r.get(c, "") for c in props}
        elif "fundamento" in props:
            r = {"fundamento": "o INSS negou mesmo com os laudos", "prova_chave": "os laudos e a carta do INSS",
                 "objetivo": "conseguir o benefício"}
        else:
            r = self.parecer
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(r))])


def novo(area_txt, area, campos=None):
    global w, conv, cli, LEAD
    w, cli = Mundo(), Cliente(FA.AREAS[area]["campos"])
    cli.campos.update(campos or {})
    conv = Conversas(w)
    LEAD = {"nome": "Joana Teste", "tel": TEL, "quando": T0, "texto": f"🆕 NOVA OPORTUNIDADE\nÁREA: {area_txt}\nx"}
    f._estado.update(falhas={}, devolvidos=set(), iniciados=set(), eventos=[], erros=0, privados={},
                     motivados=set(), feitos={}, segurados=set())
    w.msg(TEL, "CONTACT", "Oi, preciso de ajuda", seg=-600)
    w.msg(TEL, "AGENT", "*Annie*:\nobrigada", seg=-300)


def rodada(minutos=0, privados=None):
    w.agora += timedelta(minutes=minutos)
    f.rodada(w, conv, [LEAD], {"mensagens": w.grupo}, w.agora, {}, d, privados=privados, cliente=cli)


def ultima(tel=TEL):
    return w.conv[tel][-1]["content"] if w.conv[tel] else ""


def lead_diz(txt, **campos):
    cli.campos.update(campos)
    w.msg(TEL, "CONTACT", txt, seg=5)


# 1. trava: sem honorários, sem data de entrada no ar e sem critérios, a área não entra no fechador
ok(FA.NO_AR["previdenciario"] and FA.NO_AR["civel"], "data de entrada das duas áreas (03/12, 17h)")
FA.NO_AR["previdenciario"] = FA.NO_AR["civel"] = None  # o teste parte das áreas desligadas e liga uma a uma
NO_AR_TRIB, FA.NO_AR["tributario"] = FA.NO_AR["tributario"], None
LEAD = {"nome": "x", "tel": TEL, "quando": T0, "texto": "🆕 NOVA OPORTUNIDADE\nÁREA: Previdenciário — BPC/LOAS\nx"}
ok(not f.cuida(LEAD, d), "previdenciário entrou sem estar ligado")
ok(f.ligadas() == {"trabalhista"}, "áreas ligadas por padrão: " + str(f.ligadas()))
ok(FA.condicoes("previdenciario").startswith("Você não paga nada") and "30% dos atrasados" in FA.condicoes("previdenciario")
   and "13º" in FA.honorarios("previdenciario"), "honorários prev: " + FA.condicoes("previdenciario"))
ok("aumentar por mês" in FA.honorarios("previdenciario", tese="revisao"), "revisão sem base própria")
ok("não paga nada" not in FA.condicoes("civel") and "antes do contrato" in FA.condicoes("civel"), "honorários cível")
ok("30% no êxito sem entrada" in FA.ADVOGADO_ESCOLHE["civel"] and "previdenciario" not in FA.ADVOGADO_ESCOLHE,
   "escolha do advogado no cível")
FA.HONORARIOS["previdenciario"] = "Os honorários são de TESTE, só se tiver resultado."
FA.NO_AR["previdenciario"] = T0 - timedelta(hours=1)
ok(not f.cuida(LEAD, d), "entrou sem o segredo CRITERIOS_PREVIDENCIARIO")
os.environ["CRITERIOS_PREVIDENCIARIO"] = "CRITÉRIOS PREV FICTÍCIOS"
ok(f.cuida(LEAD, d), "não entrou com tudo pronto")
ok(not f.cuida(dict(LEAD, quando=T0 - timedelta(hours=2)), d), "pegou briefing de antes de ligar")
os.environ["FECHADOR_AREAS"] = "trabalhista"
ok(not f.cuida(LEAD, d), "FECHADOR_AREAS não desligou a área")
os.environ.pop("FECHADOR_AREAS")
ok(not f.cuida(dict(LEAD, texto="ÁREA: Cível — Consumidor"), d), "cível entrou sem estar ligado")

# 2. teses pelo briefing
sa = d.sem_acento
ok(FA.tese_do(sa("área: previdenciário — bpc/loas"), "previdenciario") == "bpc", "tese bpc")
ok(FA.tese_do(sa("área: previdenciário — aposentadoria rural"), "previdenciario") == "rural", "tese rural")
ok(FA.tese_do(sa("área: previdenciário — salário-maternidade"), "previdenciario") == "salario_maternidade", "tese sm")
ok(FA.tese_do(sa("área: cível — revisão contratual (juros abusivos)"), "civel") == "juros", "tese juros")
ok(FA.tese_do(sa("área: consumidor — cartão de crédito consignado rmc"), "civel") == "rmc", "tese rmc")
ok(FA.tese_do(sa("área: tributário — multa da receita federal"), "civel") == "tributario", "tese tributário")
ok(FA.tese_do(sa("área: cível — nome negativado no serasa"), "civel") == "negativacao", "tese negativação")

# 3. previdenciário (BPC) pelo chat: perguntas da área, parecer ao grupo, OK → proposta da Dra. Danielle
novo("Previdenciário — BPC/LOAS", "previdenciario")
rodada(3)
ok(f.INTRO_BASICAS in ultima() and "como está esse benefício" in ultima(), "1ª básica prev errada: " + ultima())
lead_diz("foi negado", situacao_inss="negado")
rodada(2)
ok("quando foi isso" in ultima(), "2ª básica prev errada: " + ultima())
lead_diz("em 03/2026", data_evento="03/2026", contribuicao="nunca contribuiu")
rodada(2)
ok("Quantas pessoas moram com você" in ultima(), "pergunta de provas do BPC: " + ultima())
lead_diz("moro com 3, renda 800", provas="laudos e CadÚnico", renda_casa="4 pessoas, 800")
rodada(2)
ok(f.ESCOLHA in ultima() and "benefício na Justiça ou no INSS" in ultima(), "escolha prev: " + ultima())
lead_diz("1")
rodada(2)
ok(f.INTRO in ultima() and "Quantos anos" in ultima(), "coleta prev: " + ultima())
cli.campos.update(idade="40", extra="mais de 2 anos", impacto="aperto", objetivo="conceder", outro_advogado="nao",
                  urgencia="nao")
lead_diz("40, laudo diz mais de 2 anos, sem advogado")
rodada(2)
ok(f.RECAP in ultima() and "a Dra. Danielle analisa" in ultima(), "recapitulação prev: " + ultima())
lead_diz("está certo")
rodada(2)
ok(w.grupo and "Previdenciário · bpc" in w.grupo[-1]["content"], "parecer prev sem área no grupo")
ok("assinada pela Dra. Danielle Esteves" in w.grupo[-1]["content"], "OK do parecer prev sem a advogada")
ok(any("CRITÉRIOS PREV FICTÍCIOS" in s for s in cli.sistemas), "analista sem os critérios do previdenciário")
ok(any("PEDIDO_ADMINISTRATIVO" in json.dumps(s) for s in cli.schemas), "prev sem a decisão de pedido no INSS")
ok(f.ENTREGUE in ultima() and "a Dra. Danielle" in ultima(), "aviso de entrega prev: " + ultima())
w.grupo.append({"sender": "USER", "content": "OK 5678", "createdAt": iso(w.agora + timedelta(seconds=30))})
rodada(1, privados={})
ok(ultima().startswith(f.ASSINA_DANI) and "Os honorários são de TESTE" in ultima(), "proposta prev: " + ultima())

# 4. previdenciário sem pedido no INSS: nota 9 não sai sozinha (alerta de pedido administrativo)
alertas = FA.filtros_prev({"situacao_inss": "vai_pedir"}, "bpc", T0)
ok(any("Tema 350" in a for a in alertas) and not f.automatico({"decisao": "ACAO_JUDICIAL", "nota": 9}, alertas),
   "vai_pedir deixou a proposta sair sozinha")
ok(any("Tema 629" in a for a in FA.filtros_prev({"provas": "nenhuma"}, "rural", T0)), "rural sem documento sem alerta")
ok(f.automatico({"decisao": "ACAO_JUDICIAL", "nota": 8}, FA.filtros_prev({"situacao_inss": "negado"}, "bpc", T0)),
   "caso limpo de prev não sairia sozinho")

# 5. cível: proposta automática assinada pela Annie com honorários da área; tributário nunca sai sozinho
FA.HONORARIOS["civel"] = "Os honorários do cível são de TESTE."
FA.NO_AR["civel"] = T0 - timedelta(hours=1)
os.environ["CRITERIOS_CIVEL"] = "CRITÉRIOS CÍVEL FICTÍCIOS"
TUDO_CIVEL = {k: "x" for k in FA.CAMPOS_CIVEL}
TUDO_CIVEL.update(outro_advogado="nao", urgencia="nao", data_fato="10/2026", reconhece="nao", recebeu_dinheiro="nao",
                  outras_negativacoes="nao", nome_completo="", cpf="", estado_civil="", profissao="", endereco="",
                  email="")
novo("Cível — descontos de empréstimo que não fiz", "civel", TUDO_CIVEL)
cli.parecer = dict(cli.parecer, nota=8)
rodada(3)
ok(f.ESCOLHA in ultima() and "base para uma ação" in ultima(), "escolha cível: " + ultima())
lead_diz("1")
rodada(2)
ok(f.RECAP in ultima() and "o Dr. Lucas analisa" in ultima(), "recapitulação cível: " + ultima())
lead_diz("isso")
rodada(2)
ok(f.PROPOSTA in ultima() and "Os honorários do cível são de TESTE" in ultima() and ultima().startswith("*Annie*"),
   "proposta automática cível: " + ultima())
ok("não paga nada" not in ultima(), "cível prometeu que não paga nada para começar: " + ultima())
ok(any(k.get("numero") == d.LUCAS["tel"] and f.MARCA_MOTIVO in k.get("texto", "") and "Cível · descontos" in k["texto"]
       for fn, k in w.env), "motivo cível ao Dr. Lucas")
cli.intencao = "valor"
lead_diz("faz desconto?")
rodada(2)
ok("o Dr. Lucas conversa direto" in ultima(), "valor no cível não foi ao Dr. Lucas: " + ultima())
ok(any(k.get("numero") == d.LUCAS["tel"] and "valor ou desconto" in k.get("texto", "") and "o senhor" in k["texto"]
       for fn, k in w.env), "aviso de valor ao Dr. Lucas")

# 5b. cível aceito: o kit não sai sozinho; a ficha vai ao Dr. Lucas com as formas de honorários e o pedido fica
# guardado para o secretário gerar o contrato depois que ele escolher
import tempfile  # noqa: E402
import escolha_honorarios  # noqa: E402
os.environ["ESTADO_DIR"] = tempfile.mkdtemp()
novo("Cível — descontos de empréstimo que não fiz", "civel", TUDO_CIVEL)
cli.parecer = dict(cli.parecer, nota=8)
rodada(3)
lead_diz("1")
rodada(2)
lead_diz("isso")
rodada(2)
cli.intencao = "aceitou"
lead_diz("pode fazer")
rodada(2)
cli.intencao = "responde"
lead_diz("Joana Teste, solteira, vendedora, Rua A 1 CEP 68500-000", nome_completo="Joana Teste da Silva",
         estado_civil="solteira", profissao="vendedora", endereco="Rua A 1, CEP 68500-000", email="não tem")
rodada(2)
ok(f.PREPARANDO in ultima() and "confirma com você os honorários" in ultima() and "zapsign" not in ultima().lower(),
   "dados do cível: " + ultima())
ficha = next((k["texto"] for fn, k in reversed(w.env) if k.get("numero") == d.LUCAS["tel"]
              and "CONTRATO PARA GERAR" in k.get("texto", "")), "")
pend = escolha_honorarios.ler(w.agora)
ok(len(pend) == 1 and list(pend)[0] in ficha and "(4) outra forma" in ficha and "secretário" in ficha
   and list(pend.values())[0]["campos"]["NOME_COMPLETO"] == "Joana Teste da Silva", "ficha do cível: " + ficha)

FA.NO_AR["tributario"] = NO_AR_TRIB
# tributário de antes de FA.NO_AR["tributario"] (briefing de 03/12): continua no cível, nunca sai sozinho
LEAD_T = {"nome": "x", "tel": TEL, "quando": FA.NO_AR["tributario"] - timedelta(hours=1),
          "texto": "🆕 NOVA OPORTUNIDADE\nÁREA: Tributário — multa da Receita Federal\nx"}
ok(f.area_do(LEAD_T, d) == "civel", "tributário antigo trocou de área")
ok(f.area_do(dict(LEAD_T, quando=FA.NO_AR["tributario"]), d) == "tributario", "tributário novo ficou no cível")
novo("Tributário — multa da Receita Federal", "civel", TUDO_CIVEL)
LEAD["quando"] = LEAD_T["quando"]
FA.NO_AR["civel"] = LEAD["quando"] - timedelta(hours=1)
cli.parecer = dict(cli.parecer, nota=10)
rodada(3)
lead_diz("1")
rodada(2)
lead_diz("isso")
rodada(2)
ok(w.grupo and f.MARCA_PARECER in w.grupo[-1]["content"] and "tributário" in w.grupo[-1]["content"],
   "tributário saiu sozinho")
ok("pelo Dr. Lucas" in w.grupo[-1]["content"], "OK do tributário sem o Dr. Lucas")
w.grupo.append({"sender": "USER", "content": "NAO 5678", "createdAt": iso(w.agora + timedelta(seconds=30))})
rodada(1, privados={})
ok(ultima().startswith("*Dr. Lucas Seoane*:") and f.DESCARTE in ultima() and "trabalhista" not in ultima() and "Obrigado pela" in ultima(),
   "descarte cível: " + ultima())
FA.NO_AR["civel"] = T0 - timedelta(hours=1)
ok(any("Súmula 385" in a for a in FA.filtros_civel({"outras_negativacoes": "sim"}, "negativacao", T0)),
   "negativação anterior sem alerta")
ok(any("REUNIAO" in a for a in FA.filtros_civel({"recebeu_dinheiro": "sim"}, "rmc", T0)), "RMC com TED sem alerta")
ok(any("REUNIAO" in a for a in FA.filtros_civel({"recebeu_dinheiro": "sim"}, "descontos", T0)), "descontos com dinheiro creditado sem alerta")
ok(any("em análise" in a for a in FA.filtros_prev({"situacao_inss": "em_analise"}, "incapacidade", T0)), "incapacidade em análise no INSS sem alerta")
ok(not any("em análise" in a for a in FA.filtros_prev({"situacao_inss": "em_analise"}, "bpc", T0)), "alerta de análise fora da incapacidade")

# 6. TESTE FECHADOR com área e textos sem travessão nem dois-pontos nas perguntas
ok("ÁREA: Previdenciário — bpc" in f.texto_do_teste("previdenciario bpc"), "teste prev")
ok("ÁREA: Cível — juros" in f.texto_do_teste("CIVEL juros"), "teste cível")
ok("ÁREA: Trabalhista — assedio" in f.texto_do_teste("assedio"), "teste trabalhista mudou")
for area, c in FA.AREAS.items():
    textos = [p for _, p in c["perguntas"] if p] + [x for t in c["teses"] for x in t[2:] if x]
    textos += list(c["respostas"].values()) + [c["base"], c["descarte"]]
    for t in textos:
        ok("—" not in t and "–" not in t, f"travessão em {area}: {t[:60]}")
    ok(len({k for k, _ in c["perguntas"]}) == len(c["perguntas"]), f"pergunta repetida em {area}")
ok(list(analista.ESQUEMA["properties"]["decisao"]["enum"]) == list(analista.DECISOES), "esquema trabalhista mudou")

# 7. tese principal e secundárias gravadas no começo (arquivo comum com a lista de documentos, 03/12)
import sys as _sys  # noqa: E402
gravadas = {}
_sys.modules["lista_documentos"] = SimpleNamespace(
    gravar_teses=lambda tel, area, p, sec, origem, agora: gravadas.update({tel: (area, p, list(sec), origem)}),
    teses_marcadas=lambda texto: ("gestante", ["verbas_rescisorias"]) if "TESES DO CASO" in (texto or "") else ("", []))
p, sec = f.teses_do_caso("ÁREA: Trabalhista — Assédio\ntambém fazia hora extra sem receber", d, "trabalhista")
ok(p == "assedio_moral" and "horas_extras_jornada" in sec, f"teses trabalhistas: {p} {sec}")
p, sec = f.teses_do_caso("ÁREA: Previdenciário — BPC/LOAS\nidosa de 67 anos", d, "previdenciario")
ok(p == "bpc_idoso", f"bpc idoso: {p} {sec}")
p, sec = f.teses_do_caso("ÁREA: Cível — revisão contratual (juros abusivos)\nfinanciamento do carro", d, "civel")
ok(p == "revisao_juros_veiculo", f"juros veículo: {p} {sec}")
p, sec = f.teses_do_caso("TESES DO CASO: principal=gestante", d, "trabalhista")
ok((p, sec) == ("gestante", ["verbas_rescisorias"]), f"marcada pelo advogado: {p} {sec}")
novo("Previdenciário — BPC/LOAS", "previdenciario")
rodada(3)
ok(gravadas.get(TEL, ("", ""))[:2] == ("previdenciario", "bpc_deficiencia"), f"teses não gravadas: {gravadas.get(TEL)}")
del _sys.modules["lista_documentos"]


# 03/12: campos do contrato do kit previdenciário (o cliente só completa os dados dele no link)
KIT_CAMPOS = {"OBJETO_DO_CONTRATO", "ESPECIE_BENEFICIO", "FASES_CONTRATADAS", "HONORARIOS_INICIAIS",
              "PERCENTUAL_ADM_ANUIDADE", "PERCENTUAL_ADM_ANUIDADE_EXTENSO", "PERCENTUAL_ADM_ATRASADOS",
              "PERCENTUAL_ADM_ATRASADOS_EXTENSO", "PERCENTUAL_ANUIDADE", "PERCENTUAL_ANUIDADE_EXTENSO",
              "PERCENTUAL_ATRASADOS", "PERCENTUAL_ATRASADOS_EXTENSO", "QTD_SM_AVERBACAO", "QTD_SM_DESISTENCIA",
              "FORMA_ACESSO_INSS"}
ck = FA.campos_kit("previdenciario", "bpc")
ok(set(ck) == KIT_CAMPOS and all(ck.values()) and "BPC" in ck["ESPECIE_BENEFICIO"], "kit prev: todos os campos do contrato")
ok(ck["PERCENTUAL_ANUIDADE"] == "30" and ck["QTD_SM_AVERBACAO"].startswith("1") and "gov.br" in ck["FORMA_ACESSO_INSS"],
   "kit prev: 30%, 1 SM e acesso gov.br")
ok(FA.campos_kit("previdenciario", "revisao") is None and FA.campos_kit("previdenciario", "prev_outros") is None
   and FA.campos_kit("civel", "juros") is None, "revisão, outros e cível: kit não sai sozinho")

# família (03/12): só o kit da reunião pela escolha de honorários; o fechador de conversa fica desligado
for area in ("familia",):
    c = FA.AREAS[area]
    ok(c["kit"] == "ZAPSIGN_MODELO_" + area.upper() and c["adv"] == "FERNANDA" and c["contraria"] is None,
       f"{area}: kit, advogada ou parte contrária")
    ok(FA.tese_do(sa("área: " + area + " — qualquer coisa"), area) == "familia_outros", f"{area}: tese_do quebrou")
    ok(FA.campos_kit(area, "familia_outros") is None, f"{area}: kit não pode sair sozinho")
    ok(area in FA.ADVOGADO_ESCOLHE and not any(ch.isdigit() for ch in FA.ADVOGADO_ESCOLHE[area]),
       f"{area}: escolha de honorários sem valor inventado")
    os.environ["CRITERIOS_" + area.upper()] = "x"
    ok(not f.area_pronta(area) and area not in f.ligadas() and not FA.honorarios(area),
       f"{area}: o fechador de conversa ligou sem aprovação")
    os.environ.pop("CRITERIOS_" + area.upper())

# 04/12: tributário em fechador próprio (ligado); família e criminal prontas e desligadas
# --- tributário: perguntas próprias, nunca sai sozinho, só o Dr. Lucas decide
ok(FA.tese_do(sa("área: tributário — execução fiscal com bloqueio"), "tributario") == "execucao_fiscal", "tese execução")
ok(FA.tese_do(sa("área: tributário — isenção do imposto de renda"), "tributario") == "isencao_ir", "tese isenção IR")
ok(FA.tese_do(sa("área: tributário — ipva atrasado"), "tributario") == "ipva_iptu", "tese ipva")
ok(FA.tese_do(sa("área: tributário — auto de infração da sefaz"), "tributario") == "autuacao", "tese autuação")
ok(not any(ch.isdigit() for ch in FA.ADVOGADO_ESCOLHE["tributario"]), "tributário com valor inventado na escolha")
ok("Dr. Lucas combina com você antes do contrato" in FA.condicoes("tributario")
   and "não paga nada" not in FA.condicoes("tributario"), "honorários tributário: " + FA.condicoes("tributario"))
ok(FA.NO_AR["tributario"] and FA.AREAS["tributario"]["nunca_auto"] and FA.AREAS["tributario"]["so_decide"] == "LUCAS",
   "tributário: ligado, nunca sozinho, só o Dr. Lucas")
os.environ.pop("CRITERIOS_TRIBUTARIO", None)
ok(f.criterios_da("tributario") == os.environ["CRITERIOS_CIVEL"], "tributário sem os critérios do cível de reserva")
TUDO_TRIB = {k: "x" for k in FA.CAMPOS_TRIB}
TUDO_TRIB.update(outro_advogado="nao", urgencia="nao", data_fato="10/2026", ja_fez="nada", aposentado="sim",
                 laudos="sim", bloqueio="nao", nome_completo="", cpf="", estado_civil="", profissao="", endereco="",
                 email="")
novo("Tributário — execução fiscal da Receita", "tributario")
rodada(3)
ok(f.INTRO_BASICAS in ultima() and "Receita Federal" in ultima(), "1ª básica tributário: " + ultima())
novo("Tributário — execução fiscal da Receita", "tributario", TUDO_TRIB)
cli.parecer = dict(cli.parecer, nota=10)
rodada(3)
ok(f.ESCOLHA in ultima() and "defesa ou uma ação" in ultima(), "escolha tributário: " + ultima())
lead_diz("1")
rodada(2)
ok(f.RECAP in ultima() and "o Dr. Lucas analisa" in ultima(), "recapitulação tributário: " + ultima())
lead_diz("isso")
rodada(2)
par = w.grupo[-1]["content"] if w.grupo else ""
ok(f.MARCA_PARECER in par and "Tributário · execucao_fiscal" in par and "Só o Dr. Lucas decide" in par
   and "🧾" in par, "parecer tributário (nota 10 não pode sair sozinho): " + par)
ok(any("CRITÉRIOS CÍVEL FICTÍCIOS" in x for x in cli.sistemas), "analista do tributário sem critérios")
w.grupo.append({"sender": "CONTACT", "senderName": "Danielle Esteves", "content": "OK 5678",
                "createdAt": iso(w.agora + timedelta(seconds=30))})
rodada(1, privados={})
ok(f.PROPOSTA not in ultima(), "OK de outra advogada liberou o tributário: " + ultima())
w.grupo.append({"sender": "CONTACT", "senderName": "Lucas Seoane", "content": "OK 5678",
                "createdAt": iso(w.agora + timedelta(seconds=30))})
rodada(1, privados={})
ok(ultima().startswith("*Dr. Lucas Seoane*:") and "Dr. Lucas combina com você antes do contrato" in ultima(),
   "proposta tributário depois do OK do Dr. Lucas: " + ultima())
cli.intencao = "aceitou"
lead_diz("pode fazer")
rodada(2)
cli.intencao = "responde"
lead_diz("Joana, solteira, vendedora, Rua A 1 CEP 68500-000", nome_completo="Joana Teste da Silva",
         estado_civil="solteira", profissao="vendedora", endereco="Rua A 1, CEP 68500-000", email="não tem")
rodada(2)
ficha = next((k["texto"] for fn, k in reversed(w.env) if k.get("numero") == d.LUCAS["tel"]
              and "CONTRATO PARA GERAR" in k.get("texto", "")), "")
ok("caso tributário" in ficha and "kit Tributário" in ficha, "ficha do tributário: " + ficha)
pend = [v for v in escolha_honorarios.ler(w.agora).values() if v["area"] == "tributario"]
ok(pend and pend[-1]["kit_env"] == "ZAPSIGN_MODELO_CIVEL" and pend[-1]["adv"] == "lucas", f"pedido tributário: {pend}")
import secretario_ia  # noqa: E402
ok(secretario_ia.AREAS_KIT.get("tributario") == "Direito Tributário", "kit tributário sem a área no contrato")
# só o privado do Dr. Lucas e o nome dele no grupo valem
priv = {d.DANIELLE["tel"]: [{"sender": "CONTACT", "content": "OK 1234", "createdAt": iso(T0)}],
        "grupo": [{"sender": "CONTACT", "senderName": "Fernanda Mesquita", "content": "NAO 1234", "createdAt": iso(T0)}]}
ok(f.decisao_do_advogado(priv, "1234", T0 - timedelta(minutes=1), d, "LUCAS") is None, "tributário aceitou outro advogado")
ok(f.decisao_do_advogado(priv, "1234", T0 - timedelta(minutes=1), d) in ("OK", "NAO"), "demais áreas: qualquer advogado")
priv[d.LUCAS["tel"]] = [{"sender": "CONTACT", "content": "REUNIAO 1234", "createdAt": iso(T0)}]
ok(f.decisao_do_advogado(priv, "1234", T0 - timedelta(minutes=1), d, "LUCAS") == "REUNIAO", "privado do Dr. Lucas")
# alertas do tributário
ok(any("833" in a for a in FA.filtros_trib({"bloqueio": "sim_salario"}, "execucao_fiscal", T0)), "bloqueio de salário")
ok(any("confissão" in a for a in FA.filtros_trib({"ja_fez": "parcelou"}, "autuacao", T0)), "parcelamento")
ok(any("1.037" in a for a in FA.filtros_trib({"aposentado": "nao"}, "isencao_ir", T0)), "isenção IR na ativa")
ok(any("CTN" in a for a in FA.filtros_trib({"data_fato": "01/2020"}, "restituicao", T0)), "mais de 5 anos")
ok(f.texto_do_teste("TRIBUTARIO isencao").endswith("ÁREA: Tributário — isencao"), "TESTE FECHADOR TRIBUTARIO")

# --- família: pronta e desligada (sem honorário definido); ligada só para conferir o fluxo
for area in ("familia", "criminal"):
    os.environ["CRITERIOS_" + area.upper()] = "x"
    ok(not FA.honorarios(area) and not FA.NO_AR.get(area) and area not in f.ligadas() and not f.area_pronta(area),
       f"{area}: ligou sem honorário aprovado")
    ok(FA.HONORARIOS_PRONTO[area] and not any(ch.isdigit() for ch in FA.HONORARIOS_PRONTO[area]),
       f"{area}: frase pronta com valor inventado")
    ok("[A DEFINIR" in FA.honorarios(area, teste=True), f"{area}: teste sem marcador")
    ok(f.texto_do_teste(area + " x").endswith(" — x"), f"{area}: TESTE FECHADOR")
    ok(not f.cuida({"nome": "x", "tel": TEL, "quando": T0, "texto": f"ÁREA: {area}\nx"}, d), f"{area}: fechador pegou")
    os.environ.pop("CRITERIOS_" + area.upper())
ok(FA.tese_do(sa("área: família — divórcio litigioso"), "familia") == "divorcio", "tese divórcio")
ok(FA.tese_do(sa("área: família — pensão alimentícia"), "familia") == "alimentos", "tese alimentos")
ok(FA.tese_do(sa("área: família — inventário do meu pai"), "familia") == "inventario", "tese inventário")
ok(any("🛑" in a for a in FA.filtros_fam({"urgencia": "ele me ameaçou ontem"}, "guarda", T0)), "família: risco")
ok(not any("🛑" in a for a in FA.filtros_fam({"impacto": "debate sobre a escola"}, "guarda", T0)), "família: falso risco")
ok(any("611" in a for a in FA.filtros_fam({"data_fato": "01/2026"}, "inventario", T0)), "inventário fora do prazo")


def liga(area):
    FA.HONORARIOS[area] = FA.HONORARIOS_PRONTO[area]
    FA.NO_AR[area] = T0 - timedelta(hours=1)
    os.environ["CRITERIOS_" + area.upper()] = f"CRITÉRIOS {area.upper()} FICTÍCIOS"


def desliga(area):
    FA.HONORARIOS.pop(area, None)
    FA.NO_AR.pop(area, None)
    os.environ.pop("CRITERIOS_" + area.upper(), None)


liga("familia")
TUDO_FAM = {k: "x" for k in FA.CAMPOS_FAM}
TUDO_FAM.update(outro_advogado="nao", urgencia="nao", impacto="cansada", extra="sim", acordo="consensual",
                data_fato="10/2026", nome_completo="", cpf="", estado_civil="", profissao="", endereco="", email="")
novo("Família — Divórcio", "familia")
rodada(3)
ok(f.INTRO_BASICAS in ultima() and "casados no papel" in ultima(), "1ª básica família: " + ultima())
novo("Família — Divórcio", "familia", TUDO_FAM)
cli.parecer = dict(cli.parecer, nota=6)
rodada(3)
lead_diz("1")
rodada(2)
ok(f.RECAP in ultima() and "a Dra. Fernanda analisa" in ultima(), "recapitulação família: " + ultima())
lead_diz("isso")
rodada(2)
par = w.grupo[-1]["content"] if w.grupo else ""
ok("Família · divorcio" in par and "Fernanda" in par and "qualquer advogado" in par, "parecer família: " + par)
w.grupo.append({"sender": "USER", "content": "OK 5678", "createdAt": iso(w.agora + timedelta(seconds=30))})
rodada(1, privados={})
ok(ultima().startswith("*Dra. Fernanda Mesquita*:") and "Dra. Fernanda combina com você" in ultima(),
   "proposta família: " + ultima())
desliga("familia")

# --- criminal: pronto e desligado; nunca sai sozinho; urgente nunca entra; aviso à Dra. Fernanda antes de tudo
liga("criminal")
ok(not f.cuida({"nome": "x", "tel": TEL, "quando": T0, "texto": "ÁREA: Criminal — Defesa\nfoi intimado para depoimento"},
               d), "criminal com depoimento entrou no fechador")
ok(not f.cuida({"nome": "x", "tel": TEL, "quando": T0, "texto": "ÁREA: Criminal\nmeu filho está preso"}, d),
   "criminal com preso entrou no fechador")
ok(f.cuida({"nome": "x", "tel": TEL, "quando": T0, "texto": "ÁREA: Criminal — Defesa\nrecebi uma intimação"}, d),
   "criminal comum não entrou com a área ligada")
TUDO_CRIM = {k: "x" for k in FA.CAMPOS_CRIM}
TUDO_CRIM.update(outro_advogado="nao", urgencia="nao", preso="nao", data_fato="10/2026", nome_completo="", cpf="",
                 estado_civil="", profissao="", endereco="", email="")
novo("Criminal — Defesa em inquérito", "criminal")
rodada(3)
ok(f.INTRO_BASICAS in ultima() and "Não precisa me contar detalhes" in ultima(), "1ª básica criminal: " + ultima())
novo("Criminal — Defesa em inquérito", "criminal", TUDO_CRIM)
cli.parecer = dict(cli.parecer, nota=10)
rodada(3)
lead_diz("1")
rodada(2)
lead_diz("isso")
rodada(2)
par = w.grupo[-1]["content"] if w.grupo else ""
ok(f.MARCA_PARECER in par and "Criminal · defesa" in par and "⚖️" in par, "criminal saiu sozinho: " + par)
desliga("criminal")
ok(any("art. 38 do CPP" in a for a in FA.filtros_crim({"data_fato": "01/2026"}, "vitima", T0)), "decadência da queixa")
ok(any("preso" in a for a in FA.filtros_crim({"preso": "sim"}, "defesa", T0)), "criminal: preso sem alerta")
ok("criminal" not in FA.ADVOGADO_ESCOLHE, "criminal com escolha de honorários sem o modelo da Dra. Fernanda")
# 04/12, teses de massa (fase A, aprovada pelo Dr. Lucas): IR por doença grave, BPC de autismo e prorrogação
ok(FA.honorarios("tributario", tese="isencao_ir") == "Os honorários são de 30% do valor que você receber de volta.",
   "IR doença grave sem os 30%: " + FA.honorarios("tributario", tese="isencao_ir"))
ok("combina com você" in FA.honorarios("tributario", tese="execucao_fiscal"), "outras teses tributárias mudaram")
ok("30%" in FA.ESCOLHE_TESE[("tributario", "isencao_ir")], "ficha do IR sem o honorário aprovado")
ok("informes de rendimentos" in FA.pergunta_tese("tributario", "isencao_ir", "provas"), "provas do IR")
av = FA.filtros_trib({"aposentado": "nao", "doenca_no_rol": "nao", "ano_diagnostico": "2018"}, "isencao_ir", T0)
ok(any(a.startswith("⛔") and "1.037" in a for a in av) and any("Tema 250" in a for a in av)
   and any("últimos 5 anos" in a for a in av), f"alertas do IR: {av}")
ok(not any("últimos 5 anos" in a for a in FA.filtros_trib({"ano_diagnostico": "2024"}, "isencao_ir", T0)),
   "diagnóstico recente com alerta de 5 anos")
ok("contra a União" in FA.AREAS["tributario"]["respostas_tese"][("isencao_ir", "medo_empresa")], "objeção do IR")
ok(f.tese_fina("isencao_ir", "x") == "ir_molestia_grave" and f.tese_fina("bpc_tea", "x") == "bpc_deficiencia",
   "base do DJEN das teses novas")
ok(FA.tese_do(sa("área: previdenciário — bpc/loas\nmeu filho tem autismo"), "previdenciario") == "bpc_tea",
   "BPC de autismo pela linha do BPC")
ok(FA.tese_do(sa("área: previdenciário — benefício para criança com TEA"), "previdenciario") == "bpc_tea", "TEA direto")
ok(FA.tese_do(sa("área: previdenciário — bpc/loas\nidosa de 70 anos"), "previdenciario") == "bpc", "BPC idoso mudou")
ok("SUS não dá" in FA.pergunta_tese("previdenciario", "bpc_tea", "provas")
   and "CadÚnico" in FA.pergunta_tese("previdenciario", "bpc_tea", "extra"), "perguntas do BPC TEA")
ok(FA.campos_kit("previdenciario", "bpc_tea") is not None
   and FA.honorarios("previdenciario", tese="bpc_tea") == FA.honorarios("previdenciario", tese="bpc"),
   "BPC TEA sem kit ou com honorário diferente do BPC")
ok(any("Tema 350" not in a and "laudo" in a for a in FA.filtros_prev({"laudos": "nao"}, "bpc_tea", T0)), "TEA sem laudo")
ok("prorrogação antes da data do corte" in FA.pergunta_tese("previdenciario", "incapacidade", "provas"),
   "incapacidade sem a pergunta da prorrogação")
ok(FA.tese_do(sa("área: cível / consumidor / tributário — produto com defeito"), "civel") == "consumo",
   "rótulo do roteiro virou tributário")
ok(f.area_do({"tel": TEL, "quando": T0, "texto": "ÁREA: Cível / Consumidor / Tributário — negativação"}, d) == "civel",
   "rótulo do roteiro mandou cível ao tributário")
ok(f.area_do({"tel": TEL, "quando": T0, "texto": "ÁREA: Tributário — isenção do IR por doença grave"}, d) == "tributario"
   and FA.tese_do(sa("área: tributário — isenção do ir por doença grave"), "tributario") == "isencao_ir",
   "briefing do roteiro tributário")
import inspect  # noqa: E402
fonte = inspect.getsource(d.ofertar)
ok(fonte.index("avisar_criminal(") < fonte.index("fechador.cuida("),
   "o aviso criminal à Dra. Fernanda tem de vir antes do fechador")

# consulta por área (Dr. Lucas, 04/12): sem custo só no trabalhista e no previdenciário; nunca "gratuita" nem valor
for _a in ("trabalhista", "previdenciario"):
    ok("primeira reunião não tem custo" in f.termos_reuniao(_a) and "passa a ser paga" in f.termos_reuniao(_a),
       f"{_a}: sem a reunião sem custo e a regra da falta")
for _a in ("civel", "tributario", "familia", "criminal"):
    ok("pode ser cobrada" in f.termos_reuniao(_a) and "não tem custo" not in f.termos_reuniao(_a),
       f"{_a}: prometeu reunião sem custo")
for _a in ("trabalhista", "previdenciario", "civel", "tributario", "familia", "criminal"):
    ok(not any(x in f.termos_reuniao(_a).lower() for x in ("gratuit", "r$", "reais", "—")), f"{_a}: termo proibido")

# 07/12 (Heloíse): cobrança indevida numa festa de formatura é consumo, não desconto em conta (não pergunta do INSS)
for _t, _tese in [("Área: Cível / Consumidor / Tributário\nFesta de formatura: cobrança indevida de convites extras", "consumo"),
                  ("Descontos no meu benefício do INSS que eu não contratei", "descontos"),
                  ("Não reconheço esse desconto de seguro na conta", "descontos"),
                  ("Tarifa de cesta de serviços cobrada todo mês", "descontos")]:
    assert FA.tese_do(d.sem_acento(_t).lower(), "civel") == _tese, (_t, FA.tese_do(d.sem_acento(_t).lower(), "civel"))
print("OK — formatura com cobrança indevida é consumo; desconto em conta ou benefício continua descontos")

print("OK" if not erros else f"{len(erros)} falha(s)")
raise SystemExit(1 if erros else 0)
