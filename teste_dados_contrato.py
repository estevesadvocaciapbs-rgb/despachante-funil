"""Testes dos dados do contrato colhidos pela Annie ao marcar a reunião (03/12), sem Za.Ia de verdade. Dados fictícios.
Rodar: python teste_dados_contrato.py"""
import os
import tempfile
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

os.environ["ESTADO_DIR"] = tempfile.mkdtemp()
import dados_contrato as dc  # noqa: E402

erros = []


def ok(cond, msg):
    if not cond:
        erros.append(msg)
        print("FALHOU:", msg)


T0 = datetime(2026, 12, 3, 13, 0, tzinfo=timezone.utc)
TEL = "5594900005678"


def msg(min_, quem, txt):
    return {"createdAt": (T0 + timedelta(minutes=min_)).isoformat().replace("+00:00", "Z"),
            "sender": "CONTACT" if quem == "c" else "AGENT", "content": txt}


CONFIRMA = ("*Annie*\nPerfeito, Maria! Seu atendimento com a Dra. Danielle ficou marcado para quinta-feira, 04/12, às "
            "10h, por videochamada. Um pouco antes eu te mando uma mensagem para confirmar, tá bom? 😊\n\nPara já "
            "deixar o seu contrato adiantado, posso anotar alguns dados rapidinho? Qual é o seu nome completo?")
CONVERSA = [
    msg(0, "a", "*Annie*\nTenho estes horários: 1) ... Qual fica melhor pra você?"),
    msg(1, "c", "o primeiro"),
    msg(2, "a", CONFIRMA),
    msg(3, "a", "*Annie*\nOlá, Maria! Sua reunião está confirmada... Este é o link de acesso: https://meet.x — Até lá!"),
    msg(4, "c", "Maria Fictícia da Silva"),
    msg(5, "a", "*Annie*\nObrigada! Qual é o seu estado civil?"),
    msg(6, "c", "solteira"),
    msg(7, "a", "*Annie*\nQual é a sua profissão?"),
    msg(8, "c", "auxiliar de cozinha, meu cpf é 123.456.789-09"),
    msg(9, "a", "*Annie*\nNão precisa me mandar por aqui. Qual é o seu endereço completo, com o CEP?"),
    msg(10, "c", "Rua Inventada, 10, Bairro Teste"),
    msg(10.5, "c", "CEP 68500-000"),
    msg(11, "a", "*Annie*\nE o seu e-mail? Se não tiver, pode me dizer que não tem."),
    msg(12, "c", "não tenho"),
    msg(13, "a", "*Annie*\nObrigada, Maria! Já deixei anotado para o seu contrato. O CPF, o RG e a foto do documento "
                 "você preenche depois, com segurança, no próprio link do contrato. Até a reunião! 😊"),
]

# 1. leitura da coleta completa
c = dc.coleta(CONVERSA)
ok(c and c["fim"] and not c["recusou"], f"coleta não terminou: {c}")
ok(c["campos"]["nome_completo"] == "Maria Fictícia da Silva", f"nome errado: {c['campos']}")
ok(c["campos"]["estado_civil"] == "solteira", "estado civil errado")
ok("123.456" not in c["campos"]["profissao"] and "CPF no link" in c["campos"]["profissao"],
   f"CPF não foi apagado: {c['campos']['profissao']}")
ok(c["campos"]["endereco"] == "Rua Inventada, 10, Bairro Teste CEP 68500-000", f"endereço: {c['campos']['endereco']}")
ok(c["campos"]["email"] == "não tem", f"e-mail: {c['campos']['email']}")
ok(dc.pronta(c, T0 + timedelta(minutes=14)), "coleta fechada não ficou pronta")

# 2. lembrete com pergunta no meio não vira dado
meio = CONVERSA[:5] + [msg(5, "a", "*Annie*\nObrigada! Qual é o seu estado civil?"),
                       msg(6, "a", "*Annie*\nPassando para confirmar nosso atendimento de hoje às 10h. Podemos "
                                   "confirmar sua presença?"),
                       msg(7, "c", "sim")]
c2 = dc.coleta(meio)
ok("estado_civil" not in c2["campos"], f"'sim' do lembrete virou estado civil: {c2['campos']}")
ok(not dc.pronta(c2, T0 + timedelta(minutes=30)), "coleta pela metade não pode estar pronta em 30 min")
ok(dc.pronta(c2, T0 + timedelta(hours=13)), "coleta parada há 12 h deveria gravar o que tem")

