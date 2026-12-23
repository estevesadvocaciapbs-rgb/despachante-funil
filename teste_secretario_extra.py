"""Testes das funções novas do Secretário (23/12), sem rede. Dados fictícios. Rodar: python teste_secretario_extra.py"""
import io
import os
import tempfile
import zipfile
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS

os.environ.update(ZAIA_TOKEN="x", EASYJUR_TOKEN="x", ANTHROPIC_API_KEY="teste", ESTADO_DIR=tempfile.mkdtemp())
import despachante  # noqa: E402,F401
import agenda_google  # noqa: E402
import agenda_robo  # noqa: E402
import alma  # noqa: E402
import contrato_cadastro as cc  # noqa: E402
import encaminhar_midia  # noqa: E402
import secretario_extra as x  # noqa: E402
import secretario_ia as s  # noqa: E402

TEL, CID = "5594900005555", "claude-contato-900"
AGORA = datetime.now(timezone.utc)
erros, feito = [], []


def ok(c, m):
    if not c:
        erros.append(m)
        print("FALHOU:", m)


def recusa(f, trecho, m):
    try:
        f()
    except (ValueError, RuntimeError) as e:
        ok(trecho in str(e), f"{m}: {e}")
    else:
        ok(False, m + " (passou)")


RESP = {}


def responder(nome, a):
    feito.append((nome, a))
    r = RESP.get(nome)
    return r(a) if callable(r) else r if r is not None else {}


class Sis:
    zaia = NS(chamar=lambda f, **a: responder(f, a))
    conversas = {}

    def ej(self, f, **a):
        return responder(f, a)

    def conversa(self, tel):
        return {}, self.conversas.get(tel, [])


S = Sis()


def usar(ferramenta, adv="lucas", **a):
    return s.executar_ferramenta(S, adv, ferramenta, a, {"seq": 0, "planos": {}}, AGORA)


def plano(adv="lucas", **acao):
    s.validar_acao(S, acao, adv, [acao])
    return acao, s.descrever(acao, adv)


def chamadas(n):
    return [a for f, a in feito if f == n]


# ferramentas: nome único, todas com função, nenhuma ação executada sem plano
nomes = [f["name"] for f in s.FERRAMENTAS]
ok(len(nomes) == len(set(nomes)) and set(x.CONSULTAS) <= set(nomes) & set(s.LEITURA), "ferramenta sem função ou repetida")
ok("ainda não consigo; diga isso" not in s.INSTRUCOES and "guardar_documentos" in s.INSTRUCOES, "instruções antigas")

# 1. valores do período
RESP["list_receitas"] = lambda a: {"data": [{"id": 1 if a["status"] == "A" else 2, "valor": 100.5, "descricao": "parcela",
                                            "obs_interna": "x"}]}
r = usar("valores_do_periodo", natureza="receber", de="23/12/2026")
ok(r["soma"] == 201 and r["quantidade"] == 2 and "obs_interna" not in r["itens"][0], f"soma: {r}")
ok(chamadas("list_receitas")[0]["data_vencimento_fim"] == "2026-12-23" and "id_advogado" not in chamadas("list_receitas")[0],
   "período")
usar("valores_do_periodo", adv="fernanda", natureza="receber", de="23/12/2026")
ok(chamadas("list_receitas")[-1]["id_advogado"] == s.EQUIPE_EASYJUR["fernanda"], "Fernanda viu o financeiro de todos")
RESP["list_despesas"] = {"data": [{"id": i, "valor": 1} for i in range(100)]}
r = usar("valores_do_periodo", natureza="pagar", de="01/12/2026", ate="31/12/2026")
ok("INCOMPLETA" in r["aviso"] and len(r["itens"]) == 40, "lista cheia sem aviso")

