"""Testes da cópia da Za.Ia (copia_zaia.py), só com dados fictícios. Rodar: python teste_copia_zaia.py"""
import io
import json
import os
import urllib.error
from contextlib import redirect_stdout
from datetime import datetime, timezone

os.environ.setdefault("ZAIA_TOKEN", "x")
import copia_zaia as cz  # noqa: E402


def cpf_ficticio(base):
    dig = [int(x) for x in base]
    for n in (9, 10):
        soma = sum(dig[i] * (n + 1 - i) for i in range(n))
        dig.append(soma * 10 % 11 % 10)
    return "".join(map(str, dig))


CPF = cpf_ficticio("111444777")                 # 11144477735, o exemplo de livro
CPF_FMT = f"{CPF[:3]}.{CPF[3:6]}.{CPF[6:9]}-{CPF[9:]}"
TEL1, TEL2 = "5591900000001", "5591988880002"
SENSIVEIS = ["Fulana Ficticia", "Beltrano Ficticio", TEL1, TEL2, CPF, CPF_FMT, "texto secreto do cliente",
             "fulana@exemplo.test"]


# ---------------------------------------------------------------- Za.Ia de mentira
class ZaiaFalsa:
    def __init__(self):
        self.chamadas = []
        self.limite_vezes = 0
        self.contatos = [
            {"id": "claude-contato-1", "name": "Fulana Ficticia", "phone": TEL1, "email": "fulana@exemplo.test",
             "status": "LEAD", "source": "SYNC", "createdAt": "2026-11-01T10:00:00.000Z",
             "labels": [{"id": "claude-etiqueta-1", "name": "🔕 Não contatar"}]},
            {"id": "claude-contato-2", "name": "Beltrano Ficticio", "phone": "(91) 8888-0002", "email": None,
             "status": "CLIENT", "source": "SYNC", "createdAt": "2026-11-02T10:00:00.000Z", "labels": []},
            {"id": "claude-contato-3", "name": "Sem Telefone", "phone": None, "email": None, "status": "LEAD",
             "source": "SYNC", "createdAt": "2026-11-03T10:00:00.000Z", "labels": []},
        ] + [{"id": f"claude-contato-{i}", "name": f"Pessoa {i}", "phone": f"55919000{i:05d}", "email": None,
              "status": "LEAD", "source": "SYNC", "createdAt": "2026-11-04T10:00:00.000Z", "labels": []}
             for i in range(10, 215)]       # 208 contatos: obriga a paginar (100 por página)
        self.etiquetas = [{"id": "claude-etiqueta-1", "nome": "🔕 Não contatar", "descricao": "x", "cor": "#000",
                           "padrao": False, "sistema": False, "bloqueiaIa": True, "agenteResponde": False,
                           "modoAudio": "NUNCA", "agentId": "claude-agente-1", "totalContatos": 1}]
        self.status = {"id": "prop-status", "name": "Status", "slug": "status", "type": "SELECT",
                       "isRequired": False, "opcoes": ["Novo", "Reunião", "Fechado"]}
        self.funis = [{"id": "claude-database-4", "name": "Vendas", "description": "", "createdAt":
                       "2026-01-01T00:00:00.000Z", "properties": [self.status,
                                                                 {"id": "prop-obs", "slug": "observacoes",
                                                                  "type": "TEXT", "name": "Obs"}]}]
        self.cards = [
            {"id": "claude-contatocrm-1", "name": "Fulana Ficticia", "phone": TEL1, "email": None,
             "createdAt": "2026-11-01T10:00:00.000Z", "propertyValues": [
                 {"propertyId": "prop-status", "optionIds": ["op-reuniao"]},
                 {"propertyId": "prop-obs", "textValue": f"cpf {CPF_FMT}"}]},
            {"id": "claude-contatocrm-2", "name": "Beltrano Ficticio", "phone": TEL2, "email": None,
             "createdAt": "2026-11-02T10:00:00.000Z", "propertyValues": [
                 {"propertyId": "prop-status", "optionIds": ["op-reuniao"]}]},
        ]
        self.historicos = {
            "claude-contatocrm-1": [
                {"id": "h2", "evento": "CARD_MOVED", "dados": {"from": "Novo", "to": "Reunião"}, "autor": "Annie",
                 "via": None, "dataHora": "2026-11-05T10:00:00.000Z"},
                {"id": "h1", "evento": "CONTACT_CREATED", "dados": {"name": "Fulana Ficticia"}, "autor": "Annie",
                 "via": None, "dataHora": "2026-11-01T10:00:00.000Z"}],
            "claude-contatocrm-2": [],
        }
        self.alterados = []
        self.colunas = [{"id": "col-1", "nome": "A fazer", "slug": "a_fazer", "ordem": 0, "totalTarefas": 120},
                        {"id": "col-2", "nome": "Concluída", "slug": "concluida", "ordem": 1, "totalTarefas": 1}]
        self.tarefas = [{"id": f"claude-tarefa-{i}", "title": f"Tarefa {i}", "description": None,
                         "priority": "HIGH", "dueDate": None, "completedAt": None,
                         "createdAt": f"2026-11-{1 + i % 27:02d}T10:00:00.000Z", "assigneeId": f"claude-usuario-{1 + i % 2}",
                         "column": {"id": "col-1", "name": "A fazer", "slug": "a_fazer"},
                         "assignee": {"id": f"claude-usuario-{1 + i % 2}", "name": "Equipe"}, "contatoId": "claude-contato-10",
                         "contatoCrmId": None} for i in range(120)]
        self.tarefas.append({"id": "claude-tarefa-x", "title": "Enviar contrato", "description":
                             f"CPF {CPF} da cliente", "priority": "MEDIUM", "dueDate": None,
                             "completedAt": "2026-11-20T10:00:00.000Z", "createdAt": "2026-10-01T10:00:00.000Z",
                             "assigneeId": None, "column": {"id": "col-2", "slug": "concluida"}, "assignee": None,
                             "contatoId": "claude-contato-2", "contatoCrmId": "claude-contatocrm-2"})
        self.roteiros = [{"slug": f"r{i}", "nome": f"Roteiro {i}", "tipo": "TRIAGEM", "ativo": i != 2,
                          "builtIn": False, "ordem": i, "totalPassos": 2} for i in range(3)]
        self.conhecimento = [{"tipo": "faq", "id": "faq-1", "pergunta": "Atendem online?", "resposta": "Sim",
                              "categoria": "Atendimento", "tags": ["a"]},
                             {"tipo": "erro", "pergunta": "x", "resposta": f"nunca peça {CPF_FMT}",
                              "categoria": None, "tags": [], "ruleType": "CORRECAO"}]
        self.conversas = [
            {"id": "claude-conversa-1", "status": "OPEN", "channel": "WHATSAPP",
             "lastMessageAt": "2026-11-27T10:00:00.000Z", "updatedAt": "2026-11-27T10:00:00.000Z",
             "createdAt": "2026-11-01T10:00:00.000Z", "contact": {"id": "claude-contato-1", "name": "Fulana Ficticia",
                                                                  "phone": TEL1}},
            {"id": "claude-conversa-2", "status": "CLOSED", "channel": "WHATSAPP",
             "lastMessageAt": "2026-11-20T10:00:00.000Z", "updatedAt": "2026-11-20T10:00:00.000Z",
             "createdAt": "2026-11-02T10:00:00.000Z", "contact": {"id": "claude-contato-99", "name": "Arquivado",
                                                                  "phone": "5591900000099"}},
        ]
        self.escondidas = []      # conversas que a lista geral não mostra (só aparecem por contato)
        self.mensagens = {
            "claude-conversa-1": [
                {"id": "W3", "sender": "AGENT", "content": "Obrigada!", "contentType": "CHAT",
                 "createdAt": "2026-11-27T10:00:00.000Z"},
                {"id": "W2", "sender": "CONTACT", "content": f"meu cpf é {CPF}", "contentType": "CHAT",
                 "createdAt": "2026-11-27T09:59:00.000Z"},
                {"id": "W1", "sender": "CONTACT", "content": "texto secreto do cliente", "contentType": "PTT",
                 "mediaUrl": "/media/abc", "createdAt": "2026-11-27T09:58:00.000Z"}],
            "claude-conversa-2": [
                {"id": "V1", "sender": "USER", "content": "Bom dia", "contentType": "CHAT",
                 "createdAt": "2026-11-20T10:00:00.000Z"}],
        }

    def _pag(self, lista, a, chave, total=True):
        off, lim = a.get("offset", 0), a.get("limit", 20)
        r = {chave: lista[off:off + lim]}
        if total:
            r["total"] = len(lista)
        return r

    def chamar_cru(self, f, **a):
        self.chamadas.append(f)
        if self.limite_vezes:
            self.limite_vezes -= 1
            raise RuntimeError("Za.Ia: HTTP 429 — Limite de requisições excedido")
        if f == "listar_membros":
            return {"membros": [{"id": "claude-usuario-1", "nome": "Equipe", "email": "e@x.test", "papel": "OWNER"},
                                {"id": "claude-usuario-2", "nome": "Equipe 2", "email": "f@x.test", "papel": "MEMBER"}]}
        if f == "listar_etiquetas":
            return {"etiquetas": self.etiquetas}
        if f == "listar_contatos":
            return self._pag(self.contatos, a, "contatos")
        if f == "listar_databases_crm":
            return {"databases": self.funis}
        if f == "listar_contatos_crm":
            lista = self.alterados if a.get("alteradosDesde") else self.cards
            r = self._pag(lista, a, "contatos", total=False)
            r["total"] = len(r["contatos"])       # a Za.Ia devolve o tamanho da página, não o total
            return r
        if f == "ler_historico_card":
            h = self.historicos[a["id"]]
            return {"data": h[a["offset"]:a["offset"] + a["limit"]], "total": len(h), "limit": a["limit"],
                    "offset": a["offset"]}
        if f == "listar_colunas_kanban":
            return {"colunas": self.colunas}
        if f == "listar_tarefas":
            # como a Za.Ia: ignora offset, filtra só por coluna e responsável, "total" é o tamanho da página
            lista = [t for t in self.tarefas
                     if (not a.get("slugColuna") or (t["column"] or {}).get("slug") == a["slugColuna"])
                     and (not a.get("responsavelId") or t["assigneeId"] == a["responsavelId"])]
            r = {"tarefas": lista[:min(a.get("limit", 20), 100)]}
            r["total"] = len(r["tarefas"])
            return r
        if f == "listar_roteiros":
            return {"roteiros": self.roteiros}
        if f == "ler_roteiro":
            return {"slug": a["slug"], "descricao": "d", "passos": [{"id": "p1", "ordem": 1, "instrucao": "i"}]}
        if f == "listar_conhecimento":
            return dict(self._pag(self.conhecimento, a, "itens"), fonte="todas")
        if f == "listar_conversas":       # o total conta também as que a lista não mostra
            return dict(self._pag(self.conversas, a, "conversas"), total=len(self.conversas) + len(self.escondidas))
        if f == "listar_conversas_por_contato":
            return {"conversas": [c for c in self.conversas + self.escondidas
                                  if c["contact"]["id"] == a["contatoId"]]}
        if f == "ler_conversa":
            return {"id": a["conversaId"], "messages": self.mensagens[a["conversaId"]]}
        if f == "exportar_conversa":
            assert a["formato"] == "json"
            return {"id": a["conversaId"], "status": "OPEN", "channel": "WHATSAPP", "contact": {},
                    "messages": [{k: v for k, v in m.items() if k != "mediaUrl"} | {"origem": None, "senderName": None}
                                 for m in self.mensagens[a["conversaId"]]]}
        raise AssertionError(f"ferramenta inesperada {f}")


