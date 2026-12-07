"""Testes do vigia da Annie repetindo o passo (dados inventados; padrões vistos em 21/11, 23/11 e 24/11)."""
import os
import tempfile
from datetime import datetime, timezone

os.environ["ESTADO_DIR"] = tempfile.mkdtemp()
import annie_repete as ar
import despachante as d

d.DRY_RUN = False
AGORA = datetime(2026, 12, 3, 15, 30, tzinfo=timezone.utc)


def h(hhmm):
    return f"2026-12-03T{hhmm}:00.000Z"


def msg(quem, hhmm, texto, tipo="CHAT", nome=None):
    m = {"sender": quem, "createdAt": h(hhmm), "content": texto, "contentType": tipo}
    if nome:
        m["senderName"] = nome
    return m


DESC = ("Fulano Teste pergunta se a perícia já saiu. A equipe precisa verificar e retornar.\n\n"
        "Resumo do atendimento: (raciocínio interno da IA retirado)\n\nTom do cliente: CALMO\n\n"
        "Departamento: acompanhamento_de_clientes\nContato: Fulano Teste (5594900000001)")
DESC2 = DESC.replace("pergunta se a perícia já saiu", "encerrou as perguntas e agradeceu")


def tarefa(i, hhmm, desc=DESC, contato="claude-contato-1", titulo="Acompanhamento de cliente - Fulano", feita=None):
    return {"id": f"claude-tarefa-{i}", "title": titulo, "description": desc, "createdAt": h(hhmm),
            "completedAt": feita, "contatoId": contato, "assigneeId": "claude-usuario-1"}


# --- regras puras
for ok in ["ok", "Obrigado 🫱🏼‍🫲🏻", "Tá bom", "No momento não,, obrigada", "✅✅", "beleza, fico no aguardo", ""]:
    assert ar.e_fechamento(ok, d), ok
for nao in ["Ok, e quanto vou receber?", "obrigado, mandei o laudo agora", "Sim, fui demitido ontem"]:
    assert not ar.e_fechamento(nao, d), nao
print("OK — agradecimento e confirmação contam como fechamento; pergunta ou fato novo não")

PASSO_FINAL = "*Annie*:\nVou informar a Dra. Ciclana sobre o seu pedido e, assim que possível, ela entra em contato."
conv = [msg("CONTACT", "14:00", "Bom dia, saiu a perícia?"),
        msg("AGENT", "14:01", PASSO_FINAL),
        msg("CONTACT", "14:10", "Ok obrigado"),
        msg("AGENT", "14:11", "*Annie*:\nDe nada! Qualquer coisa estou por aqui.")]
t1, t2 = tarefa(1, "14:02"), tarefa(2, "14:12", DESC2)
assert ar.pares_de_tarefas([t1, t2], AGORA, d) == [(t2, t1)]
assert ar.tarefa_repetida(t2, t1, conv, d)
# fato novo no meio: não é repetição
assert not ar.tarefa_repetida(t2, t1, conv[:2] + [msg("CONTACT", "14:10", "A empresa me chamou para voltar amanhã")], d)
# alguém da equipe escreveu no meio: não é repetição
assert not ar.tarefa_repetida(t2, t1, conv + [msg("USER", "14:09", "*Dra Ciclana*:\nAinda não saiu", nome="Ciclana")], d)
# áudio no meio (transcrição): conservador, não é repetição
assert not ar.tarefa_repetida(t2, t1, conv[:2] + [msg("CONTACT", "14:10", "ok", "PTT")], d)
# sem a conversa: só se a tarefa não traz nada novo
assert ar.tarefa_repetida(tarefa(3, "14:12"), t1, None, d)
# mais de 45 min, tarefa velha, tarefa da plataforma, tarefa feita à mão: fora
assert ar.pares_de_tarefas([t1, tarefa(4, "14:50")], AGORA, d) == []
assert ar.pares_de_tarefas([tarefa(5, "10:00"), tarefa(6, "10:10")], AGORA, d) == []
assert ar.pares_de_tarefas([t1, tarefa(7, "14:12", titulo="IA optou por não responder: revisar a conversa")], AGORA, d) == []
assert ar.pares_de_tarefas([t1, tarefa(8, "14:12", desc="Ligar para o fórum")], AGORA, d) == []
print("OK — tarefa reaberta depois de um \"ok\" é repetida; fato novo, equipe no meio ou janela longa não")

