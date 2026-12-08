"""Controladoria sem códigos (04/12): o Secretário com IA entende a resposta solta do advogado aos lembretes de prazo e ao
resumo das 7h30 e, no "sim", faz no EasyJur o mesmo que os comandos antigos. Sem API, Za.Ia nem EasyJur de verdade;
só dados inventados. Rodar: python teste_secretario_controladoria.py"""
import json
import os
import tempfile
from datetime import datetime, timezone
from types import SimpleNamespace

os.environ.setdefault("ZAIA_TOKEN", "x")
os.environ.setdefault("EASYJUR_TOKEN", "x")
os.environ["ANTHROPIC_API_KEY"] = "teste"
os.environ["ESTADO_DIR"] = tempfile.mkdtemp()
import despachante as d  # noqa: E402,F401
import secretario_ia as s  # noqa: E402

FER, DANI, LUCAS = (s.ADVS[k]["tel"] for k in ("fernanda", "danielle", "lucas"))
AGORA = datetime(2026, 12, 7, 13, 0, tzinfo=timezone.utc)   # segunda, 10h em Belém
PROC = "0000123-45.2026.5.08.0130"
erros = []


def ok(cond, msg):
    if not cond:
        erros.append(msg)
        print("FALHOU:", msg)


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%S.000Z")


class Zaia:
    def __init__(self):
        self.conv, self.feito = {}, []

    def msg(self, tel, sender, texto, quando):
        c = self.conv.setdefault(tel, [])
        c.append({"id": f"m{len(c)}-{tel[-4:]}", "sender": sender, "content": texto, "contentType": "CHAT",
                  "createdAt": iso(quando)})

    def chamar(self, f, **a):
        self.feito.append((f, a))
        if f == "buscar_conversa_por_telefone":
            msgs = self.conv.get(a["telefone"])
            return {"conversa": {"id": "conv-" + a["telefone"], "lastMessageAt": msgs[-1]["createdAt"],
                                 "contact": {"id": "c-" + a["telefone"][-4:]}} if msgs else None}
        if f == "ler_conversa":
            return {"messages": list(self.conv.get(a["conversaId"][5:], []))}
        return {"ok": True}


class EJ:
    """EasyJur falso com um prazo aberto (901), um concluído (902) e uma publicação pendente (P-5551)."""

    def __init__(self):
        self.feito = []
        self.agenda = {
            901: {"id": 901, "tipo": "PRAZO", "status": "A", "id_advogado": 378457, "advogado": "Fernanda",
                  "nome_cliente": "ROSA INVENTADA DA SILVA", "data": "2026-12-07", "data_fim": "2026-12-09",
                  "descricao": f"<p>RECURSO ORDINARIO | Rosa x Empresa | Proc. {PROC}</p>"},
            902: {"id": 902, "tipo": "PRAZO", "status": "C", "id_advogado": 344269, "advogado": "Danielle",
                  "nome_cliente": "JOAO INVENTADO", "data": "2026-12-01", "data_fim": "2026-12-03",
                  "descricao": "Réplica à contestação"}}
        self.pub = {"id": 77, "codPublicacao": "5551", "status": "A", "lida": False, "numProcesso": PROC,
                    "dataPublicacao": "2026-12-04", "dataDisponibilizacao": "2026-12-03"}
        self.criados = []

    def chamar(self, f, **a):
        self.feito.append((f, a))
        if f == "list_agenda":
            if a.get("cod_publicacao"):
                return {"data": [x for x in self.criados if x["status"] == "A"]}
            itens = [x for x in self.agenda.values() if (x["status"] == "C") == (a.get("status") == "C")]
            if a.get("cliente_nome"):
                itens = [x for x in itens if a["cliente_nome"].lower() in x["nome_cliente"].lower()]
            return {"data": itens}
        if f == "get_agenda":
            return {"data": dict(self.agenda.get(a["agenda_id"]) or {})}
        if f == "update_agenda":
            x = self.agenda[a["agenda_id"]]
            for k, v in a.items():
                if k == "id_advogado":
                    x["id_advogado"] = v
                elif k in ("status", "data", "data_fim"):
                    x[k] = v
            return {"data": x}
        if f == "get_publicacao":
            return {"data": dict(self.pub, conteudoPublicacao="Conteúdo: Intime-se a parte.",
                                 processo={"id_processo": 4242, "numero": PROC, "nome_cliente": "Rosa Inventada",
                                           "id_cliente": 1}, siglaDiario="DEJT")}
        if f == "get_processo":
            return {"data": {"id_processo": 4242, "numero": PROC, "id_cliente": 1}}
        if f == "list_publicacoes":
            return {"data": [dict(self.pub)] if self.pub["status"] == "A" or a.get("codPublicacao") else []}
        if f == "atualizar_leitura_publicacao":
            self.pub.update(status="C", lida=True)
            return {"ok": True}
        if f == "create_agenda":
            novo = {"id": 990, "status": "A", "data": "2026-12-15", "data_fim": "2026-12-17",
                    "descricao": "Origem: OK pelo WhatsApp"}
            self.criados.append(novo)
            return {"data": novo}
        if f == "e_feriado":
            return {"data": {"e_feriado": False}}
        return {"data": []}


