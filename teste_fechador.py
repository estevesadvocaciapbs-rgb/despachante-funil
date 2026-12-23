"""Testes do fechador (28/11), sem chamar a API nem a Za.Ia (falsos). Dados fictícios.
Rodar: python teste_fechador.py"""
import json
import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

os.environ.setdefault("ZAIA_TOKEN", "x")
os.environ.setdefault("EASYJUR_TOKEN", "x")
os.environ["ANTHROPIC_API_KEY"], os.environ["CRITERIOS_TRIAGEM"] = "teste", "CRITÉRIOS FICTÍCIOS"
import analista  # noqa: E402
import despachante as d  # noqa: E402
import fechador as f  # noqa: E402

TEL = "5594900001234"
COD = "1234"
T0 = datetime(2026, 11, 30, 13, 0, tzinfo=timezone.utc)  # segunda, 10h BRT
VAZIO = {c: "" for c in f.CAMPOS}
PARECER = {"decisao": "ACAO_JUDICIAL", "nota": 6,  # abaixo de 7: vai à advogada
            "prova": 3, "solidez": 3, "valor": 1, "risco": 1,
           "teses": ["FGTS sem depósito", "hora extra"], "ponto_fragil": "sem testemunha",
           "perguntas_faltantes": [], "recomendacao": "Fechar pelo chat.", "mensagem_ao_cliente": ""}
erros = []


def ok(cond, msg):
    if not cond:
        erros.append(msg)
        print("FALHOU:", msg)


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%S.000Z")


class Mundo:
    """Za.Ia falsa: guarda as conversas e o que foi enviado."""

    def __init__(self):
        self.agora = T0
        self.conv = {TEL: [], d.DANIELLE["tel"]: [], d.LUCAS["tel"]: []}
        self.env, self.grupo, self.etiquetas = [], [], set()

    def msg(self, tel, sender, content, tipo="TEXT", seg=0):
        self.conv.setdefault(tel, []).append({"sender": sender, "content": content, "contentType": tipo,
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
        return ({"id": "c-" + tel, "contact": {"id": "k1", "name": "Maria Teste", "labels": labels}},
                sorted(self.w.conv.get(tel, []), key=lambda m: m["createdAt"]))


class Cliente:
    """IA falsa: responde conforme o esquema pedido."""

    def __init__(self):
        self.campos, self.intencao, self.pedidos = dict(VAZIO), "responde", []
        self.messages = SimpleNamespace(create=self.create)
        self.quebrar = False
        self.parecer = PARECER

    def create(self, **k):
        if self.quebrar:
            raise RuntimeError("API fora")
        esquema = k["output_config"]["format"]["schema"]
        self.pedidos.append(esquema)
        if esquema is f.ESQUEMA:
            r = {**self.campos, "intencao": self.intencao, "pergunta_do_cliente": "",
                 "resumo_para_cliente": "Você trabalha como auxiliar desde 03/2024 e o FGTS não é depositado."}
        elif esquema is f.PROPOSTA_ESQUEMA:
            r = {"fundamento": "o FGTS que não foi depositado", "prova_chave": "o extrato do FGTS",
                 "objetivo": "sair recebendo tudo certo"}
        else:
            r = self.parecer
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(r))])


LEAD = {"nome": "Maria Teste", "tel": TEL, "quando": T0,
        "texto": "🆕 NOVA OPORTUNIDADE\nÁREA: Trabalhista — Rescisão Indireta: Outros Motivos\nFGTS sem depósito."}
w, cli = Mundo(), Cliente()
conv = Conversas(w)


def rodada(minutos=0, privados=None):
    w.agora += timedelta(minutes=minutos)
    f.rodada(w, conv, [LEAD], {"mensagens": w.grupo}, w.agora, {}, d, privados=privados, cliente=cli)


def ultima(tel=TEL):
    return w.conv[tel][-1]["content"] if w.conv[tel] else ""


def lead_diz(txt, **campos):
    cli.campos.update(campos)
    w.msg(TEL, "CONTACT", txt, seg=5)


f._estado.update(falhas={}, devolvidos=set(), iniciados=set(), eventos=[], erros=0)
w.msg(TEL, "CONTACT", "Oi, a empresa não deposita meu FGTS", seg=-600)
w.msg(TEL, "AGENT", "*Annie*:\nEntendi. A equipe vai te chamar.", seg=-300)

# 1. antes de 2 minutos não começa; depois começa pelas perguntas básicas, com a etiqueta
rodada(1)
ok(not w.etiquetas, "começou antes de a Annie terminar")
rodada(2)
ok(f.ETIQUETA in w.etiquetas, "não pôs a etiqueta FECHAMENTO")
ok(f.INTRO_BASICAS in ultima() and "mês e ano" in ultima(), "primeira básica errada: " + ultima())
ok(f.etapa(conv.de(TEL)[1]) == "basicas", "etapa não é basicas")

# 2. resposta ainda sendo digitada (menos de 75 s): espera
lead_diz("março de 2024", admissao="03/2024")
rodada(0.5)
ok(ultima().startswith("março"), "respondeu antes da calma")
rodada(1)
ok("trabalhando lá ou já saiu" in ultima(), "segunda básica errada: " + ultima())

