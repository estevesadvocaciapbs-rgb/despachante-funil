"""Teste da lista de documentos depois da reunião (pendência 57), com dados inventados e sem acessar sistema nenhum."""
import json
import os
import shutil
import tempfile
import types
import unicodedata
from datetime import datetime, timedelta, timezone

TMP = tempfile.mkdtemp()
os.environ["REUNIOES_DIR"] = TMP
os.environ["ESTADO_DIR"] = tempfile.mkdtemp()
os.environ.setdefault("ANTHROPIC_API_KEY", "teste")

import lista_documentos as L  # noqa: E402
import secretaria as s  # noqa: E402

s.COMECO = datetime(2026, 10, 1, tzinfo=timezone.utc)
AGORA = datetime(2026, 12, 3, 14, 0, tzinfo=timezone.utc)
TEL_CLI = "5594999990001"


def sem_acento(t):
    return "".join(c for c in unicodedata.normalize("NFD", t or "") if unicodedata.category(c) != "Mn")


logs = []
D = types.SimpleNamespace(log=logs.append, sem_acento=sem_acento, DRY_RUN=False)


class FakeIA:
    def __init__(self, resposta):
        self.resposta, self.pedidos = resposta, []
        self.messages = self

    def create(self, **k):
        self.pedidos.append(k)
        bloco = types.SimpleNamespace(type="text", text=json.dumps(self.resposta))
        return types.SimpleNamespace(stop_reason="end_turn", content=[bloco])


class FakeZ:
    def __init__(self, contatos=None):
        self.enviadas, self.notas = [], []
        self.contatos = contatos if contatos is not None else [
            {"id": "claude-contato-1", "name": "Maria Aparecida Souza Cliente Danielle", "phone": TEL_CLI},
            {"id": "claude-contato-2", "name": "Maria Souza Lima", "phone": "5594999990002"},
            {"id": "claude-contato-3", "name": "Grupo Maria Souza", "phone": "120363404465280428"}]

    def chamar(self, f, **a):
        if f == "enviar_mensagem":
            self.enviadas.append((a["numero"], a["texto"], a["assinatura"]))
        elif f == "buscar_contatos":
            q = a["query"]
            if q.isdigit():
                return {"contatos": [c for c in self.contatos if c["phone"] == q]}
            return {"contatos": [c for c in self.contatos if all(w in sem_acento(c["name"]).lower()
                                                                 for w in sem_acento(q).lower().split())]}
        elif f == "salvar_nota_contato":
            self.notas.append(a)
        return {}


RESPOSTA = {"e_reuniao_de_caso": True, "assunto": "rescisão indireta",
            "documentos": [{"documento": "Carteira de trabalho (página da foto e do contrato)", "detalhe": ""},
                           {"documento": "Últimos 3 contracheques", "detalhe": "de agosto a outubro"},
                           {"documento": "Prints das conversas com o \"gerente\"", "detalhe": "CPF 123.456.789-00"}],
            "para_o_advogado": "Confirme se ela tem o termo de rescisão."}
REUNIAO = {"cliente": "MARIA APARECIDA SOUZA - Trabalhista", "area": "TRABALHISTA", "lead": False,
           "docs": ["RG.pdf", "Contrato ZapSign assinado.pdf"], "advogado": "Dra. Danielle",
           "quando": "2026-12-03 10:30", "texto": "[00:00:01] Dra. Danielle: Olá Maria... CPF 987.654.321-00 " * 50}

# 1. a IA recebe o texto mascarado e os arquivos já entregues
ia = FakeIA(RESPOSTA)
res = L.montar(REUNIAO, ia)
corpo = ia.pedidos[0]["messages"][0]["content"]
assert "987.654.321-00" not in corpo and "[CPF]" in corpo and "RG.pdf" in corpo, corpo[:300]
assert len(res["documentos"]) == 3

# 2. celular só com certeza: "Maria Aparecida Souza" casa com 1 contato; "Maria Souza" casa com 2 (não arrisca)
z = FakeZ()
assert L.telefone_do_cliente(z, "MARIA APARECIDA SOUZA - Trabalhista", D) == TEL_CLI
assert L.telefone_do_cliente(z, "Maria Souza", D) is None
assert L.telefone_do_cliente(z, "Maria", D) is None

