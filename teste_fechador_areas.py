"""Testes do fechador nas outras áreas (previdenciário e cível, D50 de 02/12), sem chamar a API nem a Za.Ia.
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
            txt = k["texto"] if k["assinatura"] == "usuario" else "*Annie*:\n" + k["texto"]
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
                     motivados=set(), segurados=set())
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

novo("Tributário — multa da Receita Federal", "civel", TUDO_CIVEL)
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
    ok(FA.tese_do(sa("área: " + area + " — qualquer coisa"), area) == "outros", f"{area}: tese_do quebrou")
    ok(FA.campos_kit(area, "outros") is None, f"{area}: kit não pode sair sozinho")
    ok(area in FA.ADVOGADO_ESCOLHE and not any(ch.isdigit() for ch in FA.ADVOGADO_ESCOLHE[area]),
       f"{area}: escolha de honorários sem valor inventado")
    os.environ["CRITERIOS_" + area.upper()] = "x"
    ok(not f.area_pronta(area) and area not in f.ligadas() and not FA.honorarios(area),
       f"{area}: o fechador de conversa ligou sem aprovação")
    os.environ.pop("CRITERIOS_" + area.upper())
ok("criminal" not in FA.AREAS and "criminal" not in FA.ADVOGADO_ESCOLHE, "criminal voltou sem o modelo da Dra. Fernanda")

print("OK" if not erros else f"{len(erros)} falha(s)")
raise SystemExit(1 if erros else 0)