# ---------------------------------------------------------------- Supabase de mentira (mesma interface do Banco)
CHAVES = {"pessoas": ("telefone",), "zaia_membros": ("zaia_id",), "zaia_etiquetas": ("zaia_id",),
          "zaia_contatos": ("zaia_id",), "zaia_funis": ("zaia_id",), "zaia_etapas": ("funil_id", "rotulo"),
          "zaia_cards": ("zaia_id",), "zaia_card_historico": ("zaia_id",), "zaia_colunas_tarefa": ("zaia_id",),
          "zaia_tarefas": ("zaia_id",), "zaia_roteiros": ("slug",), "zaia_conhecimento": ("zaia_id",),
          "zaia_conversas": ("zaia_id",), "zaia_mensagens": ("conversa_id", "zaia_id"), "estado": ("chave",)}


class BancoFalso:
    def __init__(self):
        self.t = {k: {} for k in CHAVES}
        self.execucoes = []

    def _ok(self, linha, filtros):
        for col, (op, val) in (filtros or {}).items():
            v = linha.get(col)
            if op == "eq" and str(v).lower() != str(val).lower():
                return False
            if op == "lt" and not (v is not None and str(v) < str(val)):
                return False
            if op == "is" and v is not None:
                return False
            if op == "not.is" and v is None:
                return False
        return True

    def gravar(self, tabela, linhas, conflito, ignorar_existentes=False):
        chaves = sorted({k for l in linhas for k in l})
        for l in linhas:
            assert set(l) == set(chaves)
            k = tuple(l[c] for c in CHAVES[tabela])
            assert conflito == ",".join(CHAVES[tabela]), (tabela, conflito)
            if k in self.t[tabela]:
                if not ignorar_existentes:
                    self.t[tabela][k].update(l)
            else:
                self.t[tabela][k] = dict(l)
        return len(linhas)

    def atualizar(self, tabela, filtros, valores):
        for l in self.t[tabela].values():
            if self._ok(l, filtros):
                l.update(valores)

    def ler(self, tabela, colunas, filtros=None):
        cols = colunas.split(",")
        return [{c: l.get(c) for c in cols} for l in self.t[tabela].values() if self._ok(l, filtros)]

    def contar(self, tabela, filtros=None):
        return sum(1 for l in self.t[tabela].values() if self._ok(l, filtros)) if tabela in self.t else 0

    def ler_estado(self, chave, padrao=None):
        r = self.t["estado"].get((chave,))
        return r["valor"] if r else padrao

    def gravar_estado(self, chave, valor):
        self.gravar("estado", [{"chave": chave, "valor": valor, "atualizado": "x"}], "chave")

    def _req(self, metodo, caminho, corpo=None, extra=None):
        assert metodo == "POST" and caminho == "copia_execucoes"
        self.execucoes.append(corpo)


