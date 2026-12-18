"""Testes do secretário com IA (03/12), sem chamar a API, a Za.Ia nem o EasyJur (falsos). Dados fictícios.
Rodar: python teste_secretario_ia.py"""
import hashlib
import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

os.environ.setdefault("ZAIA_TOKEN", "x")
os.environ.setdefault("EASYJUR_TOKEN", "x")
os.environ["ANTHROPIC_API_KEY"] = "teste"
os.environ["ESTADO_DIR"] = tempfile.mkdtemp()
import despachante as d  # noqa: E402,F401
import secretario_ia as s  # noqa: E402

LUCAS, DANI = s.ADVS["lucas"]["tel"], s.ADVS["danielle"]["tel"]
CLI_TEL, CLI_ID = "5594900005555", "claude-contato-900"
T0 = datetime(2026, 12, 3, 13, 0, tzinfo=timezone.utc)  # quinta, 10h BRT
erros = []


def ok(cond, msg):
    if not cond:
        erros.append(msg)
        print("FALHOU:", msg)


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%S.000Z")


class Zaia:
    """Za.Ia falsa: conversas por telefone, contatos e o registro de tudo o que foi chamado."""

    def __init__(self):
        self.conv, self.feito, self.quebrado = {}, [], False

    def msg(self, tel, sender, texto, quando, tipo="CHAT"):
        c = self.conv.setdefault(tel, [])
        c.append({"id": f"m{len(c)}-{tel[-4:]}", "sender": sender, "content": texto, "contentType": tipo,
                  "createdAt": iso(quando)})

    def chamar(self, f, **a):
        self.feito.append((f, a))
        if f == "buscar_conversa_por_telefone":
            msgs = self.conv.get(a["telefone"])
            if not msgs:
                return {"conversa": None}
            return {"conversa": {"id": "conv-" + a["telefone"], "lastMessageAt": msgs[-1]["createdAt"],
                                 "contact": {"id": "contato-" + a["telefone"][-4:]}}}
        if f == "ler_conversa":
            return {"messages": list(self.conv.get(a["conversaId"][5:], []))}
        if f == "buscar_contatos":
            return {"contatos": [{"id": CLI_ID, "name": "Cliente Fictício da Silva", "phone": CLI_TEL,
                                  "etiquetas": [{"nome": "CLIENTE"}]}]}
        if f == "enviar_mensagem":
            self.msg(a["numero"], "USER", a["texto"], AGORA[0])
        if f == "ler_grupo":
            return {"mensagens": list(self.conv.get(a["grupoId"], []))}
        if f == "enviar_mensagem_grupo":
            self.msg(a["grupoId"], "AGENT", a["texto"], AGORA[0])
        return {"ok": True}

    def enviados(self, tel=None):
        return [a for f, a in self.feito if f == "enviar_mensagem" and (tel is None or a["numero"] == tel)]


class EJ:
    def __init__(self):
        self.feito = []

    def chamar(self, f, **a):
        self.feito.append((f, a))
        if f == "list_agenda":
            return {"data": []}
        if f == "list_pessoas":
            return {"data": [{"id": 555, "nome": "Cliente Fictício da Silva"}]}
        if f == "create_agenda":
            return {"data": {"id": 777}}
        return {"data": []}


class Sis(s.Sistemas):
    def __init__(self, z, ej):
        self._zf, self._ejf = z, ej

    @property
    def zaia(self):
        return self._zf

    def ej(self, f, **a):
        return self._ejf.chamar(f, **a)


def bloco_texto(t):
    return SimpleNamespace(type="text", text=t)


def bloco_ferramenta(nome, entrada, n=[0]):
    n[0] += 1
    return SimpleNamespace(type="tool_use", name=nome, input=entrada, id=f"tu{n[0]}")


class Modelo:
    """Cliente da Anthropic falso: devolve as respostas do roteiro, uma por chamada, e guarda o que recebeu."""

    def __init__(self):
        self.roteiro, self.recebido = [], []
        self.messages = self

    def create(self, **k):
        self.recebido.append(json.loads(json.dumps(k, default=lambda o: getattr(o, "__dict__", str(o)))))
        blocos = self.roteiro.pop(0)
        usa = any(b.type == "tool_use" for b in blocos)
        return SimpleNamespace(content=blocos, stop_reason="tool_use" if usa else "end_turn",
                               usage=SimpleNamespace(input_tokens=1000, output_tokens=200,
                                                     cache_read_input_tokens=3000, cache_creation_input_tokens=0))


AGORA = [T0]
z, ej, modelo = Zaia(), EJ(), Modelo()
S = Sis(z, ej)
e = s.ler_estado()


def volta(seg=30):
    AGORA[0] = AGORA[0] + timedelta(seconds=seg)
    s.rodada(S, modelo, e, AGORA[0])


def ultima_para(tel):
    env = z.enviados(tel)
    return env[-1]["texto"] if env else ""


# 1. primeira volta: só marca o ponto de partida, não responde o passado
z.msg(LUCAS, "CONTACT", "pedido antigo", T0 - timedelta(hours=3))
z.msg(DANI, "CONTACT", "pedido antigo", T0 - timedelta(hours=3))
z.msg(s.ADVS["fernanda"]["tel"], "CONTACT", "pedido antigo", T0 - timedelta(hours=3))
volta(0)
ok(not z.enviados() and not modelo.recebido, "respondeu mensagem de antes do plantão")

