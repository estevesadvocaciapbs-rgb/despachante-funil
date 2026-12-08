"""Testes do andamento_cliente (D109). Dados fictícios; nada sai para a rede."""
import json
import os
import sys
import tempfile
import types
from datetime import datetime, timedelta, timezone

PASTA = tempfile.mkdtemp()
os.environ["ESTADO_DIR"] = PASTA

import andamento_cliente as ac  # noqa: E402

assert ac.advs_ligados() == [], "desligado por padrão"
os.environ["ANDAMENTO_CLIENTE_ADVS"] = "lucas"
import secretario_ia as sec  # noqa: E402
import lista_documentos  # noqa: E402

BRT = ac.BRT
falhas = []


def ok(cond, nome):
    print(("OK  " if cond else "FALHOU ") + nome)
    if not cond:
        falhas.append(nome)


def iso(dt):
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


d = types.SimpleNamespace(
    EQUIPE={"5524992432455"}, DRY_RUN=False, LUCAS={"curto": "Dr. Lucas", "tel": "5524992432455"},
    log=lambda m: print("   log:", m),
    ler_iso=lambda t: datetime.fromisoformat(t.replace("Z", "+00:00")),
    escrita_por_humano=lambda m: m.get("sender") == "USER" and m.get("senderName") not in ("", None, "Automação"))

# ---------------------------------------------------------------- regex
for t in ["Boa tarde, alguma novidade do meu processo?", "Doutor, como está o meu caso?", "já saiu a sentença?",
          "e o processo, teve alguma resposta?", "Tem previsão de quando vou receber?", "Alguma notícia?"]:
    ok(ac.e_pergunta(t), f"pergunta: {t}")
for t in ["Bom dia", "Quero marcar uma consulta", "Mandei o RG", "obrigado doutor"]:
    ok(not ac.e_pergunta(t), f"não é pergunta: {t}")

# ---------------------------------------------------------------- pergunta pendente
agora = datetime(2026, 12, 8, 14, 0, tzinfo=BRT)
msgs = [{"id": "m1", "sender": "CONTACT", "content": "alguma novidade do processo?", "createdAt": iso(agora - timedelta(days=1))},
        {"id": "m2", "sender": "CONTACT", "content": "Doutor, e o meu processo?", "createdAt": iso(agora - timedelta(minutes=10))}]
m, vezes = ac.pergunta_pendente(msgs, agora, d)
ok(m and m["id"] == "m2" and vezes == 2, "acha a última pergunta e conta 2 em 3 dias")
ok(ac.urgente(m, vezes), "2 perguntas = urgente")
resp = msgs + [{"id": "m3", "sender": "USER", "senderName": "Thalyta", "content": "Vou ver", "createdAt": iso(agora - timedelta(minutes=5))}]
ok(ac.pergunta_pendente(resp, agora, d)[0] is None, "humano respondeu depois: ignora")
annie = msgs + [{"id": "m4", "sender": "AI", "content": "Vou avisar o doutor", "createdAt": iso(agora - timedelta(minutes=5))}]
ok(ac.pergunta_pendente(annie, agora, d)[0] is not None, "só a Annie respondeu: segue")
velha = [{"id": "m5", "sender": "CONTACT", "content": "alguma novidade?", "createdAt": iso(agora - timedelta(hours=8))}]
ok(ac.pergunta_pendente(velha, agora, d)[0] is None, "pergunta mais velha que 6 h: ignora")

# ---------------------------------------------------------------- horários
ok(ac.hora_de_entregar(datetime(2026, 12, 8, 8, 25, tzinfo=BRT), None), "8h25 de terça entrega")
ok(not ac.hora_de_entregar(datetime(2026, 12, 8, 8, 25, tzinfo=BRT), iso(datetime(2026, 12, 8, 8, 21, tzinfo=BRT))),
   "8h25 depois de entregar às 8h21: não repete")
ok(not ac.hora_de_entregar(datetime(2026, 12, 8, 12, 0, tzinfo=BRT), iso(datetime(2026, 12, 8, 8, 21, tzinfo=BRT))),
   "meio-dia não entrega")
