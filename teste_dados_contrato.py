"""Testes dos dados do contrato colhidos pela Annie ao marcar a reunião e do kit pré-preenchido (03/12), sem Za.Ia,
ZapSign nem IA de verdade. Dados fictícios.
Rodar: python teste_dados_contrato.py"""
import json
import os
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

os.environ["ESTADO_DIR"] = tempfile.mkdtemp()
os.environ.setdefault("ZAIA_TOKEN", "x")
os.environ.setdefault("EASYJUR_TOKEN", "x")
os.environ.setdefault("ANTHROPIC_API_KEY", "teste")
os.environ.setdefault("CRITERIOS_TRIAGEM", "x")
os.environ["ZAPSIGN_TOKEN"] = "teste"
import dados_contrato as dc  # noqa: E402
import despachante as d  # noqa: E402
import fechador as f  # noqa: E402
import zapsign  # noqa: E402

erros = []


def ok(cond, msg):
    if not cond:
        erros.append(msg)
        print("FALHOU:", msg)


T0 = datetime(2026, 12, 3, 13, 0, tzinfo=timezone.utc)  # quarta 10h BRT
TEL = "5594900005678"
BRIEFING = "ÁREA: Trabalhista — Jornada\nTrabalha na Empresa Fictícia Ltda como auxiliar de cozinha, sem folga."


def msg(min_, quem, txt):
    return {"createdAt": (T0 + timedelta(minutes=min_)).isoformat().replace("+00:00", "Z"),
            "sender": "CONTACT" if quem == "c" else "AGENT", "content": txt}


OFERTA = ("*Annie*\nTenho estes horários: • quinta-feira, 04/12 às 10:30 • quinta-feira, 04/12 às 15:30 "
          "Qual fica melhor pra você?")
CONFIRMA = ("*Annie*\nPerfeito, Maria! Seu atendimento com a Dra. Danielle ficou marcado para quinta-feira, 04/12, às "
            "10h30, por videochamada. Um pouco antes eu te mando uma mensagem para confirmar, tá bom? 😊\n\nPara já "
            "deixar o seu contrato pronto para a reunião, pode me passar o seu nome completo, estado civil, profissão, "
            "endereço completo com CEP e e-mail?")
CONVERSA = [
    msg(0, "a", OFERTA),
    msg(1, "c", "o primeiro"),
    msg(2, "a", CONFIRMA),
    msg(3, "a", "*Annie*\nOlá, Maria! Sua reunião está confirmada... Este é o link de acesso: https://meet.x — Até lá!"),
    msg(4, "c", "Maria Fictícia da Silva, solteira, Rua Inventada 10, Bairro Teste, Parauapebas, cep 68500-000"),
    msg(5, "c", "meu cpf é 123.456.789-09"),
    msg(6, "a", "*Annie*\nObrigada! Ficou faltando só a sua profissão e o seu e-mail. Pode me mandar?"),
    msg(7, "c", "auxiliar de cozinha. email não tenho"),
    msg(8, "a", "*Annie*\nObrigada, Maria! Já deixei anotado para o seu contrato. O CPF, o RG e a foto do documento "
                "você preenche depois, com segurança, no próprio link do contrato. Até a reunião! 😊"),
]
EXTRAIDO = {"nome_completo": "Maria Fictícia da Silva", "estado_civil": "solteira", "profissao": "auxiliar de cozinha",
            "endereco": "Rua Inventada 10, Bairro Teste", "cidade": "Parauapebas", "uf": "PA", "cep": "68500-000",
            "email": "não tem", "parte_contraria": "Empresa Fictícia Ltda"}


class IA:
    def __init__(self, saida):
        self.saida, self.pedidos = saida, []
        self.messages = self

    def create(self, **kw):
        self.pedidos.append(kw)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps(self.saida))])


# 1. leitura da coleta (uma mensagem só + cobrança do que faltou)
c = dc.coleta(CONVERSA)
ok(c and c["fim"] and not c["recusou"], f"coleta não terminou: {c}")
ok(len(c["respostas"]) == 3, f"respostas: {c['respostas']}")
ok(not any("123.456" in r for r in c["respostas"]), "CPF não foi apagado das respostas")
ok(dc.pronta(c, T0 + timedelta(minutes=9)), "coleta fechada não ficou pronta")
ok(dc.coleta(CONVERSA[:2]) is None, "conversa sem a frase da coleta virou coleta")
antiga = [msg(0, "a", CONFIRMA.replace("pronto para a reunião, pode me passar", "adiantado, posso anotar"))]
ok(dc.coleta(antiga) is not None, "a frase de 03/12 cedo (\"adiantado\") deixou de ser reconhecida")