# 2. rajada: mensagem de 3 s atrás espera; depois de 8 s vai ao modelo, que consulta e propõe o plano
z.msg(LUCAS, "CONTACT", "[áudio] manda uma mensagem pro cliente fictício dizendo que a audiência foi marcada",
      AGORA[0] + timedelta(seconds=27), tipo="PTT")
volta(30)
ok(not modelo.recebido, "respondeu antes de o advogado terminar de mandar")
modelo.roteiro = [
    [bloco_ferramenta("buscar_contato", {"busca": "cliente fictício"})],
    [bloco_ferramenta("propor_plano", {"acoes": [{"tipo": "mensagem_cliente", "contato_id": CLI_ID,
                                                  "texto": "Olá! Sua audiência foi marcada. Depois explico os detalhes."}]})],
    [bloco_texto("Deixa eu ver se entendi:")],
]
volta(30)
r = ultima_para(LUCAS)
ok(r.startswith("🧭") and "Posso fazer?" in r and "Cliente Fictício" in r, f"plano mal mostrado: {r!r}")
ok(not z.enviados(CLI_TEL), "mandou ao cliente sem o sim")
ok(all(a["assinatura"] == "ia" for a in z.enviados(LUCAS)), "resposta ao advogado sem assinatura ia")
ok(CLI_TEL not in json.dumps(modelo.recebido), "telefone do cliente foi ao modelo")
ok(modelo.recebido[0]["system"][0]["cache_control"]["type"] == "ephemeral", "system sem cache")
ok(modelo.recebido[0]["output_config"]["effort"] == s.ESFORCO and modelo.recebido[0]["model"] == s.MODELO,
   "modelo/esforço errado")
ok("[áudio]" in json.dumps(modelo.recebido[0]["messages"][0], ensure_ascii=False), "áudio não foi como texto")

# 3. "sim" executa o plano sem chamar o modelo; assinatura do advogado + assinatura "usuario"
n_modelo = len(modelo.recebido)
z.msg(LUCAS, "CONTACT", "Sim, pode", AGORA[0] + timedelta(seconds=5))
volta(30)
env = z.enviados(CLI_TEL)
ok(len(env) == 1 and env[0]["assinatura"] == "nenhuma" and env[0]["texto"].startswith("*Dr. Lucas*:\n"),
   f"mensagem ao cliente errada: {env}")
ok(len(modelo.recebido) == n_modelo, "o sim passou pelo modelo")
ok("Feito" in ultima_para(LUCAS) and "✅" in ultima_para(LUCAS), "não confirmou o feito")
ok("lucas" not in e["planos"], "plano não foi apagado depois de feito")

# 4. "sim" solto sem plano: não chama o modelo nem responde
n_env = len(z.enviados())
z.msg(LUCAS, "CONTACT", "ok", AGORA[0] + timedelta(seconds=5))
volta(30)
ok(len(z.enviados()) == n_env and len(modelo.recebido) == n_modelo, "respondeu a um ok solto")

# 5. plano e "não": descarta
modelo.roteiro = [[bloco_ferramenta("propor_plano", {"acoes": [
    {"tipo": "tarefa", "titulo": "Ligar para o cliente", "responsavel": "thalyta"}]})], [bloco_texto("Entendi:")]]
z.msg(LUCAS, "CONTACT", "cria uma tarefa pra Thalyta ligar pro cliente", AGORA[0] + timedelta(seconds=5))
volta(30)
ok("lucas" in e["planos"], "plano da tarefa não foi guardado")
z.msg(LUCAS, "CONTACT", "Não", AGORA[0] + timedelta(seconds=5))
volta(30)
ok("lucas" not in e["planos"] and not any(f == "criar_tarefa" for f, _ in z.feito), "o não não descartou")

# 6. plano inválido volta como erro ao modelo (contato que ele não buscou), e ele corrige
modelo.roteiro = [
    [bloco_ferramenta("propor_plano", {"acoes": [{"tipo": "nota", "contato_id": "claude-contato-1", "texto": "x"}]})],
    [bloco_texto("Não achei esse cliente. Qual o nome completo?")],
]
z.msg(LUCAS, "CONTACT", "anota no cliente tal", AGORA[0] + timedelta(seconds=5))
volta(30)
res = modelo.recebido[-1]["messages"][-1]["content"][0]
ok(res.get("is_error") and "contato desconhecido" in res["content"], f"erro de validação não voltou: {res}")
ok("lucas" not in e["planos"], "plano inválido foi guardado")

# 7. compromisso no EasyJur pelo plano: vira ficha do agenda_robo e grava só depois do sim.
#    Pedido sem falar do Google (05/12): o plano pergunta e o "sim" leva também ao Google Agenda de quem pediu.
import agenda_advogado  # noqa: E402
import agenda_google  # noqa: E402
espelhos = []
_ag_antigo = (agenda_google.configurado, agenda_google._chamar)
agenda_google.configurado = lambda: True
agenda_google._chamar = lambda corpo, timeout=60, url=None: (espelhos.append(corpo) or
                                                             {"ok": True, "feito": "criado", "modo": "convite"})