# 3. pergunta "é robô?" → desvia sem dizer que é robô e repete a pergunta
cli.intencao = "robo"
lead_diz("vc é robô?")
rodada(2)
msgs = conv.de(TEL)[1]
ok(any(f.ROBO in m["content"] for m in msgs[-2:]), "não desviou a pergunta do robô")
ok("trabalhando lá ou já saiu" in ultima(), "não repetiu a pergunta depois do robô")
ok(not any("sou um robô" in m["content"].lower() or "sou humana" in m["content"].lower() for m in msgs),
   "admitiu ou negou ser robô")
cli.intencao = "responde"

# 4. básicas até o fim → escolha WhatsApp ou reunião; WhatsApp → o resto, uma pergunta por vez
basicas = []
for txt, campos in [("ainda trabalho", {"situacao": "ativo"}),
                    ("auxiliar, 1800", {"funcao": "auxiliar", "salario": "1800"}),
                    ("tenho o extrato", {"provas": "extrato do FGTS", "testemunhas": "nao"})]:
    basicas.append(ultima())
    lead_diz(txt, **campos)
    rodada(2)
ok("FGTS se tem mês sem depósito" in basicas[2], "pergunta de provas da tese errada: " + basicas[2])
ok(f.ESCOLHA in ultima() and "1. Por aqui mesmo" in ultima() and "2. Marcar uma reunião" in ultima(),
   "não ofereceu WhatsApp ou reunião depois das básicas: " + ultima())
ok("Danielle" not in ultima(), "a escolha fixou a Dra. Danielle")
ok(f.etapa(conv.de(TEL)[1]) == "escolha", "etapa não é escolha")
lead_diz("1")
rodada(2)
ok(f.INTRO in ultima() and "carteira foi assinada" in ultima(), "WhatsApp não seguiu com a carteira: " + ultima())
ok(f.etapa(conv.de(TEL)[1]) == "coleta", "etapa não é coleta")
respostas = [("sim", {"carteira": "sim"}),
             ("Empresa X em Parauapebas", {"empresa": "Empresa X", "cidade": "Parauapebas"}),
             ("hora extra", {"raio_x": "hora_extra"}),
             ("tá difícil pagar as contas", {"impacto": "difícil pagar as contas"}),
             ("sair com tudo certo", {"objetivo": "sair_com_direitos"}),
             ("não procurei", {"outro_advogado": "nao"}),
             ("nada marcado", {"urgencia": "nao"})]
perguntas = []
for txt, campos in respostas:
    perguntas.append(ultima())
    lead_diz(txt, **campos)
    rodada(2)
ok("aguentando" in perguntas[3], "impacto de contrato ativo errado: " + perguntas[3])
ok(f.RECAP in ultima() and "Está certo assim?" in ultima(), "não recapitulou: " + ultima())
ok(len(set(perguntas + basicas)) == len(perguntas + basicas), "repetiu pergunta")
ok(f.etapa(conv.de(TEL)[1]) == "recap", "etapa não é recap")

# 5. confirma → parecer no GRUPO Firma 2026 (decisão de 01/12), com o código e a recapitulação; aviso ao lead
lead_diz("sim, está certo")
rodada(2)
par = w.grupo[-1]["content"] if w.grupo else ""
ok(f.MARCA_PARECER + COD in par and "Maria, pode fechar" in par and "nota 6/10" in par and "Recapitulação" in par
   and "qualquer advogado" in par and f"OK {COD}" not in par and "\n\n*Ficha do caso:*\n• " in par and "=" not in par
   and " | " not in par, "parecer no grupo errado: " + par)
# 04/12: decisão em frase normal, com o nome do cliente (sem código)
ok(f.decisao_natural("Maria, pode fechar", "Maria Teste", d) == "OK"
   and f.decisao_natural("marca reunião com a Maria", "Maria Teste", d) == "REUNIAO"
   and f.decisao_natural("Não vamos pegar o caso da Maria", "Maria Teste", d) == "NAO"
   and f.decisao_natural("pode fechar a Maria, sem reunião", "Maria Teste", d) == "OK"
   and f.decisao_natural("a Maria mandou o documento?", "Maria Teste", d) is None
   and f.decisao_natural("pode fechar", "Maria Teste", d) is None
   and f.decisao_natural("João, pode fechar", "Maria Teste", d) is None, "decisão em frase normal")
ok(not w.conv.get(d.DANIELLE["tel"]), "parecer ainda foi ao privado da Dra. Danielle")
ok(f.ENTREGUE in ultima(), "lead não soube que foi à advogada")
ok(f.etapa(conv.de(TEL)[1]) == "parecer", "etapa não é parecer")

# 6. sem decisão por 2 horas → lembrete à advogada e aviso ao lead, uma vez só
rodada(125, privados={})
ok("esperando decisão" in w.grupo[-1]["content"] and not w.conv.get(d.DANIELLE["tel"]), "sem lembrete no grupo")
ok(f.LEMBRA_ADV in ultima(), "sem aviso ao lead")
n = len(w.env)
rodada(5, privados={})
ok(len(w.env) == n, "lembrete repetido")