# 2. publicação com texto, sem CPF
RESP["list_publicacoes"] = {"data": [{"id": 9, "numProcesso": "1", "status": "A"}]}
RESP["detalhes_de_publicacoes"] = {"data": [{"id": 9, "inteiroTeor": "<p>Julgo procedente. CPF 123.456.789-00</p>"}]}
r = usar("publicacoes", processo_numero="0000001", com_texto=True)
ok("Julgo procedente" in r[0]["texto"] and "123.456" not in r[0]["texto"] and r[0]["situacao"] == "pendente", f"teor: {r}")
ok("diga o número" in usar("publicacoes"), "publicação sem filtro")

# 3. tarefas da Za.Ia
RESP["listar_tarefas"] = {"tarefas": [{"id": "t1", "title": "Ligar para João", "dueDate": "2026-12-24T21:00:00Z"},
                                      {"id": "t2", "title": "Outra"}]}
recusa(lambda: plano(tipo="atualizar_tarefa", tarefa_id="t1", o_que="concluir"), "desconhecido", "tarefa não consultada")
r = usar("tarefas_zaia", busca="joao")
ok([i["tarefa_id"] for i in r] == ["t1"], f"busca de tarefa: {r}")
a, d = plano(tipo="atualizar_tarefa", tarefa_id="t1", o_que="concluir")
ok("Ligar para João" in d and not chamadas("completar_tarefa"), "concluiu antes do sim")
s.executar_acao(S, a, "lucas", 1, 1)
ok(chamadas("completar_tarefa") == [{"tarefaId": "t1"}], "não concluiu")
a, d = plano(tipo="atualizar_tarefa", tarefa_id="t1", o_que="mudar", prazo="30/12/2026", responsavel="thalyta")
s.executar_acao(S, a, "lucas", 1, 1)
c = chamadas("atualizar_tarefa")[0]["campos"]
ok(c == {"prazo": "2026-12-30T21:00:00Z", "responsavelId": s.EQUIPE_ZAIA["thalyta"]}, f"campos: {c}")
recusa(lambda: plano(tipo="atualizar_tarefa", tarefa_id="t1", o_que="mudar"), "o que mudar", "mudança vazia")

# 4. mensagens programadas
s._estado["contatos"][CID] = {"tel": TEL, "nome": "Fulano Fictício da Silva"}
RESP["listar_agendamentos"] = {"agendamentos": [{"id": "ag1", "scheduledAt": "2026-12-24T12:00:00Z", "content": None,
                                                "mensagens": [{"tipo": "texto", "texto": "Bom dia"}]}]}
recusa(lambda: plano(tipo="cancelar_programada", agendamento_id="ag1"), "desconhecido", "agendamento não consultado")
r = usar("mensagens_programadas", contato_id=CID)
ok(r[0]["sai_em"] == "24/12/2026 09:00" and r[0]["texto"] == "Bom dia", f"programada: {r}")
a, d = plano(tipo="cancelar_programada", agendamento_id="ag1")
ok("Fulano Fictício" in d and "Bom dia" in d, "cancelamento sem mostrar a mensagem")
s.executar_acao(S, a, "lucas", 1, 1)
ok(chamadas("cancelar_agendamento") == [{"agendamentoId": "ag1"}], "não cancelou")

# 5. ZapSign
import zapsign  # noqa: E402
pags = {"/docs/": {"next": "https://h/api/v1/docs/?page=2", "results": [{"name": "Kit JOÃO da Silva", "status": "signed"}]},
        "/docs/?page=2": {"next": None, "results": [{"name": "João Silva procuração", "status": "pending"},
                                                     {"name": "João Silva velho", "deleted": True}]},
        "/templates/": {"results": [{"name": "Procuração Criminal", "active": True}, {"name": "x", "active": False}]}}
zapsign._chamar = lambda m, c: pags[c]
r = usar("assinaturas", nome="joao silva")
ok(sorted(i["situacao"] for i in r) == ["assinado", "falta assinar"], f"assinaturas: {r}")
ok(usar("assinaturas", modelos=True) == ["Procuração Criminal"], "modelos")

