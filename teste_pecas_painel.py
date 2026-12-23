"""Teste offline do painel "Criador de peças". Só dados inventados. Rodar: python teste_pecas_painel.py"""
import json
from datetime import date, datetime, timezone

import pecas_painel as p

HOJE = date(2026, 12, 23)
FILA = """
rodada_atual: 3
itens:
- {id: dispensa-ficticia-fundamento, estado: enviado, rodada: 3, enviado_em: '2026-12-20', pergunta: 'Serve?'}
- {id: adicional-inventado-fundamento, estado: enviado, rodada: 3, enviado_em: '2026-12-20'}
- {id: tema-pronto-fundamento, estado: aplicado}
- {id: tema-parado-valor, estado: na_fila}
"""
fila = p.ler_fila(FILA, {"rodada": 3, "respostas": [{"bloco": 2, "resposta": "ok"}]})
assert [i["estado"] for i in fila] == ["enviado", "respondido", "aplicado", "na_fila"]
assert [i["estado"] for i in p.ler_fila(FILA, {"rodada": 2, "respostas": [{"bloco": 1}]})][0] == "enviado", "rodada velha não conta"
assert p.achar_bloco("dispensa ficticia da pessoa: não há bloco", fila)["id"] == "dispensa-ficticia-fundamento"
assert p.achar_bloco("assunto sem relação", fila) is None
par = [{"id": "verba-teste-fundamento", "estado": "aplicado"}, {"id": "pedido-verba-teste", "estado": "enviado"}]
assert p.achar_bloco("pedido da verba teste", par)["estado"] == "enviado" and p.achar_bloco("verba teste", par)["estado"] == "aplicado"


def cartao(nome, desc="", dia=datetime(2026, 12, 11, 12, tzinfo=timezone.utc)):
    return p.ler_cartao({"id": f"{int(dia.timestamp()):08x}" + "0" * 16, "name": nome, "desc": desc, "shortUrl": "http://t"})


c = cartao("FULANO INVENTADO (10/12) (DANI)", "Pasta: https://drive.google.com/drive/folders/PASTA_teste-123\nAdvogado: Dra. Danielle")
assert (c["cliente"], c["responsavel"], c["pasta"], c["manual"]) == ("FULANO INVENTADO", "Danielle", "PASTA_teste-123", False)
assert cartao("RT - BELTRANA TESTE (FÊ)")["cliente"] == "BELTRANA TESTE" and cartao("RT - BELTRANA TESTE (FÊ)")["responsavel"] == "Fernanda"
assert cartao("CICRANO TESTE (28/07)", dia=datetime(2026, 7, 29, tzinfo=timezone.utc))["manual"]
assert cartao("RECURSO ORDINÁRIO - CICRANO")["outra"]

Q = "2026-12-21T12:00:00Z"


def caso(rascunho=None, dentro=(), textos=None, relato=("fala.txt",)):
    return {"nome": "x", "link": "http://pasta", "relato": [[n, Q] for n in relato],
            "rascunho": None if rascunho is None else [[n, Q] for n in rascunho], "caso": [[n, Q] for n in dentro], "textos": textos or {}}


def sit(cas, card=c):
    linha = p.montar_caso(card, cas, fila, HOJE)
    assert len(linha) == len(p.COLUNAS["pecas"]) and all(isinstance(x, str) for x in linha)
    return linha


assert sit(None)[3] == "travado" and "pasta" in sit(None)[4]
assert sit({"erro": "Exception: serviço"})[5] == "sistema"
assert sit(caso(relato=()))[3] == "travado"
assert sit(caso(relato=("fala.m4a",)))[3] == "andando"
assert sit(caso())[3] == "andando"
assert sit(caso(["RT - briefing.docx"]))[3] == "decisao" and sit(caso(["RT - briefing.docx"]))[6] == "2"
assert sit(caso(["RT - briefing.docx"], ["aprovacao.md"]))[5] == "Redator"
assert sit(caso(["RT - briefing.docx"], ["recusado.md"]))[3] == "encerrado"
assert sit(caso(["RT - rascunho.docx"]))[3] == "pronto"
assert sit(caso([], ["travado.md"], {"travado.md": "Motivo: falta a CTPS"}))[4] == "falta a CTPS"
assert sit(None, cartao("CICRANO TESTE", dia=datetime(2026, 7, 29, tzinfo=timezone.utc)))[3] == "manual"