ok(ac.hora_de_entregar(datetime(2026, 12, 8, 18, 30, tzinfo=BRT), iso(datetime(2026, 12, 8, 8, 21, tzinfo=BRT))),
   "18h30 entrega")
ok(not ac.hora_de_entregar(datetime(2026, 12, 12, 8, 30, tzinfo=BRT), None), "sábado não entrega")


# ---------------------------------------------------------------- rodada ponta a ponta (fakes)
class Zaia:
    def __init__(self, msgs):
        self.msgs, self.enviadas = msgs, []

    def chamar(self, nome, **k):
        if nome == "listar_conversas":
            return {"atendimentos": [
                {"conversa": {"id": "c1", "status": "OPEN"}, "phone": "5594999990000",
                 "contact": {"id": "k1", "name": "Maria Teste"}},
                {"conversa": {"id": "c2", "status": "OPEN"}, "phone": "5524992432455", "contact": {"id": "k2"}}]}
        if nome == "ler_conversa":
            return {"messages": self.msgs}
        if nome == "enviar_mensagem":
            self.enviadas.append(k)
            return {}
        raise AssertionError(nome)


class EJ:
    def __init__(self):
        self.chamadas = []

    def chamar(self, nome, **k):
        self.chamadas.append(nome)
        if nome == "list_pessoas":
            return {"data": [{"id": 1}]}
        if nome == "list_processos":
            return {"data": [{"numero": "0000001-11.2025.8.14.0040", "id_advogado": 344268, "titulo_acao": "Ação X",
                              "area_info": {"nome": "Cível"}, "resultado_label": "Recursal"}]}
        if nome == "recepcao_processos_do_cliente":
            return {"data": {"processos": [{"numero_cnj": "0000001-11.2025.8.14.0040",
                                            "andamentos": [{"data": "2026-12-05", "texto": "Conclusos para julgamento"}]}]}}
        if nome == "list_publicacoes":
            return {"data": [{"id": 9, "dataPublicacao": "2026-12-04", "nomeDiario": "DJEN"}]}
        if nome == "get_publicacao":
            return {"data": {"conteudoPublicacao": "Intimação das partes.", "inteiroTeor": ""}}
        raise AssertionError(nome)


class IA:
    def __init__(self, res):
        self.res, self.messages, self.pedidos = res, self, []

    def create(self, **k):
        self.pedidos.append(k)
        return types.SimpleNamespace(stop_reason="end_turn",
                                     content=[types.SimpleNamespace(type="text", text=json.dumps(self.res))])


RES = {"e_pergunta_de_andamento": True, "processo": "0000001-11.2025.8.14.0040",
       "o_que_achei": "05/12: conclusos para julgamento.", "rascunho": "Olá, Maria! O processo está com o juiz para decidir.",
       "falta_completar": False, "aviso": ""}

lista_documentos.secretario_no_ar = lambda: sec
sec._arquivo = lambda: os.path.join(PASTA, "sec.json")

# 1) pergunta única ao meio-dia: guarda, não entrega
ac._mem["ultima"] = None
z = Zaia([{"id": "p1", "sender": "CONTACT", "content": "alguma novidade do meu processo?",
           "createdAt": iso(datetime(2026, 12, 8, 11, 50, tzinfo=BRT))}])
ej, ia = EJ(), IA(RES)
cont = {}
ac.rodada(z, lambda: ej, datetime(2026, 12, 8, 12, 0, tzinfo=BRT), cont, d, ia)
ok(cont.get("andamento_rascunhos") == 1 and not z.enviadas, "meio-dia: rascunho guardado, nada enviado")
ok("DADOS DO EASYJUR" in ia.pedidos[0]["messages"][0]["content"] and "Conclusos" in ia.pedidos[0]["messages"][0]["content"],
   "IA recebe os andamentos do EasyJur")
e = ac.ler(datetime(2026, 12, 8, 12, 0, tzinfo=BRT))
ok(len(e["fila"]["lucas"]) == 1, "fila do Dr. Lucas com 1 item")

# 2) mesma mensagem de novo: não repete
ac._mem["ultima"] = None
ac.rodada(z, lambda: ej, datetime(2026, 12, 8, 12, 10, tzinfo=BRT), cont, d, ia)
ok(len(ia.pedidos) == 1, "mesma pergunta não gera segundo rascunho")