class Relogio:
    def __init__(self):
        self.t, self.dormidas = 1000.0, []

    def __call__(self):
        return self.t

    def dormir(self, s):
        self.dormidas.append(s)
        self.t += s


def rodada(zaia, banco, chave="chave-de-teste", instante="2026-11-28T06:10:00", prazo=None, relogio=None):
    relogio = relogio or Relogio()
    leitor = cz.Leitor(lambda: zaia, dormir=relogio.dormir, relogio=relogio, prazo=prazo)
    momento = datetime.fromisoformat(instante).replace(tzinfo=timezone.utc)
    saida = io.StringIO()
    with redirect_stdout(saida):
        reg = cz.Copia(leitor, banco, chave, agora=lambda: momento).rodar()
    return reg, saida.getvalue(), relogio


# ---------------------------------------------------------------- 1. primeira carga completa
zaia, banco = ZaiaFalsa(), BancoFalso()
reg, log, rel = rodada(zaia, banco)
assert reg["completa"], reg["erro"]
z, b = reg["zaia"], reg["banco"]
for chave in ("contatos", "conversas", "cards", "tarefas", "roteiros", "faq", "conhecimento", "etiquetas", "membros"):
    assert z[chave] == b[chave], (chave, z[chave], b[chave])
assert z["contatos"] == 208 and z["tarefas"] == 121 and z["cards"] == 2 and z["roteiros"] == 3
assert b["mensagens"] == 4 and b["conversas_em_dia"] == 2
assert set(zaia.chamadas) <= cz.LEITURAS
assert zaia.chamadas.count("listar_contatos") == 3       # 100 + 100 + 8
assert zaia.chamadas.count("listar_tarefas") == 4        # a_fazer (cheia) + 2 responsáveis + concluida
assert any(k[0].startswith("sem-id-") for k in banco.t["zaia_conhecimento"])   # exemplo sem id ganha id estável
# pessoas: telefone normalizado com o 9, Não contatar vira optout, CLIENT vira cliente, sem telefone fica sem pessoa
p = banco.t["pessoas"]
assert p[(TEL1,)]["optout"] is True and p[(TEL1,)].get("optout_em")
assert p[(TEL2,)]["tipo"] == "cliente"         # "(91) 8888-0002" virou 55 91 9 8888-0002
assert ("5591900000099",) in p                           # contato arquivado que só aparece na conversa
assert banco.t["zaia_contatos"][("claude-contato-3",)]["pessoa_tel"] is None
assert banco.t["zaia_contatos"][("claude-contato-1",)]["etiquetas"] == ["claude-etiqueta-1"]
# CPF: nunca gravado; mascarado nos textos e guardado só como HMAC na pessoa
tudo = json.dumps({k: list(v.values()) for k, v in banco.t.items()}, ensure_ascii=False, default=str)
assert CPF not in tudo and CPF_FMT not in tudo and "[CPF]" in tudo
assert p[(TEL1,)]["cpf_hash"] == cz.hash_cpf(CPF, "chave-de-teste")
assert p[(TEL2,)]["cpf_hash"] == cz.hash_cpf(CPF, "chave-de-teste")   # veio da tarefa
# mensagens: remetente, tipo e áudio transcrito
m = banco.t["zaia_mensagens"]
assert m[("claude-conversa-1", "W1")]["de"] == "pessoa" and m[("claude-conversa-1", "W1")]["audio_transcrito"]
assert m[("claude-conversa-1", "W3")]["de"] == "agente" and m[("claude-conversa-2", "V1")]["de"] == "equipe"
assert m[("claude-conversa-1", "W1")]["midia_url"] == "/media/abc"
# CRM: etapa pelo histórico, e o id da opção aprendido serve para o card sem histórico
cards = banco.t["zaia_cards"]
assert cards[("claude-contatocrm-1",)]["etapa"] == "Reunião"
assert cards[("claude-contatocrm-2",)]["etapa"] == "Reunião"
assert banco.t["zaia_etapas"][("claude-database-4", "Reunião")]["opcao_id"] == "op-reuniao"
assert banco.t["zaia_card_historico"][("h2",)]["de_etapa"] == "Novo"
assert banco.ler_estado("copia_zaia/crm/claude-database-4")["cursor"] == "2026-11-28T06:10:00+00:00"
# ritmo: nunca menos de 7,5 s entre leituras (8 por minuto)
assert all(abs(d - cz.INTERVALO_S) < 1e-9 or d >= cz.INTERVALO_S for d in rel.dormidas)
assert len(rel.dormidas) == reg["leituras"] - 1
# privacidade: o log e o registro da rodada só têm números
registro = json.dumps(banco.execucoes, ensure_ascii=False)
for s in SENSIVEIS:
    assert s not in log and s not in registro, s

