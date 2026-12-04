"""Testes offline do fase_processual.py. Só textos e ids inventados. Rodar: python teste_fase_processual.py"""
import os
import tempfile
from datetime import date, datetime, timezone

for _v in ("SUPABASE_URL", "PLANTAO_LOCAL", "FASE_PROCESSUAL"):
    os.environ.pop(_v, None)
import fase_processual as f  # noqa: E402

assert f.modo() == "simulacao", "o padrão sem FASE_PROCESSUAL deve ser simulação"
os.environ["FASE_PROCESSUAL"] = "1"   # daqui em diante, testes do modo que grava
os.environ["ESTADO_DIR"] = tempfile.mkdtemp()
os.environ["MATINAL"] = "0"   # aqui só o relatório; a mensagem única da manhã tem o teste_matinal.py

HOJE = date(2026, 12, 3)
AGORA = datetime(2026, 12, 3, 10, 30, tzinfo=timezone.utc)   # quinta, 7h30 em Belém
erros = []


def ok(cond, msg):
    if not cond:
        erros.append(msg)
        print("FALHOU:", msg)


# 1. regras de texto
CASOS = [
    ("Processo suspenso por homologação de acordo", ("fase", "acordo")),
    ("Homologado o acordo celebrado entre as partes", ("fase", "acordo")),
    ("Juntada de termo de acordo", ("fase", "aguardando_homologacao_acordo")),
    ("Publicada a sentença", ("fase", "decisao")),
    ("Sentença proferida", ("fase", "decisao")),
    ("Julgado procedente em parte o pedido", ("fase", "decisao")),
    ("Apresentação de quesitos", ("fase", "aguardando_pericia")),
    ("Perícia designada para 10/12/2026", ("fase", "aguardando_pericia")),
    ("Conclusos para julgamento", ("fase", "aguardando_sentenca")),
    ("Conclusos para sentença", ("fase", "aguardando_sentenca")),
    ("Publicado o acórdão", ("fase", "recursal")),
    ("Certidão de trânsito em julgado", ("fase", "transito_julgado")),
    ("Transitado em julgado em 01/12/2026", ("fase", "transito_julgado")),
    ("Iniciado o cumprimento de sentença", ("fase", "cumprimento_sentenca")),
    ("Cumprimento provisório de sentença", ("fase", "execucao_prov")),
    ("Iniciada a liquidação", ("fase", "liquidacao")),
    ("Iniciada a execução", ("fase", "execucao")),
    ("Audiência de instrução realizada", ("fase", "instrucao")),
    ("Audiência inicial realizada", ("fase", "conhecimento")),
    ("Juntada de laudo pericial", ("fase", "instrucao")),
    ("Expedição de mandado de citação", ("fase", "citacao")),
    ("ARQUIVADO DEFINITIVAMENTE", ("arquivo", None)),
    ("Arquivados os autos definitivamente", ("arquivo", None)),
    ("Baixa Definitiva", ("arquivo", None)),
]
NEUTROS = ["Juntada de Petição de Manifestação", "Juntada de Petição de Cumprimento de Sentença", "Certidão",
           "Conclusos para decisão", "Decorrido prazo de PARTE FICTÍCIA", "Publicação", "Disponibilizado no DJEN",
           "Intimação eletrônica", "Ato ordinatório", "Audiência não realizada", "Citado o executado para pagamento",
           "Arquivado provisoriamente", "Processo sobrestado", "Baixa definitiva - remessa à origem",
           "Remetidos os autos ao 1º grau", "", None]
for texto, esperado in CASOS:
    ok(f.classificar(texto) == esperado, f"{texto!r}: {f.classificar(texto)} != {esperado}")
for texto in NEUTROS:
    ok(f.classificar(texto) == (None, None), f"neutro {texto!r} classificado {f.classificar(texto)}")
ok(f.classificar("Sob pena de serem os autos arquivados definitivamente")[0] == "verificar", "ordem virou arquivo")
ok(f.classificar("Arquivados definitivamente " + "x" * 300)[0] == "verificar", "texto longo virou arquivo")

