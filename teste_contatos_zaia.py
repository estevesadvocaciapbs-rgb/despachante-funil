"""Testes da rodada de contatos da Za.Ia (contatos_zaia.py), com nomes e telefones inventados.
Rodar: python teste_contatos_zaia.py"""
import os
import tempfile
from datetime import datetime, timedelta, timezone

os.environ["ESTADO_DIR"] = tempfile.mkdtemp()
import contatos_zaia as cz  # noqa: E402

BRT = cz.BRT
AGORA = datetime(2026, 12, 1, 14, 0, tzinfo=BRT).astimezone(timezone.utc)


def msg(sender, texto, minutos_atras, tipo="CHAT", nome=None):
    m = {"sender": sender, "content": texto, "contentType": tipo,
         "createdAt": (AGORA - timedelta(minutes=minutos_atras)).strftime("%Y-%m-%dT%H:%M:%S.000Z")}
    if nome:
        m["senderName"] = nome
    return m


class ZaiaFalsa:
    def __init__(self, conversas, grupo=None, etiquetas=None):
        self.conversas, self.grupo, self.etiquetas, self.enviados = conversas, grupo or [], etiquetas or {}, []

    def chamar(self, ferramenta, **a):
        if ferramenta == "listar_conversas":
            itens = [] if a.get("offset") else [c["item"] for c in self.conversas]
            return {"atendimentos": itens, "total": len(itens)}
        if ferramenta in ("ler_conversa", "exportar_conversa"):
            c = next(c for c in self.conversas if c["item"]["conversa"]["id"] == a["conversaId"])
            if ferramenta == "ler_conversa" and c.get("longa"):
                raise RuntimeError("Za.Ia ler_conversa: resposta vazia")
            if c.get("quebrada"):
                raise RuntimeError("Za.Ia: erro interno")
            return {"messages": c["msgs"]}
        if ferramenta == "ler_grupo":
            return {"mensagens": self.grupo}
        if ferramenta == "buscar_contatos":
            return {"contatos": [{"phone": a["query"], "labels": [{"name": n} for n in self.etiquetas.get(a["query"], [])]}]}
        if ferramenta == "enviar_mensagem_grupo":
            self.enviados.append(a)
            return {"ok": True}
        raise AssertionError(ferramenta)


def conversa(n, nome, tel, msgs, criada_dias=3):
    return {"item": {"phone": tel, "name": nome, "contact": {"id": f"c{n}", "name": nome, "phone": tel},
                     "conversa": {"id": f"conv-{n}", "createdAt": (AGORA - timedelta(days=criada_dias)).isoformat()}},
            "msgs": msgs}


# o que deseja: resumo da Annie primeiro
d, annie = cz.o_que_deseja([msg("CONTACT", "Nao", 5)], [
    msg("CONTACT", "Nao", 5),
    msg("AGENT", "*Annie*:\nDeixa eu organizar o que o senhor me contou, Ciro: o pedido é para a renovação do alvará "
                 "2027 da empresa Alfa, filial 0001-23, em Marabá. Está certo?", 3)])
assert annie and d.startswith("quer a renovação do alvará 2027 da empresa Alfa"), d
assert "Está certo" not in d

# palavras-chave (com o trecho da mensagem, sem o cumprimento do começo)
d = cz.o_que_deseja([msg("CONTACT", "Boa tarde, alguma novidade do meu processo?", 10)], [])[0]
assert d == 'pergunta pelo andamento do processo, disse "alguma novidade do meu processo?"', d
assert cz.o_que_deseja([msg("CONTACT", "remarcar", 10)], [])[0].startswith("quer remarcar ou cancelar a reunião")
assert cz.o_que_deseja([msg("CONTACT", "Oi, boa tarde Dra!", 10)], [])[0] ==     "mandou só um cumprimento, ainda não disse o assunto"
assert cz.o_que_deseja([msg("CONTACT", "Tá bom", 10)], [])[0] == "mandou só um cumprimento, ainda não disse o assunto"
assert cz.o_que_deseja([msg("CONTACT", "Não estou conseguindo acessar a sala", 10)], [])[0].startswith(
    "não consegue entrar na reunião online")
assert cz.o_que_deseja([msg("CONTACT", "", 10, "PTT"), msg("CONTACT", "", 9, "PTT")], [])[0] == "mandou 2 áudio(s)"
assert cz.o_que_deseja([msg("CONTACT", "", 10, "IMAGE")], [])[0] == "mandou 1 arquivo(s)"

# áudio vem transcrito e conta como fala (caso de 30/11: 8 áudios sobre o acerto viraram "só cumprimentou")
d = cz.o_que_deseja([msg("CONTACT", "Oi", 12),
                     msg("CONTACT", "Esse papel do acerto, você dá uma olhada para mim se tá correto", 10, "PTT"),
                     msg("CONTACT", "Declaração de quitação trabalhista", 9, "IMAGE")], [])[0]
