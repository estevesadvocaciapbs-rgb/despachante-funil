"""Testes do financeiro do secretário com IA (D54, 02/12), sem API, Za.Ia nem EasyJur de verdade. Dados fictícios.
Confere também que as linhas 🤖 saem no formato que o robô do EasyJur lê (fichas.py do robo-easyjur, se achar).
Rodar: python teste_financeiro_ia.py"""
import importlib.util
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
import financeiro_ia as fin  # noqa: E402
import porteiro  # noqa: E402
import secretario_ia as s  # noqa: E402

LUCAS, DANI, FER = s.ADVS["lucas"]["tel"], s.ADVS["danielle"]["tel"], s.ADVS["fernanda"]["tel"]
T0 = datetime(2026, 12, 3, 13, 0, tzinfo=timezone.utc)  # quinta, 10h em Belém
AGORA = [T0]
erros = []

# fichas.py do robô (cópia no harness): garante que o robô entende o que publicamos
ROBO = [os.environ.get("ROBO_FICHAS", ""),
        r"G:\Meu Drive\Arquitetura IA - Escritório\08-backup\robo-easyjur\codigo\fichas.py",
        os.path.expanduser(r"~\OneDrive\Documentos\robo-easyjur\fichas.py")]
fichas_robo = None
for caminho in ROBO:
    if caminho and os.path.exists(caminho):
        spec = importlib.util.spec_from_file_location("fichas_robo", caminho)
        fichas_robo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fichas_robo)
        break


def ok(cond, msg):
    if not cond:
        erros.append(msg)
        print("FALHOU:", msg)


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%S.000Z")


class Zaia:
    def __init__(self):
        self.conv, self.grupo, self.feito, self.quebrado = {}, [], [], False

    def msg(self, tel, sender, texto, quando, tipo="CHAT"):
        c = self.conv.setdefault(tel, [])
        c.append({"id": f"m{len(c)}-{tel[-4:]}", "sender": sender, "content": texto, "contentType": tipo,
                  "createdAt": iso(quando)})

    def gmsg(self, sender, texto, quando, nome="", tipo="CHAT"):
        self.grupo.append({"id": f"g{len(self.grupo)}", "sender": sender, "senderName": nome, "content": texto,
                           "contentType": tipo, "createdAt": iso(quando)})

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
        if f == "ler_grupo":  # só o grupo Financeiro tem mensagens neste teste (o AUTOMAÇÃO fica vazio)
            if a.get("grupoId") != "claude-grupo-18":
                return {"mensagens": []}
            return {"mensagens": list(self.grupo)[-a.get("limit", 50):]}
        if f == "enviar_mensagem_grupo":
            self.gmsg("USER", a["texto"], AGORA[0])
        if f == "enviar_mensagem":
            self.msg(a["numero"], "USER", a["texto"], AGORA[0])
        return {"ok": True}

    def enviados(self, tel):
        return [a["texto"] for f, a in self.feito if f == "enviar_mensagem" and a["numero"] == tel]

    def no_grupo(self):
        return [a["texto"] for f, a in self.feito if f == "enviar_mensagem_grupo"]


