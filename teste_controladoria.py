"""Testes offline do controladoria.py. Só dados inventados. Rodar: python teste_controladoria.py"""
import contextlib
import io
from datetime import date, datetime, timezone

import controladoria as c
import controladoria_painel
import secretaria

PAINEL = []
controladoria_painel.PONTE = lambda acao, **x: PAINEL.append((acao, x)) or {"ok": True}

# segunda-feira 30/11/2026, 8h10 em Belém (11h10 UTC); 02/12 é feriado inventado
AGORA = datetime(2026, 11, 30, 11, 10, tzinfo=timezone.utc)
HOJE = date(2026, 11, 30)
FERIADO = date(2026, 12, 2)
SEGREDO = "Cliente Inventado da Silva"
DANI, FER, LUC = 344269, 378457, 344268


def item(i, adv, interna, fatal=None, status="A", cliente=SEGREDO, desc="Réplica"):
    return {"id": i, "id_advogado": adv, "advogado": "Fulano Teste" if adv else "", "data": interna,
            "data_fim": fatal or interna, "status": status, "nome_cliente": cliente, "descricao": desc}


ITENS = [
    item(1, DANI, "2026-11-20", "2026-11-27"),            # vencido
    item(2, DANI, "2026-11-27", "2026-12-04"),            # interno passou
    item(3, FER, "2026-11-30"),                           # hoje
    item(4, FER, "2026-12-01"),                           # D-1
    item(5, LUC, "2026-12-04"),                           # 01, 03, 04 → D-3 (02 é feriado)
    item(6, LUC, "2026-12-03"),                           # 01, 03 → 2 dias úteis: sem aviso
    item(7, None, "2026-12-01", cliente=""),              # sem responsável, D-1
    item(8, DANI, "2026-11-30", status="C"),              # concluído: fora
    item(9, 372515, "2026-11-30", desc="ManifestaÃ§Ã£o"),  # sem WhatsApp cadastrado: só no quadro geral
]


class FakeEJ:
    def __init__(self):
        self.chamadas = []

    def chamar(self, ferr, **x):
        self.chamadas.append(ferr)
        if ferr == "e_feriado":
            return {"data": {"e_feriado": x["data"] == FERIADO.isoformat()}}
        if ferr == "list_agenda":
            assert x["tipo"] == "PRAZO" and x["data_interna_inicio"] == "2026-10-31", x
            assert x["data_interna_fim"] == "2026-12-10", x
            return {"data": ITENS, "meta": {"total_pages": 1}}
        raise AssertionError(ferr)


class FakeZaia:
    def __init__(self, ja=()):
        self.enviadas, self.ja = [], set(ja)

    def chamar(self, ferr, **x):
        if ferr == "buscar_conversa_por_telefone":
            return {"conversa": {"id": "c" + x["telefone"]}}
        if ferr == "ler_conversa":
            tel = x["conversaId"][1:]
            if tel in self.ja:
                return {"messages": [{"sender": "USER", "createdAt": "2026-11-30T11:05:00Z",
                                      "content": "*Annie*:\n📌 *Controladoria · prazos de 30/11*"}]}
            return {"messages": []}
        if ferr == "enviar_mensagem":
            self.enviadas.append((x["numero"], x["texto"]))
            return {"ok": True}
        raise AssertionError(ferr)


secretaria._feriados.clear()
ej = FakeEJ()
grupos = {i["id"]: c.classificar(ej, i, HOJE) for i in ITENS}
assert grupos == {1: "vencido", 2: "interno", 3: "hoje", 4: "d1", 5: "d3", 6: None, 7: "d1", 8: "hoje",
                  9: "hoje"}, grupos
# sexta 04/12: prazo na segunda 07/12 é o próximo dia útil (D-1)
assert c.classificar(ej, item(10, DANI, "2026-12-07"), date(2026, 12, 4)) == "d1"

c._estado["feito"] = None
zaia = FakeZaia()
saida = io.StringIO()
with contextlib.redirect_stdout(saida):
    c.rodada(zaia, lambda: FakeEJ(), agora=AGORA)
por_tel = {}
for tel, txt in zaia.enviadas:
    por_tel.setdefault(tel, []).append(txt)