# 2. pela metade: não fecha cedo; 12 h parada grava o que tem
meio = CONVERSA[:5]
ok(not dc.pronta(dc.coleta(meio), T0 + timedelta(minutes=30)), "coleta pela metade pronta em 30 min")
ok(dc.pronta(dc.coleta(meio), T0 + timedelta(hours=13)), "coleta parada há 12 h deveria gravar o que tem")

# 3. recusa
rec = CONVERSA[:3] + [msg(4, "c", "prefiro ver isso na reunião"),
                      msg(5, "a", "*Annie*\nSem problema, Maria! A Dra. Danielle vê isso com você na reunião. Até lá! 😊")]
c3 = dc.coleta(rec)
ok(c3["recusou"] and dc.pronta(c3, T0 + timedelta(minutes=6)), "recusa não fechou a coleta")

# 4. IA: recebe as respostas sem CPF e o briefing; CEP inválido sai
ia = IA(dict(EXTRAIDO, cep="680"))
r = dc.extrair(c, BRIEFING, ia)
ok(r["cep"] == "" and r["nome_completo"] == "Maria Fictícia da Silva", f"extração: {r}")
conteudo = ia.pedidos[0]["messages"][0]["content"]
ok("123.456" not in conteudo and "Empresa Fictícia" in conteudo, "a IA recebeu CPF ou ficou sem o briefing")

# 5. rodada: nota, registro e kit no ZapSign (trabalhista); não grava de novo
kits = []
zapsign.criar_kit = lambda cli, tel, ref, **kw: kits.append((cli, tel, kw)) or {
    "doc": "doc-1", "link": "https://app.zapsign.com.br/verificar/x", "signatario": "s"}
chamadas = []
zaia = SimpleNamespace(chamar=lambda nome, **kw: chamadas.append((nome, kw)) or {})
contato = {"id": "claude-contato-9", "name": "Maria Fictícia"}
conversas = SimpleNamespace(de=lambda tel: ({"id": "conv-1", "contact": contato}, CONVERSA))
lead = {"tel": TEL, "texto": BRIEFING, "area": "trabalhista"}
cont = {}
dc.rodada(zaia, conversas, [lead], T0 + timedelta(minutes=10), cont, d, cliente_ia=IA(EXTRAIDO), sec=False)
notas = [kw for n, kw in chamadas if n == "salvar_nota_contato"]
ok(len(notas) == 1 and notas[0]["visivelIa"], f"nota não saiu: {chamadas}")
ok(dc.TITULO in notas[0]["conteudo"] and "Parauapebas, PA, 68500-000" in notas[0]["conteudo"]
   and "pré-preenchido no ZapSign: pronto" in notas[0]["conteudo"], f"nota errada: {notas[0]['conteudo']}")
ok("Parte contrária: Empresa Fictícia Ltda" in notas[0]["conteudo"], "nota sem a parte contrária")
ok(len(kits) == 1, f"kit não foi gerado: {kits}")
cli = kits[0][0]
ok(cli["NOME_COMPLETO"] == "Maria Fictícia da Silva" and cli["PROFISSAO"] == "auxiliar de cozinha"
   and cli["CIDADE"] == "Parauapebas" and cli["UF"] == "PA" and cli["CEP"] == "68500-000"
   and cli["EMAIL_CLIENTE"] == "" and cli["PARTE_CONTRARIA"] == "Empresa Fictícia Ltda"
   and "CPF" not in cli and "RG" not in cli, f"campos do kit: {cli}")
ok(not any(n == "enviar_mensagem" for n, _ in chamadas), "mandou mensagem antes da reunião")
ok(dc.kit_pronto(TEL) == "https://app.zapsign.com.br/verificar/x", "registro sem o link do kit")
dc.rodada(zaia, conversas, [lead], T0 + timedelta(minutes=20), cont, d, cliente_ia=IA(EXTRAIDO), sec=False)
ok(len(kits) == 1 and len(notas) == 1 and len([1 for n, _ in chamadas if n == "salvar_nota_contato"]) == 1,
   "gravou a mesma coleta duas vezes")