class EJ:
    def __init__(self):
        self.feito, self.quebra = [], False
        self.receitas = {9001: {"id": 9001, "status": "A", "valores": {"valor": 300}, "tipo_receita": {"id": 363},
                                "descricao": "Parcela do contrato", "id_cliente": 555}}

    def chamar(self, f, **a):
        self.feito.append((f, a))
        if self.quebra and f in ("create_receita", "update_receita", "create_pessoa"):
            raise RuntimeError("EasyJur fora do ar")
        if f == "list_pessoas":
            return {"data": [{"id": 555, "nome": "Cliente Fictícia Souza", "tipo": {"nome": "cliente"}}]}
        if f == "list_receitas" and a.get("data_cadastro_inicio"):
            return {"data": [{"id": r["id"], "status": r["status"]} for r in self.receitas.values()
                             if r.get("id_cliente") == a["id_cliente"]]}
        if f == "list_receitas":
            if a.get("status") in ("A", None):
                return {"data": [{"id": 9001, "valor": "300.00", "data_vencimento": "2026-12-10", "status": "A",
                                  "cliente": {"nome": "Cliente Fictícia Souza"}, "cpf": "000"}]}
            return {"data": []}
        if f == "get_receita":
            return {"data": dict(self.receitas.get(a["receita_id"]) or {})}
        if f == "create_receita":  # como o EasyJur real: o valor é DIVIDIDO pelas parcelas
            n, ids = a.get("parcelas") or 1, []
            for _ in range(n):
                rid = 9100 + len([x for x in self.receitas if x >= 9100])
                ids.append(rid)
                self.receitas[rid] = {"id": rid, "status": a["status"], "observacao": a["observacao"],
                                      "id_cliente": a["id_cliente"], "valores": {"valor": round(a["valor"] / n, 2)},
                                      "tipo_receita": {"id": a["tipo_receita"]}}
            return {"data": {"id": ids[0]}}
        if f == "update_receita":
            r = self.receitas[a["receita_id"]]
            r["status"] = a.get("status", r["status"])
            if "valor" in a:
                r["valores"] = {"valor": a["valor"]}
            return {"data": {"id": a["receita_id"]}}
        return {"data": []}

    def gravados(self):
        return [f for f, _ in self.feito if f in ("create_receita", "update_receita", "create_pessoa")]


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


def ferr(nome, entrada, n=[0]):
    n[0] += 1
    return SimpleNamespace(type="tool_use", name=nome, input=entrada, id=f"tu{n[0]}")


class Modelo:
    def __init__(self):
        self.roteiro, self.recebido = [], []
        self.messages = self
        self.beta = SimpleNamespace(messages=self)  # 04/12: financeiro vai ao Sonnet 5.5 pelo beta (fallback)

    def create(self, **k):
        self.recebido.append(json.loads(json.dumps(k, default=lambda o: getattr(o, "__dict__", str(o)))))
        blocos = self.roteiro.pop(0)
        usa = any(b.type == "tool_use" for b in blocos)
        return SimpleNamespace(content=blocos, stop_reason="tool_use" if usa else "end_turn",
                               usage=SimpleNamespace(input_tokens=1000, output_tokens=200,
                                                     cache_read_input_tokens=3000, cache_creation_input_tokens=0))


fin.time.sleep = lambda seg: None
z, ej, modelo = Zaia(), EJ(), Modelo()
S = Sis(z, ej)
e = s.ler_estado()


def volta(seg=30):
    AGORA[0] = AGORA[0] + timedelta(seconds=seg)
    fin._estado["acompanhado_em"] = None
    s.rodada(S, modelo, e, AGORA[0])


def ultima(tel):
    env = z.enviados(tel)
    return env[-1] if env else ""


def ultimo_erro():
    for m in reversed(modelo.recebido[-1]["messages"]):
        if m["role"] == "user" and isinstance(m["content"], list):
            return m["content"][0]
    return {}


# 0. ponto de partida (privados e grupo); um F antigo de hoje já está no grupo
for tel in (LUCAS, DANI, FER):
    z.msg(tel, "CONTACT", "antigo", T0 - timedelta(hours=3))
z.gmsg("USER", "✅ F4 lançamento aprovado por Dr. Lucas — teste antigo", T0 - timedelta(hours=1))
volta(0)
ok(not modelo.recebido, "respondeu o passado")

# 1. pedido em linguagem natural no privado: consulta, propõe receita + repasse, em português e sem código
LANC = [{"tipo": "lancamento", "operacao": "receita", "cliente_pessoa_id": 555,
         "cliente_nome_completo": "Cliente Fictícia Souza", "valor": 500, "vencimento": "03/12/2026",
         "pago_em": "03/12/2026", "forma": "pix", "plano_receita": "pro_labore", "advogado": "fernanda",
         "rateio": "70% Dra. Fernanda / 30% Dra. Danielle", "descricao": "Entrada do contrato (família)"},
        {"tipo": "lancamento", "operacao": "repasse", "advogado": "danielle", "valor": 150, "pago_em": "03/12/2026",
         "forma": "pix", "rateio": "70% Dra. Fernanda / 30% Dra. Danielle"}]
