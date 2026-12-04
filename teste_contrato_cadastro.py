"""Testes do contrato assinado → cadastro (04/12), sem API, Za.Ia, EasyJur nem ZapSign (falsos). Dados INVENTADOS
(o CPF de teste é o 123.456.789-09, que só passa na conta dos dígitos). Rodar: python teste_contrato_cadastro.py"""
import base64
import os
import tempfile
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

os.environ.setdefault("ZAIA_TOKEN", "x")
os.environ.setdefault("EASYJUR_TOKEN", "x")
os.environ["ANTHROPIC_API_KEY"] = "teste"
os.environ["ESTADO_DIR"] = tempfile.mkdtemp()
import despachante as d  # noqa: E402,F401
import contrato_cadastro as cc  # noqa: E402
import secretario_ia as s  # noqa: E402

erros = []
AGORA = datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)


def ok(cond, msg):
    if not cond:
        erros.append(msg)
        print("FALHOU:", msg)


BRUTO = {"e_contrato_de_honorarios": True, "assinado": True, "data_assinatura": "2026-12-03",
         "cliente": {"nome": "Fulana Inventada de Teste", "cpf": "123.456.789-09", "rg": "0000000", "rg_orgao": "SSP/PA",
                     "estado_civil": "solteira", "profissao": "auxiliar", "endereco": "Rua Fictícia", "numero": "10",
                     "bairro": "Centro", "cidade": "Cidade Teste", "uf": "pa", "cep": "68500000",
                     "email": "fulana.teste@exemplo.com", "celular": "(94) 90000-1111"},
         "advogados_contratados": ["Dra. Fernanda Mesquita"], "area": "Família", "objeto": "ação de alimentos",
         "honorarios": {"texto_iniciais": "R$ 2.500,00 em 5 parcelas de R$ 500,00", "texto_exito": "não haverá",
                        "entrada_valor": None, "parcelas_qtd": 5, "parcela_valor": 500, "primeiro_vencimento": "2026-12-10",
                        "valor_total": 2500, "forma": "pix"}, "duvidas": []}

# 1. conferências
ok(cc.cpf_valido("123.456.789-09") and not cc.cpf_valido("123.456.789-00") and not cc.cpf_valido("111.111.111-11"),
   "conta do CPF")
n = cc.normalizar(BRUTO)
c = n["cliente"]
ok(c["cpf"] == "123.456.789-09" and c["estado"] == "PA" and c["cep"] == "68500-000" and c["numero"] == 10
   and c["celular"] == "5594900001111" and "Cidade Teste" in c["endereco"], f"normalização: {c}")
ruim = cc.normalizar(dict(BRUTO, cliente=dict(BRUTO["cliente"], cpf="123.456.789-00"),
                          honorarios=dict(BRUTO["honorarios"], valor_total=3000)))
ok("cpf" not in ruim["cliente"] and any("CPF" in x for x in ruim["duvidas"])
   and any("somam" in x for x in ruim["duvidas"]), f"CPF inválido ou soma errada passaram: {ruim['duvidas']}")

# 2. o modelo da conversa nunca vê CPF, RG, e-mail nem celular inteiros
r = cc.resumo("contrato-lido-x", n)
ok("123.456" not in r and "0000000" not in r and "fulana.teste" not in r and "90000" not in r
   and "CPF final 09" in r and "celular final 1111" in r and "5 parcela(s) de R$ 500.00" in r, f"resumo: {r}")

# 3. o que acorda o secretário
ok(cc.parece_contrato({"sender": "CONTACT", "contentType": "DOCUMENT", "content": "Contrato de honorários assinado.pdf"}),
   "contrato não acordou")
ok(not cc.parece_contrato({"sender": "CONTACT", "contentType": "IMAGE", "content": "foto de um atestado"}), "atestado")
ok(not cc.parece_contrato({"sender": "USER", "contentType": "DOCUMENT", "content": "Kit Geral - Civel.docx"}),
   "mensagem do escritório acordou")


# 4. leitura: ponte falsa + modelo falso (tool_use com os dados inventados), teto por arquivo
class Modelo:
    def __init__(self):
        self.chamadas = []
        self.messages = self

    def create(self, **k):
        self.chamadas.append(k)
        return SimpleNamespace(content=[SimpleNamespace(type="tool_use", input=BRUTO)],
                               usage=SimpleNamespace(input_tokens=9000, output_tokens=700))


cc._CLIENTE = Modelo()
PDF = b"%PDF-1.4 inventado"
ponte = lambda corpo: {"achou": True, "nome": "contrato.pdf", "mime": "application/pdf",  # noqa: E731
                       "base64": base64.b64encode(PDF).decode()}