# 6. na reunião (quinta 10h30 BRT = 13h30 UTC): aos 15 min o advogado da reunião recebe a pergunta + plano
estado = {"planos": {}, "seq": 0}
sec = SimpleNamespace(QUEM_POR_TEL={d.DANIELLE["tel"]: "danielle"}, ADVS={"danielle": {"nome": "Dra. Danielle"}},
                      MARCA="🧭", _trava=threading.Lock(), ler_estado=lambda: estado,
                      gravar_estado=lambda e: estado.update(e), PLANO_VALE=timedelta(hours=2),
                      ler_iso=lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")))
REUNIAO = datetime(2026, 12, 4, 13, 30, tzinfo=timezone.utc)
chamadas.clear()
dc.rodada(zaia, conversas, [lead], REUNIAO + timedelta(minutes=5), cont, d, sec=sec)
ok(not chamadas, "perguntou antes dos 15 min da reunião")
dc.rodada(zaia, conversas, [lead], REUNIAO + timedelta(minutes=16), cont, d, sec=sec)
env = [kw for n, kw in chamadas if n == "enviar_mensagem"]
ok(len(env) == 1 and env[0]["numero"] == d.DANIELLE["tel"] and "pode mandar" in env[0]["texto"],
   f"pergunta ao advogado: {env}")
plano = estado["planos"].get("danielle")
ok("não informou o nome da empresa" not in env[0]["texto"], "avisou falta de empresa que foi informada")
ok(plano and plano["acoes"][0]["tipo"] == "mensagem_cliente" and "verificar/x" in plano["acoes"][0]["texto"]
   and plano["contatos"]["claude-contato-9"]["tel"] == TEL, f"plano: {plano}")
dc.rodada(zaia, conversas, [lead], REUNIAO + timedelta(minutes=30), cont, d, sec=sec)
ok(len([1 for n, _ in chamadas if n == "enviar_mensagem"]) == 1, "perguntou duas vezes")

# 7. advogado com outro plano esperando: espera a vez
TEL2 = "5594900009999"
dc.gravar(TEL2, {"campos": EXTRAIDO, "inicio": c["inicio"], "area": "trabalhista", "kit": {"doc": "d2", "link": "L2"}}, T0)
estado["planos"]["danielle"] = {"criado": "2026-12-04T13:40:00Z", "vale_ate": "2026-12-04T19:40:00Z", "acoes": []}
conv2 = SimpleNamespace(de=lambda tel: ({"id": "c2", "contact": {"id": "claude-contato-10", "name": "Ana"}}, CONVERSA))
chamadas.clear()
dc.rodada(zaia, conv2, [{"tel": TEL2, "texto": BRIEFING}], REUNIAO + timedelta(minutes=20), cont, d, sec=sec)
ok(not chamadas and not (dc.ler(TEL2) or {}).get("perguntado"), "atropelou o plano que estava esperando")

# 8. áreas: família não gera kit; previdenciário sem modelo não gera
ok(dc.gerar_kit(TEL, EXTRAIDO, "familia", "", T0, d)[0] is None, "família gerou kit")
os.environ.pop("ZAPSIGN_MODELO_PREVIDENCIARIO", None)
ok(dc.gerar_kit(TEL, EXTRAIDO, "previdenciario", "bpc_deficiencia", T0, d)[0] is None, "prev sem modelo gerou kit")

# 9. fechador: completar, não perguntar de novo e reaproveitar o kit
r = dc.completar({"nome_completo": "", "estado_civil": "casada", "email": ""}, TEL)
ok(r["nome_completo"] == "Maria Fictícia da Silva" and r["estado_civil"] == "casada" and r["email"] == "não tem",
   f"completar errado: {r}")
ok(dc.completar({}, "5594900000000") == {}, "completar inventou dado de outro telefone")
ok(dc.completar({}, TEL).get("parte_contraria") == "Empresa Fictícia Ltda", "completar não trouxe a empresa")

# 9b. trabalhista sem a empresa: o advogado é avisado de que o campo ficou em branco
est3 = {"planos": {}, "seq": 0}
sec3 = SimpleNamespace(**dict(vars(sec), ler_estado=lambda: est3, gravar_estado=lambda e: est3.update(e)))
chamadas.clear()
sem = {"campos": dict(EXTRAIDO, parte_contraria=""), "area": "trabalhista", "kit": {"doc": "d3", "link": "L3"}}
ok(dc.perguntar_ao_advogado(zaia, sec3, TEL, sem, contato, d.DANIELLE, REUNIAO, d), "não perguntou ao advogado")
ok("não informou o nome da empresa" in chamadas[-1][1]["texto"], "faltou o aviso da empresa em branco")



class L:
    tel, nome, msgs, teste = TEL, "Maria", [], False
    d = SimpleNamespace(DRY_RUN=False)


ok(f.dado_que_falta(L, {k: "" for k in dc.CAMPOS}) is None, "fechador ainda pergunta os dados")
ok(f.gerar_contrato(L, {}) == ("https://app.zapsign.com.br/verificar/x", ""), "fechador gerou outro kit")

# 10. a confirmação com a coleta aberta continua sendo reconhecida pelo despachante
ok(d.e_confirmacao(CONFIRMA, set(d.RE_SLOT.findall(OFERTA))), "a confirmação com o pedido dos dados não é reconhecida")
ok(dc.reuniao_marcada(CONVERSA, REUNIAO, d)[0] == REUNIAO.astimezone(d.BRT), "não achou o horário da reunião")

# 11. família (Dra. Fernanda): sem kit na hora; na reunião o pedido vai à escolha de honorários e o secretário gera
#     o kit com o modelo da área (Kit Geral com "Direito de Família"). Criminal: só a nota, sem pedido nem kit
import escolha_honorarios as eh  # noqa: E402
import secretario_ia as sec_ia  # noqa: E402
os.environ["ZAPSIGN_MODELO_FAMILIA"] = "modelo-familia-teste"
CONV_FER = [m if m["content"] != CONFIRMA else dict(m, content=CONFIRMA.replace("Dra. Danielle", "Dra. Fernanda"))
            for m in CONVERSA]
area, tel_a = "familia", "5594900007001"
kits.clear()
chamadas.clear()
conv_a = SimpleNamespace(de=lambda tel: ({"id": "conv-fam", "contact": {"id": "claude-contato-fam",
                                                                         "name": "Cliente Fictício"}}, CONV_FER))
lead_a = {"tel": tel_a, "texto": "ÁREA: Família — Divórcio\nquer se divorciar e pedir guarda", "area": area}
dc.rodada(zaia, conv_a, [lead_a], T0 + timedelta(minutes=10), cont, d, cliente_ia=IA(EXTRAIDO), sec=False)
nota = [kw for n, kw in chamadas if n == "salvar_nota_contato"]
ok(len(nota) == 1 and "a escolha dos honorários fica com o advogado" in nota[0]["conteudo"],
   f"família: nota sem a escolha de honorários: {nota}")
ok(not kits and (dc.ler(tel_a) or {}).get("area") == area, f"família: kit antes da forma de honorários: {kits}")
dc.rodada(zaia, conv_a, [lead_a], REUNIAO + timedelta(minutes=16), cont, d, sec=sec)
pedidos = {k: v for k, v in eh.ler().items() if v["tel"] == tel_a}
ok(len(pedidos) == 1, f"família: pedido não entrou na escolha de honorários: {eh.ler()}")
cid, p = next(iter(pedidos.items()))
ok(p["area"] == area and p["adv"] == "fernanda" and p["kit_env"] == "ZAPSIGN_MODELO_FAMILIA"
   and p["campos"]["NOME_COMPLETO"] == "Maria Fictícia da Silva" and "CPF" not in p["campos"],
   f"família: pedido errado: {p}")
ok(not any(n == "enviar_mensagem" for n, _ in chamadas), "família: mandou mensagem sem o sim")
acao = {"tipo": "contrato_zapsign", "contrato_id": cid, "objeto": "ação de divórcio", "fases": "primeira instância",
        "honorarios_iniciais": "o CONTRATANTE pagará R$ 1.000,00 (mil reais) à vista",
        "honorarios_exito": "não haverá honorários de êxito"}
sec_ia.validar_acao(SimpleNamespace(), acao, "fernanda")
env_s = []
r = sec_ia.executar_acao(SimpleNamespace(zaia=SimpleNamespace(chamar=lambda n, **kw: env_s.append((n, kw)) or {})),
                         acao, "fernanda", 1, 0)
ok(len(kits) == 1 and kits[0][2]["modelo_id"] == "modelo-familia-teste" and kits[0][1] == tel_a,
   f"família: kit com modelo errado: {kits}")
campos_k = kits[0][0]
ok(campos_k["AREAS_DE_ATUACAO"] == "Direito de Família" and campos_k["OBJETO_DO_CONTRATO"] == "ação de divórcio"
   and campos_k["HONORARIOS_EXITO"] == "não haverá honorários de êxito", f"família: campos do kit: {campos_k}")
ok(len(env_s) == 1 and env_s[0][1]["numero"] == tel_a and "verificar/x" in env_s[0][1]["texto"]
   and cid not in eh.ler(), f"família: link ao cliente/lista: {env_s} {r}")

# criminal (Dr. Lucas, 03/12): fica de fora até o modelo da Dra. Fernanda; só a nota, sem pedido nem kit
tel_c = "5594900007002"
kits.clear()
chamadas.clear()
lead_c = {"tel": tel_c, "texto": "ÁREA: Criminal — Defesa\nfoi intimado para depoimento", "area": "criminal"}
dc.rodada(zaia, conv_a, [lead_c], T0 + timedelta(minutes=10), cont, d, cliente_ia=IA(EXTRAIDO), sec=False)
nota = [kw for n, kw in chamadas if n == "salvar_nota_contato"]
ok(len(nota) == 1 and "escolha dos honorários" not in nota[0]["conteudo"], f"criminal: nota: {nota}")
dc.rodada(zaia, conv_a, [lead_c], REUNIAO + timedelta(minutes=16), cont, d, sec=sec)
ok(not kits and not any(v["tel"] == tel_c for v in eh.ler().values()), "criminal entrou na escolha de honorários")

print("OK" if not erros else f"{len(erros)} falha(s)")
raise SystemExit(1 if erros else 0)