# 7. OK 1234 no grupo, de outra advogada → proposta assinada só pela Dra. Danielle (área trabalhista)
w.grupo.append({"sender": "CONTACT", "senderName": "Dra Fernanda", "content": f"ok {COD}",
                "createdAt": iso(w.agora + timedelta(seconds=5))})
rodada(1, privados={})
prop = conv.de(TEL)[1][-1]
ok("FGTS" in prop["content"], "proposta não leu as teses do parecer no grupo")
ok(prop["sender"] == "USER" and prop["content"].startswith(f.ASSINA_DANI), "proposta sem a assinatura da advogada")
ok("Annie*:" not in prop["content"].split("\n")[0], "proposta com Annie em cima")
ok("não paga nada para começar" in prop["content"] and "30%" in prop["content"], "proposta sem honorários")
ok("—" not in prop["content"], "travessão na proposta")
ok(f.etapa(conv.de(TEL)[1]) == "proposta", "etapa não é proposta")

# 8. objeção "e se perder?" → justiça gratuita
cli.intencao = "se_perder"
lead_diz("e se eu perder?")
rodada(2)
ok("justiça gratuita" in ultima() and "Posso preparar" in ultima(), "resposta de se perder errada: " + ultima())

# 9. aceita → dados, foto do documento, depois os dados, ficha ao Dr. Lucas e à Dra. Danielle, etiqueta sai
cli.intencao = "aceitou"
lead_diz("pode fazer")
rodada(2)
ok(f.DADOS in ultima() and "nome completo" in ultima() and "RG" not in ultima(),
   "pediu documento pelo chat ou não pediu o nome: " + ultima())
cli.intencao = "responde"
lead_diz("Maria Teste da Silva, solteira, auxiliar, Rua A 1 CEP 68500-000, sem email",
         nome_completo="Maria Teste da Silva", estado_civil="solteira", profissao="auxiliar",
         endereco="Rua A 1, CEP 68500-000", email="não tem")
rodada(2)
ok(f.PREPARANDO in ultima() and "CPF e o RG" in ultima(), "não fechou a coleta de dados: " + ultima())
ok("CPF" not in ultima(d.LUCAS["tel"]).split("CPF, RG e foto")[0], "ficha ainda pede CPF pelo chat")
ok("CONTRATO PARA GERAR" in ultima(d.LUCAS["tel"]) and "CONTRATO PARA GERAR" in ultima(d.DANIELLE["tel"]),
   "ficha do contrato não chegou")
ok(f.ETIQUETA not in w.etiquetas, "etiqueta não saiu no fim")
ok(f.etapa(conv.de(TEL)[1]) == "fim", "etapa não é fim")
n = len(w.env)
rodada(5)
ok(len(w.env) == n, "mexeu no lead depois do fim")

# 10. a oferta de horários: lead do fechador fica fora; REUNIAO libera
msgs = conv.de(TEL)[1]
ok(f.cuida(LEAD, d) and not f.libera_oferta(LEAD, msgs, {"mensagens": []}), "oferta não bloqueada no fechador")
ok(f.libera_oferta(LEAD, msgs + [{"sender": "AGENT", "content": "*Annie*:\nClaro! " + f.REUNIAO + ".",
                                  "createdAt": iso(w.agora)}], {}), "REUNIAO não libera a oferta")
velho = dict(LEAD, quando=f.DESDE - timedelta(hours=1))
ok(not f.cuida(velho, d), "pegou lead anterior à entrada no ar")
ok(not f.cuida(dict(LEAD, texto="ÁREA: Família"), d), "pegou lead de outra área")

# 11. pejotização: tese, pergunta de provas e aviso de reunião no parecer
ok(f.tese_do("ÁREA: Trabalhista. Pejotização, me fizeram abrir MEI", d) == "pejotizacao", "tese pejotização")
ok(any("Tema 1.389" in a for a in f.filtros({"saida": ""}, "pejotizacao", T0)), "sem aviso de pejotização")
ok(any("prescrição" in a for a in f.filtros({"saida": "01/2024"}, "outros", T0)), "sem aviso de prescrição")
ok(not any("prescrição" in a for a in f.filtros({"saida": "01/2025"}, "outros", T0)), "prescrição falsa")

# 12. secretaria não confunde "OK 1234" com itens do relatório
import secretaria  # noqa: E402
ok(secretaria.ordens_lucas("OK 1234") == [] and secretaria.ordens_lucas("ok 2") != [], "secretaria e OK 1234")

# 13. falha da IA 3 vezes seguidas → devolve ao fluxo antigo, avisa grupo e Dr. Lucas
w2, cli2 = Mundo(), Cliente()
w, cli, conv = w2, cli2, Conversas(w2)
f._estado.update(falhas={}, devolvidos=set(), iniciados=set(), eventos=[], erros=0)
d._avisos_lucas["carregado"] = True
w.msg(TEL, "AGENT", "*Annie*:\nobrigada", seg=-300)
rodada(3)
cli.quebrar = True
for _ in range(3):
    lead_diz("sim")
    rodada(2)