os.environ["AGENDA_GOOGLE_EMAILS"] = "lucas=ficticio.lucas@gmail.com"
os.environ["AGENDA_ADVOGADO"] = "1"
modelo.roteiro = [[bloco_ferramenta("propor_plano", {"acoes": [
    {"tipo": "compromisso", "op": "novo", "tipo_agenda": "ATENDIMENTO", "advogado": "lucas", "advogado2": "danielle",
     "data": "07/12/2026", "hora": "14:30", "cliente_nome_completo": "Cliente Fictício da Silva",
     "descricao": "Coleta de informações"}]})], [bloco_texto("Deixa eu ver se entendi:")]]
z.msg(LUCAS, "CONTACT", "marca o cliente segunda 14h30 comigo e a Dani", AGORA[0] + timedelta(seconds=5))
volta(30)
r = ultima_para(LUCAS)
ok("• Quando: segunda, 07/12, às 14:30" in r and "• Junto: Dra. Danielle" in r and "• Cliente: Cliente Fictício da Silva" in r
   and "• Descrição: Coleta de informações" in r and " · " not in r.split("Pôr na agenda", 1)[1],
   f"compromisso mal descrito (em tópicos, um dado por linha): {r!r}")
ok("Quer que eu coloque também no seu Google Agenda?" in r, f"plano não perguntou do Google Agenda: {r!r}")
ok(not any(f == "create_agenda" for f, _ in ej.feito), "gravou no EasyJur sem o sim")
ok(not espelhos, "foi ao Google Agenda antes do sim")
z.msg(LUCAS, "CONTACT", "pode", AGORA[0] + timedelta(seconds=5))
volta(30)
cria = [a for f, a in ej.feito if f == "create_agenda"]
ok(len(cria) == 1 and cria[0]["id_advogado"] == 344268 and cria[0]["id_advogado2"] == 344269
   and cria[0]["hora_inicio"] == "14:30" and cria[0]["hora_fim"] == "15:00" and "[IA" in cria[0]["descricao"] and cria[0]["cliente"] == 555,
   f"agenda gravada errada: {cria}")
ok("agenda nº 777" in ultima_para(LUCAS), "não informou o número da agenda")
ok(len(espelhos) == 1 and espelhos[0]["op"] == "criar" and espelhos[0]["calendario"] == "ficticio.lucas@gmail.com"
   and espelhos[0]["marca"] == "ej777", f"o sim não levou ao Google Agenda de quem pediu: {espelhos}")
ok("Google Agenda" in ultima_para(LUCAS), "resposta não disse que foi ao Google Agenda")

# 7b. "só no EasyJur" (google=false): sem pergunta e sem Google; pedido do Google (google=true): sem pergunta, vai
for google, esperado in ((False, 0), (True, 1)):
    espelhos.clear()
    modelo.roteiro = [[bloco_ferramenta("propor_plano", {"acoes": [
        {"tipo": "compromisso", "op": "novo", "tipo_agenda": "TAREFA", "advogado": "lucas", "data": "08/12/2026",
         "hora": "09:00", "descricao": "Revisar peça fictícia", "google": google}]})], [bloco_texto("Confere:")]]
    z.msg(LUCAS, "CONTACT", "marca terça 9h revisar a peça" + (" e põe no Google também" if google else " só no EasyJur"),
          AGORA[0] + timedelta(seconds=5))
    volta(30)
    r = ultima_para(LUCAS)
    ok("Quer que eu coloque" not in r and (("também no seu Google Agenda" in r) == google),
       f"plano com google={google} mal descrito: {r!r}")
    z.msg(LUCAS, "CONTACT", "pode", AGORA[0] + timedelta(seconds=5))
    volta(30)
    ok(len(espelhos) == esperado, f"google={google}: {len(espelhos)} cópia(s) no Google, esperado {esperado}")
agenda_google.configurado, agenda_google._chamar = _ag_antigo
os.environ.pop("AGENDA_GOOGLE_EMAILS", None)

# 8. recado à Dra. Danielle: sai na hora; a resposta dela volta ao Dr. Lucas; sem resposta, lembra e avisa
modelo.roteiro = [[bloco_ferramenta("enviar_recado", {"para": "danielle", "texto": "Pode atender o cliente segunda 14h30?",
                                                      "esperar_resposta": True})],
                  [bloco_texto("Mandei o recado à Dra. Danielle. Aviso quando ela responder.")]]
z.msg(LUCAS, "CONTACT", "pergunta pra Dani se ela pode segunda 14h30", AGORA[0] + timedelta(seconds=5))
volta(30)
ok("Recado de Dr. Lucas" in ultima_para(DANI) and len(e["recados"]) == 1, "recado não saiu")
rid = e["recados"][0]["id"]
volta(2 * 3600 + 60)
ok("ainda espera sua resposta" in ultima_para(DANI), "sem lembrete à Dra. Danielle em 2 h")
volta(2 * 3600)
ok("ainda não respondeu" not in (ultima_para(LUCAS) or ""), "D108: quem mandou o recado não recebe 2º aviso")

# D108 (08/12): reativo — figurinha, risada e conversa com a Thalyta no privado não ganham resposta
def _m(snd, txt, minutos, tipo="CHAT"):
    return {"createdAt": (datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc) + timedelta(minutes=minutos)).isoformat()
            .replace("+00:00", "Z"), "sender": snd, "content": txt, "contentType": tipo}