# 3. advogado: quem gravou recebe; quem não recebe a secretaria (Dra. Diva) vai ao Dr. Lucas
assert L.advogado_de("Dra. Danielle", D)[0]["chave"] == "danielle"
adv, gravou = L.advogado_de("Dra. Diva", D)
assert adv["chave"] == "lucas" and gravou == "Dra. Diva"

# 4. rodada: arquivo vira mensagem D1 ao privado da Dra. Danielle, o texto da reunião some do VPS
with open(os.path.join(TMP, "20261203-103000-ab.json"), "w", encoding="utf-8") as f:
    json.dump(REUNIAO, f)
contagem = {}
L.montar_original = L.montar
L.montar = lambda r, c=None: L.montar_original(r, FakeIA(RESPOSTA))
L.rodada(z, AGORA, contagem, D)
assert contagem == {"listas_documentos": 1}, (contagem, logs)
assert not os.path.exists(os.path.join(TMP, "20261203-103000-ab.json"))
reg = json.load(open(os.path.join(TMP, "feitas", "20261203-103000-ab.json"), encoding="utf-8"))
assert reg["item"] == "D1" and "texto" not in reg and reg["com_celular"]
(numero, msg, assinatura), = z.enviadas
assert numero == s.ADVOGADAS_RESUMO[1]["tel"] and assinatura == "ia"
assert msg.startswith("📋 *Documentos da reunião* — Maria Aparecida Souza, 03/12 10h30"), msg
assert "123.456.789-00" not in msg and "OK D1" in msg and "NÃO D1" in msg
print(msg)
print()
assert not any("Maria" in x or "5594" in x for x in logs), logs  # log sem nome nem telefone

# 5. a secretaria lê o rascunho de várias linhas
conteudo = "*Annie*:\n" + msg
rasc = s.rascunhos_cliente(s.sem_assinatura(conteudo))
assert set(rasc) == {"D1"}, rasc
assert rasc["D1"]["tel"] == TEL_CLI and rasc["D1"]["nome"] == "Maria"
texto = rasc["D1"]["texto"]
assert texto.startswith("Olá, Maria! Como conversamos") and "\n2) Últimos 3 contracheques (de agosto a outubro)" in texto
assert texto.endswith("é só responder esta mensagem."), texto

# 6. comandos aceitos
assert s.classificar_linha("OK D1") == ("CLIENTE", "d1")
assert s.classificar_linha("ok d 1") == ("CLIENTE", "d1")
assert s.classificar_linha("Ok D1 e D3") == ("CLIENTE", "d1 e d3")
assert s.classificar_linha("NÃO D1") == ("NAO_DOC", "d1")
assert s.classificar_linha("Cliente D1: Olá, Maria! Mande a CTPS.")[0] == "CLIENTE_TEXTO"
assert s.classificar_linha("OK 2") == ("OK", "2")          # comando do resumo matinal continua igual
assert s.classificar_linha("não sei") is None and s.classificar_linha("Ok") is None


def m(i, quando, quem, texto):
    return {"id": f"claude-mensagem-{i}", "createdAt": quando.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "sender": quem, "contentType": "CHAT", "content": texto}


ADV = s.ADVOGADAS_RESUMO[1]
msg2 = msg.replace("D1", "D2").replace("10h30", "15h00")


def conversa(resposta):
    return [m(1, AGORA - timedelta(days=1), "AGENT", conteudo),
            m(2, AGORA - timedelta(hours=2), "AGENT", "*Annie*:\n" + msg2),
            m(3, AGORA - timedelta(minutes=1), "CONTACT", resposta)]