# ---------------------------------------------------------------- 2. segunda rodada: idempotente e incremental
zaia.chamadas.clear()
antes = {k: len(v) for k, v in banco.t.items()}
reg2, log2, _ = rodada(zaia, banco, instante="2026-11-29T06:10:00")
assert reg2["completa"]
assert {k: len(v) for k, v in banco.t.items()} == antes                      # nada duplicou
assert zaia.chamadas.count("ler_conversa") == 0                              # nenhuma conversa mudou
assert zaia.chamadas.count("ler_historico_card") == 0                        # nenhum card mudou

# conversa nova mensagem + card alterado: só eles são relidos
zaia.conversas[1]["updatedAt"] = "2026-11-29T12:00:00.000Z"
zaia.conversas[1]["lastMessageAt"] = "2026-11-29T12:00:00.000Z"
zaia.conversas[0]["updatedAt"] = "2026-11-29T13:00:00.000Z"      # só o updatedAt (ler pelo MCP muda): não relê
zaia.mensagens["claude-conversa-2"].insert(0, {"id": "V2", "sender": "CONTACT", "content": "oi",
                                               "contentType": "CHAT", "createdAt": "2026-11-29T12:00:00.000Z"})
zaia.cards[1]["propertyValues"][0]["optionIds"] = ["op-fechado"]
zaia.historicos["claude-contatocrm-2"] = [{"id": "h3", "evento": "CARD_MOVED", "dados": {"from": "Reunião",
                                           "to": "Fechado"}, "autor": "x", "via": "API",
                                           "dataHora": "2026-11-29T12:00:00.000Z"}]
