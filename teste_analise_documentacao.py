"""Teste da análise da documentação na agenda do EasyJur (Dr. Lucas, 04/12/2026). Dados inventados, sem sistema real."""
import json
import os
import tempfile
import types
import unicodedata
from datetime import date, datetime, timedelta, timezone

for _v in ("SUPABASE_URL", "PLANTAO_LOCAL"):
    os.environ.pop(_v, None)
os.environ["ESTADO_DIR"] = tempfile.mkdtemp()
os.environ["REUNIOES_DIR"] = tempfile.mkdtemp()
os.environ.setdefault("ANTHROPIC_API_KEY", "teste")

import analise_documentacao as A  # noqa: E402
import ficha_cliente as fc  # noqa: E402
import lista_documentos as L  # noqa: E402
import secretaria  # noqa: E402
import secretario_ia as S  # noqa: E402

TEL = "5500000000077"
AGORA = datetime(2026, 12, 5, 13, 0, tzinfo=timezone.utc)        # sexta, 10h de Belém


def sem_acento(t):
    return "".join(c for c in unicodedata.normalize("NFD", t or "") if unicodedata.category(c) != "Mn")


logs = []
BRIEFING = ("📋 *NOVO LEAD — Fulano Teste Ficticio (5500000000077)*\nÁREA: Trabalhista — rescisão indireta\n"
            "Relato: trabalha sem registro há 2 anos, sem folga, CPF 000.000.001-91.\n"
            "🎯 TESES DO CASO: principal=rescisao_indireta")
D = types.SimpleNamespace(
    log=logs.append, sem_acento=sem_acento, DRY_RUN=False, GRUPO="g", EQUIPE=set(), ADVOGADOS=[], BRT=A.BRT,
    classificar=lambda t: ("trabalhista", None), eh_briefing=lambda t: "NOVO LEAD" in t,
    leads_recentes=lambda g, t, agora, janela_h=0: [{"tel": TEL, "nome": "Fulano", "texto": BRIEFING}])


class FakeIA:
    def __init__(self, resposta):
        self.resposta, self.pedidos = resposta, []
        self.messages = self

    def create(self, **k):
        self.pedidos.append(k)
        return types.SimpleNamespace(stop_reason="end_turn",
                                     content=[types.SimpleNamespace(type="text", text=json.dumps(self.resposta))])


MOTIVO = ("🧾 *POR QUE FECHOU V0077 — Fulano (5500000000077)*\nTrabalhista · nota 8/10 · ação judicial\n"
          "*Sustenta:* rescisão indireta por falta de registro\n*Frágil:* sem testemunha confirmada")
CONVERSA = [{"sender": "CONTACT", "content": "trabalho sem carteira faz 2 anos", "createdAt": "2026-12-04T10:00:00Z"},
            {"sender": "AI", "content": "Você não paga nada para começar. Os honorários são de 30% do que você receber. "
                                        "O contrato é assinado pelo celular", "createdAt": "2026-12-04T10:05:00Z"}]


class FakeZ:
    def __init__(self, motivo=True):
        self.enviadas, self.motivo = [], motivo

    def chamar(self, f, **a):
        if f == "ler_grupo":
            return {"mensagens": [{"sender": "AGENT", "content": BRIEFING},
                                  {"sender": "AGENT", "content": "outro caso (5500000000099)"}]
                    + ([{"sender": "AGENT", "content": MOTIVO}] if self.motivo else [])}
        if f == "buscar_conversa_por_telefone":
            return {"conversa": {"id": "claude-conversa-77"}}
        if f == "ler_conversa":
            return {"messages": CONVERSA}
        if f == "enviar_mensagem":
            self.enviadas.append((a["numero"], a["texto"]))
        elif f == "buscar_contatos":
            return {"contatos": [{"id": "claude-contato-77", "name": "Fulano Teste", "phone": TEL}]
                    if a["query"] == TEL else []}
        return {}


class FakeEJ:
    def __init__(self, atendimento_de=None, ja=False):
        self.criadas, self.comentarios, self.atend, self.ja = [], [], atendimento_de, ja

    def chamar(self, f, **a):
        if f == "e_feriado":
            return {"data": {"e_feriado": a["data"] == "2026-12-08"}}
        if f == "list_agenda" and a.get("tipo") == "ATENDIMENTO":
            return {"data": [{"id": 1, "data": "2026-12-03", "id_advogado": self.atend}] if self.atend else []}
        if f == "list_agenda":
            return {"data": [{"id": 9}] if self.ja else []}
        if f == "create_agenda":
            self.criadas.append(a)
            return {"data": {"id": 555}}
        if f == "create_comentario_agenda":
            self.comentarios.append(a)
            return {}
        if f == "list_pessoas":
            return {"data": [{"id": 42, "nome": "Fulano Teste Ficticio"}]}
        return {}