# 7. OK D1 (a lista de ontem, com a D2 chegando depois): vai ao cliente com a assinatura dela e vira nota no contato
s._feitos.clear()
z = FakeZ()
s.comandos_do_resumo(z, None, ADV, conversa("OK D1"), AGORA, {})
cli = [e for e in z.enviadas if e[0] == TEL_CLI]
assert len(cli) == 1 and cli[0][2] == "usuario", z.enviadas
assert cli[0][1].startswith("*Dra. Danielle Esteves*:\nOlá, Maria! Como conversamos"), cli[0][1]
assert "✅ Cliente avisado: item D1" in z.enviadas[-1][1], z.enviadas
nota, = z.notas
assert nota["contatoId"] == "claude-contato-1" and nota["visivelIa"] is True
assert nota["conteudo"].startswith("📋 DOCUMENTOS PEDIDOS em ") and "1) Carteira de trabalho" in nota["conteudo"]
assert "Olá" not in nota["conteudo"]

# 8. NÃO D2: nada ao cliente
s._feitos.clear()
z = FakeZ()
s.comandos_do_resumo(z, None, ADV, conversa("Não D2"), AGORA, {})
assert [e[0] for e in z.enviadas] == [ADV["tel"]] and "🗑️ Descartado: item D2" in z.enviadas[0][1], z.enviadas

# 9. CLIENTE D2: texto do advogado no lugar
s._feitos.clear()
z = FakeZ()
s.comandos_do_resumo(z, None, ADV, conversa("Cliente D2: Oi, Maria! Só falta a CTPS.\nObrigada!"), AGORA, {})
cli = [e for e in z.enviadas if e[0] == TEL_CLI]
assert cli and cli[0][1] == "*Dra. Danielle Esteves*:\nOi, Maria! Só falta a CTPS.\nObrigada!", z.enviadas

# 10. no privado do Dr. Lucas (só comandos de cliente) o OK D e o NÃO D também valem
s._feitos.clear()
z = FakeZ()
s.comandos_do_resumo(z, None, s.DR_LUCAS, conversa("NÃO D1"), AGORA, {}, so_cliente=True)
assert "🗑️ Descartado: item D1" in z.enviadas[0][1], z.enviadas

# 11. "CLIENTE TODOS" do resumo matinal não manda listas de documentos
exe = s.Execucao(None, ADV, AGORA.date(), {}, FakeZ(), {"D1": rasc["D1"]}, set())
exe.cliente("todos")
assert exe.linhas == ["❓ Não há rascunhos para clientes no resumo mais recente."], exe.linhas

# 12. reunião sem documentos: aviso curto, sem número D
z = FakeZ()
L.montar = lambda r, c=None: {"e_reuniao_de_caso": False, "assunto": "", "documentos": [], "para_o_advogado": ""}
with open(os.path.join(TMP, "20261203-110000-cd.json"), "w", encoding="utf-8") as f:
    json.dump(dict(REUNIAO, advogado="Dra. Diva"), f)
L.rodada(z, AGORA, {}, D)
(numero, texto_aviso, _), = z.enviadas
assert numero == s.DR_LUCAS["tel"] and "não vi documentos" in texto_aviso and "gravada por Dra. Diva" in texto_aviso
assert "D2" not in texto_aviso

# 13. sem pasta do VPS (reserva do GitHub): não faz nada
os.environ["REUNIOES_DIR"] = os.path.join(TMP, "nao-existe")
L.PASTA = os.environ["REUNIOES_DIR"]
L.rodada(FakeZ(), AGORA, {}, D)

shutil.rmtree(TMP, ignore_errors=True)
print("OK — lista de documentos: IA mascarada, celular com certeza, item D, OK/NÃO/CLIENTE D, nota no contato")


# ---------------------------------------------------------------- 03/12: lista em conversa natural (Secretário com IA)
ESTADO = tempfile.mkdtemp()
os.environ["ESTADO_DIR"] = ESTADO
import secretario_ia as sia  # noqa: E402

L.secretario_no_ar = lambda: sia
L.montar = L.montar_original
TMP = tempfile.mkdtemp()
L.PASTA = TMP
RESPOSTA2 = {"e_reuniao_de_caso": True, "assunto": "rescisão indireta",
             "documentos": [{"documento": "Prints das conversas com o gerente", "detalhe": "",
                             "para_provar": "ordens fora do horário", "prioridade": "recomendavel"},
                            {"documento": "Extrato analítico do FGTS", "detalhe": "pelo aplicativo FGTS",
                             "para_provar": "depósitos faltando", "prioridade": "imprescindivel"}],
             "para_o_advogado": "Ela disse que não tem contracheques; extrato bancário pode substituir."}