MIDIA = {"tel": "5524900000000", "t": "2026-12-04T14:00:00.000Z", "tipo": "document", "conteudo": "contrato.pdf",
         "nome": "", "de_cliente": True}
cid, dados = cc.ler(MIDIA, ponte, AGORA)
k = cc._CLIENTE.chamadas[-1]
ok(k["model"] == cc.MODELO and k["tool_choice"]["name"] == "dados_do_contrato"
   and k["messages"][0]["content"][0]["type"] == "document", "chamada de leitura")
cc.ler(MIDIA, ponte, AGORA)
try:
    cc.ler(MIDIA, ponte, AGORA)
    ok(False, "leu o mesmo arquivo 3 vezes")
except ValueError:
    pass


# 5. EasyJur falso
class EJ:
    def __init__(self, pessoas=()):
        self.feito, self.pessoas = [], list(pessoas)

    def __call__(self, f, **a):
        self.feito.append((f, a))
        if f == "list_pessoas":
            return {"data": [p for p in self.pessoas if ("cpf" in a and p.get("cpf") == a["cpf"])
                             or ("nome" in a and p["nome"] == a["nome"])]}
        if f == "get_pessoa":
            return {"data": next(p for p in self.pessoas if p["id"] == a["pessoa_id"])}
        if f == "create_pessoa":
            return {"data": {"id": 9001}}
        if f == "list_contratos":
            return {"data": []}
        if f == "create_contrato":
            return {"data": {"id": 55, "numero": 12}}
        return {}

    def chamadas(self, f):
        return [a for x, a in self.feito if x == f]


ej = EJ()
frase, pid = cc.executar(ej, {"contrato_lido": cid}, 378457, 675802211, hoje=AGORA.date())
cp = ej.chamadas("create_pessoa")
ok(pid == 9001 and len(cp) == 1 and cp[0]["cpf"] == "123.456.789-09" and cp[0]["tipos"] == ["cliente"]
   and cp[0]["rg_orgao"] == "SSP/PA" and cp[0]["celular"] == "5594900001111" and "cidade" not in cp[0],
   f"pessoa nova: {cp}")
ct = ej.chamadas("create_contrato")
ok(len(ct) == 1 and ct[0]["id_cliente"] == 9001 and ct[0]["tipo_contrato"] == "HONORARIOS" and ct[0]["status"] == "VIGENTE"
   and ct[0]["valor"] == 2500 and ct[0]["data_inicio"] == "2026-12-03" and "5 parcelas" in ct[0]["observacoes"],
   f"contrato: {ct}")

# pessoa que já existe: só os campos vazios, nada trocado
ej2 = EJ([{"id": 700, "nome": "Fulana Inventada de Teste", "cpf": "", "profissao": "professora", "celular": "(94) 1",
           "tipos": ["lead"]}])
cc.executar(ej2, {"contrato_lido": cid, "cliente_pessoa_id": 700, "criar_contrato": False}, 378457, 675802211)
up = ej2.chamadas("update_pessoa")
ok(len(up) == 1 and up[0]["pessoa_id"] == 700 and up[0]["cpf"] == "123.456.789-09" and "profissao" not in up[0]
   and "celular" not in up[0] and up[0]["tipos"] == ["lead", "cliente"] and "nome" not in up[0]
   and not ej2.chamadas("create_contrato"), f"completar: {up}")

# 6. Secretário: validação acha a pessoa existente e pede cliente_pessoa_id; plano cadastra antes da receita
S = SimpleNamespace(ej=lambda f, **a: ej2(f, **a))
try:
    s.validar_acao(S, {"tipo": "cadastro_do_contrato", "contrato_lido": cid}, "fernanda")
    ok(False, "não avisou que a pessoa já existe")
except ValueError as erro:
    ok("pessoa 700" in str(erro), f"erro: {erro}")
s.fin._estado["agora"] = AGORA
ej3 = EJ()
S3 = SimpleNamespace(ej=lambda f, **a: ej3(f, **a))
acao = {"tipo": "cadastro_do_contrato", "contrato_lido": cid, "advogado": "fernanda"}
s.validar_acao(S3, acao, "fernanda")
ok(acao.get("_fonte") == {"midia": {"tel": MIDIA["tel"], "t": MIDIA["t"], "tipo": "document"}}, "fonte do arquivo")
ok("Cadastrar no *EasyJur* a pessoa *Fulana Inventada de Teste*" in s.descrever(acao, "fernanda"), "descrição")
publicado = []
_pub = s.fin.publicar
s.fin.publicar = lambda s_, acoes, *a, **k: publicado.append([dict(x) for x in acoes]) or "lançamento aprovado"
receita = {"tipo": "lancamento", "operacao": "receita", "cliente_novo": True,
           "cliente_nome_completo": "Fulana Inventada de Teste", "valor": 500, "parcelas": 5, "vencimento": "10/12/2026",
           "plano_receita": "pro_labore", "advogado": "fernanda", "descricao": "honorários"}
