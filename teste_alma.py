"""Teste da alma da Annie, com dados inventados (não acessa nenhum sistema nem a IA)."""
import json
from datetime import datetime, timedelta, timezone

import alma as a
import despachante as d

AGORA = datetime(2026, 11, 28, 23, 30, tzinfo=timezone.utc)  # 20h30 em Belém
TEL = "5571000000001"


def iso(minutos):
    return (AGORA - timedelta(minutes=minutos)).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def msg(i, sender, texto, minutos, nome=""):
    return {"id": f"m{i}", "sender": sender, "senderName": nome, "content": texto, "createdAt": iso(minutos)}


LEAD = [
    msg(1, "CONTACT", "Quero ir no escritório, tem tempo de espera? Meu CPF é 123.456.789-00", 300),
    msg(2, "AGENT", "*Annie*:\nVou pedir para a equipe verificar o tempo de espera e te chamar por aqui.", 299),
    msg(3, "USER", "*Thalyta*:\nNão tem fila: o atendimento presencial é com hora marcada, de segunda a quinta.", 200,
        "Thalyta"),
]


class Bloco:
    type = "text"

    def __init__(self, t):
        self.text = t


class Resp:
    stop_reason = "end_turn"

    def __init__(self, t):
        self.content = [Bloco(t)]


class IA:
    def __init__(self, sugestoes):
        self.sugestoes, self.pedidos = sugestoes, []
        self.messages = self

    def create(self, **k):
        self.pedidos.append(k)
        return Resp(json.dumps({"sugestoes": self.sugestoes}))


class Z:
    def __init__(self, privado=(), lead=LEAD):
        self.privado, self.lead, self.env, self.faqs = list(privado), lead, [], []

    def chamar(self, f, **k):
        if f == "listar_conversas":
            return {"atendimentos": [
                {"phone": d.DANIELLE["tel"], "conversa": {"id": "interna"}},
                {"phone": TEL, "conversa": {"id": "c1"}}]}
        if f == "ler_conversa":
            assert k["conversaId"] == "c1", "conversa de advogado não pode ser lida pela alma"
            return {"messages": self.lead}
        if f == "buscar_conversa_por_telefone":
            return {"conversa": {"id": "lucas"}}
        if f == "criar_faq":
            self.faqs.append(k)
            return {"id": "claude-faq-99"}
        if f == "enviar_mensagem":
            self.env.append(k)
            self.privado.append({"id": f"e{len(self.env)}", "sender": "USER", "senderName": "Automação",
                                 "content": k["texto"], "createdAt": iso(0)})
            return {}
        raise AssertionError(f)


class Conv:
    def __init__(self, z):
        self.z = z

    def de(self, tel):
        assert tel == d.LUCAS["tel"]
        return {"id": "lucas"}, self.z.privado


SUG = [{"situacao": "Quando perguntarem se o presencial tem tempo de espera",
        "resposta": "Não tem fila: o presencial é com hora marcada.", "motivo": "A Annie adiou; a equipe respondeu.",
        "envolve_valor": False},
       {"situacao": "Quando perguntarem o preço da consulta", "resposta": "Explicar conforme a equipe.",
        "motivo": "teste", "envolve_valor": True}]


def limpar():
    a._estado.update({"feito": None, "comandos": set()})


def teste_envia_sugestoes_e_mascara():
    limpar()
    z, ia, cont = Z(), IA(SUG), {}
    a.rodada(z, Conv(z), AGORA, cont, d, cliente=ia)
    assert cont["alma_conversas"] == 1 and cont["alma_sugestoes"] == 2
    enviado = z.env[0]
    assert enviado["numero"] == d.LUCAS["tel"] and a.MARCA in enviado["texto"]
    assert "*1.* Quando:" in enviado["texto"] and "Provimento 205" in enviado["texto"]
    corpo = ia.pedidos[0]["messages"][0]["content"]
    assert "123.456.789-00" not in corpo and "[CPF]" in corpo
    assert "Equipe: Não tem fila" in corpo and "Annie: Vou pedir" in corpo
    # segunda rodada no mesmo dia: não manda de novo
    a.rodada(z, Conv(z), AGORA + timedelta(minutes=2), {}, d, cliente=ia)
    assert len(z.env) == 1 and len(ia.pedidos) == 1


def teste_aprende_cria_faq_uma_vez():
    limpar()
    z = Z()
    a.rodada(z, Conv(z), AGORA, {}, d, cliente=IA(SUG))
    z.privado.append(msg(50, "CONTACT", "Aprende 1", -1))
    limpar()
    a._estado["feito"] = AGORA.astimezone(a.BRT).date()
    cont = {}
    a.rodada(z, Conv(z), AGORA + timedelta(minutes=4), cont, d)
    assert len(z.faqs) == 1 and z.faqs[0]["pergunta"].startswith("Quando perguntarem se o presencial")
    assert z.faqs[0]["resposta"] == "Não tem fila: o presencial é com hora marcada."
    assert cont["aprendizados_aprovados"] == 1 and "virou regra" in z.env[-1]["texto"]
    a._estado["comandos"].clear()  # outro plantão: a marca na resposta impede repetir
    a.rodada(z, Conv(z), AGORA + timedelta(minutes=6), {}, d)
    assert len(z.faqs) == 1


def teste_sem_correcao_nao_chama_ia():
    limpar()
    lead = [LEAD[0], LEAD[1]]
    z, ia, cont = Z(lead=lead), IA(SUG), {}
    a.rodada(z, Conv(z), AGORA, cont, d, cliente=ia)
    assert not ia.pedidos and not z.env and cont["alma_conversas"] == 0


def teste_fora_do_horario_nao_le_conversas():
    limpar()
    z, ia = Z(), IA(SUG)
    a.rodada(z, Conv(z), AGORA - timedelta(hours=5), {}, d, cliente=ia)  # 15h30 em Belém
    assert not ia.pedidos and not z.env


def teste_porteiro_nao_acorda_ia():
    import porteiro
    assert porteiro.resolvido_pelo_codigo("APRENDE 1 3", "lucas")
    assert porteiro.resolvido_pelo_codigo("aprende 2", "lucas")


if __name__ == "__main__":
    import os
    os.environ.setdefault("ANTHROPIC_API_KEY", "teste")
    for nome, f in list(globals().items()):
        if nome.startswith("teste_"):
            f()
            print("ok", nome)