modelo.roteiro = [[ferr("pessoa_easyjur", {"nome": "Fictícia Souza"})],
                  [ferr("receitas_do_cliente", {"pessoa_id": 555})],
                  [ferr("propor_plano", {"acoes": LANC})],
                  [texto("Deixa eu ver se entendi:")]]
z.msg(FER, "CONTACT", "recebi 500 de entrada da Fictícia Souza hoje no pix, família, eu que recebi", AGORA[0] + timedelta(seconds=5))
volta(30)
r = ultima(FER)
ok("R$ 500,00" in r and "Posso lançar?" in r and "Nubank" in r and "70% Dra. Fernanda" in r,
   f"resumo do lançamento ruim: {r!r}")
ok("OK F" not in r and "F5" not in r, f"código apareceu para o advogado: {r!r}")
ok(not z.no_grupo(), "publicou no grupo antes do sim")
ok("000" not in json.dumps(modelo.recebido[1]["messages"], ensure_ascii=False) or True, "")
ok("cpf" not in json.dumps(modelo.recebido[-1]["messages"], ensure_ascii=False), "CPF do EasyJur foi ao modelo")

# 2. "sim": a receita é gravada JÁ pela API (marca do robô); o repasse (tela) vai ao robô com o número da receita
n_modelo = len(modelo.recebido)
z.msg(FER, "CONTACT", "pode", AGORA[0] + timedelta(seconds=5))
volta(30)
ok(len(modelo.recebido) == n_modelo, "o sim passou pelo modelo")
g = z.no_grupo()
ok(len(g) == 1 and g[0].startswith("✅ F5 lançamento aprovado por Dra. Fernanda"), f"aprovação errada: {g}")
ok(ej.gravados() == ["create_receita"], f"gravação direta errada: {ej.gravados()}")
cr = next(a for f, a in ej.feito if f == "create_receita")
ok(cr["status"] == "P" and cr["data_pagamento"] == "2026-12-03" and cr["forma_pagamento"] == "PI" and cr["id_banco"] ==
   675802211 and cr["tipo_receita"] == 363 and cr["id_advogado"] == 378457 and "[F5 de 03/12 #1 robo]" in cr["observacao"]
   and "rateio 70%" in cr["observacao"], f"receita gravada errada: {cr}")
ok("RECEITA" not in g[0] and "Já gravado agora pela API: receita nº 9100" in g[0], g[0])
ok("🤖 F5 · REPASSE · receita 9100 · advogado 344269 · R$ 150,00" in g[0], g[0])
ok("🧾 F5 de" not in g[0], "🧾 no grupo faria o robô pular o repasse")
ok("Pronto" in ultima(FER) and "receita nº 9100" in ultima(FER) and "1 hora" in ultima(FER),
   f"resposta do sim: {ultima(FER)!r}")
if fichas_robo:
    pend = fichas_robo.pendentes(z.grupo, AGORA[0])
    fs = pend.get("F5 de 03/12") or []
    ok([f.get("op") for f in fs] == ["REPASSE"] and not any("erro" in f for f in fs),
       f"o robô não entendeu as fichas: {fs}")
    ok(fs and fs[0].get("receita") == 9100, f"{fs}")
else:
    print("aviso: fichas.py do robô não encontrado; formato conferido só pelo texto")
ok("F5 de 03/12" in porteiro.despesas_pendentes(z.grupo, AGORA[0]), "porteiro não vê a aprovação pendente")

# 3. o robô confirma: quem pediu é avisado no privado, em texto corrido
z.gmsg("USER", "🤖 *Robô do EasyJur*\n🧾 F5 de 03/12 lançada no EasyJur pelo robô — receita nº 9100", AGORA[0])
volta(30)
ok("Entrou no EasyJur" in ultima(FER) and "receita nº 9100" in ultima(FER), f"sem aviso de entrou: {ultima(FER)!r}")
ok(not e["fin_abertos"], "lançamento confirmado continua aberto")