zaia.alterados = [zaia.cards[1]]
zaia.chamadas.clear()
reg3, _, _ = rodada(zaia, banco, instante="2026-11-30T06:10:00")
assert zaia.chamadas.count("ler_conversa") == 1 and zaia.chamadas.count("ler_historico_card") == 1
assert zaia.chamadas.count("ler_roteiro") == 0 and reg3["zaia"]["roteiros_relidos"] == 0   # segunda-feira, nada mudou
assert reg3["banco"]["mensagens"] == 5 and cards[("claude-contatocrm-2",)]["etapa"] == "Fechado"

# ---------------------------------------------------------------- 3. sumiu da Za.Ia: marca, não apaga
zaia.contatos = [c for c in zaia.contatos if c["id"] != "claude-contato-12"]
reg4, _, _ = rodada(zaia, banco, instante="2026-12-01T06:10:00")
assert banco.t["zaia_contatos"][("claude-contato-12",)]["sumiu_em"] == "2026-12-01T06:10:00+00:00"
assert reg4["zaia"]["contatos"] == reg4["banco"]["contatos"] == 207

# lista incompleta (total maior que o que veio): não marca nada como sumido
copia = cz.Copia(cz.Leitor(lambda: zaia, dormir=lambda s: None), banco, None,
                 agora=lambda: datetime(2026, 12, 2, tzinfo=timezone.utc))