# 3) 18h20: entrega o lote como plano do Secretário
ac._mem["ultima"] = None
z2 = Zaia([])
ac.rodada(z2, lambda: ej, datetime(2026, 12, 8, 18, 21, tzinfo=BRT), cont, d, ia)
ok(len(z2.enviadas) == 1 and z2.enviadas[0]["numero"] == "5524992432455", "18h21: uma mensagem ao Dr. Lucas")
txt = z2.enviadas[0]["texto"] if z2.enviadas else ""
ok("Maria Teste" in txt and "Olá, Maria!" in txt and "*sim*" in txt, "mensagem traz nome, rascunho e pergunta")
es = sec.ler_estado()
p = es["planos"].get("lucas") or {}
ok(p.get("origem") == "andamento_cliente" and p["acoes"][0]["tipo"] == "mensagem_cliente"
   and p["acoes"][0]["contato_id"] == "k1" and p["contatos"]["k1"]["tel"] == "5594999990000", "plano do Secretário montado")
ok(not ac.ler(datetime(2026, 12, 8, 18, 21, tzinfo=BRT))["fila"]["lucas"], "fila esvaziada")

# 4) urgente (2 perguntas) com plano já aberto: espera
ac._mem["ultima"] = None
z3 = Zaia([{"id": "u1", "sender": "CONTACT", "content": "alguma novidade?", "createdAt": iso(datetime(2026, 12, 8, 9, 0, tzinfo=BRT))},
           {"id": "u2", "sender": "CONTACT", "content": "e o meu processo??", "createdAt": iso(datetime(2026, 12, 8, 18, 40, tzinfo=BRT))}])
ac.rodada(z3, lambda: ej, datetime(2026, 12, 8, 18, 45, tzinfo=BRT), cont, d, ia)
ok(not z3.enviadas, "urgente com plano aberto: espera a vez")
with sec._trava:
    es = sec.ler_estado()
    es["planos"].pop("lucas")
    sec.gravar_estado(es)
ac._mem["ultima"] = None
ac.rodada(Zaia([]), lambda: ej, datetime(2026, 12, 8, 18, 51, tzinfo=BRT), cont, d, ia)
ok(sec.ler_estado()["planos"].get("lucas", {}).get("origem") == "andamento_cliente", "plano liberado: urgente sai na hora")

# 5) cliente de outro advogado: ignora
ac._mem["ultima"] = None
ej2 = EJ()
ej2.chamar = (lambda orig: lambda nome, **k: ({"data": [{"numero": "1", "id_advogado": 344269}]}
                                              if nome == "list_processos" else orig(nome, **k)))(ej2.chamar)
ia2 = IA(RES)
ac.rodada(Zaia([{"id": "o1", "sender": "CONTACT", "content": "alguma novidade?",
                 "createdAt": iso(datetime(2026, 12, 9, 10, 0, tzinfo=BRT))}]),
          lambda: ej2, datetime(2026, 12, 9, 10, 5, tzinfo=BRT), cont, d, ia2)
ok(not ia2.pedidos, "processo da Dra. Danielle: não mexe (piloto só Dr. Lucas)")

# 6) IA diz que não era pergunta de andamento
ac._mem["ultima"] = None
ia3 = IA(dict(RES, e_pergunta_de_andamento=False, rascunho=""))
ac.rodada(Zaia([{"id": "n1", "sender": "CONTACT", "content": "já saiu o resultado do exame",
                 "createdAt": iso(datetime(2026, 12, 9, 10, 0, tzinfo=BRT))}]),
          lambda: EJ(), datetime(2026, 12, 9, 10, 6, tzinfo=BRT), cont, d, ia3)
ok(cont.get("andamento_nao_era") == 1, "IA descarta o que não é andamento")

# 7) contexto do Secretário rotula a origem nova
ok("respostas a clientes" in open("secretario_ia.py", encoding="utf-8").read(), "rótulo novo no Secretário")

print("\n" + ("TUDO OK" if not falhas else f"{len(falhas)} FALHA(S): {falhas}"))
sys.exit(1 if falhas else 0)