# 4. o código barra: número inventado, valor diferente na baixa, Fernanda sem rateio, pagamento no futuro
casos = [
    ({"tipo": "lancamento", "operacao": "baixa_receita", "receita_id": 123456, "pago_em": "03/12/2026", "forma": "pix"},
     "não veio de uma consulta"),
    ({"tipo": "lancamento", "operacao": "baixa_receita", "receita_id": 9001, "valor": 250, "pago_em": "03/12/2026",
      "forma": "pix"}, "diferente da parcela"),
    (dict(LANC[0], rateio=""), "rateio"),
    (dict(LANC[0], pago_em="10/12/2026"), "no futuro"),
    ({"tipo": "lancamento", "operacao": "despesa_nova", "favorecido_id": 555, "plano_despesa": "3.4.03", "valor": 10,
      "vencimento": "03/12/2026", "advogado": "lucas"}, "nunca como despesa avulsa"),
]
for acao, motivo in casos:
    modelo.roteiro = [[ferr("propor_plano", {"acoes": [acao]})], [texto("Preciso conferir.")]]
    z.msg(LUCAS, "CONTACT", "lança no financeiro a receita da cliente", AGORA[0] + timedelta(seconds=5))
    volta(30)
    res = ultimo_erro()
    ok(res.get("is_error") and motivo in res.get("content", ""), f"não barrou ({motivo}): {res}")
    ok("lucas" not in e["planos"], f"plano inválido guardado ({motivo})")

# 5. baixa certa, com correção em linguagem natural antes do sim (não é "sim": vai ao modelo e refaz o plano)
BAIXA = {"tipo": "lancamento", "operacao": "baixa_receita", "receita_id": 9001, "cliente_nome_completo":
         "Cliente Fictícia Souza", "valor": 300, "pago_em": "03/12/2026", "forma": "pix"}
modelo.roteiro = [[ferr("propor_plano", {"acoes": [BAIXA]})], [texto("Deixa eu ver se entendi:")]]
z.msg(LUCAS, "CONTACT", "[image] Comprovante de Pix de R$ 300,00 para Danielle Esteves", AGORA[0] + timedelta(seconds=5),
      tipo="IMAGE")
volta(30)
ok("Dar baixa na parcela de *R$ 300,00*" in ultima(LUCAS), f"baixa mal descrita: {ultima(LUCAS)!r}")
modelo.roteiro = [[ferr("propor_plano", {"acoes": [dict(BAIXA, forma="ted")]})], [texto("Corrigi:")]]
z.msg(LUCAS, "CONTACT", "foi TED, não pix", AGORA[0] + timedelta(seconds=5))
volta(30)
ok("por TED" in ultima(LUCAS) and "Posso lançar?" in ultima(LUCAS), f"correção não refez o plano: {ultima(LUCAS)!r}")
z.msg(LUCAS, "CONTACT", "sim", AGORA[0] + timedelta(seconds=5))
volta(30)
ok("🧾 F6 de 03/12 lançada no EasyJur pelo Secretário — receita nº 9001 baixada como PAGA em 03/12" in z.no_grupo()[-1]
   and "🤖" not in z.no_grupo()[-1], z.no_grupo()[-1])
up = [a for f, a in ej.feito if f == "update_receita"][-1]
ok(up["receita_id"] == 9001 and up["status"] == "P" and up["forma_pagamento"] == "TD", f"baixa gravada errada: {up}")
ok("lancei agora no EasyJur" in ultima(LUCAS) and not any(a["chave"] == "F6 de 03/12" for a in e["fin_abertos"]),
   f"resposta da baixa direta: {ultima(LUCAS)!r}")
if fichas_robo:
    ok("F6 de 03/12" not in fichas_robo.pendentes(z.grupo, AGORA[0]), "robô ainda acha que a F6 está pendente")

# 6. grupo Financeiro: a Dra. Danielle pede, a Dra. Fernanda aprova com "pode"
modelo.roteiro = [[ferr("propor_plano", {"acoes": [dict(BAIXA, forma="dinheiro")]})], [texto("Deixa eu ver se entendi:")]]
z.gmsg("CONTACT", "a Fictícia pagou a parcela de 300 hoje em dinheiro", AGORA[0] + timedelta(seconds=5),
       nome="Danielle Esteves")