ok(s.ruido(_m("CONTACT", "Kkkkkkkk mdsss", 0)) and s.ruido(_m("CONTACT", "[sticker]", 0, "STICKER"))
   and s.ruido(_m("CONTACT", "Olaaaa bom dia", 0)) and not s.ruido(_m("CONTACT", "Verifica a agenda de hoje", 0)),
   "filtro de ruído")
conv_t = [_m("AGENT", "*Annie*: ☀️ Sua manhã", -60), _m("AGENT", "Tem um Luis que mandou mensagem", 0),
          _m("CONTACT", "sim sim esse retornei", 3), _m("CONTACT", "Estou vendo que a reunião foi confirmada", 4)]
ok(s.filtrar_reativo(conv_t, conv_t[2:], None) == [], "conversa com a Thalyta: Secretário calado")
conv_t.append(_m("CONTACT", "Annie, agenda tarefa amanhã", 5))
ok(len(s.filtrar_reativo(conv_t, conv_t[2:], None)) == 3, "chamado pelo nome: Secretário responde")
conv_a = [_m("AGENT", "*Annie*: ☀️ Sua manhã", -60), _m("CONTACT", "Verifica se está na agenda", 0)]
ok(len(s.filtrar_reativo(conv_a, conv_a[1:], None)) == 1, "pedido normal passa")
modelo.roteiro = [[bloco_ferramenta("responder_recado", {"recado_id": rid, "resposta": "Posso sim, às 14h30."})],
                  [bloco_texto("Repassei ao Dr. Lucas.")]]
z.msg(DANI, "CONTACT", "posso sim 14h30", AGORA[0] + timedelta(seconds=5))
volta(30)
ok("Dra. Danielle respondeu" in ultima_para(LUCAS) and "14h30" in ultima_para(LUCAS), "resposta não voltou")
ok(not e["recados"], "recado respondido continua aberto")
ctx = modelo.recebido[-2]["messages"][0]["content"]
ok("RECADOS ABERTOS PARA ELE" in ctx and f"recado_id {rid}" in ctx, "recado aberto não foi no contexto dela")

# 9. comandos de formato fixo e foto que não é comprovante ficam com o código de sempre (financeiro: D54, outro teste)
n_modelo = len(modelo.recebido)
for t, tipo in (("OK 1234", "CHAT"), ("PASTA D3", "CHAT"), ("OK D7", "CHAT"), ("NÃO D7", "CHAT"),
                ("CLIENTE D7: pode trazer amanhã", "CHAT"), ("", "IMAGE"), ("foto de um documento de identidade", "IMAGE")):
    z.msg(LUCAS, "CONTACT", t, AGORA[0] + timedelta(seconds=5), tipo=tipo)
    volta(30)
ok(len(modelo.recebido) == n_modelo, "o secretário pegou comando fixo ou foto")

# 10. autocorreção: a lição entra nas instruções das próximas conversas, sem dado de cliente
modelo.roteiro = [[bloco_ferramenta("registrar_licao", {"licao": "Recado à Dra. Danielle sempre com o horário. "
                                                                 "Ex.: 94 99999-0000"})],
                  [bloco_texto("Entendi, não repito.")]]
z.msg(LUCAS, "CONTACT", "errado, eu disse para mandar com o horário", AGORA[0] + timedelta(seconds=5))
volta(30)
ok(e["licoes"] and "99999" not in e["licoes"][0], f"lição não guardada ou com telefone: {e['licoes']}")
modelo.roteiro = [[bloco_texto("Amanhã o senhor tem 2 compromissos.")]]
z.msg(LUCAS, "CONTACT", "o que tenho amanhã?", AGORA[0] + timedelta(seconds=5))
volta(30)
ok("LIÇÕES APRENDIDAS" in modelo.recebido[-1]["system"][0]["text"], "lição não entrou nas instruções")

# 11. falha técnica: tenta de novo; na 2ª avisa o advogado e o Dr. Lucas
class Quebrado(Modelo):
    def create(self, **k):
        raise RuntimeError("API fora do ar")


q = Quebrado()
z.msg(DANI, "CONTACT", "quais meus prazos da semana?", AGORA[0] + timedelta(seconds=5))
AGORA[0] += timedelta(seconds=30)
s.rodada(S, q, e, AGORA[0])
s.rodada(S, q, e, AGORA[0] + timedelta(seconds=20))
ok("problema técnico" in ultima_para(DANI), "não avisou a Dra. Danielle da falha")
ok("falha ao atender Dra. Danielle" in ultima_para(LUCAS), "não avisou o Dr. Lucas da falha")

# 12. vigia: avisa se o cliente não respondeu até a hora
S._zf.conv.setdefault(CLI_TEL, [])
s._estado["contatos"][CLI_ID] = {"tel": CLI_TEL, "nome": "Cliente Fictício"}
s.f_vigiar_resposta(S, "lucas", {"contato_id": CLI_ID, "ate": (AGORA[0] + timedelta(hours=1)).astimezone(s.BRT)
                                 .strftime("%Y-%m-%dT%H:%M")}, e, AGORA[0])
volta(3700)
ok("não respondeu até" in ultima_para(LUCAS), "vigia não avisou")