RESPOSTA = {"briefing": "Trabalha sem registro há 2 anos, sem folga; quer sair com os direitos.",
            "tese_principal": "rescisao_indireta", "teses_secundarias": ["inexistente"],
            "analise_recebidos": "Chegou só uma foto (IMG_1.jpg), sem dizer o que é: abrir e conferir.",
            "documentos": [{"documento": "Prints de conversas com o chefe", "detalhe": "", "para_provar":
                            "vínculo e ordens", "prioridade": "recomendavel", "situacao": "conferir"},
                           {"documento": "Carteira de trabalho", "detalhe": "páginas da foto e do contrato",
                            "para_provar": "falta de registro", "prioridade": "imprescindivel", "situacao": "falta"},
                           {"documento": "Comprovantes de pagamento", "detalhe": "", "para_provar": "salário",
                            "prioridade": "imprescindivel", "situacao": "recebido"}],
            "duvidas": ["Tem testemunha do trabalho sem folga?"],
            "motivos_fechamento": "Nota 8/10: falta de registro sustenta a rescisão indireta.",
            "combinado_com_cliente": ["Sem custo para começar; honorários de 30% do que receber."],
            "pontos_de_atencao": ["Sem testemunha confirmada."]}


def doc(assinou="2026-12-05T12:30:00Z"):
    return {"token": "tok1", "name": "Kit Trabalhista - Empregado/Reclamante v2", "status": "signed",
            "created_at": "2026-12-04T10:00:00",
            "answers": [{"variable": "NOME_COMPLETO", "value": "FULANO TESTE FICTICIO"},
                        {"variable": "CPF", "value": "000.000.001-91"}],
            "signers": [{"status": "signed", "name": "FULANO TESTE FICTICIO", "phone_country": "55",
                         "phone_number": "00000000077", "signed_at": assinou}]}


fc.achar_pessoa = lambda dados, d: ({"id": 42, "nome": "Fulano Teste Ficticio"}, "telefone")
secretaria._feriados.clear()

# 1. dia útil seguinte: sexta -> segunda; segunda 07/12 -> quarta 09/12 (08/12 feriado no EasyJur de teste)
ej = FakeEJ()
assert A.proximo_dia_util(ej, date(2026, 12, 4)) == date(2026, 12, 7)
assert A.proximo_dia_util(ej, date(2026, 12, 7)) == date(2026, 12, 9)

# 2. advogado: último atendimento manda; sem atendimento, a área
assert A.advogado_do_caso(FakeEJ(atendimento_de=378457), 42, "trabalhista", D) == ("fernanda", 378457)
assert A.advogado_do_caso(FakeEJ(), 42, "civel", D) == ("lucas", 344268)
assert A.advogado_do_caso(FakeEJ(), None, "trabalhista", D) == ("danielle", 344269)

# 3. assinado em: signed_at do signatário
assert A.assinado_em(doc()) == datetime(2026, 12, 5, 12, 30, tzinfo=timezone.utc)

# 4. processar: agenda TAREFA no dia útil seguinte, descrição completa, CPF fora, sem "Revisão da documentação"
ia = FakeIA(RESPOSTA)
z, ej = FakeZ(), FakeEJ()
r = A.processar(z, ej, doc(), D, AGORA, ia)
(ag,) = ej.criadas
assert ag["tipo"] == "TAREFA" and ag["id_advogado"] == 344269 and ag["data"] == "2026-12-07" and ag["cliente"] == 42
desc = ag["descricao"]
assert desc.startswith("Analisar documentação - Fulano Teste Ficticio\n"), desc[:80]
for trecho in ("1. BRIEFING DO CASO", "2. POR QUE O CONTRATO FOI FECHADO", "Nota 8/10", "3. TESE",
               "4. O QUE FOI COMBINADO", "30% do que receber", "5. PONTOS DE ATENÇÃO", "Sem testemunha confirmada",
               "6. ANÁLISE PRÉVIA", "Imprescindíveis:", "Recomendáveis:", "8. O QUE FALTA", "9. DÚVIDAS DA IA", "Tem testemunha", "reunião complementar", "✅ já chegou",
               "❌ falta", "🔍 talvez"):
    assert trecho in desc, trecho
assert "000.000.001-91" not in desc and "revisao da documentacao" not in sem_acento(desc).lower()
assert "inexistente" not in desc
corpo = ia.pedidos[0]["messages"][0]["content"]
assert "000.000.001-91" not in corpo and "rescisao_indireta" in corpo
assert "POR QUE FECHOU" in corpo and "[Escritório] Você não paga nada" in corpo and "5500000000099" not in corpo
assert corpo.count("NOVO LEAD") == 1   # o briefing não vai duas vezes (grupo)

# 4b. sem o "por que fechou" no grupo: espera até 3 h depois da assinatura; depois segue sem ele
assert A.processar(FakeZ(motivo=False), FakeEJ(), doc(), D, AGORA, FakeIA(RESPOSTA)) == "esperar"
_ej = FakeEJ()
assert A.processar(FakeZ(motivo=False), _ej, doc(), D, AGORA + timedelta(hours=3), FakeIA(RESPOSTA))["agenda"] == 555
print(desc)
print()