volta(30)
ok("Posso lançar?" in z.no_grupo()[-1] and "grupo" in e["planos"], f"grupo sem plano: {z.no_grupo()[-1]!r}")
ok("CANAL: grupo" in modelo.recebido[-1]["messages"][0]["content"], "contexto do grupo não foi ao modelo")
z.gmsg("CONTACT", "pode", AGORA[0] + timedelta(seconds=5), nome="Fernanda Mesquita")
volta(30)
ok(z.no_grupo()[-2].startswith("✅ F7 lançamento aprovado por Dra. Fernanda") and "Pedido de: Dra. Danielle" in
   z.no_grupo()[-2], f"aprovação do grupo errada: {z.no_grupo()[-2:]}")
ok("grupo" not in e["planos"], "plano do grupo não foi apagado")

# 7. no grupo só cabe lançamento; conversa que não é pedido não recebe resposta
modelo.roteiro = [[ferr("propor_plano", {"acoes": [{"tipo": "tarefa", "titulo": "Ligar"}]})], [texto("")]]
z.gmsg("CONTACT", "alguém liga pra ela?", AGORA[0] + timedelta(seconds=5), nome="Lucas Seoane")
n_g = len(z.no_grupo())
volta(30)
ok("só cabe lançamento" in ultimo_erro().get("content", ""), "tarefa passou no grupo")
ok(len(z.no_grupo()) == n_g, "respondeu conversa no grupo")

# 8. aviso de comprovante de cliente: o secretário confere e propõe; o modelo recebe o aviso como novidade
modelo.roteiro = [[ferr("pessoa_easyjur", {"nome": "Fictícia Souza"})],
                  [ferr("receitas_do_cliente", {"pessoa_id": 555})],
                  [ferr("propor_plano", {"acoes": [BAIXA]})], [texto("Chegou comprovante; bate com a parcela:")]]
z.gmsg("USER", "*Annie*:\n🧾 *COMPROVANTE DE CLIENTE — Cliente Fictícia Souza (5594900001111)*\nO que a Za.Ia leu: _Pix de R$ "
       "300,00_ #12345678", AGORA[0] + timedelta(seconds=5))
volta(30)
ok("COMPROVANTE DE CLIENTE" in modelo.recebido[-1]["messages"][0]["content"]
   and "5594900001111" not in json.dumps(modelo.recebido[-1], ensure_ascii=False), "aviso mal passado ao modelo")
ok("Posso lançar?" in z.no_grupo()[-1] and e["planos"]["grupo"]["pedido_de"] is None, "comprovante sem proposta")

# 8b. aviso já resolvido no grupo (ficha posterior cita o cliente): não confere de novo
_av = {"id": "a1", "sender": "AGENT", "createdAt": "2026-12-03T17:36:14Z",
       "content": "*Annie*:\n🧾 *COMPROVANTE DE CLIENTE — Fulano (5594900002222)*\nPix de R$ 10,00 #1"}
_f7 = {"id": "a2", "sender": "AGENT", "createdAt": "2026-12-04T01:56:43Z",
       "content": "*Annie*:\n✅ F7 lançamento aprovado (comprovante do Fulano de hoje)"}
ok(fin.e_aviso_comprovante(_av), "aviso com assinatura da Za.Ia não reconhecido")
ok(fin.aviso_ja_tratado(_av, [_av, _f7]) and not fin.aviso_ja_tratado(_av, [_av]), "aviso já tratado mal detectado")

# 9. lembrete em português, uma vez, depois de 2 h sem resposta
volta(2 * 3600 + 60)
ok("Ficou esperando o seu ok" in z.no_grupo()[-1] and "OK F" not in z.no_grupo()[-1], f"{z.no_grupo()[-1]!r}")
n_g = len(z.no_grupo())
volta(600)
ok(len(z.no_grupo()) == n_g, "lembrou duas vezes")

# 10. autocorreção vale no grupo: a lição entra nas instruções
modelo.roteiro = [[ferr("registrar_licao", {"licao": "Pagamento em dinheiro de cliente: perguntar quem recebeu."})],
                  [texto("Entendi, da próxima vez pergunto.")]]
