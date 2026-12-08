"""Teste do detalhe dos andamentos vagos pelo DJEN (05/12/2026, D100, fase 2). Dados INVENTADOS (números de processo,
nomes e textos fictícios); não acessa nenhum sistema. Rodar: python teste_detalhe_andamentos.py"""
import json
import os
import shutil
import tempfile
from datetime import date, datetime, timezone

os.environ["SIMULACAO_WHATSAPP"] = "1"  # D108: simulação só vai ao WhatsApp com esta chave; o teste confere o texto
os.environ.setdefault("TELEFONES_EQUIPE", "5594992048054,5594991742534,5524992432455")
for k in ("SUPABASE_URL", "PLANTAO_LOCAL", "ESTADO_DIR", "DETALHE_ANDAMENTOS", "DETALHE_ADVOGADAS", "MATINAL",
          "FASE_PROCESSUAL"):
    os.environ.pop(k, None)
PASTA = tempfile.mkdtemp(prefix="teste_detalhe_")
os.environ["ESTADO_DIR"] = PASTA

import despachante as d
import detalhe_andamentos as da
import fase_processual as fp
import matinal

NUM1 = "00000011120265080001"   # fictícios
NUM2 = "00000022220265080002"
NUM3 = "00000033320265080003"
HOJE = date(2026, 12, 8)        # terça


def andamento(i, num, data, adv=344269, pid=None):
    return {"id": i, "id_processo": pid or i * 10, "numero_processo": num, "id_advogado_processo": adv,
            "cliente": "Fulana Teste", "data": data, "data_cadastro": "2026-12-08"}


def utc(h, m=0):
    return datetime(2026, 12, 8, h + 3, m, tzinfo=timezone.utc)


class Zaia:
    def __init__(s):
        s.env = []

    def chamar(s, f, **k):
        s.env.append((f, k))
        if f == "listar_agendamentos":
            return {"agendamentos": []}
        if f == "buscar_conversa_por_telefone":
            return {"conversa": {"id": 1, "contact": {"id": 2}}}
        return {}


def limpar():
    for f in os.listdir(PASTA):
        os.remove(os.path.join(PASTA, f))


# ---------------------------------------------------------------- chaves
assert da.modo() == "simulacao"
os.environ["DETALHE_ANDAMENTOS"] = "0"
assert da.modo() == "0"
os.environ["DETALHE_ANDAMENTOS"] = "1"
assert da.modo() == "1"
open(os.path.join(PASTA, "detalhe_andamentos_desligado"), "w").close()
assert da.modo() == "0"
os.remove(os.path.join(PASTA, "detalhe_andamentos_desligado"))
os.environ.pop("DETALHE_ANDAMENTOS")
os.environ.pop("ESTADO_DIR")
assert da.modo() == "0", "sem pasta de estado (reserva do GitHub) fica desligado"
os.environ["ESTADO_DIR"] = PASTA

# ---------------------------------------------------------------- texto
assert da.mascara(NUM1) == "0000001-11.2026.5.08.0001"
t = "<p>Vistos.</p><p>Fundamentação longa sobre o pedido.</p><p>Ante o exposto, ACOLHO os embargos opostos pela " \
    "reclamada.</p>"
assert da.trecho(t).startswith("Ante o exposto, ACOLHO"), da.trecho(t)
t2 = "Pelo presente, fica a parte reclamada intimada para, querendo, apresentar contrarrazões ao recurso. " + "x " * 300
tr = da.trecho(t2)
assert tr.startswith("fica a parte reclamada intimada") and tr.endswith("…") and len(tr) <= da.TAM_TRECHO + 1, tr
assert da.trecho("Despacho sem marcador.") == "Despacho sem marcador."