assert d.startswith("mandou documento para a advogada analisar, disse \"Esse papel do acerto"), d

# trecho: sem telefone, CPF, e-mail nem travessão; dado sensível não vai
d = cz.o_que_deseja([msg("CONTACT", "Meu vizinho fez uma obra — e derrubou meu muro, liga 94 99999-1234 ou x@y.com", 5)], [])[0]
assert "99999" not in d and "x@y.com" not in d and "—" not in d and d.startswith("escreveu"), d
assert "detalhes na Za.Ia" in cz.o_que_deseja([msg("CONTACT", "Tenho depressão e o médico deu laudo, quero saber", 5)], [])[0]
assert "detalhes na Za.Ia" in cz.o_que_deseja([], [msg("AGENT", "o pedido é revisar o benefício negado por câncer.", 1)])[0]

# área: nome do contato vale antes das mensagens
assert cz.area("Rogério Vaqueiro Trabalhista", "", "falou do banco") == "Trabalhista"
assert cz.area("Ana", "", "o INSS negou meu auxílio") == "Previdenciário"
assert cz.area("Ana", "", "oi") is None

# tipo
assert cz.tipo("5511", ["Cliente"], set(), {}, AGORA) == "cliente"
assert cz.tipo("5511", [], {"5511"}, {}, AGORA) == "cliente"
assert cz.tipo("5511", ["Reclamada"], {"5511"}, {}, AGORA) == "parte contrária"
assert cz.tipo("5511", [], set(), {"createdAt": "2026-11-20T10:00:00.000Z"}, AGORA) == "lead"
assert cz.tipo("5511", [], set(), {"createdAt": "2026-05-20T10:00:00.000Z"}, AGORA) == "contato antigo"

# situação
assert cz.situacao([msg("CONTACT", "oi", 30)], False, AGORA) == "sem resposta há 30 min"
assert cz.situacao([msg("CONTACT", "oi", 30), msg("USER", "*Thalyta*:\nOlá!", 20, nome="Thalyta")], False, AGORA) == \
    "respondido por Thalyta"
assert cz.situacao([msg("CONTACT", "oi", 30), msg("AGENT", "*Annie*:\nOi", 29)], True, AGORA) == "briefing já no grupo"

# responsável: nome salvo, etiqueta, tarefa, advogado que escreveu, advogado citado pela Annie, área
D = cz.despachante
R = lambda nome="Ana", et=(), tipo="cliente", tarefas=(), msgs=(), area=None: cz.responsavel(
    nome, list(et), tipo, "c9", list(tarefas), list(msgs), area, AGORA)
assert R("Wellington Cliente Fernanda") == (D.FERNANDA, False)
assert R("Pedro Lucas", tipo="lead") == (None, False)  # lead com Lucas no nome não é do Dr. Lucas
assert R(et=["PENDÊNCIA LUCAS"]) == (D.LUCAS, False)
assert R(tarefas=[{"contatoId": "c9", "assigneeId": "claude-usuario-4", "title": "Ligar"}])[0]["curto"] == "Thalyta"
assert R(msgs=[msg("USER", "*Dra. Danielle Esteves*:\nOi", 600), msg("USER", "*Thalyta*:\nOi", 60)]) ==     (D.DANIELLE, False)  # a Thalyta respondeu por último, mas a advogada do caso é a Dra. Danielle
assert R(msgs=[msg("AGENT", "*Annie*:\nSou a Annie, do escritório Danielle Esteves Firma de Advogados", 5)],
         area="Tributário") == (D.LUCAS, True)  # o nome do escritório não é pista
assert R(msgs=[msg("USER", "*Annie*:\nO Dr. Lucas analisou o seu caso", 5, nome="Automação")]) == (D.LUCAS, False)
assert R() == (None, False)

# horário: dias úteis, 8h às 20h
assert cz.no_horario(datetime(2026, 12, 1, 8, 0, tzinfo=BRT))
assert cz.no_horario(datetime(2026, 12, 1, 20, 0, tzinfo=BRT))
assert not cz.no_horario(datetime(2026, 12, 1, 21, 0, tzinfo=BRT))
assert not cz.no_horario(datetime(2026, 12, 5, 10, 0, tzinfo=BRT))  # sábado

# janela: estado guardado; sem estado = 2 h; nunca mais que 72 h
assert cz.inicio_da_janela({}, AGORA) == AGORA - timedelta(hours=2)
cz.gravar_estado(AGORA - timedelta(hours=3))
assert cz.inicio_da_janela(cz.ler_estado(), AGORA) == AGORA - timedelta(hours=3)
assert cz.inicio_da_janela({"ate": "2026-11-01T00:00:00.000Z"}, AGORA) == AGORA - timedelta(hours=72)