tel_dani, tel_fer, tel_luc = (c.ADVOGADOS[k]["tel"] for k in (DANI, FER, LUC))
assert set(por_tel) == {tel_dani, tel_fer, tel_luc}, por_tel.keys()
dani = "\n".join(por_tel[tel_dani])
assert "Já venceram" in dani and "O fatal era 27/11" in dani and "A data interna já passou" in dani
assert "A data interna era 27/11; o fatal é sexta, 04/12" in dani and "*Cliente Inventado da Silva*: Réplica." in dani
assert "Fernanda" not in dani and "próximo dia útil" not in dani
fer = "\n".join(por_tel[tel_fer])
assert "*Para hoje*" in fer and "Vence hoje (data fatal)" in fer and "Vence amanhã" in fer
assert "próximo dia útil" in fer and "venceram" not in fer
assert "OK " not in fer and "PRAZO " not in fer and "Responda" not in fer   # sem código (04/12)
# 12/12: o Dr. Lucas recebe só os prazos dele (como as advogadas); o quadro geral vai para o painel
luc = "\n".join(por_tel[tel_luc])
assert "Daqui a 3 dias úteis" in luc and "Controladoria geral" not in luc and "Fernanda" not in luc
assert "Sem responsável" not in luc and "Manifestação" not in luc
assert [a for a, _ in PAINEL] == ["painel_controladoria"] and PAINEL[0][1]["parte"] == "prazos", PAINEL
linhas = PAINEL[0][1]["linhas"]
assert len(linhas) == 7 and all(len(l) == len(PAINEL[0][1]["colunas"]) for l in linhas), linhas
assert [l[0] for l in linhas] == ["venceu", "data interna passou", "para hoje", "para hoje", "próximo dia útil",
                                  "próximo dia útil", "em 3 dias úteis"], linhas
assert any(l[1] == "sem responsável" and l[2] == "Sem cliente vinculado" for l in linhas), linhas
assert any(l[1] == "Fulano Teste" and l[4].startswith("Manifestação") for l in linhas), linhas   # sem WhatsApp
log = saida.getvalue()
assert SEGREDO not in log and "Réplica" not in log, log
assert "3 mensagem(ns); vencidos 1, interno passou 1, hoje 2, D-1 2, D-3 1, sem responsável 1" in log, log

# segunda rodada no mesmo plantão: nada
zaia2 = FakeZaia()
with contextlib.redirect_stdout(io.StringIO()):
    assert c.rodada(zaia2, lambda: FakeEJ(), agora=AGORA) is None
assert not zaia2.enviadas

# outro plantão no mesmo dia: quem já recebeu não recebe de novo
c._estado["feito"] = None
zaia3 = FakeZaia(ja={tel_dani})
with contextlib.redirect_stdout(io.StringIO()):
    c.rodada(zaia3, lambda: FakeEJ(), agora=AGORA)
assert tel_dani not in {t for t, _ in zaia3.enviadas} and tel_luc in {t for t, _ in zaia3.enviadas}

# fora do horário, fim de semana e feriado: nada
for quando in (datetime(2026, 11, 30, 14, 0, tzinfo=timezone.utc),     # 11h
               datetime(2026, 11, 28, 11, 10, tzinfo=timezone.utc),    # sábado
               datetime(2026, 12, 2, 11, 10, tzinfo=timezone.utc)):    # feriado
    c._estado["feito"] = None
    z = FakeZaia()
    with contextlib.redirect_stdout(io.StringIO()):
        c.rodada(z, lambda: FakeEJ(), agora=quando)
    assert not z.enviadas, quando

# mensagem longa vem em partes numeradas
muitos = {"vencido": [item(100 + k, DANI, "2026-11-01", desc="x" * 110) for k in range(60)]}
partes = c.mensagens_advogado(c.ADVOGADOS[DANI], muitos, HOJE)
assert len(partes) >= 2 and partes[0].startswith(c.INICIO) and "(1/" in partes[0]
assert all(len(p) < 4096 for p in partes)
# com o Secretário no ar, o rodapé convida a responder em conversa; sem ele, fica o caminho antigo (reserva)
c.secretario_no_ar = lambda: True
txt = "\n".join(c.mensagens_advogado(c.ADVOGADOS[FER], {"hoje": [item(3, FER, "2026-11-30")]}, HOJE))
assert "já protocolei o da Maria" in txt and "conclua no EasyJur" not in txt, txt
assert "Este prazo pede" in txt
print(txt)
c.secretario_no_ar = lambda: False
# descrição que é só o cabeçalho da publicação, ou tudo em maiúsculas: frase legível (04/12)
cru = c.linha(item(20, FER, "2026-12-07", "2026-12-09", desc="Orgao: 9ª Vara Inventada Data de disponibilizacao: "
                   "30/11/2026 Tipo de comunicacao: Intimacao"), "d1", HOJE)
assert "Prazo da publicação de 30/11." in cru and "Orgao" not in cru, cru
assert c.assunto({"descricao": "0000 - Numero do processo: Participacao: REQUERENTE Nome: TRIBUNAL"})[0] == "Prazo da publicação"
assert "Prazo contrarrazões." in c.linha(item(21, FER, "2026-12-07", desc="PRAZO CONTRARRAZÕES"), "d1", HOJE)
print("ok — controladoria")