# 3. recusa
rec = CONVERSA[:5] + [msg(5, "a", "*Annie*\nObrigada! Qual é o seu estado civil?"),
                      msg(6, "c", "prefiro ver isso na reunião"),
                      msg(7, "a", "*Annie*\nSem problema, Maria! A Dra. Danielle vê isso com você na reunião. Até lá! 😊")]
c3 = dc.coleta(rec)
ok(c3["recusou"] and dc.pronta(c3, T0 + timedelta(minutes=8)), "recusa não fechou a coleta")
ok(c3["campos"] == {"nome_completo": "Maria Fictícia da Silva"}, f"recusa guardou a recusa como dado: {c3['campos']}")
ok("preferiu passar o resto na reunião" in dc.texto_nota(c3), "nota da recusa sem aviso")

# 4. sem coleta
ok(dc.coleta(CONVERSA[:2]) is None, "conversa sem a frase da coleta virou coleta")

# 5. rodada: nota no contato + registro; não grava de novo
chamadas = []
zaia = SimpleNamespace(chamar=lambda nome, **kw: chamadas.append((nome, kw)) or {})
conversas = SimpleNamespace(de=lambda tel: ({"id": "conv-1", "contact": {"id": "claude-contato-9"}}, CONVERSA))
d = SimpleNamespace(DRY_RUN=False, log=lambda m: None)
cont = {}
dc.rodada(zaia, conversas, [{"tel": TEL}], T0 + timedelta(minutes=15), cont, d)
ok(len(chamadas) == 1 and chamadas[0][0] == "salvar_nota_contato" and chamadas[0][1]["visivelIa"],
   f"nota não saiu: {chamadas}")
nota = chamadas[0][1]["conteudo"]
ok(dc.TITULO in nota and "Estado civil: solteira" in nota and "123.456" not in nota, f"nota errada: {nota}")
ok(cont.get("dados_contrato") == 1, "contagem não subiu")
dc.rodada(zaia, conversas, [{"tel": TEL}], T0 + timedelta(minutes=20), cont, d)
ok(len(chamadas) == 1, "gravou a mesma coleta duas vezes")

# 6. fechador: completar não apaga o que a IA já leu e preenche o que falta
r = dc.completar({"nome_completo": "", "estado_civil": "casada", "email": ""}, TEL)
ok(r["nome_completo"] == "Maria Fictícia da Silva" and r["estado_civil"] == "casada" and r["email"] == "não tem",
   f"completar errado: {r}")
ok(dc.completar({}, "5594900000000") == {}, "completar inventou dado de outro telefone")

# 7. os textos da Annie batem com o fechador (mesmas perguntas)
os.environ.setdefault("ZAIA_TOKEN", "x")
os.environ.setdefault("EASYJUR_TOKEN", "x")
os.environ.setdefault("ANTHROPIC_API_KEY", "teste")
os.environ.setdefault("CRITERIOS_TRIAGEM", "x")
import fechador as f  # noqa: E402
for chave, perg in f.DADOS_CONTRATO:
    achou = [k for k, p in dc.PERGUNTAS if p.search(perg)]
    ok(achou and achou[0] == chave, f"pergunta do fechador '{perg}' não é reconhecida como {chave}: {achou}")


# 8. fechador: com os 5 dados já colhidos, o "aceitou" gera o contrato direto, sem perguntar de novo
class L:
    tel, nome, msgs, teste = TEL, "Maria", [], False


falta = f.dado_que_falta(L, {k: "" for k in dc.CAMPOS})
ok(falta is None, f"fechador ainda pergunta: {falta}")
dc.gravar(TEL, {"nome_completo": "Maria Fictícia da Silva"}, "x", T0)
falta = f.dado_que_falta(L, {k: "" for k in dc.CAMPOS})
ok(falta == f.DADOS_CONTRATO[1][1], f"fechador devia perguntar o estado civil: {falta}")

# 9. a confirmação com a coleta aberta continua sendo reconhecida como confirmação pelo despachante
import despachante as d  # noqa: E402
OFERTA = ("Tenho estes horários: • quinta-feira, 04/12 às 10:00 • quinta-feira, 04/12 às 15:00 "
          "Qual fica melhor pra você?")
ok(d.e_confirmacao(CONFIRMA.replace("às 10h", "às 10h00"), set(d.RE_SLOT.findall(OFERTA))),
   "a confirmação com a pergunta do nome completo deixou de ser reconhecida")

print("OK" if not erros else f"{len(erros)} falha(s)")
raise SystemExit(1 if erros else 0)