copia._marcar_sumidos("zaia_contatos", 10, 207)
assert banco.contar("zaia_contatos", {"sumiu_em": ("is", "null")}) == 207

# ---------------------------------------------------------------- 4. sem a chave do HMAC: só mascara; com ela, relê
zaia2, banco2 = ZaiaFalsa(), BancoFalso()
reg, _, _ = rodada(zaia2, banco2, chave=None)
assert banco2.t["pessoas"][(TEL1,)].get("cpf_hash") is None
assert banco2.t["zaia_conversas"][("claude-conversa-1",)]["cpf_pendente"] is True
assert CPF not in json.dumps({k: list(v.values()) for k, v in banco2.t.items()}, default=str)
zaia2.chamadas.clear()
rodada(zaia2, banco2, chave="chave-nova", instante="2026-11-29T06:10:00")
assert zaia2.chamadas.count("ler_conversa") == 1                             # só a conversa com CPF pendente
assert banco2.t["pessoas"][(TEL1,)]["cpf_hash"] == cz.hash_cpf(CPF, "chave-nova")
assert banco2.t["zaia_conversas"][("claude-conversa-1",)]["cpf_pendente"] is False

# ---------------------------------------------------------------- 5. limite da Za.Ia (429)
zaia3, banco3 = ZaiaFalsa(), BancoFalso()
zaia3.limite_vezes = 2
reg, _, rel = rodada(zaia3, banco3)
assert reg["completa"] and 60 in rel.dormidas and 120 in rel.dormidas       # esperou 1 e 2 min e seguiu
zaia4, banco4 = ZaiaFalsa(), BancoFalso()
zaia4.limite_vezes = 99
reg, log, _ = rodada(zaia4, banco4)
assert not reg["completa"] and reg["erro"] == "membros: LimiteZaia" and "parcial" in log
assert len(zaia4.chamadas) == 4                                              # 1 + 3 novas tentativas, e parou

# ---------------------------------------------------------------- 6. tempo da rodada: para e continua na próxima
zaia5, banco5 = ZaiaFalsa(), BancoFalso()
rel = Relogio()
reg, _, _ = rodada(zaia5, banco5, prazo=rel.t + cz.INTERVALO_S * 15, relogio=rel)   # dá para umas 15 das ~21 leituras
assert not reg["completa"] and "TempoEsgotado" in reg["erro"]
reg, _, _ = rodada(zaia5, banco5, instante="2026-11-28T07:00:00")
assert reg["completa"] and reg["zaia"]["contatos"] == reg["banco"]["contatos"]
assert reg["banco"]["mensagens"] == 4

# carga do CRM interrompida no meio do histórico: o card já lido não é relido, e o cursor é o início da 1ª passada
zaia6, banco6 = ZaiaFalsa(), BancoFalso()
copia = cz.Copia(cz.Leitor(lambda: zaia6, dormir=lambda s: None), banco6, "k",
                 agora=lambda: datetime(2026, 11, 28, 6, 0, tzinfo=timezone.utc))
original = copia._historico
copia._historico = lambda cid: (_ for _ in ()).throw(cz.TempoEsgotado()) if cid.endswith("2") else original(cid)
copia.rodar(["crm"])
assert banco6.ler_estado("copia_zaia/crm/claude-database-4") == {"cursor": None,
                                                                   "inicio_passe": "2026-11-28T06:00:00+00:00"}
zaia6.chamadas.clear()
copia = cz.Copia(cz.Leitor(lambda: zaia6, dormir=lambda s: None), banco6, "k",
                 agora=lambda: datetime(2026, 11, 28, 7, 0, tzinfo=timezone.utc))
copia.rodar(["crm"])
assert zaia6.chamadas.count("ler_historico_card") == 1
assert banco6.ler_estado("copia_zaia/crm/claude-database-4")["cursor"] == "2026-11-28T06:00:00+00:00"