ok(TEL in f._estado["devolvidos"], "não devolveu depois de 3 falhas")
ok(any(f.MARCA_DEVOLVIDO in m["content"] for m in w.grupo), "sem aviso de devolução no grupo")
ok(any(k.get("numero") == d.TEL_ERROS and "devolvido" in k.get("texto", "") for fn, k in w.env), "Dr. Lucas sem aviso")
ok(f.libera_oferta(LEAD, conv.de(TEL)[1], {"mensagens": w.grupo}), "devolvido não libera a oferta")

# 14. lembretes quando o lead some
w3, cli3 = Mundo(), Cliente()
w, cli, conv = w3, cli3, Conversas(w3)
f._estado.update(falhas={}, devolvidos=set(), iniciados=set(), eventos=[], erros=0)
w.msg(TEL, "AGENT", "*Annie*:\nobrigada", seg=-300)
rodada(3)
rodada(125)
ok(f.LEMBRA_1 in ultima(), "sem 1º lembrete: " + ultima())
rodada(60 * 22 + 5)
ok(f.LEMBRA_2 in ultima(), "sem 2º lembrete: " + ultima())
rodada(60 * 24 * 3 + 5)
ok(f.ETIQUETA not in w.etiquetas and f.PAUSA in ultima() and f.etapa(conv.de(TEL)[1]) == "fim",
   "não pausou depois de 3 dias: " + ultima())

# 16. decisão pelo grupo Firma 2026 também vale
w4, cli4 = Mundo(), Cliente()
w, cli, conv = w4, cli4, Conversas(w4)
f._estado.update(falhas={}, devolvidos=set(), iniciados=set(), eventos=[], erros=0, privados={})
w.msg(TEL, "AGENT", "*Annie*:\nobrigada", seg=-300)
rodada(3)
cli.campos.update({k: "x" for k in f.CAMPOS}, situacao="ativo", saida="", outro_advogado="nao", urgencia="nao")
lead_diz("sim")
rodada(2)
ok(f.ESCOLHA in ultima(), "básicas completas não levaram à escolha: " + ultima())
lead_diz("pode ser por aqui")
rodada(2)
ok(f.RECAP in ultima(), "não recapitulou com tudo preenchido: " + ultima())
lead_diz("certo")
rodada(2)
w.grupo.append({"sender": "CONTACT", "senderName": "Dra Danielle", "content": f"NAO {COD}",
                "createdAt": iso(w.agora + timedelta(seconds=5))})
rodada(1, privados={})
ok(f.DESCARTE in ultima() and ultima().startswith(f.ASSINA_DANI), "NAO pelo grupo não valeu: " + ultima())

# 17. modo teste: TESTE FECHADOR no privado do Dr. Lucas
w5, cli5 = Mundo(), Cliente()
w, cli, conv = w5, cli5, Conversas(w5)
f._estado.update(falhas={}, devolvidos=set(), iniciados=set(), eventos=[], erros=0, privados={})
LU = d.LUCAS["tel"]
w.msg(LU, "AGENT", "*Annie*:\n⚠️ aviso antigo qualquer", seg=-60)
w.msg(LU, "CONTACT", "Teste fechador gestante", seg=5)


def rodada_t(minutos=0, privados=None):
    w.agora += timedelta(minutes=minutos)
    f.rodada(w, conv, [], {"mensagens": w.grupo}, w.agora, {}, d, privados=privados, cliente=cli)


rodada_t(1)
ok(f.INTRO_BASICAS in ultima(LU), "teste não começou: " + ultima(LU))
ok(not w.etiquetas, "teste pôs etiqueta no Dr. Lucas")
import porteiro  # noqa: E402
resp = {"sender": "CONTACT", "content": "sim, assinada", "createdAt": iso(w.agora + timedelta(seconds=30))}
ok(not porteiro.pedido_no_privado(resp, "lucas"), "resposta do teste acordaria o Secretário")
ok(porteiro.resolvido_pelo_codigo("OK 2455", "danielle") and porteiro.resolvido_pelo_codigo("reunião 2455", "lucas"),
   "OK 1234 acordaria o Secretário")
cli.campos.update({k: "x" for k in f.CAMPOS}, situacao="ativo", saida="", outro_advogado="nao", urgencia="nao")
w.msg(LU, "CONTACT", "sim, assinada", seg=30)
rodada_t(2)
ok(f.ESCOLHA in ultima(LU), "teste sem a escolha: " + ultima(LU))
w.msg(LU, "CONTACT", "1", seg=5)
rodada_t(2)
ok(f.RECAP in ultima(LU), "teste não recapitulou: " + ultima(LU))
w.msg(LU, "CONTACT", "está certo", seg=5)
rodada_t(2)
textos = [m["content"] for m in w.conv[LU]]
ok(any(f.MARCA_PARECER in x and "🧪" in x for x in textos), "parecer do teste não veio ao Dr. Lucas")
ok(any(f.MARCA_PARECER in x and "no real isto vai ao grupo" in x for x in textos),
   "parecer do teste não veio ao Dr. Lucas marcado como do grupo")
