"""Testes da mensagem única da manhã (matinal.py). Dados inventados; nada sai para a Za.Ia."""
import os
from datetime import datetime, timedelta, timezone

import matinal
import secretaria

BRT = timezone(timedelta(hours=-3))
TEL_A, TEL_B = "5500000000001", "5500000000002"


class ZaiaFalsa:
    def __init__(self, falhar=()):
        self.ag, self.enviadas, self.n, self.falhar = [], [], 0, set(falhar)

    def chamar(self, ferramenta, **a):
        if ferramenta in self.falhar:
            raise RuntimeError("fora do ar")
        if ferramenta == "buscar_conversa_por_telefone":
            return {"conversa": {"id": "conv-" + a["telefone"][-1], "contact": {"id": "cont-" + a["telefone"][-1]}}}
        if ferramenta == "agendar_mensagem":
            assert a["_guarda"] == "humano" and a["ativarIaAoResponder"] is False
            self.n += 1
            tel = TEL_A if a["contatoId"].endswith("1") else TEL_B
            self.ag.append({"id": f"ag-{self.n}", "status": "PENDING", "kind": "MESSAGE",
                            "scheduledAt": a["dataHora"], "contact": {"phone": tel},
                            "mensagens": [{"tipo": "texto", "texto": a["mensagem"]}]})
            return {"ok": True}
        if ferramenta == "listar_agendamentos":
            tels = set(a.get("telefones") or [])
            lista = [x for x in self.ag if x["status"] == "PENDING" and (not tels or x["contact"]["phone"] in tels)]
            return {"agendamentos": lista, "temMais": False}
        if ferramenta == "cancelar_agendamento":
            next(x for x in self.ag if x["id"] == a["agendamentoId"])["status"] = "CANCELLED"
            return {"ok": True}
        if ferramenta == "enviar_mensagem":
            self.enviadas.append((a["numero"], a["texto"]))
            return {"ok": True}
        raise AssertionError(ferramenta)


def quando(h, m, dia=4):  # 04/12/2026 é sexta? não: quinta-feira (dia útil)
    return datetime(2026, 12, dia, h, m, tzinfo=BRT).astimezone(timezone.utc)


def novo():
    matinal._estado.update(manha=None, tarde=None)


def teste_junta_uma_por_advogado():
    novo()
    z = ZaiaFalsa()
    assert matinal.entregar(z, TEL_A, "Retorno mensal", "🗓️ *Retorno mensal — Fulano*\nT1. *Fulano* — 0000", quando(7, 5)) == "agendado"
    assert matinal.entregar(z, TEL_A, "Prazos", ["📌 *Controladoria (1/2)*\nprazo X", "📌 *Controladoria (2/2)*\nprazo Y"],
                            quando(7, 6)) == "agendado"
    assert matinal.entregar(z, TEL_A, "Prazos", "repetido", quando(7, 30)) == "ja"   # plantão reiniciou
    assert matinal.entregar(z, TEL_B, "Fase processual", "⚖️ *Fase processual*\nprocesso 1: instrução", quando(7, 7)) == "agendado"
    assert not z.enviadas and len(z.ag) == 4
    assert matinal.juntar(z, quando(8, 5)) is None       # antes das 8h10 não junta
    matinal.juntar(z, quando(8, 10))
    assert all(x["status"] == "CANCELLED" for x in z.ag)
    assert len(z.enviadas) == 2, z.enviadas               # 1 mensagem por advogado
    tel, texto = next(e for e in z.enviadas if e[0] == TEL_A)
    assert texto.startswith("☀️ *Sua manhã · sex, 04/12*"), texto
    assert "_Prazos · Retorno mensal_" in texto
    assert texto.index("Controladoria (1/2)") < texto.index("Controladoria (2/2)") < texto.index("Retorno mensal —")
    assert "🌅" not in texto
    matinal.juntar(z, quando(8, 11))                      # uma vez por dia
    assert len(z.enviadas) == 2


