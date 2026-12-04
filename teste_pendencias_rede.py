"""Teste: pendências do fim do dia sempre chegam (caso de 04/12/2026) e o horário vai em UTC à Za.Ia. Dados inventados."""
import os
from datetime import datetime, timezone

os.environ.setdefault("TELEFONES_EQUIPE", "5594992048054,5594991742534,5524992432455")
import despachante as d
import pendencias_rede as p

# 1) horário: a Za.Ia recusa "-03:00" desde 04/12; tudo vira UTC "Z"
assert d.data_hora_utc("2026-12-04T18:15:00-03:00") == "2026-12-04T21:15:00.000Z"
assert d.data_hora_utc("2026-12-07T11:15:00.000Z") == "2026-12-07T11:15:00.000Z"
assert d.data_hora_utc("2026-12-04T18:15:00") == "2026-12-04T21:15:00.000Z"  # sem fuso = Belém
assert d.data_hora_utc("amanhã") == "amanhã"

UTC = timezone.utc
SEXTA_1850 = datetime(2026, 12, 4, 21, 50, tzinfo=UTC)
DANI, FER, LUCAS = "5594992048054", "5594991742534", "5524992432455"


class Z:
    def __init__(s, chats, etiquetas):
        s.env, s.chats, s.etq = [], chats, etiquetas

    def chamar(s, f, **k):
        s.env.append((f, k))
        if f == "buscar_conversa_por_telefone":
            return {"conversa": {"id": k["telefone"]}}
        if f == "ler_conversa":
            return {"messages": s.chats.get(k["conversaId"], [])}
        if f == "listar_contatos":
            itens = s.etq.get(k["etiqueta"], [])
            return {"contatos": itens, "total": len(itens)}
        return {}


def msg(t, quando="2026-12-04T20:40:00.000Z", sender="AGENT"):
    return {"sender": sender, "content": t, "createdAt": quando}


envios = lambda z: [k for f, k in z.env if f == "enviar_mensagem"]

# 2) caso de 04/12: nenhuma rotina entregou -> cada um recebe a versão simples, e o Dr. Lucas o aviso
p._estado.update(dia=None, feitos=set())
z = Z({LUCAS: [msg("📋 *PENDÊNCIAS DR. LUCAS — 03/12/2026 — 17:30*", "2026-12-03T20:40:00.000Z")]},
      {"PENDÊNCIA DANI": [{"name": "Fulana", "phone": "5594990000001", "labels": []},
                           {"name": "Grupo", "phone": "120363000000000000", "labels": []},
                           {"name": "Encerrada", "phone": "5594990000002", "labels": [{"id": "claude-etiqueta-5"}]}],
       "PENDÊNCIA LUCAS": [{"name": "Beltrano", "phone": "5594990000003", "labels": []}]})
assert p.rodada(z, SEXTA_1850) == ["Dra. Danielle", "Dra. Fernanda", "Dr. Lucas"]
e = envios(z)
dani = next(k["texto"] for k in e if k["numero"] == DANI)
assert "PENDÊNCIAS DANI — 04/12/2026" in dani and "Fulana (final 0001)" in dani
assert "Grupo" not in dani and "Encerrada" not in dani and "Bom fim de semana" in dani
fer = next(k["texto"] for k in e if k["numero"] == FER)
assert fer.startswith("✅ *PENDÊNCIAS FERNANDA — 04/12/2026*") and "Nenhum contato" in fer  # sempre chega algo
assert sum(1 for k in e if k["numero"] == LUCAS) == 2 and any("⚠️" in k["texto"] for k in e if k["numero"] == LUCAS)
# 3) na volta seguinte não repete
p.rodada(z, SEXTA_1850)
assert len(envios(z)) == 4

# 4) plantão reiniciado, mas o relatório (ou a versão simples) já está no privado: não manda de novo
p._estado.update(dia=None, feitos=set())
z2 = Z({DANI: [msg("✅ Varredura 17h30 concluída — nenhum cliente aguardando a Dra. Danielle hoje.")],
        FER: [msg("🌇 *Seu fim de dia · sex, 04/12*\n📋 *PENDÊNCIAS FERNANDA — 04/12/2026 — 17:40*")],
        LUCAS: [msg("✅ *PENDÊNCIAS DR. LUCAS — 04/12/2026*\nNenhuma pendência")]}, {})
assert p.rodada(z2, SEXTA_1850) == [] and not envios(z2)

# 5) fora do horário (antes de 18h45, fim de semana) não faz nada
p._estado.update(dia=None, feitos=set())
assert p.rodada(Z({}, {}), datetime(2026, 12, 4, 21, 30, tzinfo=UTC)) is None
assert p.rodada(Z({}, {}), datetime(2026, 12, 5, 22, 0, tzinfo=UTC)) is None

# 6) mensagem do próprio advogado citando o título não conta como entregue
assert not p.chegou_hoje([msg("cadê as PENDÊNCIAS DANI?", sender="CONTACT")], p.ROTINAS[0], SEXTA_1850.date())

print("OK — pendências sempre chegam; horário vai em UTC")