ok(not w.grupo and not w.conv.get(d.DANIELLE["tel"]), "teste mandou algo ao grupo ou à Dra. Danielle")
ok(f.etapa(f.msgs_do_teste(conv.de(LU)[1], f._estado["teste_janela"][0], d)) == "parecer", "etapa do teste")
w.msg(LU, "CONTACT", "ok 2455", seg=5)
rodada_t(1, privados={})
ok(ultima(LU).startswith(f.ASSINA_DANI) and f.PROPOSTA in ultima(LU), "proposta do teste não saiu: " + ultima(LU))
w.msg(LU, "CONTACT", "TESTE FECHADOR FIM", seg=5)
n = len(w.env)
rodada_t(2)
ok(len(w.env) == n, "teste continuou depois do FIM")

# 18. caminho reunião: depois das básicas que faltam, a regra da falta e os horários com quem estiver disponível
w6, cli6 = Mundo(), Cliente()
w, cli, conv = w6, cli6, Conversas(w6)
f._estado.update(falhas={}, devolvidos=set(), iniciados=set(), eventos=[], erros=0, privados={}, reuniao=set())
w.msg(TEL, "AGENT", "*Annie*:\nobrigada", seg=-300)
cli.campos.update(admissao="03/2024")  # a triagem já trouxe a admissão: não pergunta de novo
rodada(3)
ok(f.INTRO_BASICAS in ultima() and "trabalhando lá ou já saiu" in ultima(), "básica já respondida: " + ultima())
feitas = []
for txt, campos in [("ainda trabalho", {"situacao": "ativo"}),
                    ("auxiliar, 1800", {"funcao": "auxiliar", "salario": "1800"}),
                    ("tenho o extrato", {"provas": "extrato"})]:
    feitas.append(ultima())
    lead_diz(txt, **campos)
    rodada(2)
ok(not any("mês e ano" in x for x in feitas), "perguntou a admissão que já sabia")
ok(f.ESCOLHA in ultima(), "sem a escolha depois das básicas: " + ultima())
lead_diz("prefiro marcar uma reunião")
rodada(2)
ok("primeira reunião não tem custo" in ultima() and "próxima reunião passa a ser paga" in ultima()
   and "2 horas de antecedência" in ultima() and "R$" not in ultima()
   and f.REUNIAO in ultima() and "advogados estão disponíveis" in ultima(),
   "sem a regra da falta antes dos horários: " + ultima())
ok("Danielle" not in ultima(), "a reunião fixou a Dra. Danielle")
ok(f.etapa(conv.de(TEL)[1]) == "fim" and f.ETIQUETA not in w.etiquetas, "reunião não fechou o fechador")
f._estado["reuniao"] = set()
ok(f.libera_oferta(LEAD, conv.de(TEL)[1], {"mensagens": []}), "oferta presa depois de reiniciar o plantão")
ok("—" not in ultima() and "—" not in f.TERMOS_REUNIAO, "travessão na regra da reunião")


# 19. básicas já respondidas na triagem: a escolha sai na 1ª mensagem; "2" vai à reunião
def novo_mundo(**campos):
    global w, cli, conv
    w, cli = Mundo(), Cliente()
    conv = Conversas(w)
    f._estado.update(falhas={}, devolvidos=set(), iniciados=set(), eventos=[], erros=0, privados={},
                     motivados=set(), feitos={})
    w.msg(TEL, "AGENT", "*Annie*:\nobrigada", seg=-300)
    cli.campos.update(campos)
    rodada(3)


BASICO = dict(situacao="ativo", admissao="03/2024", funcao="auxiliar", salario="1800", provas="extrato")
novo_mundo(**BASICO)
ok(f.ESCOLHA in ultima(), "básico completo não foi direto à escolha: " + ultima())
lead_diz("2")
rodada(2)
ok(f.TERMOS_REUNIAO in ultima() and f.REUNIAO in ultima(), "'2' não foi à reunião: " + ultima())
novo_mundo(**BASICO)
lead_diz("meu patrão não paga o FGTS faz tempo")
rodada(2)
ok(f.INTRO in ultima(), "resposta sem escolha não seguiu pelo WhatsApp: " + ultima())
novo_mundo(**BASICO)
cli.intencao = "escolheu_reuniao"
lead_diz("acho melhor conversar com ela")
rodada(2)
ok(f.TERMOS_REUNIAO in ultima(), "a IA leu reunião mas seguiu pelo WhatsApp: " + ultima())

# 20. caso forte (nota 7+, sem alerta): proposta sai sozinha, assinada pela Annie, motivo ao Dr. Lucas;
#     contrato assinado → aviso ao cliente, motivo no grupo com OK/NAO; NAO → descarte sem custo e cancelamento
TUDO = {k: "x" for k in f.CAMPOS}
TUDO.update(situacao="ativo", saida="", outro_advogado="nao", urgencia="nao", nome_completo="", estado_civil="",
            profissao="", endereco="", email="")


def ate_o_resumo_confirmado(nota):
    novo_mundo(**TUDO)
    cli.parecer = dict(PARECER, nota=nota, documentos_tem="extrato do FGTS", documentos_faltam="contracheques")
    lead_diz("1")
    rodada(2)
    lead_diz("está certo")
    rodada(2)


