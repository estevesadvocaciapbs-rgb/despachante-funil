"""Testes offline do controladoria_alertas.py. Só dados inventados. Rodar: python teste_controladoria_alertas.py"""
import os
os.environ["MATINAL"] = "0"   # sem mensagem única: o teste confere o envio direto
import contextlib
import io
from datetime import date, datetime, timezone

import controladoria
import controladoria_alertas as ca
import controladoria_painel
controladoria.secretario_no_ar = lambda: True   # caminho principal: o Secretário com IA no ar (04/12)
import secretaria
import controladoria_decisoes as cd
cd.ler_mes = lambda mes, ler=None: []   # base de decisões no ramo sinal: sem rede no teste

# quinta-feira 03/12/2026, 15h10 em Belém (18h10 UTC)
AGORA = datetime(2026, 12, 3, 18, 10, tzinfo=timezone.utc)
HOJE = date(2026, 12, 3)
SEGREDO = "Cliente Inventado da Silva"
DANI, FER, LUC = 344269, 378457, 344268
DANI_NOME, FER_NOME, OUTRO_NOME = "17065673", "26088398", "99999999"


def pub(i, nome, cad, proc, status="A", vinc=None, prazo=0):
    return {"id": i, "codPublicacao": str(1000 + i), "dataCadastro": cad, "dataDisponibilizacao": cad,
            "numProcesso": proc, "idNome": nome, "status": status, "lida": status == "C", "prazo_cadastrado": prazo,
            "codPublicacaoVinculada": vinc, "varaDescricao": "1ª VARA INVENTADA"}


PUBS = [
    pub(1, DANI_NOME, "2026-12-01", "0000001-00.2026.5.08.0001"),             # 2 dias: parada (> 24 h)
    pub(2, DANI_NOME, "2026-12-01", "0000001-00.2026.5.08.0001", vinc=1001),  # cópia: conta uma vez
    pub(3, DANI_NOME, "2026-11-28", "0000002-00.2026.5.08.0001"),             # 5 dias: > 48 h, vai ao Dr. Lucas
    pub(4, DANI_NOME, "2026-12-02", "0000003-00.2026.5.08.0001"),             # 1 dia: ainda não (< 24 h)
    pub(5, FER_NOME, "2026-11-30", "0000004-00.2026.8.14.0040", status="C"),  # lida: fora
    pub(6, FER_NOME, "2026-11-30", "0000004-00.2026.8.14.0040"),              # cópia da lida: família fora
    pub(7, FER_NOME, "2026-11-30", "0000005-00.2026.8.14.0040", prazo=1),     # com prazo: fora
    pub(8, FER_NOME, "2026-12-01", "0000006-00.2026.8.14.0040"),              # parada da Dra. Fernanda
    pub(9, OUTRO_NOME, "2026-11-27", "0000007-00.2026.8.19.0001"),            # nome sem dono: Dr. Lucas
    pub(10, FER_NOME, "2026-11-25", "0000008-00.2026.8.14.0040", status="D"),  # descartada: fora
]


def prazo(i, adv, concl, cliente=SEGREDO, cad="2026-11-20", fatal="2026-12-01", principal=0, proc=500):
    return {"id": i, "id_advogado": adv, "advogado": "Fulano" if adv else "", "nome_cliente": cliente,
            "data_cadastro": cad, "data_conclusao": concl, "data": fatal, "data_fim": fatal, "status": "C",
            "processo": proc + i, "descricao": f"Réplica à contestação nº {i}", "id_principal": principal}


CONCLUIDOS = [
    prazo(11, DANI, "2026-12-01"),                         # Drive com arquivo: ok
    prazo(12, DANI, "2026-12-01"),                         # pasta sem arquivo novo: aviso
    prazo(13, FER, "2026-12-02", cliente="Outro Cliente"),  # sem pasta e GED vazio: aviso (pasta não achada)
    prazo(14, FER, "2026-12-02"),                          # GED do prazo com a peça: ok
    prazo(15, DANI, "2026-12-02", principal=99),           # etapa de workflow: fora
    prazo(16, None, "2026-12-02", cliente=""),             # sem responsável e sem cliente: Dr. Lucas
    prazo(17, DANI, "2026-12-02"),                         # já avisado (marca no privado): fora
    prazo(22, LUC, "2026-12-02"),                          # do próprio Dr. Lucas: vai ao privado dele
]


