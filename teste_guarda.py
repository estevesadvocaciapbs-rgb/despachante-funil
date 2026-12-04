"""Teste da guarda de envios e da lista Não contatar, com dados inventados (não acessa nenhum sistema)."""
import os
import tempfile
from datetime import datetime, timedelta, timezone

os.environ["ESTADO_DIR"] = tempfile.mkdtemp()
import despachante as d
import followup_lead as f
import guarda_envio as g
import nao_contatar as n

BRT = g.BRT
SEG_10H = datetime(2026, 11, 30, 13, 0, tzinfo=timezone.utc)  # segunda 10h em Belém
TEL = "5571000000009"


class Cru:
    def __init__(self, lista=()):
        self.feitas, self.lista = [], list(lista)

    def chamar(self, f, **k):  # o papel do MCP para a guarda: só listar_contatos
        assert f == "listar_contatos"
        return {"contatos": self.lista}

    def cru(self, f, **k):
        self.feitas.append((f, k))
        return {}


def limpar(lista=()):
    g._lista.update(quando=0.0, ids=set(), tels=set())
    g._mem.update(slots=[], avisado=None)
    arq = g._arquivo()
    if os.path.exists(arq):
        os.remove(arq)
    return Cru(lista)


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:00.000Z")


def ag(t, cid="claude-contato-1", **extra):
    return dict(contatoId=cid, conversaId="c1", mensagem="oi", dataHora=iso(t), assinatura="ia", **extra)


def teste_nao_contatar_segura_so_o_puxado():
    c = limpar([{"id": "claude-contato-1", "phone": TEL}])
    assert g.filtrar(c, "agendar_mensagem", ag(SEG_10H), set(), c.cru, agora=SEG_10H) == {"bloqueado": "nao_contatar"}
    r = g.filtrar(c, "enviar_mensagem", {"numero": TEL, "texto": "x"}, set(), c.cru, agora=SEG_10H)
    assert r == {"bloqueado": "nao_contatar"}
    # lembrete de reunião, resposta na conversa e mensagem do advogado passam
    for tipo in ("reuniao", "janela", "humano"):
        assert g.filtrar(c, "agendar_mensagem", ag(SEG_10H, _guarda=tipo), set(), c.cru, agora=SEG_10H) is None
    # outro contato passa
    assert g.filtrar(c, "agendar_mensagem", ag(SEG_10H, "claude-contato-2"), set(), c.cru, agora=SEG_10H) is None


def teste_equipe_e_grupo_nao_passam_pela_guarda():
    c = limpar([{"id": "x", "phone": TEL}])
    assert g.filtrar(c, "enviar_mensagem", {"numero": TEL, "texto": "x"}, {TEL}, c.cru, agora=SEG_10H) is None
    assert g.filtrar(c, "enviar_mensagem_grupo", {"grupoId": "g", "texto": "x"}, set(), c.cru, agora=SEG_10H) is None


def teste_um_minuto_entre_puxadas():
    c = limpar()
    a, b = ag(SEG_10H), ag(SEG_10H)
    g.filtrar(c, "agendar_mensagem", a, set(), c.cru, agora=SEG_10H)
    g.filtrar(c, "agendar_mensagem", b, set(), c.cru, agora=SEG_10H)
    assert a["dataHora"] == iso(SEG_10H) and b["dataHora"] == iso(SEG_10H + timedelta(minutes=1))


def teste_domingo_e_noite_vao_para_o_horario_permitido():
    c = limpar()
    dom = datetime(2026, 11, 29, 14, 0, tzinfo=timezone.utc)  # domingo 11h
    a = ag(dom)
    g.filtrar(c, "agendar_mensagem", a, set(), c.cru, agora=dom)
    assert datetime.fromisoformat(a["dataHora"].replace("Z", "+00:00")).astimezone(BRT).strftime("%a %H:%M") == "Mon 08:00"
    noite = datetime(2026, 12, 1, 0, 30, tzinfo=timezone.utc)  # segunda 21h30
    b = ag(noite)
    g.filtrar(c, "agendar_mensagem", b, set(), c.cru, agora=noite)
    assert datetime.fromisoformat(b["dataHora"].replace("Z", "+00:00")).astimezone(BRT).strftime("%d %H:%M") == "01 08:00"
    # lembrete de reunião não muda de hora
    r = ag(dom, _guarda="reuniao")
    g.filtrar(c, "agendar_mensagem", r, set(), c.cru, agora=dom)
    assert r["dataHora"] == iso(dom)