# 6. Drive: guardar só o que foi pedido, na pasta certa, sem lixeira
ponte, pastas = [], []


def _ponte(corpo, timeout=60, url=None):
    ponte.append(corpo)
    if corpo["acao"] == "pasta_do_telefone":
        return {"ok": True, "pastas": []}
    if corpo["acao"] == "procurar_pasta":
        return {"ok": True, "candidatos": pastas}
    if corpo["acao"] == "listar_docs":
        return {"ok": True, "arquivos": [{"nome": "rg.pdf", "criado": "2026-12-01T10:00:00Z"}]}
    return {"ok": True, "status": "movido", "n": 1, "pasta_id": "nova"}


agenda_google.configurado = lambda: True
agenda_google._chamar = _ponte
T = "2026-12-23T12:00:00.000Z"
s._estado["midias"].update({"midia-1": {"tel": TEL, "nome": "", "t": T, "tipo": "document", "conteudo": "rg.pdf"},
                            "midia-2": {"tel": TEL, "nome": "", "t": T, "tipo": "image", "conteudo": ""}})
g = dict(tipo="guardar_documentos", midia_ids=["midia-1", "midia-2"], contato_id=CID)
recusa(lambda: plano(**g), "area_pasta", "criaria pasta sem saber a área")
a, d = plano(**g, area_pasta="CÍVEL")
ok("será criada" in d and "CÍVEL" in d and not [p for p in ponte if p["acao"] == "guardar"], f"plano da pasta: {d}")
r = s.executar_acao(S, a, "lucas", 1, 1)
gs = [p for p in ponte if p["acao"] == "guardar"]
ok(len(gs) == 2 and gs[0]["criar"] and not gs[1]["criar"] and gs[1]["pasta_id"] == "nova", f"criou duas pastas: {gs}")
ok(all("docs_esc" not in p for p in gs) and gs[0]["de"] == "2026-12-23T11:59:45Z" and "2 arquivo" in r, "janela/lixeira")
pastas[:] = [{"id": "p1", "caminho": "Processos › CÍVEL › A"}, {"id": "p2", "caminho": "Processos › FAMÍLIA › A"}]
recusa(lambda: plano(**g), "mais de uma pasta", "escolheu pasta sozinho")
a, d = plano(**g, pasta="Processos › FAMÍLIA › A")
ok(a["_destino"]["id"] == "p2", "pasta escolhida errada")
recusa(lambda: plano(tipo="guardar_documentos", midia_ids=["midia-9"], contato_id=CID), "desconhecidos", "mídia inventada")
a = dict(g, pasta="Processos › FAMÍLIA › A", _destino={"id": "alheia", "caminho": "x", "criar": False})
s.validar_acao(S, a, "lucas", [a])
ok(a["_destino"]["id"] == "p2", "aceitou campo interno vindo do modelo")
ok(usar("documentos_do_cliente", contato_id=CID)[0]["documentos_de_prova"][0]["nome"] == "rg.pdf", "documentos do cliente")

# 7. leitura de arquivo: Word sem custo; PDF uma vez só
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as zf:
    zf.writestr("word/document.xml", "<w:p><w:t>Procuração &amp; poderes</w:t></w:p><w:p><w:t>CPF 123.456.789-00</w:t></w:p>")
arq = {"mime": x.WORD, "dados": buf.getvalue(), "nome": "a.docx"}
encaminhar_midia.baixar = lambda m, p: arq
s._ponte = lambda: None
r = usar("ler_arquivo", midia_id="midia-1")
ok("Procuração & poderes\n" in r and "123.456" not in r, f"word: {r!r}")
modelo = []
cc._cliente = lambda: NS(messages=NS(create=lambda **k: modelo.append(k) or NS(content=[NS(type="text", text="lido")])))
arq = {"mime": "application/pdf", "dados": b"%PDF", "nome": "a.pdf"}
ok(usar("ler_arquivo", midia_id="midia-2") == "lido" == usar("ler_arquivo", midia_id="midia-2") and len(modelo) == 1,
   "PDF lido duas vezes")