# 9. a base do escritório vai à IA (documentos por caso + DJEN só das teses da área), recomendável vai para o fim
ia = FakeIA(RESPOSTA2)
res2 = L.montar(REUNIAO, ia)
base = ia.pedidos[0]["system"][1]["text"]
assert "Documentos por tipo de caso" in base and "Rescisão indireta" in base, base[:200]
assert ia.pedidos[0]["model"] == "claude-opus-5-5"
assert [x["prioridade"] for x in res2["documentos"]] == ["imprescindivel", "recomendavel"]
prev = L.conhecimento("PREVIDENCIÁRIO")
assert "### Rescisão indireta" not in prev and "### Rescisão indireta" in base

# 10. vira plano do Secretário e mensagem sem código ao privado dela
z = FakeZ()
L.montar = lambda r, c=None: L.montar_original(r, FakeIA(RESPOSTA2))
with open(os.path.join(TMP, "20261203-150000-cd.json"), "w", encoding="utf-8") as f:
    json.dump(REUNIAO, f)
contagem = {}
L.rodada(z, AGORA, contagem, D)
assert contagem == {"listas_documentos": 1}, (contagem, logs)
(numero, msg, _), = z.enviadas
assert numero == ADV["tel"] and msg.startswith("🧭 Dra. Danielle, li a reunião de ") and "às 10h30, com *Maria Aparecida Souza*" in msg
assert "D1" not in msg and "OK D" not in msg and "Posso mandar?" in msg and "assinada pela senhora" in msg
assert "1. Extrato analítico do FGTS — _depósitos faltando_" in msg and "Se tiver, também ajudam:\n2. Prints" in msg
print(msg)
print()
e = sia.ler_estado()
plano = e["planos"]["danielle"]
assert plano["origem"] == "lista_documentos" and [a["tipo"] for a in plano["acoes"]] == ["mensagem_cliente", "nota"]
assert "1) Extrato analítico do FGTS (pelo aplicativo FGTS)\nSe tiver, também ajudam:\n2) Prints" in plano["acoes"][0]["texto"]

# 11. "pode mandar" depois de o plantão reiniciar (contatos em memória zerados): vai assinado e vira nota
sia._estado["contatos"].clear()
z2 = FakeZ()
resposta = sia.atender(types.SimpleNamespace(zaia=z2), None, "danielle", [], [m(9, AGORA, "CONTACT", "pode mandar")],
                       e, AGORA + timedelta(hours=20))
assert "Feito" in resposta and "⚠️" not in resposta, resposta
(tel, texto, assin), = z2.enviadas
assert tel == TEL_CLI and assin == "usuario" and texto.startswith("*Dra. Danielle Esteves*:\nOlá, Maria!")
assert z2.notas[0]["conteudo"].startswith("📋 DOCUMENTOS PEDIDOS em ") and "danielle" not in e["planos"]

# 12. com outro plano esperando, a lista espera a vez (sem chamar a IA de novo)
e["planos"]["danielle"] = {"id": 99, "criado": sia.iso(AGORA), "acoes": []}
sia.gravar_estado(e)
z = FakeZ()
with open(os.path.join(TMP, "20261203-160000-ef.json"), "w", encoding="utf-8") as f:
    json.dump(REUNIAO, f)
chamadas = []
L.montar = lambda r, c=None: chamadas.append(1) or L.montar_original(r, FakeIA(RESPOSTA2))
L.rodada(z, AGORA, {}, D)
assert not z.enviadas and len(chamadas) == 1
assert "_res" in json.load(open(os.path.join(TMP, "20261203-160000-ef.json"), encoding="utf-8"))
L.rodada(z, AGORA + timedelta(minutes=30), {}, D)
assert not z.enviadas and len(chamadas) == 1
L.rodada(z, AGORA + timedelta(hours=3), {}, D)  # o outro plano venceu (2 h): agora vai
assert len(z.enviadas) == 1 and len(chamadas) == 1 and not os.path.exists(os.path.join(TMP, "20261203-160000-ef.json"))