def fecha_os_dados():
    cli.intencao = "aceitou"
    lead_diz("pode fazer")
    rodada(2)
    cli.intencao = "responde"
    cli.campos.update(nome_completo="Maria Teste da Silva", estado_civil="solteira", profissao="auxiliar",
                      endereco="Rua A 1, CEP 68500-000", email="não tem")
    lead_diz("Maria Teste da Silva, solteira, auxiliar, Rua A 1 CEP 68500-000, sem email")
    rodada(2)


def assina():
    w.grupo.append({"sender": "AGENT", "content": f"*Annie*:\n✅ *CONTRATO ASSINADO — Maria Teste ({TEL})*\nDr. Lucas",
                    "createdAt": iso(w.agora + timedelta(seconds=5))})
    rodada(1, privados={})


ate_o_resumo_confirmado(8)
prop = conv.de(TEL)[1][-1]
ok(prop["content"].startswith("*Annie*") and f.PROPOSTA in prop["content"] and "Depois que você assinar" in
   prop["content"] and "30%" in prop["content"], "proposta automática errada: " + prop["content"])
ok("Li com atenção" not in prop["content"] and "Danielle" not in prop["content"], "proposta fingiu leitura do advogado")
ok(not w.conv.get(d.DANIELLE["tel"]), "caso forte ainda foi à Dra. Danielle antes do contrato")
mot = ultima(d.LUCAS["tel"])
ok(f.MARCA_MOTIVO + COD in mot and "extrato do FGTS" in mot and "contracheques" in mot, "motivo ao Dr. Lucas: " + mot)
ok(f.etapa(conv.de(TEL)[1]) == "proposta", "etapa não é proposta depois da automática")
fecha_os_dados()
ok(f.PREPARANDO in ultima(), "não fechou os dados: " + ultima())
n = len(w.env)
rodada(2)
ok(len(w.env) == n, "mexeu antes da assinatura")
assina()
ok(f.ANALISE in ultima() and "não tem custo nenhum" in ultima(), "aviso pós-assinatura errado: " + ultima())
motivo = [g["content"] for g in w.grupo if f.MARCA_MOTIVO + COD in g["content"]]
ok(motivo and "assinado" in motivo[-1] and "Maria, pode seguir" in motivo[-1] and "Maria, não vamos seguir" in motivo[-1],
   f"motivo no grupo: {motivo}")
ok(f.etapa(conv.de(TEL)[1]) == "analise", "etapa não é analise")
ok("qualquer advogado responde" in motivo[-1] and "*Cliente:* Maria Teste da Silva" in motivo[-1]
   and "*Área:* Trabalhista" in motivo[-1] and "*Briefing da Annie:*" in motivo[-1] and "FGTS sem depósito" in motivo[-1]
   and "nota 8/10" in motivo[-1], "motivo pós-assinatura sem nome, área, briefing ou nota: " + motivo[-1])
ok(not any("PDF" in g["content"] or "anexo" in g["content"] for g in w.grupo), "falou de PDF no grupo")
ok(not [c for c in w.env if c[0] in ("enviar_midia", "preparar_upload_midia")], "mandou arquivo ao grupo")
n = len(w.grupo)
rodada(2, privados={})
ok(len(w.grupo) == n, "motivo repetido no grupo")
w.msg(d.DANIELLE["tel"], "CONTACT", f"nao {COD}", seg=5)
rodada(1, privados={})
ok(f.CANCELADO in ultima() and ultima().startswith("*Annie*"), "descarte pós-assinatura errado: " + ultima())
ok("CANCELAR CONTRATO" in ultima(d.LUCAS["tel"]), "Dr. Lucas sem o pedido de cancelamento")
ok(f.etapa(conv.de(TEL)[1]) == "fim" and f.ETIQUETA not in w.etiquetas, "descarte não fechou")

# 21. mesma coisa com OK no grupo: o cliente sabe que segue
ate_o_resumo_confirmado(9)
fecha_os_dados()
assina()
w.grupo.append({"sender": "CONTACT", "senderName": "Dra Danielle", "content": f"OK {COD}",
                "createdAt": iso(w.agora + timedelta(seconds=30))})
rodada(1, privados={})
ok(f.SEGUE in ultima(), "OK pós-assinatura não avisou o cliente: " + ultima())

# 22. nota 7+ com alerta de risco (pejotização), nota baixa ou falta de informação: vai à advogada como antes
ok(not f.automatico({"decisao": "ACAO_JUDICIAL", "nota": 9}, ["⚠️ pejotização: reunião antes"]), "risco não travou")
ok(f.automatico({"decisao": "ACAO_JUDICIAL", "nota": 7}, ["⭐ caso prioritário"]), "prioritário travou")
ok(not f.automatico({"decisao": "ACAO_JUDICIAL", "nota": 6}, []), "nota 6 saiu sozinha")
ok(not f.automatico({"decisao": "FALTA_INFORMACAO", "nota": 9}, []), "falta informação saiu sozinha")
ok("CAT" in f.provas_da_tese("acidente") and "FGTS" in f.provas_da_tese("outros"), "provas da tese não carregaram")