# 2. não volta de fase; acordo vale sempre
ok(f.pode_mudar("em_andamento", "decisao") and f.pode_mudar("", "citacao"), "fase nova recusada")
ok(not f.pode_mudar("execucao", "citacao") and not f.pode_mudar("recursal", "decisao"), "voltou de fase")
ok(f.pode_mudar("execucao", "acordo") and f.pode_mudar("acordo", "execucao"), "acordo/descumprimento recusado")
ok(not f.pode_mudar("acordo", "decisao") and not f.pode_mudar("decisao", "decisao"), "mudança indevida")


# 3. rodada com EasyJur falso (processos e andamentos fictícios)
def and_(i, pid, data, incidente=0):
    return {"id": i, "id_processo": pid, "data": data, "data_cadastro": "2026-12-03", "id_incidente": incidente,
            "cliente": "Cliente Secreto Fictício"}


TEXTOS = {101: "Juntada de Petição de Manifestação", 102: "Publicada a sentença", 201: "Decorrido prazo",
          301: "Arquivados os autos definitivamente", 401: "Arquivado definitivamente", 501: "Baixa definitiva",
          502: "Juntada de Petição de Manifestação", 601: "Expedição de mandado de citação",
          701: "Processo suspenso por homologação de acordo", 801: "Sentença proferida"}
NOVOS = [and_(101, 1, "2026-12-03"), and_(102, 1, "2026-12-02"), and_(201, 2, "2026-12-03"),
         and_(301, 3, "2026-12-02"), and_(401, 4, "2026-12-02"), and_(501, 5, "2026-12-01"),
         and_(601, 6, "2026-12-02"), and_(701, 7, "2026-12-03"), and_(801, 8, "2026-12-02")]
FASE = {1: "em_andamento", 2: "conhecimento", 3: "transito_julgado", 4: "execucao", 5: "execucao", 6: "execucao",
        7: "instrucao", 8: "decisao"}


class EJ:
    def __init__(self):
        self.feito = []

    def chamar(self, ferr, **a):
        self.feito.append((ferr, a))
        if ferr == "e_feriado":
            return {"data": {"e_feriado": False}}
        if ferr == "list_andamentos" and "data_cadastro_inicio" in a:
            assert a["status_processo"] == "1" and a["ordenar_por"] == "data_andamento", a
            return {"data": NOVOS, "meta": {"total_pages": 1}}
        if ferr == "list_andamentos" and a.get("id_incidente"):
            return {"data": []}
        if ferr == "list_andamentos":   # por processo, a partir da data do arquivamento
            pid = a["id_processo"]
            extra = [and_(502, 5, "2026-12-02")] if pid == 5 else []
            return {"data": extra + [x for x in NOVOS if x["id_processo"] == pid]}
        if ferr == "get_andamento":
            return {"data": {"id": a["andamento_id"], "descricao": TEXTOS[a["andamento_id"]]}}
        if ferr == "get_processo":
            pid = a["processo_id"]
            return {"data": {"id_processo": pid, "n_pasta": 900 + pid, "status": 1, "instancia": "1",
                             "fase_atual": FASE[pid], "nome_cliente": "Cliente Secreto Fictício"}}
        if ferr == "list_processo_desdobramentos":
            return {"data": [{"id": 9000 + a["processo_id"]}]}
        if ferr == "list_agenda":
            return {"data": [{"id": 1}]} if a["processo"] == 4 and a["status"] == "A" else {"data": []}
        if ferr == "update_processo":
            return {"data": {}}
        raise AssertionError(ferr)

    def updates(self):
        return [a for x, a in self.feito if x == "update_processo"]


class Zaia:
    def __init__(self):
        self.enviadas = []

    def chamar(self, ferr, **a):
        self.enviadas.append(a)
        return {}


ej, z = EJ(), Zaia()
ok(f.rodada(z, lambda: ej, datetime(2026, 12, 3, 13, 0, tzinfo=timezone.utc)) is None and not ej.feito,
   "rodou fora da janela das 7h às 9h")