# ---------------------------------------------------------------- 7. só leitura
try:
    cz.Leitor(lambda: zaia).ler("enviar_mensagem", telefone="x", mensagem="y")
    raise AssertionError("deveria recusar")
except PermissionError:
    pass
for proibida in ("enviar", "criar", "atualizar", "editar", "excluir", "deletar", "mover", "adicionar", "remover",
                 "agendar", "salvar", "completar", "encerrar", "reabrir", "atribuir", "bloquear", "cancelar"):
    assert not any(f.startswith(proibida) for f in cz.LEITURAS), proibida

# ---------------------------------------------------------------- 8. CPF: o que mascara e o que não
assert cz.mascarar_cpf(f"cpf {CPF_FMT}.")[0] == "cpf [CPF]."
assert cz.mascarar_cpf(f"{CPF}")[0] == "[CPF]"
assert cz.mascarar_cpf("123.456.789-00")[0] == "[CPF]"            # formatado, mesmo inválido
assert cz.mascarar_cpf("ligue 91992048054")[0] == "ligue 91992048054"   # 11 dígitos soltos que não são CPF
assert cz.mascarar_cpf("5591992048054")[0] == "5591992048054"
assert cz.tel("(91) 9204-8054") == "5591992048054" and cz.tel("120363000000000000@g.us") is None

# ---------------------------------------------------------------- 9. Banco: formato das chamadas ao Supabase
pedidos = []


class Resposta:
    def __init__(self, corpo, cab):
        self.corpo, self.headers = corpo, cab

    def read(self):
        return self.corpo

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def abrir(req, timeout):
    pedidos.append(req)
    if req.get_method() == "GET" and "count=exact" in str(req.headers):
        return Resposta(b"[]", {"Content-Range": "0-0/1487"})
    return Resposta(b"", {})


bk = cz.Banco("https://exemplo.supabase.co", "sb_secret_teste", abrir=abrir, dormir=lambda s: None)
bk.gravar("zaia_contatos", [{"zaia_id": "a", "nome": "x"}, {"zaia_id": "b"}], "zaia_id")
r = pedidos[-1]
assert r.full_url == "https://exemplo.supabase.co/rest/v1/zaia_contatos?on_conflict=zaia_id"
assert r.get_header("Prefer") == "resolution=merge-duplicates,return=minimal"
assert json.loads(r.data) == [{"nome": "x", "zaia_id": "a"}, {"nome": None, "zaia_id": "b"}]
assert r.get_header("Apikey") == "sb_secret_teste" and not r.get_header("Authorization")
bk.atualizar("zaia_contatos", {"copiado_em": ("lt", "2026-11-28T06:10:00+00:00"), "sumiu_em": ("is", "null")},
             {"sumiu_em": "x"})
assert pedidos[-1].full_url.endswith("zaia_contatos?copiado_em=lt.2026-11-28T06%3A10%3A00%2B00%3A00&sumiu_em=is.null")
assert bk.contar("zaia_contatos", {"sumiu_em": ("is", "null")}) == 1487
bk.gravar("pessoas", [{"telefone": "1"}], "telefone", ignorar_existentes=True)
assert pedidos[-1].get_header("Prefer") == "resolution=ignore-duplicates,return=minimal"


def falha(req, timeout):
    raise urllib.error.HTTPError(req.full_url, 400, "x", {}, None)


try:
    cz.Banco("https://e.supabase.co", "k", abrir=falha).gravar("pessoas", [{"telefone": TEL1}], "telefone")
    raise AssertionError("deveria falhar")
except RuntimeError as e:
    assert TEL1 not in str(e) and "HTTP 400" in str(e)

# ---------------------------------------------------------------- 10. relatório só com números
texto = cz.relatorio(reg4 | {"completa": True})
assert "Contatos: Za.Ia 207, banco 207 (confere)" in texto and "Nada foi alterado na Za.Ia" in texto
assert "—" not in texto and "–" not in texto
for s in SENSIVEIS:
    assert s not in texto

# ---------------------------------------------------------------- 11. conversa com "resposta vazia" é pulada
class ZaiaVazia(ZaiaFalsa):
    def chamar_cru(self, f, **a):
        if f == "ler_conversa" and a["conversaId"] == "claude-conversa-1":
            self.chamadas.append(f)
            raise RuntimeError("Za.Ia.ler_conversa: erro na chamada — resposta vazia")
        return super().chamar_cru(f, **a)