# 23. com a API do ZapSign: o link sai sozinho ao cliente e a assinatura é conferida no próprio ZapSign
import zapsign  # noqa: E402
SIGN = "0b1c2d3e-0000-4000-8000-00000000abcd"
kits, consultas, status_zs = [], [], {"v": "link-opened"}
os.environ["ZAPSIGN_TOKEN"] = "teste"
orig_kit, orig_ass = zapsign.criar_kit, zapsign.assinatura
zapsign.criar_kit = lambda cliente, tel, ref, **k: kits.append((cliente, k)) or {
    "doc": "d1", "link": f"https://app.zapsign.com.br/verificar/{SIGN}", "signatario": SIGN}
zapsign.assinatura = lambda s: consultas.append(s) or status_zs["v"]
ate_o_resumo_confirmado(8)
cli.campos.update(empresa="Mineradora Teste Ltda")
fecha_os_dados()
ok(kits and kits[0][0]["NOME_COMPLETO"] == "Maria Teste da Silva" and kits[0][0]["CEP"] == "68500-000"
   and kits[0][0]["PARTE_CONTRARIA"] == "Mineradora Teste Ltda" and kits[0][0]["EMAIL_CLIENTE"] == ""
   and kits[0][1]["exigir"] == ["NOME_COMPLETO"], f"kit errado: {kits}")
ok(f.LINK_CONTRATO in ultima() and SIGN in ultima() and ultima().startswith("*Annie*"), "link não foi: " + ultima())
ok("CONTRATO ENVIADO PELO ZAPSIGN" in ultima(d.LUCAS["tel"]), "Dr. Lucas sem o aviso do link")
ok(f.etapa(conv.de(TEL)[1]) == "fim", "etapa depois do link não é fim")
n = len(w.env)
rodada(1, privados={})
ok(len(w.env) == n and consultas == [SIGN], f"conferiu errado antes de assinar: {consultas}")
rodada(1, privados={})
ok(len(consultas) == 1, "conferiu o ZapSign antes de 5 min")
status_zs["v"] = "signed"
w.agora += timedelta(minutes=6)
rodada(1, privados={})
ok(f.ANALISE in ultima(), "assinatura no ZapSign não foi percebida: " + ultima())
ok(any(f.MARCA_MOTIVO + COD in g["content"] for g in w.grupo), "motivo não foi ao grupo")


def kit_falha(*a, **k):
    raise zapsign.ErroZapSign("HTTP 500 em models")


zapsign.criar_kit = kit_falha  # ZapSign fora do ar: volta à ficha para gerar à mão, com o motivo
ate_o_resumo_confirmado(8)
fecha_os_dados()
ok("CONTRATO PARA GERAR" in ultima(d.LUCAS["tel"]) and "HTTP 500" in ultima(d.LUCAS["tel"]), "sem a ficha reserva")
ok(f.LINK_CONTRATO not in ultima(), "mandou link sem kit")
zapsign.criar_kit, zapsign.assinatura = orig_kit, orig_ass
os.environ.pop("ZAPSIGN_TOKEN")

# 24. "teste" sozinho: teste completo, espera o briefing da Annie e entra com a etiqueta de verdade
w, cli = Mundo(), Cliente()
conv = Conversas(w)
f._estado.update(teste_janela=None, iniciados=set(), falhas={}, devolvidos=set(), eventos=[], privados={})
w.msg(d.LUCAS["tel"], "CONTACT", "Teste", seg=-600)
ok(f.lead_de_teste(conv, w.agora, d, {"mensagens": []}) is None, "teste completo começou sem briefing")
ok(f.no_teste(iso(w.agora - timedelta(seconds=600)), d), "o próprio 'teste' acordaria o Secretário")
brief = {"sender": "AGENT", "createdAt": iso(w.agora - timedelta(seconds=200)),
         "content": f"🆕 NOVA OPORTUNIDADE\nCONTATO: Dr Lucas ({d.LUCAS['tel']})\nÁREA: Trabalhista — Rescisão Indireta"}
lt = f.lead_de_teste(conv, w.agora, d, {"mensagens": [brief]})
ok(lt and lt["completo"] and lt["inicio"] < lt["quando"] and f.cuida(lt, d), f"lead do teste completo: {lt}")
L = f.Lead(None, d, lt, {"contact": {"id": "c1", "labels": []}}, [], w.agora)
ok(L.teste and L.completo, "Lead sem o modo completo")
w.msg(d.LUCAS["tel"], "CONTACT", "teste fim", seg=-10)
ok(f.lead_de_teste(conv, w.agora, d, {"mensagens": [brief]}) is None, "teste fim não encerrou")
ok(not f.no_teste(iso(w.agora), d), "janela do teste não fechou")

# 25. "teste 94 99999-0000": outro celular faz papel de lead novo; avisos internos só ao Dr. Lucas
w, cli = Mundo(), Cliente()
conv = Conversas(w)
f._estado.update(teste_janela=None, tel_teste=None)
w.msg(d.LUCAS["tel"], "CONTACT", "teste 94 99999-0000", seg=-900)
ok(f.lead_de_teste(conv, w.agora, d, {"mensagens": []}) is None, "teste por número virou lead do Dr. Lucas")
ok(f._estado["tel_teste"] and f._estado["tel_teste"][0] == "5594999990000", f"número do teste: {f._estado['tel_teste']}")
ok(f.no_teste(iso(w.agora - timedelta(seconds=900)), d) and not f.no_teste(iso(w.agora), d),
   "janela do teste por número errada")
