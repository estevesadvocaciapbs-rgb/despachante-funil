"""Teste da lista mensal da LGPD e do cliente do banco (Supabase), com dados inventados e sem internet."""
import io
import json
import os
from datetime import datetime, timezone

import banco
import despachante as d
import lgpd_retencao as l

DIA1 = datetime(2026, 12, 1, 13, 0, tzinfo=timezone.utc)  # 1º/12, 10h em Belém


class Z:
    def __init__(self):
        self.env = []

    def chamar(self, f, **k):
        if f == "listar_contatos":
            return {"contatos": [{"phone": "5571000000002"}] if k["etiqueta"] == "Cliente" else []}
        if f == "listar_conversas":
            if k.get("offset"):
                return {"conversas": []}
            c = lambda i, tel, q: {"id": f"c{i}", "lastMessageAt": q, "contact": {"name": f"Pessoa {i}", "phone": tel}}
            return {"conversas": [c(1, "5571000000001", "2026-03-01T12:00:00.000Z"),   # velho: entra
                                  c(2, "5571000000002", "2026-02-01T12:00:00.000Z"),   # cliente: fica
                                  c(3, "5571000000003", "2026-11-20T12:00:00.000Z"),   # recente: fica
                                  c(4, "5571000000001", "2026-04-01T12:00:00.000Z")]}  # mesmo telefone, mais novo
        if f == "enviar_mensagem":
            self.env.append(k)
            return {}
        raise AssertionError(f)


class Conv:
    def de(self, tel):
        return {"id": "l"}, []


def teste_lista_mensal():
    l._estado["mes"] = None
    z, cont = Z(), {}
    l.rodada(z, Conv(), DIA1, cont, d)
    assert cont["lgpd_vencidos"] == 1 and len(z.env) == 1
    t = z.env[0]["texto"]
    assert "Pessoa 4" in t and "01/04/2026" in t and "Pessoa 2" not in t and "Pessoa 3" not in t
    l.rodada(z, Conv(), DIA1, {}, d)  # de novo no mesmo mês: nada
    assert len(z.env) == 1


def teste_fora_do_dia_1():
    l._estado["mes"] = None
    z = Z()
    l.rodada(z, Conv(), datetime(2026, 12, 2, 13, 0, tzinfo=timezone.utc), {}, d)
    assert not z.env


def teste_banco():
    assert not banco.disponivel() or os.environ.get("SUPABASE_URL")
    os.environ.update(SUPABASE_URL="https://x.supabase.co", SUPABASE_CHAVE_SERVICO="chave-teste")
    pedidos = []

    def abrir(resp):
        def f(req, timeout=30):
            pedidos.append(req)
            return io.BytesIO(json.dumps(resp).encode())
        return f
    assert banco.ler_estado("teto/slots", abrir=abrir([{"valor": [1, 2]}])) == [1, 2]
    assert pedidos[-1].full_url == "https://x.supabase.co/rest/v1/estado?select=valor&chave=eq.teto/slots"
    assert pedidos[-1].headers["Apikey"] == "chave-teste"
    banco.gravar_estado("teto/slots", [3], abrir=abrir(None))
    assert json.loads(pedidos[-1].data) == {"chave": "teto/slots", "valor": [3]}
    assert "merge-duplicates" in pedidos[-1].headers["Prefer"]
    os.environ.pop("SUPABASE_URL"), os.environ.pop("SUPABASE_CHAVE_SERVICO")


if __name__ == "__main__":
    for nome, fn in list(globals().items()):
        if nome.startswith("teste_"):
            fn()
            print("ok", nome)