class ZaiaVaziaSemExportar(ZaiaVazia):
    def chamar_cru(self, f, **a):
        if f == "exportar_conversa":
            self.chamadas.append(f)
            raise RuntimeError("Za.Ia.exportar_conversa: erro na chamada — resposta vazia")
        return super().chamar_cru(f, **a)


# a exportação em JSON cobre a conversa longa
zv, bv = ZaiaVazia(), BancoFalso()
regv, _, _ = rodada(zv, bv)
assert regv["completa"] and regv["zaia"]["conversas_com_erro"] == 0 and regv["zaia"]["conversas_lidas"] == 2
assert zv.chamadas.count("exportar_conversa") == 1
assert ("claude-conversa-1", "W2") in bv.t["zaia_mensagens"]
assert CPF not in json.dumps(list(bv.t["zaia_mensagens"].values()), ensure_ascii=False)
# nem a exportação veio: pula e tenta amanhã
zv, bv = ZaiaVaziaSemExportar(), BancoFalso()
regv, _, _ = rodada(zv, bv)
assert regv["completa"], regv["erro"]
assert regv["zaia"]["conversas_com_erro"] == 1 and regv["zaia"]["conversas_lidas"] == 1
assert regv["zaia"]["conversas_faltando"] == 0
assert bv.t["zaia_conversas"][("claude-conversa-1",)].get("msgs_ate") is None     # relida na próxima rodada
assert bv.t["zaia_conversas"][("claude-conversa-2",)].get("msgs_ate")

# ---------------------------------------------------------------- 12. lista que muda durante a leitura: volta extra
class ListaQueMexe:
    def __init__(self):
        self.lista, self.chamadas = [{"id": f"c{i}"} for i in range(250)], 0

    def chamar_cru(self, f, **a):
        self.chamadas += 1
        r = {"conversas": self.lista[a["offset"]:a["offset"] + a["limit"]], "total": len(self.lista)}
        if self.chamadas == 1:                    # c150 recebe mensagem e sobe para o topo depois da 1a página
            self.lista.insert(0, self.lista.pop(150))
        return r


lm = ListaQueMexe()
rel = Relogio()
lt = cz.Leitor(lambda: lm, dormir=rel.dormir, relogio=rel)
itens, total = lt.paginar("listar_conversas", "conversas")
assert len(itens) == 249 and total == 250                       # sem volta extra, uma escapa
lm2 = ListaQueMexe()
lt2 = cz.Leitor(lambda: lm2, dormir=rel.dormir, relogio=rel)
itens, total = lt2.paginar("listar_conversas", "conversas", repassar=2)
assert len(itens) == 250 and lm2.chamadas == 4                  # 3 páginas + 1 da volta extra

# ---------------------------------------------------------------- 13. conversa que a lista geral esconde: achada pelo contato
zh, bh = ZaiaFalsa(), BancoFalso()
zh.escondidas = [{"id": "claude-conversa-9", "status": "OPEN", "channel": "WHATSAPP",
                  "lastMessageAt": "2026-11-26T10:00:00.000Z", "updatedAt": "2026-11-26T10:00:00.000Z",
                  "createdAt": "2026-11-26T09:00:00.000Z"}]
zh.escondidas[0]["contact"] = {"id": "claude-contato-2"}
zh.mensagens["claude-conversa-9"] = [{"id": "Z1", "sender": "CONTACT", "content": "oi", "contentType": "CHAT",
                                      "createdAt": "2026-11-26T10:00:00.000Z"}]
regh, _, _ = rodada(zh, bh)
assert regh["completa"], regh["erro"]
assert regh["zaia"]["conversas_achadas_por_contato"] == 1
assert regh["zaia"]["contatos_conferidos"] == cz.POR_CONTATO_POR_RODADA        # limite por rodada
assert bh.t["zaia_conversas"][("claude-conversa-9",)]["pessoa_tel"]
zh.chamadas.clear()
regh2, _, _ = rodada(zh, bh, instante="2026-11-29T06:10:00")
assert ("claude-conversa-9", "Z1") in bh.t["zaia_mensagens"]                    # mensagens na rodada seguinte
regh3, _, _ = rodada(zh, bh, instante="2026-11-30T06:10:00")
vistos = bh.ler_estado("copia_zaia/sem_conversa")
assert "claude-contato-2" in vistos and len(vistos) <= 3 * cz.POR_CONTATO_POR_RODADA

print("teste_copia_zaia: tudo certo")