# 13. relatório das 19h ao Dr. Lucas, com custo e lições novas, uma vez por dia
AGORA[0] = datetime(2026, 12, 3, 22, 5, tzinfo=timezone.utc)  # 19h05 BRT
s.relatorio_diario(S, e, AGORA[0])
r = ultima_para(LUCAS)
ok("Secretário com IA" in r and "US$" in r and "Lições novas" in r, f"relatório errado: {r!r}")
n_env = len(z.enviados())
s.relatorio_diario(S, e, AGORA[0] + timedelta(minutes=30))
ok(len(z.enviados()) == n_env, "relatório saiu duas vezes")

# 14. "sim" e "não"
for t in ("sim", "Pode fazer", "ok pode", "👍", "isso mesmo", "Sim!"):
    ok(s.so_sim(t), f"não reconheceu o sim: {t}")
for t in ("sim, mas muda para 15h", "pode marcar para quinta", "não sei"):
    ok(not s.so_sim(t), f"tratou como sim: {t}")
ok(s.so_nao("Não") and s.so_nao("cancela") and not s.so_nao("não, muda o horário"), "não mal reconhecido")

# 15. estado gravado em disco e sem telefone de cliente
s.gravar_estado(e)
ok(s.mascarar("cpf 123.456.789-00 tel 94 99999-0000") == "cpf [CPF] tel [telefone]", s.mascarar("cpf 123.456.789-00 tel 94 99999-0000"))

# 16. cartão de contato que o cliente mandou: o modelo vê nome e final (sem o número), salva e escreve depois do sim
INDICADO = "5594988887777"
z.msg(CLI_TEL, "CONTACT", "BEGIN:VCARD\nVERSION:3.0\nFN:Indicado Fictício\nTEL;type=CELL;waid=5594988887777:"
      "+55 94 98888-7777\nEND:VCARD", AGORA[0] - timedelta(days=3), tipo="VCARD")
s._estado["contatos"][CLI_ID] = {"tel": CLI_TEL, "nome": "Cliente Fictício"}
visto = s.f_conversa_do_contato(S, "lucas", {"contato_id": CLI_ID})
cid = next((k for k, v in s._estado["contatos"].items() if v.get("cartao") and v["tel"] == INDICADO), None)
ok(cid and f"contato_id {cid}" in visto and "final 7777" in visto and "98888" not in visto,
   f"cartão mal mostrado ao modelo: {visto[-160:]!r}")
modelo.roteiro = [[bloco_ferramenta("propor_plano", {"acoes": [
    {"tipo": "salvar_contato", "contato_id": cid},
    {"tipo": "mensagem_cliente", "contato_id": cid, "texto": "Olá! Aqui é do escritório."}]})],
    [bloco_texto("Deixa eu ver se entendi:")]]
z.msg(LUCAS, "CONTACT", "salva o contato que o cliente mandou e fala com ele", AGORA[0] + timedelta(seconds=5))
volta(30)
ok("Salvar na Za.Ia o contato *Indicado Fictício*" in ultima_para(LUCAS), f"plano do cartão: {ultima_para(LUCAS)!r}")
ok(not any(f == "criar_contato" for f, _ in z.feito), "salvou antes do sim")
z.msg(LUCAS, "CONTACT", "sim", AGORA[0] + timedelta(seconds=5))
volta(30)
criados = [a for f, a in z.feito if f == "criar_contato"]
ok(criados == [{"nome": "Indicado Fictício", "telefone": INDICADO}], f"contato salvo errado: {criados}")
ok(z.enviados(INDICADO) and z.enviados(INDICADO)[0]["texto"].startswith("*Dr. Lucas*:"), "não escreveu ao indicado")

# 17. resposta da Dra. Danielle à revisão de blocos (D60): só "📚 Anotado", sem chamar o modelo
z.msg(DANI, "USER", "*Dr. Lucas*:\n📚 Bloco 1 (rodada 1)\nTexto do bloco.\nPode usar?", AGORA[0])
z.msg(DANI, "USER", "*Dr. Lucas*:\n📚 Bloco 2 (rodada 1)\nTexto do bloco.\nPode usar?", AGORA[0])
volta(30)
n_modelo = len(modelo.recebido)
z.msg(DANI, "CONTACT", "1 ok, 2 troca a última frase", AGORA[0] + timedelta(seconds=5))
volta(30)
ok(ultima_para(DANI).endswith("📚 Anotado") and len(modelo.recebido) == n_modelo,
   f"resposta de bloco virou pedido: {ultima_para(DANI)!r}")
modelo.roteiro = [[bloco_texto("Amanhã a senhora tem 1 audiência.")]]
z.msg(DANI, "CONTACT", "o que tenho amanhã?", AGORA[0] + timedelta(seconds=5))
volta(30)
ok(len(modelo.recebido) == n_modelo + 1 and "audiência" in ultima_para(DANI), "pedido normal depois do bloco parou")

# 18. contrato do cível: o advogado escolhe a forma de honorários; o kit só sai no ZapSign depois do sim
import escolha_honorarios as eh  # noqa: E402
import zapsign  # noqa: E402
CIV_TEL = "5594900006666"
import escolha_honorarios as _eh_vale  # noqa: E402
_eh_vale.VALE = timedelta(days=3650)  # 18/12: o teste usa 03/12 fixo e a validação lê com a hora real
kits = []
zapsign.criar_kit = lambda campos, tel, ref, **k: (kits.append((campos, tel, k)) or
                                                   {"link": "https://app.zapsign.com.br/verificar/abc123", "doc": "d",
                                                    "signatario": "sg"})