# rodada completa: equipe fora, conversa só com Annie fora, um envio único, telefone só com 4 dígitos
equipe = cz.despachante.LUCAS["tel"]
zaia = ZaiaFalsa([
    conversa(1, "Ciro Lead", "5594911112222", [msg("CONTACT", "Fui demitido e não recebi a rescisão", 50),
                                                msg("AGENT", "*Annie*:\nEntendi", 49)]),
    conversa(2, "Bia Cliente ㅤ", "5594933334444", [msg("CONTACT", "Alguma novidade do meu processo?", 70)], 200),
    conversa(3, "Dr. Lucas", equipe, [msg("CONTACT", "teste", 10)]),
    conversa(4, "Só Annie", "5594955556666", [msg("AGENT", "*Annie*:\nLembrete", 10)]),
    conversa(5, "Antigo", "5594977778888", [msg("CONTACT", "oi", 200)]),  # antes da janela
], grupo=[{"sender": "AGENT", "content": "Contato - *Ciro Lead* (5594911112222)\nNOVA OPORTUNIDADE",
           "createdAt": (AGORA - timedelta(minutes=40)).strftime("%Y-%m-%dT%H:%M:%S.000Z")}],
   etiquetas={"5594933334444": ["Cliente"]})
texto = cz.rodada(zaia, AGORA, AGORA - timedelta(hours=2), clientes=set(), tarefas=[])
assert len(zaia.enviados) == 1 and zaia.enviados[0]["grupoId"] == "claude-grupo-1"
assert "Ciro Lead*, lead de Trabalhista (final 2222)" in texto and "Briefing já no grupo" in texto, texto
assert ('Bia Cliente*, cliente (final 4444). Pergunta pelo andamento do processo, disse "Alguma novidade do meu '
        'processo?". Sem resposta há 1 h 10 min' in texto), texto
assert "*Para Dra. Danielle Esteves* (1)" in texto and "Indicado pela área" in texto, texto  # Ciro, pela área
assert "*Para definir quem responde* (1)" in texto, texto  # Bia, sem pista
assert "5594911112222" not in texto and "Dr. Lucas*" not in texto and "Só Annie" not in texto and "Antigo" not in texto
assert texto.index("Ciro") < texto.index("Bia")  # leads primeiro
assert "entre 12h e 14h" in texto and "—" not in texto, texto

# nada novo: não envia
zaia = ZaiaFalsa([conversa(4, "Só Annie", "5594955556666", [msg("AGENT", "*Annie*:\nLembrete", 10)])])
assert cz.rodada(zaia, AGORA, AGORA - timedelta(hours=2), clientes=set(), tarefas=[]) is None and not zaia.enviados

# conversa longa: ler_conversa volta "resposta vazia" e a exportação traz; se nem ela ler, a pessoa aparece assim mesmo
longa = conversa(6, "Dora Longa", "5594922223333", [msg("CONTACT", "Alguma novidade do meu processo?", 30)])
longa["longa"] = True
quebrada = conversa(7, "Edu Quebrado", "5594944445555", [])
quebrada["quebrada"] = True
quebrada["item"]["lastMessageAt"] = (AGORA - timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
zaia = ZaiaFalsa([longa, quebrada])
texto = cz.rodada(zaia, AGORA, AGORA - timedelta(hours=2), clientes=set(), tarefas=[])
assert "Dora Longa*" in texto and "andamento do processo" in texto, texto
assert "Edu Quebrado*, contato (final 5555). O robô não conseguiu ler a conversa. Conferir na Za.Ia." in texto, texto

# 07/12 (Heloíse): festa cancelada não é reunião cancelada; a pergunta do fechador sobre o INSS não faz o caso virar
# previdenciário; trecho que some no limpar (só número) não vira Escreveu ""
_d = cz.o_que_deseja([msg("CONTACT", "ela falou que a festa vai ser cancelada e que não vai ter estorno", 10)], [])[0]
assert "remarcar" not in _d, _d
assert cz.o_que_deseja([msg("CONTACT", "preciso cancelar a reunião de amanhã", 10)], [])[0].startswith("quer remarcar")
assert cz.area("heloíse", "", "a festa de formatura vai ser cancelada", "Você tem o extrato do banco ou do INSS?") ==     "Cível e Consumidor"
_d = cz.o_que_deseja([msg("CONTACT", "94 99999-1234", 10)], [])[0]
assert '""' not in _d, _d
print("ok — festa cancelada não é reunião; a fala da pessoa decide a área; nada de Escreveu vazio")

print("ok — contatos da Za.Ia")