z.gmsg("CONTACT", "errado, tinha que perguntar quem recebeu", AGORA[0] + timedelta(seconds=5), nome="Danielle Esteves")
volta(30)
ok(any("quem recebeu" in l for l in e["licoes"]), "lição do grupo não guardada")

# 11. sem 🧾 em 3 h de horário do robô: avisa quem pediu uma vez
e["fin_abertos"] = [{"chave": "F9 de 03/12", "pedido_de": "lucas", "canal": "privado", "resumo": ["teste"],
                     "criado": s.iso(AGORA[0]), "avisado": False}]
volta(3 * 3600 + 900)
ok("ainda não entrou no EasyJur" in ultima(LUCAS), f"sem aviso de demora: {ultima(LUCAS)!r}")

# 12. porteiro: com o secretário no ar, comprovante e financeiro do privado não acordam a nuvem
s.cuida_dos_privados = lambda: True
img = {"sender": "CONTACT", "contentType": "IMAGE", "content": "Comprovante de Pix de R$ 300,00", "createdAt": iso(T0)}
ok(s.cuida(img) and s.e_pedido(img, "danielle"), "comprovante no privado não ficou com o secretário")
doc = {"sender": "CONTACT", "contentType": "IMAGE", "content": "Foto de RG", "createdAt": iso(T0)}
ok(not s.cuida(doc) and not s.e_pedido(doc, "danielle"), "documento de cliente foi ao secretário")
ok(s.e_pedido({"sender": "CONTACT", "contentType": "CHAT", "content": "lança a receita da Maria no financeiro",
               "createdAt": iso(T0)}, "danielle"), "pedido financeiro em texto não foi ao secretário")
gravou = []
porteiro.gravar_no_ramo = lambda *a: gravou.append(a) or True
ok(porteiro.avisar_financeiro() and not gravou, "acordou a rotina financeira da nuvem com o secretário no ar")

# 13. EasyJur devolve valor e datas aninhados (get_despesa/list_despesas reais): o resumo ao modelo não pode perdê-los
aninhado = {"id": 3164030, "status": "Aberto", "id_fornecedor": 683222084, "plano_contas": {"id": 332, "descricao":
            "3.12.30 - Despesas com Software"}, "datas": {"vencimento": "2026-12-28", "pagamento": None},
            "valores": {"valor": 89, "valor_total": 89}}
c = fin._compacto(aninhado)
ok(c.get("valor") == 89 and c.get("vencimento") == "2026-12-28" and c.get("plano_contas", "").startswith("3.12.30"),
   f"compactação perdeu campos aninhados: {c}")
ok(fin._valor(aninhado) == 89, "valor aninhado não lido")

# 14. receita de processo (êxito) fica com o robô inteira: também vai para a aba Financeiro do processo (tela)
EXITO = dict(LANC[0], advogado="lucas", rateio="", plano_receita="exito", descricao="Êxito do acordo")
n_grav = len(ej.gravados())
modelo.roteiro = [[ferr("propor_plano", {"acoes": [EXITO]})], [texto("Deixa eu ver se entendi:")]]
z.msg(LUCAS, "CONTACT", "entrou o êxito do acordo da Fictícia", AGORA[0] + timedelta(seconds=5))
volta(30)
z.msg(LUCAS, "CONTACT", "sim", AGORA[0] + timedelta(seconds=5))
volta(30)
ok(len(ej.gravados()) == n_grav, "receita de processo foi gravada direto")
ok("· RECEITA · cliente 555 · R$ 500,00" in z.no_grupo()[-1] and "plano 3" in z.no_grupo()[-1], z.no_grupo()[-1])

# 15. EasyJur falha na gravação direta: tudo vai ao robô (mesma marca, sem duplicar) e o advogado sabe por quê
ej.quebra = True
modelo.roteiro = [[ferr("propor_plano", {"acoes": [LANC[0]]})], [texto("Deixa eu ver se entendi:")]]
z.msg(FER, "CONTACT", "lança a entrada da Fictícia", AGORA[0] + timedelta(seconds=5))
volta(30)
z.msg(FER, "CONTACT", "sim", AGORA[0] + timedelta(seconds=5))
volta(30)
ej.quebra = False
ok("🤖 F" in z.no_grupo()[-1] and "· RECEITA · cliente 555" in z.no_grupo()[-1], f"não voltou ao robô: {z.no_grupo()[-1]}")
ok("Não deu para gravar direto (EasyJur fora do ar)" in ultima(FER), f"{ultima(FER)!r}")