res = f.rodada(z, lambda: ej, AGORA, {})
ups = ej.updates()
ok({"processo_id": 1, "fase_atual": "decisao"} in ups, f"sentença depois de juntada não virou decisão: {ups}")
ok({"processo_id": 7, "fase_atual": "acordo"} in ups, "acordo não gravado")
ok({"processo_id": 3, "status_processo": 3, "encerramento": "2026-12-02"} in ups, "arquivamento aprovado não gravado")
ok(not any(u["processo_id"] in (2, 4, 5, 6, 8) for u in ups), f"mexeu em processo que não devia: {ups}")
ok(all(set(u) in ({"processo_id", "fase_atual"}, {"processo_id", "status_processo", "encerramento"}) for u in ups),
   "update com campo a mais")
ok(res["voltaria"] == 1 and res["neutros"] == 1, f"contagem: {res}")
ver = "\n".join(res["verificar"])
ok("processo 4 (pasta 904)" in ver and "agenda aberta" in ver, f"agenda aberta não barrou: {ver}")
ok("processo 5 (pasta 905)" in ver and "posterior" in ver, f"andamento posterior não barrou: {ver}")
ok(len(z.enviadas) == 1 and z.enviadas[0]["numero"] == "5524992432455", "relatório não foi ao Dr. Lucas")
txt = z.enviadas[0]["texto"]
ok(txt.startswith(f.TITULO) and "processo 1 (pasta 901): em andamento → *decisão*" in txt
   and "encerramento 02/12/2026" in txt and "Secreto" not in txt, f"relatório: {txt!r}")
n = len(ej.feito)
ok(f.rodada(z, lambda: ej, AGORA, {}) is None and len(ej.feito) == n, "rodou duas vezes no mesmo dia")
f._estado["dia"] = None   # plantão novo no mesmo dia: o estado gravado segura
ok(f.rodada(z, lambda: ej, AGORA, {}) is None and len(ej.feito) == n, "plantão novo repetiu a rodada do dia")

# 4. dia seguinte: andamentos já vistos não são lidos de novo; nada novo = sem relatório
f._estado["dia"] = None
ej2, z2 = EJ(), Zaia()
f.rodada(z2, lambda: ej2, datetime(2026, 12, 4, 11, 0, tzinfo=timezone.utc), {})
ok(not any(x == "get_andamento" for x, _ in ej2.feito) and not z2.enviadas, "releu andamentos já vistos")
ok(next(a for x, a in ej2.feito if x == "list_andamentos")["data_cadastro_inicio"] == "2026-12-03",
   "não continuou de onde parou")

# 5. limite de chamadas: para no meio, o resto fica para depois e não é marcado como visto
e = {"vistos": {}}
c = f.Conta(EJ(), maximo=4)
res = f.processar(c, NOVOS, HOJE, e)
ok(c.n == 4 and res["sobrou"] > 0, f"limite não respeitado: {c.n} chamadas, {res}")
ok("801" not in e["vistos"] and len(e["vistos"]) < len(NOVOS), "andamento não lido foi marcado como visto")

# 6. simulação lê e relata, mas não grava; desligado não faz nada
os.environ["ESTADO_DIR"] = tempfile.mkdtemp()
os.environ["MATINAL"] = "0"   # aqui só o relatório; a mensagem única da manhã tem o teste_matinal.py
f._mem.clear()
f._estado["dia"] = None
os.environ["FASE_PROCESSUAL"] = "simulacao"
ej3, z3 = EJ(), Zaia()
f.rodada(z3, lambda: ej3, AGORA, {})
ok(not ej3.updates() and "simulação" in z3.enviadas[0]["texto"], "simulação gravou ou não relatou")
os.environ["FASE_PROCESSUAL"] = "0"
f._estado["dia"] = None
f._mem.clear()
os.environ["ESTADO_DIR"] = tempfile.mkdtemp()
os.environ["MATINAL"] = "0"   # aqui só o relatório; a mensagem única da manhã tem o teste_matinal.py
ej4 = EJ()
ok(f.rodada(Zaia(), lambda: ej4, AGORA, {}) is None and not ej4.feito, "desligado rodou")
os.environ.pop("FASE_PROCESSUAL")
open(os.path.join(os.environ["ESTADO_DIR"], "fase_processual_desligada"), "w").close()
ok(f.rodada(Zaia(), lambda: ej4, AGORA, {}) is None and not ej4.feito, "arquivo de desligar ignorado")

print("OK" if not erros else f"{len(erros)} falha(s)")