def drive(nome, desde):
    assert isinstance(desde, date)
    if nome == "Outro Cliente":
        return {"pastas": 0, "arquivos": []}
    return {"pastas": 1, "arquivos": [{"nome": "x.pdf"}] if drive.com_arquivo else []}


drive.com_arquivo = True


AGENDAS = []   # agendas que o teste do tratamento no EasyJur (04/12) preenche


class FakeEJ:
    def __init__(self, concluidos=CONCLUIDOS):
        self.chamadas, self.concluidos = [], concluidos

    def chamar(self, ferr, **x):
        self.chamadas.append(ferr)
        if ferr == "e_feriado":
            return {"data": {"e_feriado": False}}
        if ferr == "list_publicacoes":
            assert "status" not in x and x["data_disponibilizacao_fim"] == x["data_disponibilizacao_fim"]
            return {"data": PUBS, "meta": {"total_pages": 1}}
        if ferr == "list_agenda" and ("cod_publicacao" in x or "n_processo" in x):   # sinal de tratamento (04/12)
            return {"data": [a for a in AGENDAS
                             if ("cod_publicacao" in x and a.get("codigo_publicacao") == x["cod_publicacao"])
                             or ("n_processo" in x and a.get("_num") == x["n_processo"]
                                 and a["data_cadastro"] >= x["data_cadastro_inicio"])], "meta": {"total_pages": 1}}
        if ferr == "list_agenda" and x.get("status") == "C":
            ini, fim = x["data_conclusao_inicio"], x["data_conclusao_fim"]
            return {"data": [p for p in self.concluidos if ini <= p["data_conclusao"] <= fim], "meta": {"total_pages": 1}}
        if ferr == "list_agenda" and x.get("status") == "AT":
            return {"data": [dict(prazo(30, FER, None, fatal="2026-11-30"), status="A")], "meta": {"total_pages": 1}}
        if ferr == "list_agenda":
            return {"data": [dict(prazo(31, None, None, fatal="2026-12-07"), status="A")], "meta": {"total_pages": 1}}
        if ferr == "list_andamentos":
            # processo 518: tem "Juntada a petição de Manifestação"; 519: "Juntado(a) o(a) recurso";
            # 521: só um despacho depois da conclusão (não confirma: a busca sem termo nem é feita)
            assert x.get("conteudo"), "andamento sem termo de envio não confirma protocolo"
            if x["id_processo"] == 518 and x.get("conteudo") == "peti":
                return {"data": [{"id": 1, "data": "2026-11-27"}]}
            if x["id_processo"] == 519 and x.get("conteudo") == "juntad":
                return {"data": [{"id": 2, "data": "2026-12-03"}]}
            return {"data": []}
        if ferr == "list_processos":
            if x.get("id_cliente") == 77:
                return {"data": [{"id_processo": 518}]}
            if x.get("numero") == "0000519-00.2026.5.08.0001":
                return {"data": [{"id_processo": 519}]}
            return {"data": []}
        if ferr == "list_ged":
            if x["modulo"] == "agenda" and x["id_modulo"] == 14:
                return {"data": [{"id": 1, "created_at": "2026-12-02 10:00:00"}]}
            if x["modulo"] == "processos" and x["id_modulo"] == 512:
                return {"data": [{"id": 2, "created_at": "2026-10-01 10:00:00"}]}   # antigo: não conta
            return {"data": []}
        raise AssertionError(ferr)


