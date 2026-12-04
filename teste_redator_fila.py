"""Testes do gatilho do Redator trabalhista, lado do despachante (dados fictícios; 04/12/2026, D74)."""
import json
import os
import tempfile
from datetime import datetime, timedelta, timezone

for _v in ("SUPABASE_URL", "PLANTAO_LOCAL", "REDATOR_GATILHO"):
    os.environ.pop(_v, None)
os.environ["ESTADO_DIR"] = tempfile.mkdtemp()

import despachante as d
import ficha_cliente as fc
import pasta_cliente as pc
import redator_fila as rf

AGORA = datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)
LOG = []
d.log = LOG.append
TEL = "5500000000011"
PASTA_T = {"id": "pastaTRAB1", "caminho": "Processos › TRABALHISTA › Ana Souza Lima"}
PASTA_C = {"id": "pastaCIV1", "caminho": "Processos › CÍVEL › Ana Souza Lima"}


class Zaia:
    def __init__(self, falha=False):
        self.enviadas, self.falha = [], falha

    def chamar(self, ferramenta, **args):
        if self.falha:
            raise RuntimeError("fora do ar")
        self.enviadas.append((ferramenta, args))
        return {}


def limpar():
    rf._mem.clear()
    rf._estado["ultima"] = None
    arq = rf._arquivo()
    if os.path.exists(arq):
        os.remove(arq)


def teste_so_trabalhista_entra():
    limpar()
    assert rf.enfileirar("t1", PASTA_T, AGORA)
    assert not rf.enfileirar("t1", PASTA_T, AGORA), "repetido não entra de novo"
    assert not rf.enfileirar("t2", PASTA_C, AGORA), "cível não entra"
    assert not rf.enfileirar("t3", None, AGORA), "sem pasta não entra"
    assert list(rf.ler()["casos"]) == ["t1"]


def teste_aviso_so_quando_pronto():
    limpar()
    rf.enfileirar("t1", PASTA_T, AGORA)
    z = Zaia()
    rf.rodada(z, AGORA, {}, d)
    assert z.enviadas == [], "aguardando não avisa"
    assert rf.marcar("t1", "pronto", nota=8.4)
    rf._estado["ultima"] = None
    rf.rodada(z, AGORA, {}, d)
    assert len(z.enviadas) == 1
    ferr, args = z.enviadas[0]
    assert ferr == "enviar_mensagem" and args["numero"] == d.DANIELLE["tel"] and args["assinatura"] == "ia"
    assert "drive.google.com/drive/folders/pastaTRAB1" in args["texto"]
    assert "8,4" in args["texto"] and "Nada foi protocolado" in args["texto"]
    rf._estado["ultima"] = None
    rf.rodada(z, AGORA + timedelta(hours=1), {}, d)
    assert len(z.enviadas) == 1, "não avisa duas vezes"
    assert not any("Ana" in l for l in LOG), "log sem nome"


def teste_falha_tenta_de_novo_e_desligado():
    limpar()
    rf.enfileirar("t1", PASTA_T, AGORA)
    rf.marcar("t1", "pronto", nota=9.0)
    rf.rodada(Zaia(falha=True), AGORA, {}, d)
    assert not rf.ler()["casos"]["t1"]["avisado_em"]
    os.environ["REDATOR_GATILHO"] = "0"
    rf._estado["ultima"] = None
    z = Zaia()
    rf.rodada(z, AGORA, {}, d)
    assert z.enviadas == []
    os.environ.pop("REDATOR_GATILHO")
    rf._estado["ultima"] = None
    rf.rodada(z, AGORA, {}, d)
    assert len(z.enviadas) == 1


def teste_cli_listar_e_marcar(capsys=None):
    limpar()
    rf.enfileirar("t1", PASTA_T, AGORA)
    import io
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rf.main(["listar"])
    saida = json.loads(buf.getvalue())
    assert saida[0]["token"] == "t1" and saida[0]["caminho"] == PASTA_T["caminho"]
    with contextlib.redirect_stdout(io.StringIO()):
        assert rf.main(["marcar", "t1", "aguardando", "--motivo", "falta CTPS"]) == 0
        assert rf.main(["marcar", "xx", "pronto"]) == 1
    assert rf.ler()["casos"]["t1"]["motivo"] == "falta CTPS"


def teste_ligar_pelo_contrato_enfileira():
    limpar()
    pc._mem.clear()
    pc._mem.update({"fila": [], "pastas": {TEL: PASTA_T}, "revisar": [], "legado": [], "revisao_dia": "",
                    "feitos": []})
    os_estado = pc._arquivo
    pc._arquivo = lambda: ""
    try:
        fc._ao_redator("tok9", [TEL], AGORA, d)
    finally:
        pc._arquivo = os_estado
    assert "tok9" in rf.ler()["casos"]


def teste_limpa_antigos():
    limpar()
    rf.enfileirar("velho", PASTA_T, AGORA - timedelta(days=200))
    rf.rodada(Zaia(), AGORA, {}, d)
    assert rf.ler()["casos"] == {}


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("teste_") and callable(f):
            f()
            print("ok", nome)