def teste_expandir_para_a_secretaria():
    novo()
    z = ZaiaFalsa()
    resumo = "*Bom dia, Dra. Fulana* — 04/12\n1. Processo 0000\n   🔖 P-123\n   📲 Para o cliente *Ciclano* (📞 5500000000099):\n   \"Olá, Ciclano!\""
    matinal.entregar(z, TEL_A, "Publicações e andamentos", resumo, quando(7, 40))
    matinal.entregar(z, TEL_A, "Retorno mensal", "🗓️ *Retorno mensal*\nT1. *Beltrano* — 0001", quando(7, 41))
    matinal.juntar(z, quando(8, 12))
    _, texto = z.enviadas[0]
    msgs = [{"id": "m1", "sender": "AI", "createdAt": "2026-12-04T11:12:00Z", "content": "*Annie*:\n" + texto}]
    ex = matinal.expandir(msgs)
    assert [m["content"].splitlines()[0] for m in ex] == ["*Bom dia, Dra. Fulana* — 04/12", "🗓️ *Retorno mensal*"]
    _, itens = secretaria.resumo_vigente(ex, "2026-12-04T12:00:00Z")
    assert "1" in itens, itens
    rasc, _ = secretaria.rascunhos_vigentes(ex, "2026-12-04T12:00:00Z")
    assert rasc["1"]["texto"] == "Olá, Ciclano!", rasc


def teste_parte_sozinha_sem_marca():
    msg = {"sender": "AI", "createdAt": "2026-12-04T11:15:00Z",
           "content": "*Annie*:\n🌅 MANHÃ · Prazos\n📌 *Controladoria*\nprazo X"}
    assert matinal.expandir([msg])[0]["content"].startswith("📌 *Controladoria")
    assert secretaria.sem_assinatura(msg["content"]).startswith("📌 *Controladoria")


def teste_fora_da_janela_manda_na_hora():
    novo()
    z = ZaiaFalsa()
    assert matinal.entregar(z, TEL_A, "Prazos", "x", quando(8, 30)) == "enviado"     # depois das 8h10
    assert matinal.entregar(z, TEL_A, "Prazos", "x", quando(7, 0, dia=5)) == "enviado"  # sábado
    os.environ["MATINAL"] = "0"
    try:
        assert matinal.entregar(z, TEL_A, "Prazos", "x", quando(7, 0)) == "enviado"
    finally:
        del os.environ["MATINAL"]
    assert len(z.enviadas) == 3 and not z.ag


def teste_agenda_fora_manda_na_hora():
    novo()
    z = ZaiaFalsa(falhar={"listar_agendamentos"})
    assert matinal.entregar(z, TEL_A, "Prazos", "x", quando(7, 0)) == "enviado"


def teste_envio_falhou_manda_partes():
    novo()
    z = ZaiaFalsa()
    matinal.entregar(z, TEL_A, "Prazos", "📌 *Controladoria*\nA", quando(7, 0))
    matinal.entregar(z, TEL_A, "Retorno mensal", "🗓️ *Retorno mensal*\nB", quando(7, 1))
    chamadas = []
    original = z.chamar

    def falha_primeira(f, **a):
        if f == "enviar_mensagem" and a["texto"].startswith("☀️"):
            chamadas.append(1)
            raise RuntimeError("caiu")
        return original(f, **a)
    z.chamar = falha_primeira
    matinal.juntar(z, quando(8, 10))
    assert chamadas and [t for _, t in z.enviadas] == ["📌 *Controladoria*\nA", "🗓️ *Retorno mensal*\nB"]