class FakeZaia:
    def __init__(self, ja_hoje=(), avisados=()):
        self.enviadas, self.ja_hoje, self.avisados = [], set(ja_hoje), avisados
        self.quando = "2026-12-03T18:00:00Z"

    def chamar(self, ferr, **x):
        if ferr == "buscar_conversa_por_telefone":
            return {"conversa": {"id": "c" + x["telefone"]}}
        if ferr == "ler_conversa":
            tel = x["conversaId"][1:]
            msgs = [{"sender": "USER", "createdAt": "2026-12-02T18:00:00Z",
                     "content": f"*Annie*:\n📌 *Controladoria · pendências de 02/12*\n• x 🔖 PZ-{a}"} for a in self.avisados]
            if tel in self.ja_hoje:
                msgs.append({"sender": "USER", "createdAt": "2026-12-03T18:05:00Z",
                             "content": "*Annie*:\n📌 *Controladoria · pendências de 03/12*"})
            msgs += [{"sender": "USER", "createdAt": self.quando, "content": t}
                     for n, t in self.enviadas if n == tel]
            return {"messages": msgs}
        if ferr == "enviar_mensagem":
            assert x["assinatura"] == "ia"
            self.enviadas.append((x["numero"], x["texto"]))
            return {"ok": True}
        raise AssertionError(ferr)


secretaria._feriados.clear()
ca._mem.clear()

# --- publicações paradas
paradas = ca.publicacoes_paradas(PUBS, HOJE)
por_id = {x["pub"]["id"]: x for x in paradas}
assert set(por_id) == {1, 3, 8, 9}, por_id.keys()
assert por_id[3]["dias"] == 5 and por_id[1]["dias"] == 2 and por_id[9]["dono"] == LUC and por_id[8]["dono"] == FER

# --- confirmação de protocolo
ej = FakeEJ()
assert ca.conferir_protocolo(ej, CONCLUIDOS[0], drive) == "ok"
drive.com_arquivo = False
assert ca.conferir_protocolo(ej, CONCLUIDOS[1], drive) == "sem_peca"
assert ca.conferir_protocolo(ej, CONCLUIDOS[2], drive) == "sem_pasta"
assert ca.conferir_protocolo(ej, CONCLUIDOS[3], drive) == "ok"            # GED do prazo
assert ca.conferir_protocolo(ej, CONCLUIDOS[5], drive) == "sem_pasta"     # sem cliente
# movimentação do processo confirma o protocolo sem Drive nem GED (pedido do Dr. Lucas, 04/12)
p = prazo(18, DANI, "2026-12-02")                                          # processo 518: juntada de petição
assert ca.conferir_protocolo(ej, p, drive) == "ok"
p = dict(prazo(19, DANI, "2026-12-02", proc=0), cliente=77)                # sem processo: acha pelo cliente
p["processo"] = 0
assert ca.conferir_protocolo(ej, p, drive) == "ok"
p = dict(prazo(20, DANI, "2026-12-02"), processo=0, descricao="Peticionar no 0000519-00.2026.5.08.0001")
assert ca.conferir_protocolo(ej, p, drive) == "ok"                         # juntada achada pelo número
p = prazo(21, DANI, "2026-12-02")                                          # 521: só despacho, aviso
assert ca.conferir_protocolo(ej, p, drive) == "sem_peca"
assert any(c == "list_andamentos" for c in ej.chamadas)


def drive_velha(nome, desde):
    raise RuntimeError("Google Agenda recusou: ação desconhecida")


with contextlib.redirect_stdout(io.StringIO()):
    assert ca.conferir_protocolo(ej, CONCLUIDOS[1], drive_velha) == "nao_conferido"
drive.com_arquivo = True

# --- rodada do dia: uma mensagem por pessoa, protocolo uma vez só
CONCLUIDOS[0]["nome_cliente"] = SEGREDO


def drive_misto(nome, desde):
    return {"pastas": 0 if nome == "Outro Cliente" else 1, "arquivos": []}


