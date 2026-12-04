"""Teste: reunião presencial não recebe link de videochamada (caso Heldda, 04/12/2026). Dados inventados; não acessa nada."""
import os
from datetime import datetime, timezone

os.environ.setdefault("TELEFONES_EQUIPE", "5594992048054,5594991742534,5524992432455")
import despachante as d
import reuniao_sem_link as r
import agenda_google

UTC = timezone.utc
AGORA = datetime(2026, 12, 4, 20, 0, tzinfo=UTC)  # sexta, 17h em Belém
d.DRY_RUN = False
agenda_google.criar_reuniao = lambda *a, **k: {"link": "https://meet.google.com/aaa-bbbb-ccc"}
CLIENTE = "5594990000001"
ADV = d.DANIELLE["tel"]
LINK = "https://meet.google.com/ntn-tiqx-sqg"


def item(**kw):
    base = {"id": 901, "tipo": "ATENDIMENTO", "status": "A", "data": "2026-12-07", "data_cadastro": "2026-12-03",
            "hora_inicio": "14:30", "local": "", "descricao": "Coleta de informações.", "id_advogado": d.DANIELLE["id"],
            "id_advogado2": 0, "cliente": 77, "nome_cliente": "Fulana de Tal"}
    base.update(kw)
    return base


class EJ:
    def __init__(s, itens):
        s.env, s.itens = [], itens

    def chamar(s, f, **k):
        s.env.append((f, k))
        if f == "list_agenda":
            return {"data": s.itens}
        if f == "get_pessoa":
            return {"data": {"celular": "(94) 99000-0001"}}
        return {}


class Z:
    def __init__(s, cliente=(), advogado=(), pendentes=()):
        s.env, s.conv = [], {CLIENTE: list(cliente), ADV: list(advogado)}
        s.pend = list(pendentes)

    def chamar(s, f, **k):
        s.env.append((f, k))
        if f == "buscar_conversa_por_telefone":
            return {"conversa": {"id": k["telefone"], "contact": {"id": "c-" + k["telefone"], "name": "Fulana"}}}
        if f == "ler_conversa":
            return {"messages": s.conv.get(k["conversaId"], [])}
        if f == "listar_agendamentos":
            return {"agendamentos": s.pend}
        if f in ("ler_grupo",):
            return {"mensagens": []}
        if f == "buscar_contatos":
            return {"contatos": []}
        return {}


def rodar(itens, z, novo=True):
    if novo:
        r._estado.update(ultima=None, avisados=set(), conferidos=set(), perguntados=set())
    else:
        r._estado["ultima"] = None
    ej = EJ(itens)
    r.rodada(z, lambda: ej, d.Conversas(z), AGORA, {}, d)
    return ej


def msg(conteudo, quando, sender="USER"):
    return {"sender": sender, "content": conteudo, "createdAt": quando}


VINDA = msg("*Dr. Lucas*:\nOlá, Fulana! Confirmando sua vinda ao escritório na segunda-feira, 07/12, às 14:30, "
            "com a Dra. Danielle.", "2026-12-03T16:05:20.000Z")
LINK_ERRADO = msg(f"*Annie*:\nOlá, Fulana! Este é o link do seu atendimento com a Dra. Danielle Esteves, segunda-feira, "
                  f"07/12, às 14h30, por videochamada: {LINK} — é só clicar nele na hora marcada.", "2026-12-04T17:44:04.000Z")
envios = lambda z, f: [k for g, k in z.env if g == f]

# 1) Caso Heldda ANTES do erro: local vazio + conversa "vinda ao escritório" -> EasyJur vira presencial, nada de link
z = Z(cliente=[VINDA])
ej = rodar([item()], z)
assert [k["local"] for f, k in ej.env if f == "update_agenda"] == [r.LOCAL_PRESENCIAL]
assert not envios(z, "agendar_mensagem") and not envios(z, "enviar_mensagem")

# 2) Local vazio e conversa sem pista: pergunta ao advogado UMA vez, sem link
z = Z(cliente=[msg("Pode ser segunda", "2026-12-03T10:00:00.000Z", "CONTACT")])
ej = rodar([item()], z)
pergunta = envios(z, "enviar_mensagem")
assert len(pergunta) == 1 and pergunta[0]["numero"] == ADV and r.PERGUNTA in pergunta[0]["texto"]
assert "(EasyJur nº 901)" in pergunta[0]["texto"] and not envios(z, "agendar_mensagem")
assert not [f for f, k in ej.env if f == "update_agenda"]
rodar([item()], z, novo=False)
assert len(envios(z, "enviar_mensagem")) == 1  # não repete no mesmo plantão
# plantão novo (estado zerado): a pergunta já está no privado, sem resposta -> não pergunta de novo
z.conv[ADV] = [msg(pergunta[0]["texto"], "2026-12-04T20:00:00.000Z")]
rodar([item()], z)
assert len(envios(z, "enviar_mensagem")) == 1

