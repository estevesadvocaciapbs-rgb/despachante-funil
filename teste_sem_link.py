"""Teste da reunião gravada à mão sem link e do lead novo vindo do Suporte (dados inventados; não acessa nada)."""
import os
from datetime import datetime, timezone

os.environ.setdefault("TELEFONES_EQUIPE", "5594992048054,5594991742534,5524992432455")
import despachante as d
import reuniao_sem_link as r
import agenda_google

UTC = timezone.utc
AGORA = datetime(2026, 10, 27, 12, 20, tzinfo=UTC)  # 9h20 em Belém
d.DRY_RUN = False
agenda_google.criar_reuniao = lambda *a, **k: {"link": "https://meet.google.com/aaa-bbbb-ccc"}


def item(**kw):
    base = {"id": 900, "tipo": "ATENDIMENTO", "status": "A", "data": "2026-10-27", "data_cadastro": "2026-10-26",
            "hora_inicio": "14:30", "local": "Online", "descricao": "Relato do caso.", "id_advogado": d.DANIELLE["id"],
            "id_advogado2": 354290, "cliente": 77, "nome_cliente": "Fulana"}
    base.update(kw)
    return base


class EJ:
    def __init__(s, itens, celular="(94) 99000-0001"):
        s.env, s.itens, s.cel = [], itens, celular

    def chamar(s, f, **k):
        s.env.append((f, k))
        if f == "list_agenda":
            return {"data": s.itens}
        if f == "get_pessoa":
            return {"data": {"celular": s.cel}}
        return {}


class Z:
    def __init__(s, msgs=()):
        s.env, s.msgs = [], list(msgs)

    def chamar(s, f, **k):
        s.env.append((f, k))
        if f == "buscar_conversa_por_telefone":
            return {"conversa": {"id": "v1", "contact": {"id": "c1", "name": "Fulana"}}}
        if f == "ler_conversa":
            return {"messages": s.msgs}
        if f == "ler_grupo":
            return {"mensagens": []}
        if f == "buscar_contatos":
            return {"contatos": []}
        return {}


def rodar(itens, msgs=(), **kw):
    r._estado.update(ultima=None, avisados=set(), conferidos=set())
    ej, z = EJ(itens, **kw), Z(msgs)
    r.rodada(z, lambda: ej, d.Conversas(z), AGORA, {}, d)
    return ej, z


# reunião online sem link: Meet criado, EasyJur atualizado, link ao cliente, lembrete de 1 h e aviso ao advogado
ej, z = rodar([item()])
assert [k for f, k in ej.env if f == "update_agenda"][0]["local"] == "https://meet.google.com/aaa-bbbb-ccc"
ag = [k for f, k in z.env if f == "agendar_mensagem"]
assert len(ag) == 2 and "meet.google.com/aaa" in ag[0]["mensagem"] and ag[0]["assinatura"] == "ia"
assert any(k["numero"] == d.DANIELLE["tel"] and r.TITULO in k["texto"] for f, k in z.env if f == "enviar_mensagem")
assert [k for f, k in z.env if f == "buscar_conversa_por_telefone"][0]["telefone"] == "5594990000001"
# celular antigo no cadastro, sem o 9 (caso de 27/10): procura a conversa com o 9
ej, z = rodar([item()], celular="(81) 9211-5499")
assert [k for f, k in z.env if f == "buscar_conversa_por_telefone"][0]["telefone"] == "5581992115499"
import telefones
assert telefones.whatsapp("(94) 3346-1234") == "559433461234"      # fixo fica como está
assert telefones.whatsapp("5594991204468") == "5594991204468"
assert telefones.whatsapp("081 9211-5499") == "5581992115499"
assert telefones.whatsapp("123") is None
# já tem link, é presencial, está cancelada, começa já, não tem hora: nada
for it in (item(local="https://meet.google.com/x"), item(local="Presencial — escritório"), item(status="S"),
           item(hora_inicio="09:30"), item(hora_inicio="00:00"), item(tipo="TAREFA")):
    ej, z = rodar([it])
    assert not [f for f, k in ej.env if f == "update_agenda"] and not [f for f, k in z.env if f == "agendar_mensagem"]

# remarcada à mão com o link antigo (26/11): o link só foi mandado para o dia 26/10 -> vencido
ANTIGO = "https://meet.google.com/old-link-xxx"
MSGS_26 = [{"sender": "USER", "createdAt": "2026-10-25T18:53:00.000Z",
            "content": f"Olá! Este é o link do seu atendimento, segunda-feira, 26/10, às 11h00: {ANTIGO}"},
           {"sender": "USER", "createdAt": "2026-10-26T11:00:00.000Z",
            "content": f"Bom dia! Lembrete do seu atendimento de hoje, às 11h00. O link de acesso é: {ANTIGO}"},
           {"sender": "AGENT", "createdAt": "2026-10-26T13:25:00.000Z", "content": "Confirmado terça às 14h30."}]