w.msg(d.LUCAS["tel"], "CONTACT", "teste fim", seg=-5)
f.lead_de_teste(conv, w.agora, d, {"mensagens": []})
ok(f._estado["tel_teste"] is None, "teste fim não encerrou o teste por número")

# 26. "você é advogada?": desconversa sem afirmar nem negar e segue de onde parou
novo_mundo(situacao="ativo")
n = len(w.env)
cli.intencao = "e_advogada"
lead_diz("você é advogada?")
rodada(2)
msgs = conv.de(TEL)[1]
ok(any(f.RESPOSTAS["advogada"] in m["content"] for m in msgs[-2:]), "não desconversou sobre ser advogada")
ok(f.INTRO_BASICAS in ultima() or "mês e ano" in ultima(), "não repetiu a pergunta depois: " + ultima())
ok("sou advogada" not in f.RESPOSTAS["advogada"].lower(), "a Annie afirmou ser advogada")
ok("—" not in f.RESPOSTAS["advogada"] and ":" not in f.RESPOSTAS["advogada"], "travessão ou dois-pontos na resposta")
cli.intencao = "responde"

# 27. teste vencido não silencia o Dr. Lucas para sempre (bug de 28/11 a 02/12: janela (início, agora) crescia)
ini = T0 - timedelta(days=4)
f._estado.update(teste_janela=(ini, T0))
ok(f.no_teste(iso(ini + timedelta(hours=2)), d), "mensagem dentro das 24 h do teste deixou de ser teste")
ok(not f.no_teste(iso(T0 - timedelta(hours=1)), d), "teste vencido ainda engole as mensagens do Dr. Lucas")
f._estado.update(teste_janela=(ini, None))
ok(not f.no_teste(iso(T0), d), "teste aberto há 4 dias ainda engole as mensagens")
f._estado.update(teste_janela=None)

# 28. caso V8694 (18 a 22/12): aviso de assinatura repetido, "Ok" virando dúvida e pergunta repetida
def reinicia():
    """Plantão novo: memória zerada e o grupo já não mostra os avisos antigos."""
    for k in ("motivados", "feitos", "zapsign_visto"):
        f._estado.pop(k, None)
    w.grupo[:] = [g for g in w.grupo if f.MARCA_MOTIVO not in g["content"]]


def recebidos():
    return sum(f.RECEBI in m["content"] for m in conv.de(TEL)[1])


ate_o_resumo_confirmado(9)
fecha_os_dados()
assina()
ok(recebidos() == 1, "não avisou a assinatura uma vez")
w.grupo.append({"sender": "CONTACT", "senderName": "Dra Danielle", "content": "Maria, pode seguir",
                "createdAt": iso(w.agora + timedelta(seconds=30))})
rodada(1, privados={})
ok(f.SEGUE in ultima(), "OK em frase comum não avisou o cliente: " + ultima())
reinicia()
w.agora += timedelta(days=2)
assina()
rodada(3, privados={})
ok(recebidos() == 1 and not [g for g in w.grupo if f.MARCA_MOTIVO in g["content"]],
   "plantão novo repetiu o aviso de assinatura")
n, ng = len(w.env), len(w.grupo)
lead_diz("Ok, obrigado!")
rodada(3, privados={})
ok((len(w.env), len(w.grupo)) == (n, ng), "'Ok, obrigado!' virou dúvida")
lead_diz("Posso pedir demissão e começar em outra empresa?")
rodada(3, privados={})
ok(f.PASSEI in ultima() and "já assinou" in w.grupo[-1]["content"], "pergunta depois de assinar não foi à equipe")
ng = len(w.grupo)
lead_diz("E o meu FGTS, como fica?")
rodada(3, privados={})
rodada(3, privados={})
ok(len(w.grupo) == ng + 1 and "FGTS" in w.grupo[-1]["content"], "segunda pergunta não foi ao grupo uma vez só")
ok(sum(f.PASSEI in m["content"] for m in conv.de(TEL)[1]) == 1, "repetiu 'vou passar a sua pergunta'")
# conversa que já tinha o aviso repetido depois da decisão (é o estado do V8694): não reabre a decisão
w.msg(TEL, "AGENT", f"*Annie*:\nMaria, recebi {f.RECEBI} pela confiança! Agora {f.ANALISE}.", seg=5)
ok(f.etapa(conv.de(TEL)[1]) == "fim", "aviso repetido reabriu a decisão")
for q in ("ok", "certo", "ta bom", "muito obrigada", "blz"):
    ok(f.cortesia(q), f"'{q}' não é cortesia")
for q in ("ok?", "aqui pede a foto do rg", "ok aqui pede obrigatoriamente a foto do rg", "posso assinar amanha"):
    ok(not f.cortesia(q), f"'{q}' passou por cortesia")

# 15. textos ao cliente sem travessão
for nome in ("PERGUNTAS", "IMPACTO", "RESPOSTAS", "DADOS_CONTRATO"):
    ok("—" not in json.dumps(getattr(f, nome), ensure_ascii=False), f"travessão em {nome}")

print("OK" if not erros else f"{len(erros)} falha(s)")
raise SystemExit(1 if erros else 0)