# 3) O advogado responde "é online": cria o Meet e manda o link
z.conv[ADV].append(msg("é online", "2026-12-04T20:05:00.000Z", "CONTACT"))
ej = rodar([item()], z)
assert [k["local"] for f, k in ej.env if f == "update_agenda"] == ["https://meet.google.com/aaa-bbbb-ccc"]
assert "meet.google.com/aaa" in envios(z, "agendar_mensagem")[0]["mensagem"]

# 4) O advogado responde "presencial": EasyJur anotado, sem link
z = Z(advogado=[msg("A reunião com Fulana ... (EasyJur nº 901)", "2026-12-04T20:00:00.000Z"),
                msg("Presencial, ela vem aqui", "2026-12-04T20:05:00.000Z", "CONTACT")])
ej = rodar([item()], z)
assert [k["local"] for f, k in ej.env if f == "update_agenda"] == [r.LOCAL_PRESENCIAL]
assert not envios(z, "agendar_mensagem")

# 5) Caso Heldda DEPOIS do erro: link já mandado + lembretes com link -> cancela, corrige, desculpas, avisa
PEND = [{"id": "ag-1", "contactId": "c-" + CLIENTE, "content": f"Bom dia! O link de acesso é: {LINK}"},
        {"id": "ag-2", "contactId": "c-" + CLIENTE, "content": "Lembrando do nosso encontro hoje, no escritório."},
        {"id": "ag-3", "contactId": "outro", "content": f"Link: {LINK}"}]
z = Z(cliente=[VINDA, LINK_ERRADO], pendentes=PEND)
ej = rodar([item(local=LINK)], z)
assert [k["agendamentoId"] for k in envios(z, "cancelar_agendamento")] == ["ag-1"]
assert [k["local"] for f, k in ej.env if f == "update_agenda"] == [r.LOCAL_PRESENCIAL]
desc = envios(z, "agendar_mensagem")
assert len(desc) == 1 and "presencial" in desc[0]["mensagem"] and "desculpas" in desc[0]["mensagem"]
assert desc[0]["assinatura"] == "ia" and "meet.google" not in desc[0]["mensagem"]
aviso = envios(z, "enviar_mensagem")
assert len(aviso) == 1 and aviso[0]["numero"] == ADV and "pedi desculpas" in aviso[0]["texto"]
assert not [k for k in envios(z, "agendar_mensagem") if "meet.google" in k["mensagem"]]

# 6) Desculpas já dadas depois do link (como fizemos à mão em 04/12): só corrige o EasyJur, sem nova mensagem
DESCULPA = msg("*Annie*:\nOlá, Heldda! Pedimos desculpas pela mensagem anterior com o link de videochamada. O seu "
               "atendimento continua presencial, aqui no escritório, na segunda-feira, 07/12, às 14h30.",
               "2026-12-04T20:04:30.000Z")
z = Z(cliente=[VINDA, LINK_ERRADO, DESCULPA])
ej = rodar([item(local=LINK)], z)
assert [k["local"] for f, k in ej.env if f == "update_agenda"] == [r.LOCAL_PRESENCIAL]
assert not envios(z, "agendar_mensagem")
assert "pedi desculpas" not in envios(z, "enviar_mensagem")[0]["texto"]

# 7) Reunião online de verdade (local "Online"), conversa falando de videochamada: segue mandando o link
z = Z(cliente=[msg("Fica marcada a videochamada na segunda, 07/12, às 14h30.", "2026-12-03T16:00:00.000Z")])
ej = rodar([item(local="Online")], z)
assert "meet.google.com/aaa" in envios(z, "agendar_mensagem")[0]["mensagem"]

# 8) Mensagem que fala das duas coisas não decide; "compra online" na descrição não conta como online
assert r.modo_do_texto("mando o link da reuniao ou voce vem ao escritorio") is None
assert not r.marcado_online(item(descricao="Comprou um celular online"), d)
assert r.marcado_online(item(local="Videochamada"), d) and r.marcado_online(item(local=LINK), d)

print("OK — reunião presencial não recebe link; erro já cometido é desfeito sozinho")