rep = [msg("CONTACT", "15:00", "Quando sai o dinheiro?"),
       msg("AGENT", "15:01", "*Annie*:\nSobre os valores do processo, essa é uma informação que depende da análise da Dra. Ciclana."),
       msg("CONTACT", "15:05", "ok"),
       msg("AGENT", "15:06", "*Annie*:\nSobre os valores do processo, essa informação depende da análise da Dra. Ciclana.")]
assert ar.mensagem_repetida(rep, AGORA, d) is rep[3]
# o contato perguntou a mesma coisa de novo: responder igual não é defeito
igual = rep[:2] + [msg("CONTACT", "15:05", "Quando sai o dinheiro?"), rep[3]]
assert ar.mensagem_repetida(igual, AGORA, d) is None
# equipe no meio, mensagens diferentes ou curtas: nada
assert ar.mensagem_repetida(rep[:2] + [msg("USER", "15:03", "*Dr. Beltrano*:\nJá vejo", nome="Beltrano")] + rep[3:], AGORA, d) is None
assert ar.mensagem_repetida([msg("AGENT", "15:01", "*Annie*:\nUma hora antes eu te mando um lembrete."),
                             msg("AGENT", "15:02", "*Annie*:\nUma hora antes eu te mando um lembrete.")], AGORA, d) is None
assert ar.mensagem_repetida([rep[1], msg("AGENT", "15:06", "*Annie*:\nO senhor pode me enviar o documento que a empresa entregou?")], AGORA, d) is None
print("OK — mesma mensagem da Annie duas vezes em minutos é repetição; resposta igual a pergunta repetida não")

pend = [{"id": "ag-1", "contactId": "claude-contato-1", "scheduledAt": h("16:00"), "kind": "MESSAGE",
         "mensagens": [{"tipo": "texto", "texto": "Olá, Fulano! Passando para lembrar do seu atendimento de amanhã às 10h30."}]},
        {"id": "ag-2", "contactId": "claude-contato-1", "scheduledAt": h("16:05"), "kind": "MESSAGE",
         "content": "Olá, Fulano! Passando para lembrar do seu atendimento de amanhã às 10h30."},
        {"id": "ag-3", "contactId": "claude-contato-2", "scheduledAt": h("16:05"), "kind": "MESSAGE",
         "content": "Olá, Sicrano! Passando para lembrar do seu atendimento de amanhã às 10h30."},
        {"id": "ag-4", "contactId": "claude-contato-2", "scheduledAt": h("17:00"), "kind": "MESSAGE",
         "content": "Bom dia! Hoje às 10h30 é o seu atendimento, o link segue abaixo para a videochamada."},
        {"id": "ag-5", "contactId": "claude-contato-3", "scheduledAt": h("17:00"), "kind": "MESSAGE",
         "content": "Oi, Beltrana! A Dra. Ciclana analisou o seu caso e pode te atender por videochamada amanhã."}]
saiu = {"claude-contato-3": [msg("USER", "11:00", "*Annie*:\nOi, Beltrana! A Dra. Ciclana analisou o seu caso e pode te atender por videochamada amanhã.", nome="Automação")]}
canc = ar.agendamentos_repetidos(pend, saiu, AGORA, d)
assert [p["id"] for p, _ in canc] == ["ag-2", "ag-5"], canc
print("OK — agendada igual a outra do mesmo contato, ou igual a uma que já saiu, é cancelada; a primeira fica")


# --- rodada completa com Za.Ia de mentira
class Z:
    def __init__(s, etiquetas=()):
        s.env, s.etiquetas = [], list(etiquetas)

    def chamar(s, f, **a):
        s.env.append((f, a))
        if f == "buscar_contatos":
            return {"contatos": [{"id": "claude-contato-1", "phone": "5594900000001",
                                  "labels": [{"id": e} for e in s.etiquetas]}]}
        if f == "listar_conversas":
            return {"atendimentos": []}
        return {}


class Conv:
    def __init__(s, msgs):
        s.msgs, s.lidas = msgs, 0

    def de(s, tel):
        s.lidas += 1
        return ({"id": "claude-conversa-1"}, s.msgs)