cid = eh.guardar(CIV_TEL, "lucas", "civel", "Cível · descontos", {"NOME_COMPLETO": "Cliente Cível Fictício",
                 "PARTE_CONTRARIA": ""}, "ZAPSIGN_MODELO_CIVEL", AGORA[0])
ok(eh.guardar(CIV_TEL, "lucas", "civel", "Cível · descontos", {"NOME_COMPLETO": "Cliente Cível Fictício"},
              "ZAPSIGN_MODELO_CIVEL", AGORA[0]) == cid and len(eh.ler(AGORA[0])) == 1, "pedido do mesmo cliente duplicou")
ACAO_C = {"tipo": "contrato_zapsign", "contrato_id": cid, "objeto": "ação declaratória contra o banco",
          "fases": "primeira instância",
          "honorarios_iniciais": "o CONTRATANTE pagará 2,5 (dois e meio) salários mínimos em 12 (doze) parcelas mensais",
          "honorarios_exito": "o CONTRATANTE pagará 20% (vinte por cento) sobre o proveito econômico obtido"}
try:
    s.validar_acao(S, ACAO_C, "lucas")
    ok(False, "aceitou contrato sem o kit cível no ZapSign")
except ValueError as erro:
    ok("ainda não está no ZapSign" in str(erro), str(erro))
os.environ["ZAPSIGN_MODELO_CIVEL"] = "modelo-civel-teste"
modelo.roteiro = [[bloco_ferramenta("propor_plano", {"acoes": [ACAO_C]})], [bloco_texto("Deixa eu ver se entendi:")]]
z.msg(LUCAS, "CONTACT", "nesse caso 2,5 salários em 12 vezes e 20% no êxito", AGORA[0] + timedelta(seconds=5))
volta(30)
ctx = json.dumps(modelo.recebido[-2]["messages"][0], ensure_ascii=False)
ok("CONTRATOS ESPERANDO A FORMA" in ctx and cid in ctx and CIV_TEL not in ctx, "pedido cível fora do contexto")
r = ultima_para(LUCAS)
ok("Gerar no ZapSign o contrato de *Cliente Cível Fictício*" in r and "2,5 (dois e meio)" in r and "Posso fazer?" in r,
   f"plano do contrato: {r!r}")
ok(not kits and not z.enviados(CIV_TEL), "gerou o contrato antes do sim")
z.msg(LUCAS, "CONTACT", "sim", AGORA[0] + timedelta(seconds=5))
volta(30)
ok(len(kits) == 1 and kits[0][1] == CIV_TEL and kits[0][2]["modelo_id"] == "modelo-civel-teste"
   and kits[0][0]["HONORARIOS_EXITO"].startswith("o CONTRATANTE pagará 20%")
   and kits[0][0]["AREAS_DE_ATUACAO"] == "Direito Civil e do Consumidor", f"kit cível errado: {kits}")
env = z.enviados(CIV_TEL)
ok(len(env) == 1 and env[0]["texto"].startswith(s.LINK_CONTRATO + ": https://app.zapsign") and env[0]["assinatura"] == "ia",
   f"link ao cliente: {env}")
import fechador  # noqa: E402
ok(s.LINK_CONTRATO == fechador.LINK_CONTRATO, "frase do link diferente da do fechador (não confere a assinatura)")
ok(cid not in eh.ler(), "pedido ficou na lista depois do contrato")

# 19. pendências do fim do dia sem código: "manda a 2" vira plano com o contato do relatório (o número não vai ao modelo)
PEND = "5594977776666"
z.msg(LUCAS, "AGENT", "📋 *PENDÊNCIAS DR. LUCAS — 03/12/2026 — 17:30*\nTotal: 2\n\n*1) Outro Fictício* — 📞 5594911112222\n"
      "✍️ Sugestão: \"Olá, Outro!\"\n\n*2) Pendente Fictício* — 📞 " + PEND + "\n📋 Pendência: quer saber do processo\n"
      "✍️ Sugestão: \"Olá, Pendente! Recebi sua mensagem e retorno amanhã.\"\n\nÉ só me dizer aqui o que fazer.",
      AGORA[0] - timedelta(hours=1))
cid_pend = "tel-" + hashlib.sha1(PEND.encode()).hexdigest()[:8]
modelo.roteiro = [[bloco_ferramenta("propor_plano", {"acoes": [
    {"tipo": "mensagem_cliente", "contato_id": cid_pend, "nome": "Pendente Fictício",
     "texto": "Olá, Pendente! Recebi sua mensagem e retorno amanhã."}]})], [bloco_texto("Deixa eu ver se entendi:")]]
z.msg(LUCAS, "CONTACT", "manda a 2", AGORA[0] + timedelta(seconds=5))
n_modelo = len(modelo.recebido)
volta(30)
visto = json.dumps(modelo.recebido[n_modelo]["messages"][0], ensure_ascii=False)
ok(f"contato_id {cid_pend}" in visto and PEND not in visto and "retorno amanhã" in visto,
   "relatório de pendências não chegou inteiro/ligado ao modelo")
ok("Mandar a *Pendente Fictício*" in ultima_para(LUCAS), f"plano da pendência: {ultima_para(LUCAS)!r}")
z.msg(LUCAS, "CONTACT", "sim", AGORA[0] + timedelta(seconds=5))
volta(30)
ok(z.enviados(PEND) and z.enviados(PEND)[0]["texto"].startswith("*Dr. Lucas*:\nOlá, Pendente!"),
   f"pendência não enviada: {z.enviados(PEND)}")

