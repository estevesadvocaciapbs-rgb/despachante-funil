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