cheio = caso(["RT - rascunho.docx", "RT - briefing.docx"], ["aprovacao.md", "fatos.json"], {
    "PENDENCIAS.md": "**Revisor:** nota 4.5\n**Decisões do advogado**\n- **Grau** do dano\n- Rito\n\n**Outra**\n- não entra\n",
    "fatos.json": json.dumps({"lacunas": ["data de início", "valores dos pedidos (PJe-Calc)"]}),
    "sem_bloco.txt": "dispensa ficticia: não há bloco\nadicional inventado: não há bloco\nassunto órfão: não há bloco\n",
    "conferencia.md": "Veredito: Pode distribuir com ressalvas\n| Item | Arquivo | Status | Obs |\n|---|---|---|---|\n| CTPS | — | Não recebido | |\n| BO | bo.pdf | não consegui ler | |\n| RG | rg.pdf | Recebido | |\n",
    "RT - rascunho.revisor.md": "1. **[CRÍTICO]** sem CNPJ\n2. **[ALTO]** sem valor\n3. **[BAIXO]** vírgula\n"})
l = sit(cheio)
itens = json.loads(l[8])
assert l[3] == "incompleto" and l[9] == "4,5" and len(json.loads(l[10])) == 2 and "1 ponto crítico." in l[4]
assert [i[0] for i in itens] == ["decisão", "decisão", "fato", "cálculo", "texto", "texto", "texto", "documento", "documento"]
assert itens[-1][1] == "BO: não consegui ler"
assert [i[2] for i in itens if i[0] == "texto"] == ["Dra. Danielle", "sistema (instalar a resposta)", "sem dono: criar o texto"]
assert dict(json.loads(l[7]))["Documentos"] == "parcial"
f = p.linhas_fila(fila, [l], HOJE)
assert len(f) == 3 and f[0][5] == "FULANO INVENTADO" and f[-1][2] == "na fila" and f[0][3] == "3"
pronta = caso(["RT - rascunho.docx"], (), {"PENDENCIAS.md": "**Situação:** PRONTO PARA O ADVOGADO\n",
                                           "fatos.json": json.dumps({"lacunas": ["valores dos pedidos (PJe-Calc)"]})})
assert sit(pronta)[3] == "pronto"
par2 = p.ler_fila("rodada_atual: 5\nitens:\n- {id: a-b, estado: aplicado, rodada: 5}\n- {id: c-d, estado: enviado, rodada: 5, decisao_lucas_em: x}\n"
                  "- {id: e-f, estado: enviado, rodada: 5, bloco: 7}", {"rodada": 5, "respostas": [{"bloco": 7}]})
assert [i["estado"] for i in par2] == ["aplicado", "com_lucas", "respondido"]
assert p.prioritarios(fila, [["x"] * 8 + [json.dumps([["texto", "tema parado", ""], ["texto", "dispensa ficticia", ""]])]]) == ["tema-parado-valor"]
ilegivel = caso(["RT - rascunho.docx"], (), {"fatos.json": "{quebrado"})
assert json.loads(sit(ilegivel)[8])[0][0] == "defeito"
mapa = [{"id": "novo-texto", "cobre": "gestante.pedido", "estado": "na_fila"}, {"id": "outro", "estado": "enviado"}]
sb = "[gestante.fundamento] fundamento da gestante\n[gestante.pedido] pedido da gestante\n[insalubridade.pedido: outro] pedido\n[fulano.de_tal] x\nlivre\n"
cm = caso(["RT - rascunho.docx"], ["sem_bloco.txt"], {"sem_bloco.txt": sb})
assert p.do_mapa({"1": cm, "2": {"erro": "x"}}, mapa) == ({"novo-texto"}, ["gestante.fundamento"]), "só chave da lista fechada sai"
assert p.do_mapa({"1": caso([], ["recusado.md"], {"sem_bloco.txt": sb})}, mapa) == (set(), [])
im = p.itens_do_caso(cm, "Danielle", mapa)
assert im[0][1:] == ["fundamento da gestante", "revisão (cria a proposta)"] and im[1][2] == "Dra. Danielle"
print("ok — criador de peças")