def teste_teto_empurra_para_o_dia_seguinte_e_avisa_uma_vez():
    c = limpar()
    for i in range(g.TETO_DIA):
        g.filtrar(c, "agendar_mensagem", ag(SEG_10H + timedelta(minutes=i)), set(), c.cru, agora=SEG_10H)
    a = ag(SEG_10H)
    g.filtrar(c, "agendar_mensagem", a, set(), c.cru, agora=SEG_10H)
    t = datetime.fromisoformat(a["dataHora"].replace("Z", "+00:00")).astimezone(BRT)
    assert t.strftime("%d/%m %H:%M") == "01/12 08:00", t
    avisos = [k for f_, k in c.feitas if f_ == "enviar_mensagem"]
    assert len(avisos) == 1 and "Teto" in avisos[0]["texto"]
    g.filtrar(c, "agendar_mensagem", ag(SEG_10H), set(), c.cru, agora=SEG_10H)
    assert len([1 for f_, _ in c.feitas if f_ == "enviar_mensagem"]) == 1
    # o estado sobrevive a outro processo (lido do arquivo)
    g._mem.update(slots=[], avisado=None)
    assert len(g._ler()["slots"]) == g.TETO_DIA + 2


def teste_mensagem_imediata_fora_de_hora_fica_segurada():
    c = limpar()
    dom = datetime(2026, 11, 29, 14, 0, tzinfo=timezone.utc)
    with g.como("ativo"):
        r = g.filtrar(c, "enviar_mensagem", {"numero": TEL, "texto": "x"}, set(), c.cru, agora=dom)
    assert "adiado" in r and not c.feitas
    assert not g._ler()["slots"]  # segurada não ocupa vaga
    with g.como("ativo"):
        assert g.filtrar(c, "enviar_mensagem", {"numero": TEL, "texto": "x"}, set(), c.cru, agora=SEG_10H) is None


def teste_detecta_pedido_para_parar():
    sim = ["Para de me mandar mensagem", "por favor não me mande mais nada", "Não quero mais receber mensagens",
           "me tira dessa lista", "PARE", "não tenho interesse", "remova meu número", "vou te bloquear"]
    nao = ["não tenho interesse em fazer acordo, quero processar", "parei de trabalhar lá em março",
           "quero parar de pagar o empréstimo", "pode me mandar o contrato?", "Sair de casa foi difícil",
           "a empresa não me manda mais o holerite"]
    for t in sim:
        assert n.pediu_parar(t, d), t
    for t in nao:
        assert not n.pediu_parar(t, d), t


def teste_followup_respeita_e_textos_novos():
    assert "não te chame mais" in f.texto_followup(2, "Maria Teste", d)
    assert "tiro o seu contato da lista" in f.texto_followup(3, "Maria Teste", d)
    for k in (2, 3):
        assert f.MARCAS[k - 1] in f.texto_followup(k, "Maria", d)
    agora = SEG_10H
    msgs = [{"sender": "AGENT", "content": "*Annie*:\nQual o seu nome?", "createdAt": iso(agora - timedelta(hours=3))},
            {"sender": "CONTACT", "content": "para de me mandar mensagem", "createdAt": iso(agora - timedelta(hours=2))},
            {"sender": "AGENT", "content": "*Annie*:\nTudo bem, entendi. Pode me contar?",
             "createdAt": iso(agora - timedelta(hours=2))}]
    assert f.proximo(msgs, agora, d) == (None, "pediu para não receber mais mensagens")


if __name__ == "__main__":
    for nome, fn in list(globals().items()):
        if nome.startswith("teste_"):
            fn()
            print("ok", nome)


# ---------------------------------------------------------------- 28/11: teto no banco privado (Supabase falso)
import banco
from datetime import datetime as _dt, timezone as _tz
_guardado = {}
_orig = (banco.disponivel, banco.ler_estado, banco.gravar_estado)
banco.disponivel = lambda: True
banco.ler_estado = lambda chave, padrao=None: _guardado.get(chave, padrao)
banco.gravar_estado = lambda chave, valor: _guardado.__setitem__(chave, valor)
g._mem.update(slots=[], avisado=None)
_agora = _dt(2026, 12, 1, 13, 0, tzinfo=_tz.utc)   # terça, 10h em Belém
_e = g._ler(); _e["slots"].append(_agora); g._gravar(_e, _agora)
assert _agora.isoformat() in _guardado["teto"]["slots"], _guardado
_n = len(_guardado["teto"]["slots"])
g._mem.update(slots=[], avisado=None)              # outra máquina (reserva do GitHub) lê a mesma contagem
assert _agora in g._ler()["slots"] and len(g._ler()["slots"]) == _n, "teto não veio do banco"
def _falha(*a, **k):
    raise RuntimeError("Supabase: sem conexão (URLError)")
banco.ler_estado = _falha; banco.gravar_estado = _falha
_e = g._ler(); _e["slots"].append(_agora); g._gravar(_e, _agora)   # banco fora: segue pela memória, sem erro
assert len(g._mem["slots"]) >= 1 and _agora in g._mem["slots"]
banco.disponivel, banco.ler_estado, banco.gravar_estado = _orig
print("OK — teto no banco privado, com memória de reserva quando o banco falha")