logs = []
d.log = logs.append
z, cont = Z(), {}
tarefas = [tarefa(1, "14:02"), tarefa(2, "14:12", DESC2)]
ar.rodada(z, Conv(conv), tarefas, [], AGORA, cont, d)
f = [x for x, _ in z.env]
assert ("completar_tarefa", {"tarefaId": "claude-tarefa-2"}) in z.env, z.env
assert ("adicionar_etiqueta_contato", {"contatoId": "claude-contato-1", "etiquetaId": "claude-etiqueta-3"}) in z.env
aviso = [a["texto"] for x, a in z.env if x == "enviar_mensagem_grupo"]
assert len(aviso) == 1 and "final 0001" in aviso[0] and "5594900000001" not in aviso[0] and "pausada" in aviso[0], aviso
assert "enviar_mensagem" not in f and "agendar_mensagem" not in f, "o vigia nunca fala com o contato"
assert tarefas[1]["completedAt"] and cont["annie_repete"] == 1
assert not any("Fulano" in l or "5594" in l for l in logs), logs
est = ar.ler_estado()
assert list(est["pausas"]) == ["claude-contato-1"] and "Fulano" not in str(est), est
print("OK — rodada: conclui a repetida, pausa a IA, um aviso curto no grupo, nada ao contato, nada de nome no log")

# nova rodada logo depois: respeita o intervalo; depois dele, nada de novo e a pausa continua
z2 = Z()
ar.rodada(z2, Conv(conv), tarefas, [], AGORA, {}, d)
assert z2.env == []
ar._estado["ultima"] = None
ar.rodada(z2, Conv(conv), tarefas, [], AGORA.replace(minute=40), {}, d)
assert not any(x in ("enviar_mensagem_grupo", "completar_tarefa", "remover_etiqueta_contato") for x, _ in z2.env), z2.env
# passadas 4 h, tira a etiqueta que ele mesmo pôs
ar._estado["ultima"] = None
z3 = Z()
ar.rodada(z3, Conv(conv), tarefas, [], AGORA.replace(hour=20), {}, d)
assert ("remover_etiqueta_contato", {"contatoId": "claude-contato-1", "etiquetaId": "claude-etiqueta-3"}) in z3.env
assert ar.ler_estado()["pausas"] == {}
print("OK — pausa de 4 h e depois a IA volta; a etiqueta só sai se foi o vigia que pôs")

# contato já com a IA desligada pelo fechador: não mexe na etiqueta
ar._estado["ultima"] = None
z4 = Z(etiquetas=["claude-etiqueta-17"])
ar.rodada(z4, Conv(conv), [tarefa(11, "14:02"), tarefa(12, "14:12", DESC2)], [], AGORA, {}, d)
assert not any(x in ("adicionar_etiqueta_contato", "remover_etiqueta_contato") for x, _ in z4.env), z4.env
assert ("completar_tarefa", {"tarefaId": "claude-tarefa-12"}) in z4.env
ar._estado["ultima"] = None
ar.rodada(z4, Conv(conv), [], [], AGORA.replace(hour=23), {}, d)
assert not any(x == "remover_etiqueta_contato" for x, _ in z4.env)

# simulação não grava nada; ANNIE_REPETE=0 desliga
ar._estado["ultima"] = None
d.DRY_RUN = True
z5 = Z()
ar.rodada(z5, Conv(conv), [tarefa(21, "14:02"), tarefa(22, "14:12", DESC2)], pend, AGORA, {}, d)
assert not any(x in ("completar_tarefa", "adicionar_etiqueta_contato", "cancelar_agendamento", "enviar_mensagem_grupo",
                     "atualizar_tarefa") for x, _ in z5.env), z5.env
d.DRY_RUN = False
os.environ["ANNIE_REPETE"] = "0"
ar._estado["ultima"] = None
z6 = Z()
ar.rodada(z6, Conv(conv), [tarefa(31, "14:02"), tarefa(32, "14:12", DESC2)], pend, AGORA, {}, d)
assert z6.env == []
del os.environ["ANNIE_REPETE"]
print("OK — fechador não é mexido; simulação não grava; ANNIE_REPETE=0 desliga")

# reserva do GitHub (sem estado guardado): conclui a repetida e avisa, mas não pausa a IA
_dir = os.environ.pop("ESTADO_DIR")
os.environ.pop("PLANTAO_LOCAL", None)
ar._estado["ultima"] = None
z7 = Z()
ar.rodada(z7, Conv(conv), [tarefa(41, "14:02"), tarefa(42, "14:12", DESC2)], [], AGORA, {}, d)
assert ("completar_tarefa", {"tarefaId": "claude-tarefa-42"}) in z7.env
assert not any(x == "adicionar_etiqueta_contato" for x, _ in z7.env), z7.env
assert all("pausada" not in a["texto"] for x, a in z7.env if x == "enviar_mensagem_grupo")
os.environ["ESTADO_DIR"] = _dir
print("OK — na reserva do GitHub não pausa (a etiqueta não sairia sozinha)")