PAINEL = []
controladoria_painel.PONTE = lambda acao, **x: PAINEL.append((acao, x)) or {"ok": True}
ca._estado.update(dia=None, semana=None)
zaia = FakeZaia(avisados=("17",))
saida = io.StringIO()
with contextlib.redirect_stdout(saida):
    assert ca.rodada(zaia, lambda: FakeEJ(), agora=AGORA, drive=drive_misto) == "dia"
por_tel = {}
for tel, txt in zaia.enviadas:
    por_tel.setdefault(tel, []).append(txt)
tel_dani, tel_fer, tel_luc = (ca.ADVOGADOS[k]["tel"] for k in (DANI, FER, LUC))
assert set(por_tel) == {tel_dani, tel_fer, tel_luc}, por_tel.keys()
assert all(len(v) == 1 for v in por_tel.values()), {k: len(v) for k, v in por_tel.items()}
dani = por_tel[tel_dani][0]
assert dani.startswith("📌 *Controladoria · pendências de 03/12*") and "Dra. Danielle" in dani
assert "0000001-00.2026.5.08.0001" in dani and "0000002-00" in dani and "0000003-00" not in dani
assert "nº 11" in dani and "nº 12" in dani and "nº 15" not in dani and "nº 17" not in dani
assert "PZ-" not in dani and "LIDA" not in dani and "PRAZO" not in dani   # sem código (04/12)
fer = por_tel[tel_fer][0]
assert "0000006-00" in fer and "0000004-00" not in fer and "0000005-00" not in fer and "0000008-00" not in fer
assert "nº 13" in fer and "Não achei a pasta do cliente" in fer and "nº 14" not in fer
assert dani.count("1) ") == 2 and "O que é:" in dani and "O que fazer:" in dani and "(2 assuntos)" in dani
# 12/12: nada de quadro geral, 48 h nem pendência de terceiros no WhatsApp do Dr. Lucas; tudo no painel
luc = por_tel[tel_luc][0]
assert "Paradas há mais de 48 h" not in luc and "0000007-00" not in luc and "nº 16" not in luc
assert "nº 22" in luc, luc                                          # prazo do próprio Dr. Lucas
partes = {x["parte"]: x["linhas"] for a, x in PAINEL}
assert set(partes) == {"prazos", "vencidos", "publicacoes", "protocolo"}, partes.keys()
assert len(partes["publicacoes"]) == 4 and any(l[0].startswith("sem dono") and l[1].startswith("0000007")
                                                for l in partes["publicacoes"]), partes["publicacoes"]
assert any(l[0] == "sem responsável" and l[1] == "Sem cliente vinculado" for l in partes["protocolo"])
assert SEGREDO not in str(partes["publicacoes"])
log = saida.getvalue()
assert SEGREDO not in log and "0000001" not in log and "Réplica" not in log, log
assert ("3 mensagem(ns); publicações paradas 4 (mais de 48 h 2); tratadas no EasyJur 0; reações do EasyJur "
        "anotadas 0; protocolo sem peça 5, não conferido 0") in log, log

# segunda rodada no mesmo plantão: nada
z2 = FakeZaia()
with contextlib.redirect_stdout(io.StringIO()):
    assert ca.rodada(z2, lambda: FakeEJ(), agora=AGORA, drive=drive_misto) is None
assert not z2.enviadas

# outro plantão no mesmo dia: quem já recebeu não recebe; prazo já avisado (estado) não volta amanhã
ca._estado.update(dia=None)
z3 = FakeZaia(ja_hoje={tel_dani})
with contextlib.redirect_stdout(io.StringIO()):
    ca.rodada(z3, lambda: FakeEJ(), agora=AGORA, drive=drive_misto)
assert tel_dani not in {t for t, _ in z3.enviadas}
assert all("nº 13" not in t for _, t in z3.enviadas)        # a Dra. Fernanda já foi avisada do 13 na 1ª rodada
ca._estado.update(dia=None)
z4 = FakeZaia()
with contextlib.redirect_stdout(io.StringIO()):
    ca.rodada(z4, lambda: FakeEJ(), agora=datetime(2026, 12, 4, 18, 10, tzinfo=timezone.utc), drive=drive_misto)
