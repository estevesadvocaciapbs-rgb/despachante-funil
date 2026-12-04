"""Testes do freio da Za.Ia (28/11): teto por minuto e nova tentativa quando a Za.Ia pede para aguardar.
Rodar: python teste_freio_zaia.py"""
import os

os.environ.setdefault("ZAIA_TOKEN", "x")
os.environ.setdefault("EASYJUR_TOKEN", "x")
os.environ.setdefault("ANTHROPIC_API_KEY", "teste")
os.environ.setdefault("CRITERIOS_TRIAGEM", "CRITÉRIOS FICTÍCIOS")
import despachante as d  # noqa: E402

erros = []


def ok(cond, msg):
    if not cond:
        erros.append(msg)
        print("FALHOU:", msg)


ok(d.tipo_chamada_zaia("ler_conversa") == "leitura", "ler é leitura")
ok(d.tipo_chamada_zaia("buscar_conversa_por_telefone") == "leitura", "buscar é leitura")
ok(d.tipo_chamada_zaia("enviar_mensagem") == "escrita", "enviar é escrita")
ok(d.tipo_chamada_zaia("preparar_upload_midia") == "escrita", "preparar upload é escrita")
ok(d.tipo_chamada_zaia("enviar_midia") == "midia", "enviar mídia tem teto próprio")

# teto: as 40 primeiras leituras passam direto; a 41ª espera o minuto da 1ª vencer
d.CHAMADAS_ZAIA["leitura"].clear()
dormidas = []
for i in range(40):
    ok(d.freio_zaia("ler_conversa", agora=100.0 + i * 0.1, dormir=dormidas.append) == 0, f"leitura {i} passa")
espera = d.freio_zaia("ler_conversa", agora=105.0, dormir=dormidas.append)
ok(54 < espera < 56 and dormidas == [espera], f"41ª leitura espera ~55 s: {espera}")
ok(len(d.CHAMADAS_ZAIA["leitura"]) <= 40, "depois da espera a janela não passa de 40 chamadas")
ok(d.freio_zaia("enviar_mensagem", agora=105.0, dormir=dormidas.append) == 0, "escrita tem teto separado")
d.CHAMADAS_ZAIA["leitura"].clear()
ok(d.freio_zaia("ler_conversa", agora=500.0, dormir=dormidas.append) == 0, "janela vazia passa")


# nova tentativa: quando a Za.Ia responde "aguarde N segundos", espera e tenta de novo (até 3 vezes)
class Falso(d.MCP):
    def __init__(self, falhas):
        self.nome, self.falhas, self.vezes = "Za.Ia", falhas, 0

    def _chamar_uma_vez(self, ferramenta, args):
        self.vezes += 1
        if self.vezes <= self.falhas:
            raise RuntimeError("Za.Ia.ler_conversa: a ferramenta devolveu erro — Limite de 60 leituras por minuto "
                               "do conector Za.ia atingido. Esta chamada não foi executada: aguarde 3 segundos")
        return {"ok": True}


import time  # noqa: E402

esperas = []
time.sleep = esperas.append
d.CHAMADAS_ZAIA["leitura"].clear()
f = Falso(1)
ok(f.chamar_cru("ler_conversa", id="x") == {"ok": True} and f.vezes == 2 and esperas == [5], f"1 estouro: {esperas}")
f = Falso(5)
try:
    f.chamar_cru("ler_conversa", id="x")
    ok(False, "estouro seguido deveria subir o erro")
except RuntimeError:
    ok(f.vezes == 3, f"desiste na 3ª tentativa: {f.vezes}")


class OutroErro(Falso):
    def _chamar_uma_vez(self, ferramenta, args):
        self.vezes += 1
        raise RuntimeError("Za.Ia.ler_conversa: conversa não encontrada")


f = OutroErro(0)
try:
    f.chamar_cru("ler_conversa", id="x")
except RuntimeError:
    pass
ok(f.vezes == 1, "outro erro não tenta de novo")

print("OK" if not erros else f"{len(erros)} falha(s)")
raise SystemExit(1 if erros else 0)