def teste_fim_do_dia():
    novo()
    z = ZaiaFalsa()
    assert matinal.entregar(z, TEL_A, "Controladoria", "📌 *Controladoria · pendências — 04/12*\npub parada", quando(15, 0)) == "agendado"
    assert matinal.entregar(z, TEL_A, "Pendências", "📋 *Pendências*\nitem 1", quando(17, 30)) == "agendado"
    assert matinal.entregar(z, TEL_A, "Cronômetro", "⏱️ *Cronômetro*\nsem tempo", quando(18, 0)) == "agendado"
    assert matinal.entregar(z, TEL_A, "Pendências", "de novo", quando(17, 50)) == "ja"
    assert all(a["scheduledAt"].startswith("2026-12-04T18:15") for a in z.ag), z.ag
    assert all(a["mensagens"][0]["texto"].startswith("🌇 TARDE · ") for a in z.ag)
    matinal.juntar(z, quando(8, 10))   # de manhã não pega as partes da tarde
    assert not z.enviadas and all(a["status"] == "PENDING" for a in z.ag)
    matinal.juntar(z, quando(18, 10))
    assert len(z.enviadas) == 1 and all(a["status"] == "CANCELLED" for a in z.ag)
    _, texto = z.enviadas[0]
    assert texto.startswith("🌇 *Seu fim de dia · sex, 04/12*"), texto
    assert "_Pendências · Controladoria · Cronômetro_" in texto, texto
    assert "🌇 TARDE" not in texto
    # leitura: cada seção volta a ser mensagem própria (controladoria acha "já enviado")
    msgs = [{"id": "m", "sender": "AI", "createdAt": "2026-12-04T21:10:00Z", "content": "*Annie*:\n" + texto}]
    assert [m["content"].splitlines()[0] for m in matinal.expandir(msgs)][1] == "📌 *Controladoria · pendências — 04/12*"
    solta = {"sender": "AI", "createdAt": "x", "content": "*Annie*:\n🌇 TARDE · Cronômetro\n⏱️ *Cronômetro*\nx"}
    assert matinal.expandir([solta])[0]["content"].startswith("⏱️")
    assert secretaria.sem_assinatura(solta["content"]).startswith("⏱️")


def teste_entre_janelas_manda_na_hora():
    novo()
    z = ZaiaFalsa()
    assert matinal.entregar(z, TEL_A, "Controladoria", "x", quando(11, 0)) == "enviado"
    assert matinal.entregar(z, TEL_A, "Controladoria", "x", quando(18, 20)) == "enviado"
    assert len(z.enviadas) == 2 and not z.ag


def teste_relatorio_lucas_no_fim_do_dia():
    novo()
    z = ZaiaFalsa()
    rel = ("📋 *PENDÊNCIAS DR. LUCAS — 04/12/2026 — 17:30*" + chr(10) + "Total: 1" + chr(10) + chr(10)
           + "*1) Fulano Teste* — 📞 5500000000077" + chr(10) + "✍️ Sugestão: \"Olá, Fulano!\"")
    matinal.entregar(z, TEL_A, "Pendências", rel, quando(17, 31))
    matinal.entregar(z, TEL_A, "Controladoria", "📌 *Controladoria · pendências*" + chr(10) + "x", quando(15, 0))
    matinal.juntar(z, quando(18, 11))
    _, texto = z.enviadas[0]
    msgs = matinal.expandir([{"id": "m", "sender": "AI", "createdAt": "2026-12-04T21:11:00Z",
                              "content": "*Annie*:" + chr(10) + texto}])
    _, itens = secretaria.relatorio_lucas(msgs, "2026-12-04T22:00:00Z")
    assert "1" in itens, itens


def teste_limite_do_whatsapp():
    partes = [{"id": str(i), "tel": TEL_A, "titulo": "Prazos", "parte": i, "quando": "", "texto": ("linha\n" * 300)}
              for i in range(3)]
    textos = matinal.montar(partes, datetime(2026, 12, 4).date())
    assert len(textos) >= 2 and all(len(t) <= matinal.LIMITE for t in textos)
    assert textos[0].startswith("☀️ *Sua manhã · sex, 04/12* (1/")


if __name__ == "__main__":
    n = 0
    for nome, f in list(globals().items()):
        if nome.startswith("teste_") and callable(f):
            f()
            n += 1
            print("ok", nome)
    print(f"{n} testes ok")