# 13. ela trata de outro assunto: a lista fica de lado e volta depois; correção da lista herda a origem
e = sia.ler_estado()
lista = e["planos"]["danielle"]
cid = lista["acoes"][0]["contato_id"]
sia.guardar_plano(e, "danielle", {"id": 500, "criado": sia.iso(AGORA), "acoes": [
    {"tipo": "mensagem_cliente", "contato_id": cid, "texto": "Olá! Só o extrato do FGTS."}]})
assert e["planos"]["danielle"]["origem"] == "lista_documentos" and not e.get("planos_espera")
sia.guardar_plano(e, "danielle", {"id": 501, "criado": sia.iso(AGORA), "acoes": [{"tipo": "tarefa", "titulo": "x"}]})
assert e["planos_espera"]["danielle"][0]["id"] == 500
e["planos"].pop("danielle")
sia.gravar_estado(e)
z = FakeZ()
L.retomar_listas(z, AGORA + timedelta(hours=4), D)
assert sia.ler_estado()["planos"]["danielle"]["id"] == 500 and "voltando à lista" in z.enviadas[0][1]
print("fluxo em conversa: ok")
shutil.rmtree(ESTADO, ignore_errors=True)
shutil.rmtree(TMP, ignore_errors=True)

# 14. lead sem pasta (03/12): área pela triagem da Za.Ia, nunca "todas as teses"; tese apontada e gravada
assert "(chave: " not in L.conhecimento("") and "(chave: " in L.conhecimento("TRABALHISTA")
BRIEF = "🆕 NOVA OPORTUNIDADE\nÁREA: Trabalhista — Rescisão Indireta: Outros Motivos\nLead: Maria Aparecida Souza"
D.GRUPO = "claude-grupo-1"
D.leads_recentes = lambda g, t, a, janela_h=0: [{"nome": "Maria Aparecida Souza", "tel": TEL_CLI, "texto": BRIEF}]
D.classificar = lambda texto: ("trabalhista", None) if "Trabalhista" in texto else (None, None)
LEAD = dict(REUNIAO, area="", lead=True, cliente="Maria Aparecida Souza")
RESP3 = dict(RESPOSTA2, tese_principal="rescisao_indireta", teses_secundarias=["inexistente", "rescisao_indireta"])
ia = FakeIA(RESP3)
z = FakeZ()
L.montar = lambda r, c=None: L.montar_original(r, ia)
info = L.processar(z, LEAD, D, agora=AGORA)
corpo = ia.pedidos[0]["messages"][0]["content"]
assert corpo.startswith("ÁREA: trabalhista") and "TRIAGEM DA ZA.IA (roteiro em que a Annie encaixou o lead): Trabalhista" in corpo
assert "(chave: rescisao_indireta)" in ia.pedidos[0]["system"][1]["text"]
reg = L.ler_teses(TEL_CLI)
assert reg["area"] == "trabalhista" and reg["principal"] == "rescisao_indireta" and reg["secundarias"] == [], reg
msg = z.enviadas[0][1]
assert "o caso se encaixa principalmente em *" in msg, msg[:300]
# na próxima reunião do mesmo cliente, a tese gravada volta como ponto de partida (sem ler a Za.Ia)
D.leads_recentes = lambda *a, **k: (_ for _ in ()).throw(AssertionError("não devia ler a triagem"))
ia2 = FakeIA(RESP3)
L.montar = lambda r, c=None: L.montar_original(r, ia2)
e = sia.ler_estado(); e["planos"].pop("danielle", None); sia.gravar_estado(e)
L.processar(FakeZ(), dict(REUNIAO, area="", lead=True, cliente="Maria Aparecida Souza"), D, agora=AGORA)
assert "TESES JÁ APONTADAS (fechador ou roteiro): rescisao_indireta" in ia2.pedidos[0]["messages"][0]["content"]
print("tese do lead: ok")

# 15. a linha que o roteiro de atendimento grava no briefing da Za.Ia
assert L.teses_marcadas("ÁREA: Trabalhista\n🎯 TESES DO CASO: principal=rescisao_indireta; secundarias=jornada, xyz") == (
    "rescisao_indireta", ["jornada"])
assert L.teses_marcadas("sem marca") == ("", [])
print("marca do roteiro: ok")