# 8. aprendizados da Annie em português, só o Dr. Lucas
S.conversas[s.LUCAS_TEL] = [{"sender": "USER", "createdAt": s.iso(AGORA - timedelta(hours=5)), "content": alma.MARCA
                             + "*\n\n*1.* Quando: perguntarem do estacionamento\nResposta: Temos vaga na frente."}]
r = usar("aprendizados_da_annie")
ok(isinstance(r, list) and r[0]["item"] == 1 and "vaga" in r[0]["resposta"], f"aprendizados: {r}")
ok("Dr. Lucas" in usar("aprendizados_da_annie", adv="danielle"), "outra pessoa viu a aprovação")
recusa(lambda: plano("danielle", tipo="regra_annie", situacao="a", resposta="b"), "só o Dr. Lucas", "regra por outra pessoa")
RESP["buscar_faq"] = {"resultados": []}
a, d = plano(tipo="regra_annie", annie_item=1)
ok(not chamadas("criar_faq") and "estacionamento" in d, "criou regra sem o sim")
s.executar_acao(S, a, "lucas", 1, 1)
ok(chamadas("criar_faq")[0]["tipoRegra"] == "ORIENTATIVE", "regra não criada")
RESP["buscar_faq"] = {"resultados": [{"pergunta": a["situacao"]}]}
recusa(lambda: s.executar_acao(S, a, "lucas", 1, 1), "já tem uma regra", "regra repetida")

# 9. busca por telefone do cadastro e pelo primeiro nome
RESP["list_pessoas"] = {"data": [{"nome": "Larissa Fictícia", "celular": "(94) 90000-7777"}]}
RESP["buscar_contatos"] = lambda a: {"contatos": [{"id": "c7", "name": "Lari", "phone": "5594900007777"}]} \
    if a["query"] == "00007777" else {"contatos": []}
r = usar("buscar_contato", busca="Larissa Fictícia")
ok(isinstance(r, list) and r[0]["contato_id"] == "c7" and "5594900007777" not in str(r), f"contato pelo telefone: {r}")

# 10. EasyJur sem cota: agenda da cópia, com aviso; outro erro continua aparecendo
def cota(a):
    raise RuntimeError("cota mensal da API do EasyJur esgotada")


hoje = datetime.now(s.BRT).date().isoformat()
x._banco = lambda: NS(disponivel=lambda: True, _req=lambda m, c: [{"dados": {"em": "x"}}] if "eq.fonte" in c else [
    {"chave": "5", "dados": {"tipo": "PRAZO", "data": hoje, "fatal": hoje, "cliente": "Fictício"}}])
RESP["list_agenda"] = cota
for f in ("agenda", "prazos"):
    esq = next(t for t in s.FERRAMENTAS if t["name"] == f)["input_schema"]
    a = {k: datetime.now(s.BRT).strftime("%d/%m/%Y") for k in ("de", "ate") if k in esq["properties"]}
    r = usar(f, **a)
    ok(isinstance(r, dict) and "AVISO" in r and r["itens"][0]["agenda_id"] == 5, f"{f} sem cota: {r}")
ok(x.da_copia("lucas", RuntimeError("erro 500"), hoje, hoje) is None, "outro erro virou cópia")