# ---------------------------------------------------------------- 1. pedidos pela 36
coletados = [
    (andamento(1, NUM1, "2026-12-04"), "Juntada de petição de Embargos de Declaração"),
    (andamento(2, NUM2, "2026-12-07"), "Expedido(a) intimação a(o) EMPRESA FICTICIA LTDA"),
    (andamento(3, NUM3, "2026-12-07"), "Conclusos para decisão"),
    (andamento(4, NUM1, "2026-12-07", adv=378457), "Juntada de petição de Petição"),     # Dra. Fernanda: fora
    (andamento(5, NUM1, "2026-12-07"), "Sentença proferida"),                            # não é neutro
    (andamento(6, "123", "2026-12-07"), "Juntada de petição"),                           # número inválido
]
assert da.registrar(coletados, HOJE, utc(7)) == 3
ped = json.load(open(os.path.join(PASTA, da.ARQ_PEDIDOS), encoding="utf-8"))
assert ped["dia"] == "2026-12-08" and [p["numero"] for p in ped["pedidos"]] == [NUM1, NUM2, NUM3]
assert ped["pedidos"][0] == {"numero": NUM1, "inicio": "2026-12-04", "fim": "2026-12-08"}, ped["pedidos"][0]
assert "Juntada" not in json.dumps(ped), "o pedido leva só número e janela"
dia = json.load(open(os.path.join(PASTA, da.ARQ_DIA), encoding="utf-8"))
assert len(dia["itens"]) == 3 and all(i["adv"] == "danielle" for i in dia["itens"])

# a 36 entrega os neutros ao registrar (com a conta de chamadas falsa)
class EJ:
    def chamar(s, f, **k):
        if f == "get_andamento":
            return {"data": {"descricao": {11: "Juntada de petição de Manifestação", 12: "Certidão"}[k["andamento_id"]]}}
        return {"data": {}}


neutros = []
fp.processar(fp.Conta(EJ(), None), [andamento(11, NUM1, "2026-12-07", pid=99), andamento(12, NUM1, "2026-12-06", pid=99)],
             HOJE, {"vistos": {}}, True, neutros)
assert [a["id"] for a, _ in neutros] == [11, 12], neutros

# ---------------------------------------------------------------- 2. sem resposta do PC
z = Zaia()
assert da.rodada(z, utc(8), {}, d) is None and not z.env, "esperando o PC: nada sai"
d._avisos_lucas["textos"].clear()
d.DRY_RUN = True
da.rodada(z, utc(12, 1), {}, d)
assert not os.path.exists(os.path.join(PASTA, da.ARQ_PEDIDOS)), "passou do limite: o pedido some"
assert json.load(open(os.path.join(PASTA, da.ARQ_DIA), encoding="utf-8"))["avisado"] is True
d.DRY_RUN = False

# ---------------------------------------------------------------- 3. resposta do PC e montagem
limpar()
da.registrar(coletados, HOJE, utc(7))
ped = json.load(open(os.path.join(PASTA, da.ARQ_PEDIDOS), encoding="utf-8"))
pub_embargos = {"id": 1, "data_disponibilizacao": "2026-12-07", "tipoComunicacao": "Intimação",
                "tipoDocumento": "Decisão", "destinatarios": [{"nome": "FULANA TESTE", "polo": "A"}],
                "texto": "Vistos. Ante o exposto, REJEITO os embargos de declaração opostos pela reclamada."}
pub_velha = dict(pub_embargos, id=9, data_disponibilizacao="2026-11-20")
pub_outro = {"id": 2, "data_disponibilizacao": "2026-12-07", "tipoComunicacao": "Intimação",
             "tipoDocumento": "Despacho", "destinatarios": [{"nome": "FULANA TESTE", "polo": "A"}],
             "texto": "Intime-se a reclamante para se manifestar."}
pub_empresa = {"id": 3, "data_disponibilizacao": "2026-12-08", "tipoComunicacao": "Intimação",
               "tipoDocumento": "Sentença", "destinatarios": [{"nome": "EMPRESA FICTICIA LTDA", "polo": "P"}],
               "texto": "Isto posto, julgo PROCEDENTES em parte os pedidos. Intimem-se."}