class Sis(s.Sistemas):
    def __init__(self, z, ej):
        self._zf, self._ejf = z, ej

    @property
    def zaia(self):
        return self._zf

    def ej(self, f, **a):
        return self._ejf.chamar(f, **a)


def texto(t):
    return SimpleNamespace(type="text", text=t)


def ferramenta(nome, entrada, n=[0]):
    n[0] += 1
    return SimpleNamespace(type="tool_use", name=nome, input=entrada, id=f"tu{n[0]}")


class Modelo:
    def __init__(self, *roteiro):
        self.roteiro, self.recebido = list(roteiro), []
        self.messages = self

    def create(self, **k):
        self.recebido.append(json.loads(json.dumps(k, default=lambda o: getattr(o, "__dict__", str(o)))))
        blocos = self.roteiro.pop(0)
        usa = any(b.type == "tool_use" for b in blocos)
        return SimpleNamespace(content=blocos, stop_reason="tool_use" if usa else "end_turn",
                               usage=SimpleNamespace(input_tokens=10, output_tokens=5, cache_read_input_tokens=0,
                                                     cache_creation_input_tokens=0))


def resultados(modelo):
    """Os tool_result que o programa devolveu ao modelo (para ver erro de validação)."""
    return [c for r in modelo.recebido for m in r["messages"] if m["role"] == "user" and isinstance(m["content"], list)
            for c in m["content"] if c.get("type") == "tool_result"]


def falar(z, ej, adv, tel, fala, modelo, e):
    z.msg(tel, "CONTACT", fala, AGORA)
    _, msgs = Sis(z, ej).conversa(tel)
    return s.atender(Sis(z, ej), modelo, adv, msgs, [msgs[-1]], e, AGORA)


# ------------------------------------------------------------ 1. lembrete: "já protocolei o da Rosa" → baixa
z, ej, e = Zaia(), EJ(), s.ler_estado()
z.msg(FER, "USER", "*Annie*:\n📌 *Controladoria · prazos de 07/12*\nDra. Fernanda, bom dia. Este prazo pede a sua "
                   "atenção:\n\n🟠 *Para hoje*\n• *Rosa Inventada da Silva*: Recurso ordinário trabalhista (processo "
                   f"{PROC}). Data interna hoje; o fatal é quarta, 09/12.", AGORA)
m = Modelo([ferramenta("prazos", {"cliente": "rosa"})],
           [ferramenta("propor_plano", {"acoes": [{"tipo": "prazo", "agenda_id": 901, "o_que": "dar_baixa"}]})],
           [texto("Deixa eu ver se entendi:")])