# 20. grupo AUTOMAÇÃO Firma: resposta natural ao informe, assinada pelo advogado do caso; código antigo e AGENDAR
#     ficam com as rotinas de sempre


def no_grupo(id_, nome, texto, seg):
    z.conv.setdefault(G17, []).append({"id": id_, "sender": "CONTACT", "senderName": nome, "content": texto,
                                       "contentType": "CHAT", "createdAt": iso(AGORA[0] + timedelta(seconds=seg))})


G17, INF = "claude-grupo-17", "5594966665555"
z.msg(G17, "AGENT", "🧭 *Automação — 03/12, 14h*\n\n🔴 *Informe Fictício* (" + INF + ") · PENDÊNCIA LUCAS\n"
      "Sugestão de resposta (assinada pelo Dr. Lucas): \"Olá, Informe! Recebi o documento.\"", AGORA[0])
no_grupo("g-velho", "Danielle Esteves", "OK R3", 2)
no_grupo("g-agendar", "Danielle Esteves", "AGENDAR Fulano", 3)
n_modelo, n_grupo = len(modelo.recebido), len(z.conv[G17])
volta(30)
ok(len(modelo.recebido) == n_modelo and len(z.conv[G17]) == n_grupo, "respondeu código antigo/AGENDAR no grupo")
cid_inf = "tel-" + hashlib.sha1(INF.encode()).hexdigest()[:8]
modelo.roteiro = [[bloco_ferramenta("propor_plano", {"acoes": [
    {"tipo": "mensagem_cliente", "contato_id": cid_inf, "nome": "Informe Fictício", "advogado": "lucas",
     "texto": "Olá, Informe! Recebi o documento."}]})], [bloco_texto("Deixa eu ver se entendi:")]]
no_grupo("g-pede", "Danielle Esteves", "pode mandar a do Informe", 5)
volta(30)
resp = z.conv[G17][-1]["content"]
ok(len(modelo.recebido) == n_modelo + 2 and "assinado por Dr. Lucas" in resp and "Posso fazer?" in resp,
   f"plano do grupo: {resp!r}")
ok(INF not in json.dumps(modelo.recebido[n_modelo]["messages"][0], ensure_ascii=False),
   "telefone do informe foi ao modelo")
ok("automacao" in e["planos"] and not z.enviados(INF), "plano do grupo não guardado ou enviou sem o sim")
no_grupo("g-sim", "Fernanda Mesquita", "sim", 5)
volta(30)
ok(z.enviados(INF) and z.enviados(INF)[0]["texto"].startswith("*Dr. Lucas*:\n"),
   f"informe não enviado: {z.enviados(INF)}")
ok("Feito" in z.conv[G17][-1]["content"] and "automacao" not in e["planos"], "não confirmou no grupo")

# 21. processo no EasyJur (fase, arquivar, nota): só com o "sim"; update só com o que muda; nota no fim das observações
CAPA = {"id_processo": 4242, "status": 1, "fase_atual": "instrucao", "observacoes": "Observação antiga fictícia"}
_chamar_ej = ej.chamar
ej.chamar = lambda f, **a: {"data": dict(CAPA)} if f == "get_processo" else _chamar_ej(f, **a)
for ruim, motivo in (({"tipo": "atualizar_processo", "processo_id": 4242}, "o que mudar"),
                     ({"tipo": "atualizar_processo", "processo_id": 4242, "fase": "inventada"}, "fase inválida"),
                     ({"tipo": "atualizar_processo", "fase": "decisao"}, "processo_id"),
                     ({"tipo": "atualizar_processo", "processo_id": 4242, "arquivar": True, "encerramento": "31/12/2099"},
                      "futuro")):
    try:
        s.validar_acao(S, ruim, "danielle")
        ok(False, f"aceitou ação de processo inválida: {ruim}")
    except ValueError as erro:
        ok(motivo in str(erro), f"motivo errado: {erro}")
ACAO_P = {"tipo": "atualizar_processo", "processo_id": 4242, "fase": "decisao", "arquivar": True,
          "encerramento": "02/12/2026", "nota": "Sentença de improcedência, sem recurso."}
modelo.roteiro = [[bloco_ferramenta("propor_plano", {"acoes": [ACAO_P]})], [bloco_texto("Deixa eu ver se entendi:")]]
z.msg(DANI, "CONTACT", "esse processo teve sentença e já pode arquivar", AGORA[0] + timedelta(seconds=5))
volta(30)
r = ultima_para(DANI)
ok("processo 4242" in r and "decisão" in r and "arquivar" in r and "02/12/2026" in r and "Posso fazer?" in r,
   f"plano do processo: {r!r}")
ok(not [a for f, a in ej.feito if f == "update_processo"], "mexeu no processo antes do sim")
z.msg(DANI, "CONTACT", "sim", AGORA[0] + timedelta(seconds=5))
volta(30)
ups = [a for f, a in ej.feito if f == "update_processo"]
ok(len(ups) == 1 and ups[0]["processo_id"] == 4242 and ups[0]["fase_atual"] == "decisao"
   and ups[0]["status_processo"] == 3 and ups[0]["encerramento"] == "2026-12-02", f"update do processo: {ups}")