assert all("Protocolo a confirmar" not in t for _, t in z4.enviadas), z4.enviadas    # nenhum prazo avisado de novo
assert any("0000001-00" in t for _, t in z4.enviadas)                 # publicação parada continua no dia seguinte

# ponte antiga: nada de aviso de protocolo, mas as publicações seguem
ca._mem.clear()
ca._estado.update(dia=None)
z5 = FakeZaia()
s5 = io.StringIO()
with contextlib.redirect_stdout(s5):
    ca.rodada(z5, lambda: FakeEJ(), agora=AGORA, drive=drive_velha)
assert z5.enviadas and all(f"nº {n}" not in t for _, t in z5.enviadas for n in (11, 12, 13, 17))
assert all("nº 16" not in t for _, t in z5.enviadas)      # sem responsável: só no painel (12/12)
assert "não conferido 5" in s5.getvalue(), s5.getvalue()

# fora do horário, fim de semana: nada
for quando in (datetime(2026, 12, 3, 13, 0, tzinfo=timezone.utc),    # 10h
               datetime(2026, 12, 5, 18, 10, tzinfo=timezone.utc)):  # sábado
    ca._estado.update(dia=None, semana=None)
    z = FakeZaia()
    with contextlib.redirect_stdout(io.StringIO()):
        assert ca.rodada(z, lambda: FakeEJ(), agora=quando, drive=drive_misto) is None
    assert not z.enviadas, quando

# --- resumo da sexta (04/12, 17h): desde 12/12 só no painel, nada no WhatsApp
ca._estado.update(dia=date(2026, 12, 4), semana=None, acomp=date(2026, 12, 4))   # acompanhamento: testado abaixo
z6 = FakeZaia()
s6 = io.StringIO()
PAINEL.clear()
with contextlib.redirect_stdout(s6):
    assert ca.rodada(z6, lambda: FakeEJ(), agora=datetime(2026, 12, 4, 20, 0, tzinfo=timezone.utc),
                     drive=drive_misto) == "semana"
assert not z6.enviadas, z6.enviadas
sem = dict(next(x["linhas"] for _, x in PAINEL if x["parte"] == "semana"))
assert sem["Semana"] == "30/11 a 04/12" and sem["Prazos cumpridos"] == "7", sem
assert sem["Cumpridos depois da data fatal"] == "5" and sem["Vencidos em aberto"] == "1", sem
assert sem["Prazos sem responsável"] == "1" and sem["Publicações paradas há mais de 24 h"] == "5", sem
assert "resumo da semana no painel" in s6.getvalue() and SEGREDO not in s6.getvalue()

# --- acompanhamento pedido pelo Dr. Lucas: conferência do 1º envio (04/12) e balanço de 1 semana (11/12)
ca._mem.clear()
ca._mem.update({"protocolo": {}, "historico": {"2026-12-04": {
    "enviadas": 3, "nao_conferido": 1, "esc": 2,
    "por": {"danielle": {"pubs": 5, "prots": 1}, "fernanda": {"pubs": 1, "prots": 0}, "lucas": {"pubs": 1, "prots": 1}}}}})
ca._estado.update(dia=date(2026, 12, 4), semana=date(2026, 12, 4), acomp=None)
z8 = FakeZaia()
with contextlib.redirect_stdout(io.StringIO()):
    assert ca.rodada(z8, lambda: FakeEJ(), agora=datetime(2026, 12, 4, 19, 10, tzinfo=timezone.utc)) is None  # 16h10: cedo
    assert ca.rodada(z8, lambda: FakeEJ(), agora=datetime(2026, 12, 4, 19, 40, tzinfo=timezone.utc)) == "acompanhamento"