r = falar(z, ej, "fernanda", FER, "já protocolei o da Rosa", m, e)
achado = json.loads(resultados(m)[0]["content"])
ok(achado and achado[0]["agenda_id"] == 901 and achado[0]["processo"] == PROC
   and achado[0]["cliente"] == "ROSA INVENTADA DA SILVA" and achado[0]["o_que"] == "Recurso ordinário trabalhista",
   f"a ferramenta prazos acha pelo nome, com cliente e processo: {achado}")
ok(r and "Dar baixa (concluir) no EasyJur: Recurso ordinário trabalhista de *Rosa Inventada da Silva*" in r
   and PROC in r and "interno 07/12, fatal 09/12, com Dra. Fernanda" in r, f"plano em português: {r}")
ok("901" not in r and "agenda" not in r.lower(), f"plano sem código: {r}")
ok(not [f for f, _ in ej.feito if f == "update_agenda"], "nada muda antes do sim")
r = falar(z, ej, "fernanda", FER, "sim", Modelo(), e)
ok(ej.agenda[901]["status"] == "C", "baixa dada no EasyJur")
up = next(a for f, a in ej.feito if f == "update_agenda")
ok("Concluído pelo WhatsApp (Dra. Fernanda" in up.get("resolucao", ""), f"resolução registrada: {up}")
ok(r and "baixa dada no EasyJur" in r, f"confirmação: {r}")

# ------------------------------------------------------------ 2. "passa para sexta": só a data interna; interna > fatal recusa
z, ej, e = Zaia(), EJ(), s.ler_estado()
m = Modelo([ferramenta("propor_plano", {"acoes": [{"tipo": "prazo", "agenda_id": 901, "o_que": "mudar_datas",
                                                    "interno": "11/12/2026"}]})],
           [ferramenta("propor_plano", {"acoes": [{"tipo": "prazo", "agenda_id": 901, "o_que": "mudar_datas",
                                                    "interno": "08/12/2026"}]})],
           [texto("Sexta passa do fatal (09/12). Deixa eu ver se entendi:")])
r = falar(z, ej, "fernanda", FER, "o da Rosa passa para sexta", m, e)
res = resultados(m)
ok(res and res[0].get("is_error") and "depois da fatal" in res[0]["content"], f"interna depois da fatal recusada: {res}")
ok(r and "interno → *08/12*" in r, f"plano com a data nova: {r}")
falar(z, ej, "fernanda", FER, "pode", Modelo(), e)
ok(ej.agenda[901]["data"] == "2026-12-08" and ej.agenda[901]["data_fim"] == "2026-12-09", "só a interna mudou")

# ------------------------------------------------------------ 3. "esse não é meu, é da Dani" → troca o responsável
z, ej, e = Zaia(), EJ(), s.ler_estado()
m = Modelo([ferramenta("propor_plano", {"acoes": [{"tipo": "prazo", "agenda_id": 901, "o_que": "trocar_responsavel",
                                                    "advogado": "danielle"}]})], [texto("Deixa eu ver se entendi:")])
r = falar(z, ej, "fernanda", FER, "esse da Rosa não é meu, é da Dani", m, e)
ok(r and "Passar para Dra. Danielle o prazo" in r, f"plano de troca: {r}")
r = falar(z, ej, "fernanda", FER, "isso", Modelo(), e)
ok(ej.agenda[901]["id_advogado"] == 344269 and "passado para Dra. Danielle" in r, f"responsável trocado: {r}")

# ------------------------------------------------------------ 4. protocolo a confirmar: "foi concluído por engano" → reabre
z, ej, e = Zaia(), EJ(), s.ler_estado()
m = Modelo([ferramenta("prazos", {"advogado": "todos", "cliente": "joao", "concluidos": True})],
           [ferramenta("propor_plano", {"acoes": [{"tipo": "prazo", "agenda_id": 902, "o_que": "reabrir"}]})],
           [texto("Deixa eu ver se entendi:")])