txt = s.executar_plano(S3, "fernanda", {"id": 1, "acoes": [receita, acao]}, e={}, agora=AGORA)
s.fin.publicar = _pub
ok(publicado and publicado[0][0]["cliente_pessoa_id"] == 9001 and not publicado[0][0]["cliente_novo"],
   f"receita não usou a pessoa recém-cadastrada: {publicado}")
ok(ej3.feito.index(("create_pessoa", ej3.chamadas("create_pessoa")[0])) < len(ej3.feito)
   and "cadastrada no EasyJur" in txt and "123.456" not in txt, f"texto do plano feito: {txt!r}")

# 7. contexto: PDF do próprio advogado ganha midia_id; documento do escritório não
m_adv = {"id": "claude-mensagem-77", "sender": "CONTACT", "contentType": "DOCUMENT", "content": "contrato.pdf",
         "createdAt": "2026-12-04T14:00:00.000Z"}
ok(s._midia_do_advogado(m_adv, "fernanda") == " · midia_id midia-77" and s._estado["midias"]["midia-77"]["tel"]
   == s.ADVS["fernanda"]["tel"], "midia_id do advogado")
ok(s._midia_do_advogado(dict(m_adv, sender="USER"), "fernanda") == "", "mídia do escritório ganhou id")
ok(s.cuida(m_adv), "contrato do advogado não fica com o secretário")


# 8. ZapSign assinado sem cadastro: plano pronto ao advogado responsável (só depois de 2 h), uma vez
class Sis:
    enviados = []

    def __init__(self, _d):
        pass

    def enviar_interno(self, tel, texto):
        Sis.enviados.append((tel, texto))


_sis, _cuida = s.Sistemas, s.cuida_dos_privados
s.Sistemas, s.cuida_dos_privados = Sis, (lambda: True)
base = {"nome": "Beltrano Inventado Silva", "tels": ["5594900002222"], "campos": {"cpf": "123.456.789-09"}}
doc = {"signers": [{"phone_country": "55", "phone_number": s.ADVS["fernanda"]["tel"][2:]}]}
D = SimpleNamespace(DRY_RUN=False)
ok(cc.avisar_zapsign("tokinventado1234", base, doc, AGORA - timedelta(minutes=30), AGORA, D) is False and not Sis.enviados,
   "avisou antes de 2 h")
ok(cc.avisar_zapsign("tokinventado1234", base, doc, AGORA - timedelta(hours=3), AGORA, D) is True, "não avisou")
e = s.ler_estado()
pl = e["planos"].get("fernanda") or {}
ok(Sis.enviados and Sis.enviados[0][0] == s.ADVS["fernanda"]["tel"] and "Beltrano" in Sis.enviados[0][1]
   and "123.456" not in Sis.enviados[0][1] and "Posso cadastrar?" in Sis.enviados[0][1], f"aviso: {Sis.enviados}")
ok(pl.get("acoes") and pl["acoes"][0]["_fonte"] == {"zapsign": "tokinventado1234"} and "cpf" not in str(pl),
   f"plano do ZapSign guardou dado do cliente: {pl}")
ok(cc.avisar_zapsign("tokinventado9999", base, doc, AGORA - timedelta(hours=3), AGORA, D) is False,
   "atropelou o plano que estava esperando o sim")
ok(cc.responsavel_zapsign({"signers": []}, s.ADVS) == "lucas", "responsável padrão")
dz = cc.dados_do_zapsign(base)
ej4 = EJ()
cc._dados_zapsign = lambda tok: dz
frase, pid = cc.executar(ej4, pl["acoes"][0], 378457, 675802211)
ok(ej4.chamadas("create_pessoa")[0]["celular"] == "5594900002222" and not ej4.chamadas("create_contrato"),
   f"cadastro do ZapSign: {ej4.feito}")
s.Sistemas, s.cuida_dos_privados = _sis, _cuida

# 9. desliga
os.environ["CONTRATO_CADASTRO"] = "0"
ok(not cc.parece_contrato({"sender": "CONTACT", "contentType": "DOCUMENT", "content": "contrato de honorários"}),
   "desligado ainda acorda")
try:
    cc.ler(dict(MIDIA, t="outro"), ponte, AGORA)
    ok(False, "desligado ainda lê")
except ValueError:
    pass
ok(cc.avisar_zapsign("tok2", base, doc, AGORA - timedelta(hours=3), AGORA, D) is False, "desligado ainda avisa")
del os.environ["CONTRATO_CADASTRO"]

print("OK — contrato assinado vira cadastro" if not erros else f"{len(erros)} falha(s)")
raise SystemExit(1 if erros else 0)