assert [t for t, _ in z8.enviadas] == [tel_luc]
conf = z8.enviadas[0][1]
assert conf.startswith("📌 *Controladoria · acompanhamento · 1º envio*") and "Mensagens enviadas: *3*" in conf, conf
assert "Dra. Danielle 5 publ. + 1 prot." in conf and "2 há mais de 48 h" in conf and "sem conferir no Drive: 1" in conf
with contextlib.redirect_stdout(io.StringIO()):     # mesmo dia, outra volta: não repete
    assert ca.rodada(z8, lambda: FakeEJ(), agora=datetime(2026, 12, 4, 20, 40, tzinfo=timezone.utc)) is None
assert len(z8.enviadas) == 1
ca._estado.update(acomp=None, dia=date(2026, 12, 11), semana=date(2026, 12, 11))
z9 = FakeZaia()
z9.quando = "2026-12-11T20:00:00Z"
with contextlib.redirect_stdout(io.StringIO()):
    assert ca.rodada(z9, lambda: FakeEJ(), agora=datetime(2026, 12, 11, 20, 30, tzinfo=timezone.utc)) == "acompanhamento"
aj = z9.enviadas[0][1]
assert aj.startswith("📌 *Controladoria · acompanhamento · 1 semana*") and "04/12" in aj and "Dra. Danielle 5.0" in aj, aj
assert "horário" in aj and f"limite de {ca.MAX_LINHAS} itens" in aj and "48 h" in aj
ca._estado.update(acomp=None)
z10 = FakeZaia()                                   # outro dia qualquer: nada
with contextlib.redirect_stdout(io.StringIO()):
    ca.rodada(z10, lambda: FakeEJ(), agora=datetime(2026, 12, 9, 20, 30, tzinfo=timezone.utc))
assert not any(t.startswith("📌 *Controladoria · acompanhamento") for _, t in z10.enviadas)
# o histórico do dia é gravado pela rodada das pendências
ca._mem.clear()
ca._estado.update(dia=None)
with contextlib.redirect_stdout(io.StringIO()):
    ca.rodada(FakeZaia(), lambda: FakeEJ(), agora=AGORA, drive=drive_misto)
h = ca._mem["historico"]["2026-12-03"]
assert h["enviadas"] == 3 and h["por"]["danielle"]["pubs"] == 2 and h["esc"] == 1, h

# --- 04/12: publicação tratada direto no EasyJur sai do aviso e vira reação na base de decisões (D70)
AG_HOJE = datetime(2026, 12, 7, 18, 10, tzinfo=timezone.utc)   # segunda 07/12, 15h10
P = {k: f"00000{k}0-00.2026.5.08.0001" for k in range(1, 10)}
T = [pub(51, DANI_NOME, "2026-12-04", P[1]),                 # A: PRAZO ligado à publicação → tratada
     pub(52, DANI_NOME, "2026-12-04", P[2]),                 # B: TAREFA no processo depois dela → tratada
     pub(53, DANI_NOME, "2026-12-04", P[3]),                 # C e D: duas paradas no mesmo processo → as duas avisam
     pub(54, DANI_NOME, "2026-12-03", P[3]),
     pub(55, DANI_NOME, "2026-12-04", P[4]),                 # E: só audiência do robô → avisa
     pub(56, DANI_NOME, "2026-12-04", P[5]),                 # F: prazo no processo de ANTES da publicação → avisa
     pub(57, FER_NOME, "2026-12-04", P[6], status="C"),      # G: lida no EasyJur → reação "só ciência"
     pub(58, FER_NOME, "2026-12-04", P[7], status="C"),      # H: lida pelo WhatsApp (já na base) → não repete
     pub(59, DANI_NOME, "2026-12-04", P[8])]                 # I: prazo ligado, mas cancelado → avisa