ej, z = rodar([item(local=ANTIGO)], MSGS_26)
assert [k for f, k in ej.env if f == "update_agenda"][0]["local"] == "https://meet.google.com/aaa-bbbb-ccc"
ag = [k for f, k in z.env if f == "agendar_mensagem"]
assert len(ag) == 2 and "aaa-bbbb-ccc" in ag[0]["mensagem"] and "27/10" in ag[0]["mensagem"]
assert any("link do atendimento anterior" in k["texto"] for f, k in z.env if f == "enviar_mensagem")
# o link já foi mandado para hoje, ou foi mandado solto (sem dizer o dia), ou nunca foi mandado: não mexe
for msgs in ([dict(MSGS_26[0], content=f"Link do atendimento de terça, 27/10, às 14h30: {ANTIGO}")],
             MSGS_26 + [{"sender": "AGENT", "createdAt": "2026-10-26T13:30:00.000Z", "content": f"Segue: {ANTIGO}"}],
             []):
    ej, z = rodar([item(local=ANTIGO)], msgs)
    assert not [f for f, k in ej.env if f == "update_agenda"] and not [f for f, k in z.env if f == "agendar_mensagem"]
# confere uma vez só por plantão
r._estado.update(ultima=None, avisados=set(), conferidos=set())
ej, z = EJ([item(local=ANTIGO)]), Z([MSGS_26[2]])
r.rodada(z, lambda: ej, d.Conversas(z), AGORA, {}, d)
r._estado["ultima"] = None
r.rodada(z, lambda: ej, d.Conversas(z), AGORA, {}, d)
assert len([f for f, k in z.env if f == "buscar_conversa_por_telefone"]) == 1
# a equipe já mandou um link na conversa: só copia para o EasyJur, sem mensagem ao cliente
msg = {"sender": "USER", "content": "*Thalyta*:\nLink: https://meet.google.com/zzz-yyyy-xxx",
       "createdAt": "2026-10-27T11:00:00.000Z"}
ej, z = rodar([item()], [msg])
assert [k for f, k in ej.env if f == "update_agenda"][0]["local"].endswith("zzz-yyyy-xxx")
assert not [f for f, k in z.env if f == "agendar_mensagem"]
# sem cliente vinculado nem telefone: aviso no grupo, uma vez
ej, z = rodar([item(cliente=0, nome_cliente="")])
av = [k for f, k in z.env if f == "enviar_mensagem_grupo"]
assert len(av) == 1 and r.SEM_TEL in av[0]["texto"] and "#A900" in av[0]["texto"]

# lead novo que a Annie tratou no Suporte (caso Vera): vira lead; cliente antigo ou com equipe atendendo, não
TAREFA = {"title": "Fulana — Trabalhista: rescisão indireta por assédio - Fulana", "createdAt": "2026-10-27T12:16:03.000Z",
          "description": "Relato.\n\nDepartamento: suporte\nContato: Fulana (5571990000002)"}


class ZS(Z):
    def __init__(s, criado, msgs=(), etiquetas=()):
        super().__init__(msgs)
        s.criado, s.etq = criado, [{"name": e} for e in etiquetas]

    def chamar(s, f, **k):
        if f == "buscar_contatos":
            return {"contatos": [{"phone": "5571990000002", "createdAt": s.criado, "labels": s.etq}]}
        return super().chamar(f, **k)


agora = datetime(2026, 10, 27, 12, 30, tzinfo=UTC)
d._contatos.clear()
z = ZS("2026-10-27T11:52:12.000Z", [{"sender": "CONTACT", "content": "oi", "createdAt": "2026-10-27T11:52:00.000Z"}])
novos = d.leads_de_suporte(z, d.Conversas(z), [TAREFA], agora, set())
assert len(novos) == 1 and d.classificar(novos[0]["texto"]) == ("trabalhista", None)
# a Annie encerrou o Suporte e pôs "Finalizado": continua sendo lead novo
d._contatos.clear()
zf = ZS("2026-10-27T11:52:12.000Z", z.msgs, etiquetas=["Finalizado"])
assert len(d.leads_de_suporte(zf, d.Conversas(zf), [TAREFA], agora, set())) == 1
for zz in (ZS("2026-06-01T10:00:00.000Z"), ZS("2026-10-27T11:52:12.000Z", etiquetas=["Cliente"]),
           ZS("2026-10-27T11:52:12.000Z", [{"sender": "USER", "senderName": "Thalyta Pereira Freitas",
                                           "content": "*Thalyta*:\nOi!", "createdAt": "2026-10-27T12:00:00.000Z"}])):
    d._contatos.clear()
    assert d.leads_de_suporte(zz, d.Conversas(zz), [TAREFA], agora, set()) == []
d._contatos.clear()
assert d.leads_de_suporte(z, d.Conversas(z), [dict(TAREFA, title="Fulana — envio de documentos")], agora, set()) == []
print("OK — reunião gravada à mão sem link (Meet + link ao cliente) e lead novo vindo do Suporte")