resp = {"dia": "2026-12-08", "pedido": ped["pedido"], "respostas": [
    {"numero": NUM1, "status": "ok", "itens": [pub_velha, pub_embargos]},
    {"numero": NUM2, "status": "ok", "itens": [pub_outro, pub_empresa]},
    {"numero": NUM3, "status": "ok", "itens": []}]}
json.dump(resp, open(os.path.join(PASTA, da.ARQ_RESPOSTAS), "w", encoding="utf-8"))

z = Zaia()
secoes, verificar = da.rodada(z, utc(7, 30), {}, d)
texto, com, sem = secoes["danielle"]
assert com == 2 and sem == 1, secoes
assert "REJEITO os embargos" in texto and "- Publicado no DJEN em 07/12" in texto
assert "- O que foi: Intimação de Sentença\n   - Para: EMPRESA FICTICIA LTDA (passivo)" in texto, \
    "intimação expedida a X casa com a publicação a X"
assert " · " not in texto.split("\n", 1)[1], "em tópicos, sem itens juntados por ponto (08/12)"
assert "(+1 andamento(s) vago(s) ainda sem publicação" in texto
assert "0000002-22.2026.5.08.0002" in texto
assert len(verificar) == 1 and "sentença" in verificar[0] and "nada foi gravado" in verificar[0]
ags = [k for f, k in z.env if f == "agendar_mensagem"]
assert len(ags) == 2, z.env
assert all(k["dataHora"].startswith("2026-12-08T08:15") for k in ags)
assert ags[0]["mensagem"].startswith("🌅 MANHÃ · Simulação: o que foi (DJEN)\n🧪 *SIMULAÇÃO*")
assert ags[1]["mensagem"].startswith("🌅 MANHÃ · Fase processual (DJEN)")
assert not os.path.exists(os.path.join(PASTA, da.ARQ_RESPOSTAS)) and not os.path.exists(os.path.join(PASTA, da.ARQ_PEDIDOS))
assert da.rodada(Zaia(), utc(7, 31), {}, d) is None, "entrega uma vez por dia"

# modo 1: vai à advogada (telefone dela), não ao Dr. Lucas
limpar()
os.environ["DETALHE_ANDAMENTOS"] = "1"
da.registrar(coletados, HOJE, utc(7))
resp["pedido"] = json.load(open(os.path.join(PASTA, da.ARQ_PEDIDOS), encoding="utf-8"))["pedido"]
json.dump(resp, open(os.path.join(PASTA, da.ARQ_RESPOSTAS), "w", encoding="utf-8"))
z = Zaia()
da.rodada(z, utc(7, 40), {}, d)
busca = [k["telefone"] for f, k in z.env if f == "buscar_conversa_por_telefone"]
assert busca[0] == d.DANIELLE["tel"], busca
os.environ.pop("DETALHE_ANDAMENTOS")

# resposta de outro pedido (velha) é ignorada; arquivos de outro dia são apagados
limpar()
da.registrar(coletados, HOJE, utc(7))
json.dump(dict(resp, pedido="outro"), open(os.path.join(PASTA, da.ARQ_RESPOSTAS), "w", encoding="utf-8"))
assert da.rodada(Zaia(), utc(7, 40), {}, d) is None
amanha = datetime(2026, 12, 9, 10, tzinfo=timezone.utc)
da.rodada(Zaia(), amanha, {}, d)
assert not os.listdir(PASTA), os.listdir(PASTA)

# desligado com arquivos do dia: apaga
da.registrar(coletados, HOJE, utc(7))
os.environ["DETALHE_ANDAMENTOS"] = "0"
da.rodada(Zaia(), utc(7, 40), {}, d)
assert not os.listdir(PASTA), os.listdir(PASTA)
os.environ.pop("DETALHE_ANDAMENTOS")

# ordem na mensagem única: logo depois de "Publicações e andamentos"
o = matinal.JANELAS["manha"]["ordem"]
assert o.index("O que foi (DJEN)") == o.index("Publicações e andamentos") + 1

shutil.rmtree(PASTA, ignore_errors=True)
print("teste_detalhe_andamentos: OK")