# --- 07/12 (Heloíse): o contato perguntou no meio, a Annie respondeu e retomou a pergunta pendente: não é defeito
PERG = "*Annie*:\nAntes de chegar até nós, vocês tentaram resolver isso de alguma forma? Falaram com ela, registraram reclamação no Procon ou enviaram alguma notificação? Como foi a resposta?"
ret = [msg("AGENT", "15:10", PERG), msg("CONTACT", "15:11", "posso mandar áudio?"),
       msg("AGENT", "15:12", "*Annie*:\nPode mandar áudio, sim, como for mais confortável para você."),
       msg("AGENT", "15:12", PERG.replace("Antes", "E me conta: antes"))]
assert ar.mensagem_repetida(ret, AGORA, d) is None
# sem a resposta à parte (a Annie só repetiu), continua sendo defeito
assert ar.mensagem_repetida([ret[0], ret[1], ret[3]], AGORA, d) is ret[3]
# sem pergunta do contato no meio, continua sendo defeito
assert ar.mensagem_repetida([ret[0], ret[2], ret[3]], AGORA, d) is ret[3]
print("OK — retomar a pergunta depois de responder a dúvida do contato não pausa a IA")


# --- 07/12: a pausa não segurou (a Za.Ia respondeu depois da etiqueta): avisa uma vez, diz se a etiqueta saiu
class ZP(Z):
    def __init__(s, etiquetas=(), execs=()):
        super().__init__(etiquetas)
        s.execs = list(execs)

    def chamar(s, f, **a):
        if f == "listar_conversas":
            s.env.append((f, a))
            return {"atendimentos": [{"conversa": {"id": "claude-conversa-1", "status": "ASSIGNED"},
                                      "phone": "5594900000001", "lastMessageAt": h("15:29"),
                                      "contact": {"id": "claude-contato-1", "name": "Fulano"}}]}
        if f == "listar_atendimentos_ia":
            s.env.append((f, a))
            return {"atendimentos": [{"data": x} for x in s.execs if x >= a["periodo"]["inicio"]]}
        return super().chamar(f, **a)


def pausa_em(hhmm):
    e = ar.ler_estado()
    e["pausas"] = {"claude-contato-1": (datetime.fromisoformat(h(hhmm).replace("Z", "+00:00")) + ar.PAUSA).isoformat()}
    e["avisos"] = {}
    ar.gravar_estado(e, AGORA)


pausa_em("15:00")
ar._estado.update(ultima=None, visto={})
zp = ZP(etiquetas=[], execs=[h("15:00"), h("15:05"), h("15:12")])  # a das 15:00 já estava saindo
cont = {}
ar.rodada(zp, Conv([]), [], [], AGORA, cont, d)
av = [a["texto"] for x, a in zp.env if x == "enviar_mensagem_grupo"]
assert len(av) == 1 and "não segurou" in av[0] and "2 vez(es)" in av[0] and "saiu do contato" in av[0], av
assert not any(x == "adicionar_etiqueta_contato" for x, _ in zp.env), "não põe a etiqueta de volta sozinho"
assert ar.ler_estado()["pausas"] == {} and cont["annie_repete"] == 1
# etiqueta no contato e a Za.Ia respondendo assim mesmo: avisa e a pausa continua (sai sozinha depois das 4 h)
pausa_em("15:00")
ar._estado.update(ultima=None, visto={})
zp2 = ZP(etiquetas=["claude-etiqueta-3"], execs=[h("15:20")])
ar.rodada(zp2, Conv([]), [], [], AGORA, {}, d)
av = [a["texto"] for x, a in zp2.env if x == "enviar_mensagem_grupo"]
assert len(av) == 1 and "está no contato" in av[0], av
assert list(ar.ler_estado()["pausas"]) == ["claude-contato-1"]
# na volta seguinte, mesmo com mensagem nova, não avisa de novo
ar._estado.update(ultima=None, visto={})
zp3 = ZP(etiquetas=["claude-etiqueta-3"], execs=[h("15:20"), h("15:25")])
ar.rodada(zp3, Conv([]), [], [], AGORA, {}, d)
assert not any(x == "enviar_mensagem_grupo" for x, _ in zp3.env), zp3.env
# pausa que segurou: nada a dizer
pausa_em("15:00")
ar._estado.update(ultima=None, visto={})
zp4 = ZP(etiquetas=["claude-etiqueta-3"], execs=[h("14:58")])
ar.rodada(zp4, Conv([]), [], [], AGORA, {}, d)
assert not any(x == "enviar_mensagem_grupo" for x, _ in zp4.env), zp4.env
assert not any("Fulano" in l or "5594" in l for l in logs), logs
print("OK — pausa furada: um aviso só, diz se a etiqueta saiu, não repõe a etiqueta, pausa que segurou fica quieta")