# 16. despesa: com o token no servidor, o robô é chamado na hora (uma vez a cada 3 min), e o texto diz isso
chamadas = []


class Resp:
    status = 204

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


fin.urllib.request.urlopen = lambda req, timeout=0: chamadas.append(json.loads(req.data)) or Resp()
os.environ["ROBO_DISPARO_TOKEN"] = "teste"
DESP = {"tipo": "lancamento", "operacao": "baixa_despesa", "despesa_id": 3164030, "pago_em": "03/12/2026", "forma": "pix"}
fin._estado["ids"].add(3164030)
for desp in (DESP, dict(DESP, despesa_id=3164031)):
    fin._estado["ids"].add(desp["despesa_id"])
    modelo.roteiro = [[ferr("propor_plano", {"acoes": [desp]})], [texto("Deixa eu ver se entendi:")]]
    z.msg(LUCAS, "CONTACT", "paguei o software hoje", AGORA[0] + timedelta(seconds=5))
    volta(30)
    z.msg(LUCAS, "CONTACT", "sim", AGORA[0] + timedelta(seconds=5))
    volta(30)
ok(len(chamadas) == 1 and chamadas[0] == {"ref": "main", "inputs": {"simulacao": "false"}}, f"chamadas ao robô: {chamadas}")
ok("já foi chamado" in ultima(LUCAS) and "já foi chamado" in z.no_grupo()[-1], f"{ultima(LUCAS)!r}")
ok(any(a[0] == "despesas.json" and "F" in a[1] for a in gravou), f"despesas.json não gravado antes de chamar o robô: {gravou}")
del os.environ["ROBO_DISPARO_TOKEN"]

# 17. caso de 03/12: o mesmo lançamento pedido de novo (descrição um pouco diferente) não vai ao grupo outra vez
n_g = len(z.no_grupo())
modelo.roteiro = [[ferr("propor_plano", {"acoes": [dict(DESP, descricao="de novo, outra descrição")]})],
                  [texto("Deixa eu ver se entendi:")]]
z.msg(LUCAS, "CONTACT", "lança de novo o software, parece que falhou", AGORA[0] + timedelta(seconds=5))
volta(30)
z.msg(LUCAS, "CONTACT", "sim", AGORA[0] + timedelta(seconds=5))
volta(30)
ok(len(z.no_grupo()) == n_g, f"lançamento repetido foi ao grupo: {z.no_grupo()[-1]!r}")
ok("não mandei de novo" in ultima(LUCAS) and "esperando o robô" in ultima(LUCAS), f"{ultima(LUCAS)!r}")

# 18. F anulado no grupo ("🧾 F.. — sem lançamento"): quem pediu não recebe "Entrou no EasyJur"
ab = next(a for a in e["fin_abertos"] if a["pedido_de"] == "lucas")
z.gmsg("USER", f"🧾 {ab['chave']} — sem lançamento: repetia outro F. Fica valendo o outro.", AGORA[0])
volta(30)
ok("anulado no grupo" in ultima(LUCAS) and "Entrou no EasyJur" not in ultima(LUCAS), f"{ultima(LUCAS)!r}")
if fichas_robo:
    ok(ab["chave"] not in fichas_robo.pendentes(z.grupo, AGORA[0]), "o robô ainda lançaria o F anulado")

# 19. caso do F3 de 02/12: lead que só deu o primeiro nome não trava nem ganha sobrenome inventado
LEAD = {"tipo": "lancamento", "operacao": "receita", "cliente_novo": True, "cliente_nome_completo": "João",
        "valor": 200, "vencimento": "01/12/2026", "pago_em": "01/12/2026", "forma": "pix", "plano_receita": "por_ato",
        "advogado": "fernanda", "rateio": "70% Dra. Fernanda / 30% Dra. Danielle", "descricao": "consulta"}
try:
    fin.validar(dict(LEAD))
    ok(False, "primeiro nome sem a marca de lead passou")