r = falar(z, ej, "lucas", LUCAS, "o do João foi concluído por engano, ainda não protocolaram", m, e)
ok(r and "Reabrir no EasyJur o prazo Réplica à contestação de *Joao Inventado*" in r, f"plano reabrir: {r}")
falar(z, ej, "lucas", LUCAS, "sim", Modelo(), e)
ok(ej.agenda[902]["status"] == "A", "prazo reaberto")

# ------------------------------------------------------------ 5. resumo das 7h30: "pode cadastrar o 1"
RESUMO = ("*Annie*:\n*Bom dia, Dra. Danielle!* ☀️\n_Resumo de 04/12_\n\n*📌 Publicações (1)*\n"
          f"1. *{PROC}* — 1ª Vara Inventada\n   Rosa Inventada x Empresa Inventada\n   Sentença de procedência parcial\n"
          "   🔖 P-5551\n   ⚙️ Prazo sugerido: recurso ordinário trabalhista\n\n"
          "_Me diga o que fazer com cada item, do seu jeito._")
z, ej, e = Zaia(), EJ(), s.ler_estado()
z.msg(DANI, "USER", RESUMO, datetime(2026, 12, 7, 11, 15, tzinfo=timezone.utc))
m = Modelo([ferramenta("propor_plano", {"acoes": [{"tipo": "publicacao", "item": "1", "o_que": "cadastrar_sugerido"}]})],
           [texto("Deixa eu ver se entendi:")])
r = falar(z, ej, "danielle", DANI, "pode cadastrar o 1", m, e)
ctx = m.recebido[0]["messages"][0]["content"]
ok("ITENS DO RESUMO DAS 7H30 DE 07/12" in ctx and "item 1 (publicação)" in ctx
   and "prazo sugerido: Recurso ordinário trabalhista" in ctx, f"itens do resumo no contexto: {ctx[-600:]}")
ok(r and "Cadastrar no EasyJur o prazo sugerido" in r and "Sentença de procedência parcial" in r, f"plano: {r}")
r = falar(z, ej, "danielle", DANI, "sim", Modelo(), e)
cria = next((a for f, a in ej.feito if f == "create_agenda"), {})
ok(cria.get("subtipo") == 161638 and cria.get("data_publicacao") == "2026-12-04" and cria.get("id_advogado") == 344269,
   f"prazo pelo workflow da tabela, datas do EasyJur: {cria}")
ok(ej.pub["status"] == "A", "publicação continua pendente: prazo não é leitura (D104)")
ok(r and "Prazo cadastrado no EasyJur (o processo" in r and "fatal 17/12, interno 15/12" in r, f"confirmação: {r}")
ok("PRAZO 1" not in r and "(id " not in r and "161638" not in r, f"confirmação sem código: {r}")

# ------------------------------------------------------------ 6. publicação parada (aviso da tarde) pelo número do processo
z, ej, e = Zaia(), EJ(), s.ler_estado()
m = Modelo([ferramenta("propor_plano", {"acoes": [{"tipo": "publicacao", "processo_numero": PROC,
                                                    "o_que": "cadastrar_sugerido"}]})],
           [ferramenta("propor_plano", {"acoes": [{"tipo": "publicacao", "processo_numero": PROC,
                                                    "o_que": "marcar_lida"}]})],
           [texto("Deixa eu ver se entendi:")])
r = falar(z, ej, "danielle", DANI, f"a do processo {PROC} é só ciência", m, e)
ok(resultados(m)[0].get("is_error"), "fora do resumo não há prazo sugerido: recusa")
ok(r and "Marcar como lida no EasyJur (sem prazo): processo " + PROC in r, f"plano lida: {r}")
r = falar(z, ej, "danielle", DANI, "pode", Modelo(), e)
ok(ej.pub["status"] == "C" and "Lida" in r, f"publicação lida: {r}")