AGENDAS[:] = [
    {"id": 1, "tipo": "PRAZO", "status": "A", "codigo_publicacao": "1051", "data_cadastro": "2026-12-05",
     "subtipo": 161638, "processo": 7001, "data": "2026-12-14", "data_fim": "2026-12-16", "descricao": "x"},
    {"id": 2, "tipo": "TAREFA", "status": "A", "_num": P[2], "data_cadastro": "2026-12-05", "processo": 7002,
     "descricao": "ligar para o cliente"},
    {"id": 3, "tipo": "PRAZO", "status": "A", "_num": P[3], "data_cadastro": "2026-12-05", "processo": 7003},
    {"id": 4, "tipo": "AUDIENCIA", "status": "A", "codigo_publicacao": "1055", "data_cadastro": "2026-12-05",
     "descricao": "Audiência designada. Cadastrada automaticamente a partir da publicação — conferir."},
    {"id": 5, "tipo": "PRAZO", "status": "A", "_num": P[5], "data_cadastro": "2026-12-02", "processo": 7005},
    {"id": 6, "tipo": "PRAZO", "status": "S", "codigo_publicacao": "1059", "data_cadastro": "2026-12-05"}]
ej_t = FakeEJ()
par = ca.publicacoes_paradas(T, date(2026, 12, 7))
restam, trat = ca.separar_tratadas(ej_t, par)
assert {x["pub"]["id"] for x, _ in trat} == {51, 52}, trat
assert {x["pub"]["id"] for x in restam} == {53, 54, 55, 56, 59}, restam
resumo = {"sender": "USER", "createdAt": "2026-12-07T11:15:00Z", "content":
          "*Annie*:\n*Bom dia, Dra. Danielle!*\n\n1. *Processo 0000010*\n🔖 P-1051\n"
          "⚙️ Prazo sugerido: recurso ordinário trabalhista"}
resumo_f = {"sender": "USER", "createdAt": "2026-12-07T11:15:00Z", "content":
            "*Annie*:\n*Bom dia, Dra. Fernanda!*\n\n1. *Processo 0000060*\n🔖 P-1057\nℹ️ só ciência"}
est = {"protocolo": {}}
n = ca.registrar_reacoes_easyjur(ej_t, T, trat, {DANI: [resumo], FER: [resumo_f], LUC: []}, est, AG_HOJE,
                                 ja_decididas={"1058"})
regs = {r["cod_pub"]: r for r in cd._pendentes if r.get("canal") == "easyjur"}
assert n == 3 and set(regs) == {"1051", "1052", "1057"}, regs
assert regs["1051"]["reacao"] == "aceitou" and regs["1051"]["sugerido"] == 161638 and regs["1051"]["adv"] == "danielle"
assert regs["1051"]["fatal"] == "2026-12-16" and regs["1052"]["reacao"] == "tarefa" and regs["1052"]["sugerido"] == "nenhum"
assert regs["1057"]["reacao"] == "so_ciencia" and regs["1057"]["adv"] == "fernanda"
assert all(cd.seguro(r) for r in regs.values())
assert ca.registrar_reacoes_easyjur(ej_t, T, trat, {}, est, AG_HOJE, ja_decididas={"1058"}) == 0   # uma vez só
cd._pendentes.clear()
# na rodada do dia: o aviso da Dra. Danielle não traz as tratadas, e traz as que seguem sem sinal
PUBS_ANT = PUBS[:]
PUBS[:] = T
ca._mem.clear()
ca._estado.update(dia=None, semana=None, acomp=None)
zt = FakeZaia()
st = io.StringIO()
with contextlib.redirect_stdout(st):
    ca.rodada(zt, lambda: FakeEJ(concluidos=[]), agora=AG_HOJE, drive=drive_misto)
dani_t = "".join(t for tel, t in zt.enviadas if tel == tel_dani)
assert P[1] not in dani_t and P[2] not in dani_t, dani_t
assert all(P[k] in dani_t for k in (3, 4, 5, 8)), dani_t
assert "tratadas no EasyJur 2; reações do EasyJur anotadas 4" in st.getvalue(), st.getvalue()
assert "0000010" not in st.getvalue()
PUBS[:] = PUBS_ANT
AGENDAS[:] = []
cd._pendentes.clear()
print("ok — controladoria (alertas)")