# 11. agenda: tarefa sem horário e tipo que o EasyJur não aceita
b = dict(tipo="compromisso", op="novo", advogado="lucas", data="28/12/2026", descricao="Protocolar")
ok("hora 00:00" in s.linha_ficha(dict(b, tipo_agenda="TAREFA"), "lucas"), "tarefa sem horário")
recusa(lambda: s.linha_ficha(dict(b, tipo_agenda="REUNIAO"), "lucas"), "horário", "reunião sem horário")
RESP["list_agenda"], RESP["list_pessoas"], RESP["create_agenda"] = {"data": []}, {"data": []}, {"data": {"id": 77}}
ficha = agenda_robo.ler_ficha(1, s.linha_ficha(dict(b, hora="10:00", cliente_nome_completo="Fulano Fictício"), "lucas"))
ficha.setdefault("ordem", 1)
r = agenda_robo._gravar(NS(chamar=S.ej), "k1", ficha)
c = chamadas("create_agenda")[-1]
ok(c["tipo"] == "OUTROS" and "cliente" not in c and "Fulano Fictício" in c["descricao"] and "sem ligar" in r, f"agenda: {c} {r}")

# 12. Trello: sem chave avisa; com chave, lê, propõe e só mexe com o sim
import trello  # noqa: E402
os.environ.pop("TRELLO_CHAVE", None)
ok("ainda não foi ligado" in usar("trello_cartoes", busca="x"), "trello sem chave")
os.environ.update(TRELLO_CHAVE="kk", TRELLO_TOKEN="tt")
pedidos = []


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


def abrir(req, timeout=0):
    pedidos.append(req)
    import json
    return Resp(json.dumps([{"id": "L1", "name": "CÍVEL", "cards": [{"id": "c1", "name": "JOÃO FICTÍCIO (LUCAS)", "desc":
                "Telefone: 5594900005555", "due": "2027-02-02T21:00:00.000Z", "shortUrl": "u"}]}, {"id": "L2", "name": "REVISÃO",
                "cards": []}] if req.get_method() == "GET" else {"id": "novo", "shortUrl": "https://t/x"}).encode())


trello.urllib.request.urlopen = abrir
r = usar("trello_cartoes", busca="joao")
ok(r[0]["cartao_id"] == "c1" and r[0]["prazo"] == "02/02/2027" and TEL not in str(r), f"trello: {r}")
ok("tt" not in pedidos[0].full_url.split("?")[1] and "kk" in pedidos[0].get_header("Authorization"), "chave no endereço")
ok("CÍVEL" in usar("trello_cartoes", busca="ninguem"), "sem cartão, não listou as listas")
recusa(lambda: plano(tipo="cartao_trello", o_que="criar", titulo="A", lista="nada"), "diga a lista", "lista inventada")
recusa(lambda: plano(tipo="cartao_trello", o_que="mover", cartao_id="zz", lista="REVISÃO"), "desconhecido", "cartão inventado")
a, d = plano(tipo="cartao_trello", o_que="criar", titulo="JOÃO FICTÍCIO (23/12) (LUCAS)", lista="civel", prazo="02/02/2027")
ok("Já existe cartão parecido" in d and "CÍVEL" in d, f"cartão repetido sem aviso: {d}")
b, d = plano(tipo="cartao_trello", o_que="mover", cartao_id="c1", lista="revisao")
ok("de *CÍVEL* para *REVISÃO*" in d and all(p.get_method() == "GET" for p in pedidos), "mexeu antes do sim")
r = s.executar_acao(S, a, "lucas", 1, 1)
corpo = __import__("json").loads(pedidos[-1].data)
ok(pedidos[-1].get_method() == "POST" and corpo["idList"] == "L1" and corpo["due"] == "2027-02-02T21:00:00Z" and "https://t/x" in r,
   f"criar: {corpo} {r}")
s.executar_acao(S, b, "lucas", 1, 1)
ok(pedidos[-1].get_method() == "PUT" and b'"L2"' in pedidos[-1].data, "não moveu")
a, d = plano(tipo="cartao_trello", o_que="comentar", cartao_id="c1", texto="Falta o RG")
s.executar_acao(S, a, "lucas", 1, 1)
ok(pedidos[-1].full_url.endswith("/cards/c1/actions/comments"), "não comentou")

print("funções novas do Secretário:", "ok" if not erros else f"{len(erros)} falha(s)")
raise SystemExit(bool(erros))