# ------------------------------------------------------------ 7. item que não existe e Dr. Lucas sem resumo
z, ej, e = Zaia(), EJ(), s.ler_estado()
z.msg(DANI, "USER", RESUMO, datetime(2026, 12, 7, 11, 15, tzinfo=timezone.utc))
try:
    s.validar_acao(Sis(z, ej), {"tipo": "publicacao", "item": "4", "o_que": "marcar_lida"}, "danielle")
    ok(False, "item inexistente deveria falhar")
except ValueError as erro:
    ok("não há item 4" in str(erro) and "itens: 1" in str(erro), str(erro))
try:
    s.validar_acao(Sis(z, ej), {"tipo": "publicacao", "item": "1", "o_que": "marcar_lida"}, "lucas")
    ok(False, "Dr. Lucas não tem resumo")
except ValueError as erro:
    ok("número do processo" in str(erro), str(erro))
try:
    s.validar_acao(Sis(z, ej), {"tipo": "publicacao", "item": "1", "o_que": "lancar_datas"}, "danielle")
    ok(False, "datas sem fatal")
except ValueError as erro:
    ok("nunca calcule" in str(erro), str(erro))

# ------------------------------------------------------------ 8. "manda o aviso do 1 para a cliente": rascunho do resumo
CLI_TEL = "5591900000001"   # telefone inventado
RESUMO_CLI = RESUMO.replace("\n\n_Me diga", "\n   📲 Para o cliente *Rosa* (📞 " + CLI_TEL + "):\n"
                            "   \"Olá, Rosa! Saiu a sentença do seu processo; vamos recorrer da parte negada.\""
                            "\n\n_Me diga")
z, ej, e = Zaia(), EJ(), s.ler_estado()
s._estado.pop("resumos", None)   # cache de 60 s do resumo (o cenário 7 leu outro resumo no mesmo minuto)
z.msg(DANI, "USER", RESUMO_CLI, datetime(2026, 12, 7, 11, 15, tzinfo=timezone.utc))
m = Modelo([ferramenta("propor_plano", {"acoes": [{"tipo": "publicacao", "item": "1", "o_que": "avisar_cliente"}]})],
           [texto("Deixa eu ver se entendi:")])
r = falar(z, ej, "danielle", DANI, "manda o aviso do 1 para a Rosa", m, e)
ctx = m.recebido[0]["messages"][0]["content"]
ok("tem aviso pronto ao cliente Rosa" in ctx and CLI_TEL not in ctx, f"aviso no contexto, sem telefone: {ctx[-400:]}")
ok(r and "Enviar ao cliente *Rosa*" in r and "Saiu a sentença do seu processo" in r, f"plano mostra o texto: {r}")
ok(not [a for f, a in z.feito if f == "enviar_mensagem" and a.get("numero") == CLI_TEL], "nada ao cliente antes do sim")
r = falar(z, ej, "danielle", DANI, "sim", Modelo(), e)
env = [a for f, a in z.feito if f == "enviar_mensagem" and a.get("numero") == CLI_TEL]
ok(len(env) == 1 and "Saiu a sentença" in env[0]["texto"] and env[0]["texto"].startswith(s.ADVS["danielle"].get(
    "assinatura", "*Dra. Danielle*")[:5]), f"enviado uma vez, com a assinatura da advogada: {env}")
ok(r and "Cliente avisado: item 1" in r, f"confirmação (marca usada contra reenvio): {r}")
z.msg(DANI, "USER", r, AGORA)
try:   # pedir de novo: já foi
    s.validar_acao(Sis(z, ej), {"tipo": "publicacao", "item": "1", "o_que": "avisar_cliente"}, "danielle")
    ok(False, "aviso repetido deveria ser recusado")
except ValueError as erro:
    ok("já foi enviado" in str(erro), str(erro))

print("\n".join(erros) if erros else "OK — controladoria sem códigos pelo Secretário")
raise SystemExit(1 if erros else 0)