# 5. lista básica guardada para a reunião; o plano ao cliente só com o que falta
basica = A.ler_basica(TEL)
assert basica["agenda"] == 555 and len(basica["itens"]) == 3
p = r["pendente"]
texto_cli = p["plano"]["acoes"][0]["texto"]
assert texto_cli.startswith("Olá, Fulano! Para começarmos o seu caso") and "Comprovantes" not in texto_cli, texto_cli
assert "Carteira de trabalho" in texto_cli and "Se tiver, também ajudam:" in texto_cli
assert "lista básica do contrato" in p["plano"]["acoes"][1]["texto"]

# 6. aviso breve, sem Secretário: uma mensagem curta, sem a lista
L.secretario_no_ar = lambda: None
assert A.avisar(z, dict(p, desde=AGORA.isoformat()), AGORA, D)
(num, msg), = z.enviadas
assert num == S.ADVS["danielle"]["tel"]
assert "Coloquei na sua agenda do EasyJur, para segunda, 07/12," in msg and "reunião complementar" in msg, msg
assert "Carteira" not in msg and "pode mandar" not in msg
print(msg)


# 7. com o Secretário no ar: plano guardado, "pode mandar"; ocupado com outro plano: espera
class Sec:
    MARCA, PLANO_VALE = "🧭", timedelta(hours=2)
    ler_iso = staticmethod(S.ler_iso)

    def __init__(self, planos):
        import threading
        self._trava, self.e = threading.Lock(), {"seq": 0, "planos": planos}

    def ler_estado(self):
        return self.e

    def gravar_estado(self, e):
        self.e = e


sec = Sec({})
L.secretario_no_ar = lambda: sec
z = FakeZ()
assert A.avisar(z, p, AGORA, D) and "pode mandar" in z.enviadas[0][1]
assert sec.e["planos"]["danielle"]["acoes"][0]["tipo"] == "mensagem_cliente"
sec = Sec({"danielle": {"criado": AGORA.isoformat(), "id": 1}})
L.secretario_no_ar = lambda: sec
z = FakeZ()
assert A.avisar(z, p, AGORA, D) is False and not z.enviadas

# 8. já existe a agenda: não repete
assert A.processar(FakeZ(), FakeEJ(ja=True), doc(), D, AGORA, FakeIA(RESPOSTA)) is None

# 9. rodada: contrato de antes do NO_AR é ignorado; o novo cria agenda uma vez só
L.secretario_no_ar = lambda: None


class ZS:
    @staticmethod
    def _chamar(m, caminho):
        return {"/docs/velho/": doc("2026-12-03T12:00:00Z"), "/docs/tok1/": doc()}[caminho]


import sys  # noqa: E402
import pasta_cliente as pc  # noqa: E402
sys.modules["zapsign"] = ZS
ej = FakeEJ()
pc._easyjur = lambda d: ej
A.ler_estado().clear()
fc._estado.update(docs=[{"token": "velho"}, {"token": "tok1"}], docs_em="x1")
A.montar = (lambda m: (lambda info, c=None: m(info, FakeIA(RESPOSTA))))(A.montar)
cont = {}
A.rodada(FakeZ(), AGORA, cont, D)
A._estado["visto"] = None
A.rodada(FakeZ(), AGORA, cont, D)
assert len(ej.criadas) == 1 and cont == {"analises_documentacao": 1}, (ej.criadas, cont, logs)
assert not any("Fulano" in x or TEL in x for x in logs), logs

# 10. lista complementar da reunião: leva a básica à IA, abre com "além dos que já pedimos" e comenta na agenda
ia2 = FakeIA({"e_reuniao_de_caso": True, "assunto": "rescisão indireta", "tese_principal": "", "teses_secundarias": [],
              "documentos": [{"documento": "Extrato do FGTS", "detalhe": "", "para_provar": "depósitos faltando",
                              "prioridade": "imprescindivel"}], "para_o_advogado": ""})
R = {"cliente": "Fulano Teste Ficticio", "area": "TRABALHISTA", "lead": False, "docs": [], "advogado": "Dra. Danielle",
     "quando": "2026-12-08 10:00", "texto": "conversa"}
sec = Sec({})
L.secretario_no_ar = lambda: sec
L.contato_do_cliente = lambda *a, **k: {"id": "claude-contato-77", "tel": TEL, "nome": "Fulano Teste"}
z, ej2 = FakeZ(), FakeEJ()
info = L.processar(z, R, D, ej_fn=lambda: ej2, cliente_ia=ia2, agora=AGORA)
assert info and info["item"] == "conversa"
assert "LISTA BÁSICA JÁ PEDIDA" in ia2.pedidos[0]["messages"][0]["content"]
(com,) = ej2.comentarios
assert com["id_agenda"] == 555 and "Extrato do FGTS" in com["comentario"]
msg = z.enviadas[0][1]
assert "lista complementar" in msg and "agenda de análise" in msg, msg
plano = sec.e["planos"]["danielle"]
assert "além dos documentos que já pedimos" in plano["acoes"][0]["texto"]
assert "lista complementar da reunião" in plano["acoes"][1]["texto"]
print()
print(msg)
print("OK")