ok(ups and ups[0]["observacoes"].startswith("Observação antiga fictícia\n")
   and ups[0]["observacoes"].endswith("(Dra. Danielle): Sentença de improcedência, sem recurso."),
   f"nota não foi ao fim das observações: {ups}")
ok(ups and set(ups[0]) == {"processo_id", "fase_atual", "status_processo", "encerramento", "observacoes"},
   "update com campo a mais")
ok("atualizado no EasyJur" in ultima_para(DANI), f"confirmação: {ultima_para(DANI)!r}")
CAPA["fase_atual"] = "decisao"
ok(s.atualizar_processo(S, {"processo_id": 4242, "fase": "decisao"}, "lucas").endswith("já estava assim no EasyJur"),
   "regravou fase igual")
ej.chamar = _chamar_ej

# 19. "cadastra no EasyJur" (04/12, queixa da Dra. Fernanda): ação da Za.Ia é recusada e a pessoa nasce no EasyJur
for t, esperado in (("cadastra no EasyJur", True), ("coloca no sistema como tarefa", True),
                    ("Não é na zaia, é no easyjur", True), ("salva na Za.Ia", False), ("tarefa no kanban", False),
                    ("pode cadastrar", False)):
    ok(s.pediu_easyjur(t) == esperado, f"pediu_easyjur({t!r}) != {esperado}")
NOVO_TEL = "5594977776666"
z.msg(LUCAS, "CONTACT", "BEGIN:VCARD\nVERSION:3.0\nFN:Pessoa Nova Fictícia\nTEL;type=CELL;waid=5594977776666:"
      "+55 94 97777-6666\nEND:VCARD", AGORA[0] + timedelta(seconds=1), tipo="VCARD")
ej.chamar = lambda f, **a: (ej.feito.append((f, a)) or {"data": []} if f == "list_pessoas"
                            else ej.feito.append((f, a)) or {"data": {"id": 9001}} if f == "create_pessoa"
                            else _chamar_ej(f, **a))
cid_novo = []


def _roteiro_pessoa():
    c = next(k for k, v in s._estado["contatos"].items() if v.get("tel") == NOVO_TEL)
    cid_novo.append(c)
    return c


class _Roteiro(list):
    """Monta as ações na hora (o contato_id do cartão só existe depois que o programa lê a conversa)."""

    def pop(self, i=0):
        passo = super().pop(i)
        return passo() if callable(passo) else passo


modelo.roteiro = _Roteiro([
    lambda: [bloco_ferramenta("propor_plano", {"acoes": [{"tipo": "salvar_contato", "contato_id": _roteiro_pessoa()}]})],
    lambda: [bloco_ferramenta("propor_plano", {"acoes": [{"tipo": "cadastrar_pessoa", "contato_id": cid_novo[0],
                                                          "nome": "Pessoa Nova Fictícia", "papel": "cliente"}]})],
    [bloco_texto("Deixa eu ver se entendi:")]])
z.msg(LUCAS, "CONTACT", "cadastra essa pessoa no EasyJur", AGORA[0] + timedelta(seconds=5))
volta(30)
erro_zaia = [c for m in modelo.recebido[-2]["messages"] if m["role"] == "user" and isinstance(m["content"], list)
             for c in m["content"] if c.get("is_error")]
ok(erro_zaia and "pediu no EasyJur" in erro_zaia[0]["content"], f"salvar_contato na Za.Ia não foi recusado: {erro_zaia}")
ok("Cadastrar no *EasyJur* a pessoa *Pessoa Nova Fictícia* (cliente, celular final 6666)" in ultima_para(LUCAS),
   f"plano da pessoa: {ultima_para(LUCAS)!r}")
ok(not [a for f, a in ej.feito if f == "create_pessoa"], "cadastrou antes do sim")
z.msg(LUCAS, "CONTACT", "sim", AGORA[0] + timedelta(seconds=5))
volta(30)
criadas = [a for f, a in ej.feito if f == "create_pessoa"]
ok(criadas == [{"nome": "Pessoa Nova Fictícia", "fisica_juridica": "F", "tipos": ["cliente"], "celular": NOVO_TEL}],
   f"pessoa criada errado no EasyJur: {criadas}")
ok(not [a for f, a in z.feito if f == "criar_contato" and a.get("telefone") == NOVO_TEL], "salvou na Za.Ia")
ok("cadastrada no EasyJur" in ultima_para(LUCAS), f"confirmação: {ultima_para(LUCAS)!r}")
# nome só com o primeiro nome e pessoa que já existe: não cadastra
ej.chamar = lambda f, **a: ({"data": [{"id": 555, "nome": "Cliente Fictício da Silva"}]} if f == "list_pessoas"
                            else _chamar_ej(f, **a))
for acao, trecho in (({"tipo": "cadastrar_pessoa", "nome": "Maria"}, "nome completo"),
                     ({"tipo": "cadastrar_pessoa", "nome": "Cliente Ficticio da Silva"}, "já existe no EasyJur")):
    try:
        s.validar_acao(S, acao, "lucas")
        ok(False, f"aceitou {acao}")
    except ValueError as erro:
        ok(trecho in str(erro), f"erro inesperado: {erro}")
ej.chamar = _chamar_ej

print("OK" if not erros else f"{len(erros)} falha(s)")
raise SystemExit(1 if erros else 0)