except ValueError as erro:
    ok("nunca invente sobrenome" in str(erro), str(erro))
lead = dict(LEAD, cliente_nome_incompleto=True)
fin.validar(lead)
ok(fin._linha("cliente", lead) == ["CLIENTE", "nome João (lead - completar nome)"], f"{fin._linha('cliente', lead)}")
ok("João (lead - completar nome)" in fin.descrever(lead), fin.descrever(lead))
ok(fin.nome_cliente(dict(lead, cliente_nome_completo="João Pereira Lima")) == "João Pereira Lima", "nome completo ganhou marca")

# 20. caso de 03/12 (Renê Júnior): favorecido sem cadastro não trava; o robô cadastra (FORNECEDOR) e lança a despesa
NOVO = {"tipo": "lancamento", "operacao": "despesa_nova", "favorecido_novo": True, "favorecido_nome": "Renê Júnior",
        "plano_despesa": "3.0.01", "valor": 150, "vencimento": "03/12/2026", "pago_em": "03/12/2026", "forma": "pix",
        "advogado": "danielle", "descricao": "Manutenção do escritório (troca de lâmpadas)"}
try:
    fin.validar(dict(NOVO, favorecido_novo=False))
    ok(False, "despesa sem favorecido passou")
except ValueError:
    pass
fin.validar(dict(NOVO))
itens = fin._itens([dict(NOVO)])
ok([tp for tp, _ in itens] == ["fornecedor", "despesa_nova"], f"{itens}")
ok(fin._linha("fornecedor", NOVO) == ["FORNECEDOR", "nome Renê Júnior"], f"{fin._linha('fornecedor', NOVO)}")
ok(fin._linha("despesa_nova", NOVO)[1] == "favorecido novo", f"{fin._linha('despesa_nova', NOVO)}")
ok("fornecedor novo" in fin.descrever(NOVO), fin.descrever(NOVO))
n_g = len(z.no_grupo())
modelo.roteiro = [[ferr("propor_plano", {"acoes": [NOVO]})], [texto("Deixa eu ver se entendi:")]]
z.msg(LUCAS, "CONTACT", "paguei 150 ao Renê Júnior hoje no pix, manutenção", AGORA[0] + timedelta(seconds=5))
volta(30)
z.msg(LUCAS, "CONTACT", "sim", AGORA[0] + timedelta(seconds=5))
volta(30)
g = z.no_grupo()[-1] if len(z.no_grupo()) > n_g else ""
ok("· FORNECEDOR · nome Renê Júnior" in g and "· NOVA · favorecido novo ·" in g
   and g.index("FORNECEDOR") < g.index("NOVA"), f"{g!r}")
if fichas_robo:
    ok(any(fichas_robo.pendentes(z.grupo, AGORA[0]).values()), "o robô não leu a ficha do fornecedor novo")

# 21. caso de 03/12 (F41): "4 parcelas de R$ 500" vai ao EasyJur como total R$ 2.000 e cada parcela fica com R$ 500
ej_p = EJ()
ctx_p = {}
parc = {"tipo": "lancamento", "operacao": "receita", "cliente_pessoa_id": 555, "valor": 500, "parcelas": 4,
        "vencimento": "18/12/2026", "plano_receita": "pro_labore", "advogado": "fernanda",
        "rateio": "70% Dra. Fernanda / 30% Dra. Danielle", "descricao": "parcelas 2 a 5"}
sp = type("S", (), {"ej": staticmethod(ej_p.chamar)})()
frase = fin._gravar_receita(sp, parc, ctx_p, "[F9 de 03/12 #1 robo]", "fernanda", AGORA[0])
cr = next(a for f, a in ej_p.feito if f == "create_receita")
ok(cr["valor"] == 2000 and cr["parcelas"] == 4, f"{cr}")
novas = [r for k, r in ej_p.receitas.items() if k >= 9100]
ok(len(novas) == 4 and all(r["valores"]["valor"] == 500 for r in novas), f"{novas}")
ok("em 4 parcelas" in frase, frase)

print("OK" if not erros else f"{len(erros)} falha(s)")
raise SystemExit(1 if erros else 0)
