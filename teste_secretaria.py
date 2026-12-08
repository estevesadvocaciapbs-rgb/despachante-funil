"""Teste da secretaria sem IA, com dados inventados (não acessa nenhum sistema)."""
from datetime import date, datetime, timezone
import secretaria as s

s.COMECO = datetime(2026, 10, 1, tzinfo=timezone.utc)
AGORA = datetime(2026, 10, 19, 14, 0, tzinfo=timezone.utc)  # segunda-feira, 11h em Belém


class FakeZ:
    def __init__(self):
        self.enviadas, self.removidas = [], []

    def chamar(self, f, **a):
        if f == "enviar_mensagem":
            self.enviadas.append((a["numero"], a["texto"]))
        elif f == "buscar_contatos":
            return {"contatos": [{"id": "c9", "phone": a["query"],
                                  "labels": [{"id": "e13", "name": "PENDÊNCIA LUCAS"}, {"id": "e7", "name": "Cliente"}]}]}
        elif f == "remover_etiqueta_contato":
            self.removidas.append(a["etiquetaId"])
        return {}


class FakeEJ:
    def __init__(self):
        self.chamadas = []

    def chamar(self, f, **a):
        self.chamadas.append((f, a))
        if f == "e_feriado":
            return {"data": {"e_feriado": a["data"] == "2026-10-28"}}
        if f == "list_publicacoes" and "codPublicacao" in a:
            lida = any(c == "atualizar_leitura_publicacao" for c, _ in self.chamadas) and not getattr(self, "trava", False)
            return {"data": [{"id": 501, "numProcesso": "0000137-11.2026.5.08.0114", "dataPublicacao": "2026-10-16",
                              "lida": lida, "status": "C" if lida else "A"}]}
        if f == "get_andamento":
            lido = any(c == "update_andamento" for c, _ in self.chamadas)
            return {"data": {"id": a["andamento_id"], "status": "C" if lido else "A",
                             "data_leitura": "2026-10-19" if lido else None}}
        if f == "list_publicacoes":
            return {"data": [{"id": 501}, {"id": 502}]}
        if f == "get_publicacao":
            return {"data": {"processo": PROC_FAKE, "dataPublicacao": "2026-10-16", "siglaDiario": "TRT8DJN",
                             "conteudoPublicacao": PUB_FAKE, "inteiroTeor": "https://pje.exemplo/doc/1"}}
        if f == "create_agenda":
            return {"data": {"id": 9001}}
        if f == "list_agenda":
            return {"data": [{"data": "2026-10-19", "hora_inicio": "14:00:00", "tipo": "AUDIENCIA", "status": "A",
                              "nome_cliente": "Cliente Teste", "descricao": "Audiência de instrução"},
                             {"data": "2026-10-19", "hora_inicio": "00:00:00", "tipo": "PRAZO", "status": "C",
                              "descricao": "já concluído"}]}
        return {"data": {}}


PROC_FAKE = {"id_processo": 777, "numero": "0000137-11.2026.5.08.0114", "nome_cliente": "Fulano de Tal",
             "nome_contrario": "Empresa Teste Ltda", "id_cliente": 55, "id_contrario": 66, "vinculo": "Autor",
             "titulo_acao": "Reclamação Trabalhista", "vara": "2ª Vara do Trabalho", "pasta": 12}
PUB_FAKE = ("Publicacao Processo: 0000137-11.2026.5.08.0114 Orgao: 2ª VARA DO TRABALHO Parte: FULANO DE TAL "
            "Polo: ATIVO Parte: EMPRESA TESTE LTDA Polo: PASSIVO Classe: ATOrd Conteudo: PODER JUDICIARIO "
            "JUSTICA DO TRABALHO RECLAMANTE: FULANO DE TAL RECLAMADO: EMPRESA TESTE LTDA INTIMACAO Fica V. Sa. "
            "intimado para apresentar contrarrazoes ao recurso da reclamada, no prazo de 8 dias. Nada mais. "
            "|comunicacao_id: 123|")


def msg(i, sender, texto, quando):
    return {"id": f"claude-mensagem-{i}", "sender": sender, "contentType": "CHAT", "content": texto,
            "createdAt": quando}


RESUMO = ("*Bom dia, Dra. Fernanda!* ☀️\n_Resumo de 16/10/2026_\n\n*📌 Publicações (2)*\n"
          "1. *0000137-11.2026.5.08.0114* — 2ª Vara do Trabalho\n   Fulano x Empresa\n   Intimação para manifestação\n"
          "   🔖 P-7925421011\n"
          "2. *0814563-68.2026.8.14.0040* — 1ª Vara Cível\n   Beltrana x Banco\n   Prazo de 15 dias\n   🔖 P-7925421099\n\n"
          "*📂 Andamentos (1)*\nA1. *0001261-22.2026.5.08.0130* — Ciclano: juntada de petição\n   🔖 A-111,112\n"
          "A2. *0809623-10.2026.8.14.0040* — Sicrano: audiência redesignada\n   📨 só no PJe\n"
          "   🔖 E-0809623-10.2026.8.14.0040\n")
FERN = s.ADVOGADAS_RESUMO[0]


def rodar_resumo(conversa):
    z, ej = FakeZ(), FakeEJ()
    s.comandos_do_resumo(z, lambda: ej, FERN, conversa, AGORA, {})
    return z, ej


# ---- leitura dos itens do resumo
it = s.itens_do_resumo(RESUMO)
assert it["1"]["ref"] == ("P", "7925421011") and it["A1"]["ref"] == ("A", "111,112")
assert it["A2"]["ref"][0] == "E" and it["2"]["processo"].startswith("0814563")
print("OK — itens do resumo")

# ---- formatos aceitos e ignorados
assert s.classificar_linha("Lida 1.")[0] == "LIDA"
assert s.classificar_linha("LIDAS 1, 3 e A2")[0] == "LIDA"
assert s.classificar_linha("lida todas")[0] == "LIDA"
assert s.classificar_linha("PRAZO 2 13/10 contestar")[0] == "PRAZO"
assert s.classificar_linha("agende na minha agenda Fernanda, atendimento teste para o dia 15/10/2026")[0] == "AGENDAR"
assert s.classificar_linha("MINHA AGENDA") == ("MINHA AGENDA", "")
assert s.classificar_linha("agenda Lucas") == ("AGENDA", "lucas")
for conversa in ("agenda a cliente para amanhã", "Lida a mensagem?", "Ok", "prazo do João é amanhã", "Não sei"):
    assert s.classificar_linha(conversa) is None, conversa
print("OK — só formatos exatos viram comando")

# ---- LIDA de publicação, andamento e evento só do PJe
s._feitos.clear()
conv = [msg(1, "AGENT", RESUMO, "2026-10-19T10:36:00.000Z"),
        msg(2, "CONTACT", "LIDA 1 A1 A2", "2026-10-19T13:00:00.000Z")]
z, ej = rodar_resumo(conv)
nomes = [c[0] for c in ej.chamadas]
assert nomes.count("atualizar_leitura_publicacao") == 2  # a publicação e a cópia 502
assert [c[1]["andamento_id"] for c in ej.chamadas if c[0] == "update_andamento"] == [111, 112]
texto = z.enviadas[0][1]
assert z.enviadas[0][0] == FERN["tel"] and "✅ Lida: item 1" in texto and "Ciente: item A2" in texto
assert s.marca(conv[1]) in texto
# na rodada seguinte a resposta já está na conversa: não executa de novo
s._feitos.clear()
z2, ej2 = rodar_resumo(conv + [msg(3, "AGENT", texto, "2026-10-19T13:02:00.000Z")])
assert not z2.enviadas and not ej2.chamadas
print("OK — LIDA executa uma vez só")

# ---- caso de 29/10: "lida 2 manter 1" numa linha; publicação descartada; erro de um item não trava o outro
assert [c for _, c in s.linhas_de_comando("lida 2 manter 1")] == [("LIDA", "2"), ("MANTER", "1")]
assert [c[0] for _, c in s.linhas_de_comando("lida 1 2 , manter 2 1")] == ["LIDA", "MANTER"]
assert len(s.linhas_de_comando("CLIENTE 1: a carta foi lida 2 vezes")) == 1
assert s.motivo_erro(RuntimeError("Error calling tool 'x': HTTP error 422: Unprocessable Entity - {'errors': "
                                  "[{'field': '', 'message': 'Publicação descartada não pode'}]}")) == "Publicação descartada não pode"


class EJDescartada(FakeEJ):
    def chamar(self, f, **a):
        if f == "list_publicacoes" and a.get("codPublicacao") == "7925421099":
            self.chamadas.append((f, a))
            return {"data": [{"id": 601, "status": "D", "lida": False}]}
        if f == "atualizar_leitura_publicacao" and a["publicacao_id"] == 601:
            raise RuntimeError("não devia tentar")
        return super().chamar(f, **a)


s._feitos.clear()
z, ej = FakeZ(), EJDescartada()
s.comandos_do_resumo(z, lambda: ej, FERN, [msg(1, "AGENT", RESUMO, "2026-10-19T10:36:00.000Z"),
                                           msg(5, "CONTACT", "lida 2 1", "2026-10-19T13:00:00.000Z")], AGORA, {})
texto = z.enviadas[0][1]
assert "item 2" in texto and "descartada" in texto and "✅ Lida: item 1" in texto and "⚠️" not in texto
print("OK — descartada não dá erro, e LIDA/MANTER na mesma linha")

# ---- PRAZO: data interna 2 dias úteis antes, pulando fim de semana e feriado
s._feitos.clear()
z, ej = rodar_resumo([msg(1, "AGENT", RESUMO, "2026-10-19T10:36:00.000Z"),
                      msg(4, "CONTACT", "PRAZO 2 29/10 contestar", "2026-10-19T13:00:00.000Z")])
ag = [c[1] for c in ej.chamadas if c[0] == "create_agenda"][0]
assert ag["tipo"] == "PRAZO" and ag["data_fim"] == "2026-10-29" and ag["data"] == "2026-10-26"  # 28 é feriado
assert ag["id_advogado"] == 378457 and "id_advogado2" not in ag and ag["processo"] == 777
assert ag["codigo_publicacao"] == "7925421099" and s.texto_da_descricao(ag["descricao"]).startswith("CONTESTAR | Fulano de Tal x Empresa")
assert "(criado pelo WhatsApp)" in ag["descricao"] and "apresentar contrarrazoes" in ag["descricao"]
assert ag["cliente"] == 55 and ag["contrario"] == 66
assert "✅ Prazo criado: item 2" in z.enviadas[0][1] and "interno 26/10" in z.enviadas[0][1]
assert "Para escolher outra" in z.enviadas[0][1]
assert not any(c[0] in ("atualizar_leitura_publicacao", "update_andamento") for c in ej.chamadas)  # D104
print("OK — PRAZO com data interna em dia útil, sem marcar como lida")

# ---- PRAZO: o advogado escolhe a data fatal e a interna (23/10)
H = date(2026, 10, 19)
assert s.datas_do_prazo("fatal 29/10 interno 22/10 contestar", H) == (date(2026, 10, 29), date(2026, 10, 22))
assert s.datas_do_prazo("interna: 22/10, fatal: 29/10", H) == (date(2026, 10, 29), date(2026, 10, 22))
assert s.datas_do_prazo("29/10 22/10 contestar", H) == (date(2026, 10, 29), date(2026, 10, 22))
assert s.datas_do_prazo("22/10 29/10", H) == (date(2026, 10, 29), date(2026, 10, 22))
assert s.datas_do_prazo("29/10 contestar", H) == (date(2026, 10, 29), None)
assert s.datas_do_prazo("fatal 29/10 int 27/10", H) == (date(2026, 10, 29), date(2026, 10, 27))
assert s.datas_do_prazo("interno 27/10", H) == (None, None)
s._feitos.clear()
z, ej = rodar_resumo([msg(1, "AGENT", RESUMO, "2026-10-19T10:36:00.000Z"),
                      msg(40, "CONTACT", "PRAZO 2 fatal 29/10 interno 21/10 contestar", "2026-10-19T13:00:00.000Z")])
ag = [c[1] for c in ej.chamadas if c[0] == "create_agenda"][0]
assert ag["data_fim"] == "2026-10-29" and ag["data"] == "2026-10-21" and s.texto_da_descricao(ag["descricao"]).startswith("CONTESTAR")
assert "interno 21/10" in z.enviadas[0][1] and "Para escolher outra" not in z.enviadas[0][1]
s._feitos.clear()
z, ej = rodar_resumo([msg(1, "AGENT", RESUMO, "2026-10-19T10:36:00.000Z"),
                      msg(41, "CONTACT", "PRAZO 2 fatal 22/10 interno 29/10", "2026-10-19T13:00:00.000Z")])
assert not [c for c in ej.chamadas if c[0] == "create_agenda"] and "depois da fatal" in z.enviadas[0][1]
print("OK — PRAZO com data fatal e interna escolhidas pelo advogado")

# ---- LIDA conferida no EasyJur: se continuar pendente, avisa
s._feitos.clear()
z, ej = FakeZ(), FakeEJ()
ej.trava = True
s.comandos_do_resumo(z, lambda: ej, FERN, [msg(1, "AGENT", RESUMO, "2026-10-19T10:36:00.000Z"),
                                           msg(42, "CONTACT", "LIDA 1", "2026-10-19T13:00:00.000Z")], AGORA, {})
assert "⚠️" in z.enviadas[0][1] and "ainda mostra pendente" in z.enviadas[0][1]
print("OK — LIDA conferida no EasyJur")

# ---- AGENDAR: sem hora pergunta; com início e fim grava
s._feitos.clear()
z, ej = rodar_resumo([msg(5, "CONTACT", "Agendar 22/10 atendimento Patrícia", "2026-10-19T13:00:00.000Z")])
assert not ej.chamadas and "❓ Qual horário" in z.enviadas[0][1]
s._feitos.clear()
z, ej = rodar_resumo([msg(6, "CONTACT", "Agendar atendimento hoje 19/10/2026 as 16:30 até as 16:45, demarcar no google agenda",
                          "2026-10-19T13:00:00.000Z")])
ag = [c[1] for c in ej.chamadas if c[0] == "create_agenda"][0]
assert (ag["tipo"], ag["data"], ag["hora_inicio"], ag["hora_fim"]) == ("ATENDIMENTO", "2026-10-19", "16:30", "16:45")
assert "Google" in z.enviadas[0][1]
s._feitos.clear()
z, ej = rodar_resumo([msg(7, "CONTACT", "AGENDAR 1, 21/10 as 16:00. ASSUNTO: olhar decisão do processo",
                          "2026-10-19T13:00:00.000Z")])
ag = [c[1] for c in ej.chamadas if c[0] == "create_agenda"][0]
assert ag["hora_inicio"] == "16:00" and ag["hora_fim"] == "17:00" and ag["tipo"] == "TAREFA"
assert ag["descricao"].startswith("olhar decisão do processo")
print("OK — AGENDAR")

# ---- MINHA AGENDA lista só o que está em aberto
s._feitos.clear()
z, ej = rodar_resumo([msg(8, "CONTACT", "minha agenda", "2026-10-19T13:00:00.000Z")])
assert "Audiência de instrução" in z.enviadas[0][1] and "já concluído" not in z.enviadas[0][1]
print("OK — MINHA AGENDA")

# ---- comando antigo (mais de 24 h) é ignorado
s._feitos.clear()
z, ej = rodar_resumo([msg(1, "AGENT", RESUMO, "2026-10-16T10:36:00.000Z"),
                      msg(9, "CONTACT", "LIDA 1", "2026-10-17T10:00:00.000Z")])
assert not z.enviadas and not ej.chamadas
print("OK — comando antigo ignorado")

# ---- pendências do Dr. Lucas
REL = ("📋 *PENDÊNCIAS DR. LUCAS — 19/10/2026 — 17:30*\n━━━━━━━━\nTotal: 3 pendência(s)\n\n"
       "*[1]) MARIA TESTE* — 📞 5594900000001\n⚡ Urgência: ALTA\n✍️ Sugestão: \"Olá, Maria! Recebi seus documentos.\"\n\n"
       "*2) JOSÉ TESTE* — 📞 5594900000002\n✍️ Sugestão: \"Olá, José! ⟨informar o andamento⟩.\"  ⚠️ completar com EDITAR ou áudio\n\n"
       "*3) ANA TESTE* — 📞 5594900000003\n✍️ Sugestão: \"Olá, Ana! Vou verificar e te retorno.\"\n\n"
       "━━━━━━━━\n*Para responder aos clientes por aqui:*\n• *OK 2* — envia a sugestão 2\n")
_, itens = s.relatorio_lucas([msg(20, "AGENT", REL, "2026-10-18T20:39:00.000Z")], "2026-10-19")
assert set(itens) == {"1", "2", "3"} and itens["2"]["alerta"] and not itens["1"]["alerta"]


def rodar_lucas(texto):
    s._feitos.clear()
    z = FakeZ()
    conv = [msg(20, "AGENT", REL, "2026-10-18T20:39:00.000Z"), msg(21, "CONTACT", texto, "2026-10-19T12:00:00.000Z")]
    s.aprovacoes_lucas(z, conv, AGORA, {})
    return z


z = rodar_lucas("OK 1 2\nNão 3")
assert z.enviadas[0] == ("5594900000001", "*Dr. Lucas*:\nOlá, Maria! Recebi seus documentos.")
conf = z.enviadas[-1]
assert conf[0] == s.DR_LUCAS["tel"] and "✅ Enviado para MARIA TESTE (item 1)" in conf[1]
assert "❓ Item 2" in conf[1] and "⏭️ Item 3" in conf[1] and len(z.enviadas) == 2 and z.removidas == ["e13", "e13"]
assert "⏭️ Item 3 (ANA TESTE) não enviado e tirei a etiqueta PENDÊNCIA LUCAS" in conf[1]
# NÃO TODAS e NÃO 1 2: nada vai ao cliente e a etiqueta sai de cada um (13/11, caso José Wilson)
z = rodar_lucas("Não todas")
assert len(z.enviadas) == 1 and z.removidas == ["e13"] * 3 and z.enviadas[0][1].count("⏭️") == 3
z = rodar_lucas("não 1 e 3")
assert len(z.enviadas) == 1 and z.removidas == ["e13"] * 2 and "Item 2" not in z.enviadas[0][1]
z = rodar_lucas("EDITAR 2: Olá, José! O processo está concluso para sentença.\nAssim que sair, aviso.")
assert z.enviadas[0] == ("5594900000002", "*Dr. Lucas*:\nOlá, José! O processo está concluso para sentença.\nAssim que sair, aviso.")
z = rodar_lucas("ok todas")
assert [e[0] for e in z.enviadas[:-1]] == ["5594900000001", "5594900000003"]
z = rodar_lucas("Não lembrava disso")
assert not z.enviadas
print("OK — pendências do Dr. Lucas")

# ---- datas
assert s.data_br("13/10", date(2026, 10, 19)) == date(2027, 10, 13)
assert s.data_br("20/10", date(2026, 10, 19)) == date(2026, 10, 20)
assert s.horas("21/10 as 16:00") == ("16:00", None) and s.horas("19/10 14h30 até 15h") == ("14:30", "15:00")
print("OK — datas e horas")

# ---- aviso ao cliente a partir do resumo (CLIENTE 1 / CLIENTE A1: texto)
RESUMO_CLI = RESUMO.replace(
    "   🔖 P-7925421011\n",
    "   🔖 P-7925421011\n   📲 Para o cliente *Fulano* (📞 5594900000011):\n"
    "   \"Olá, Fulano! Saiu uma intimação no seu processo e já estamos cuidando.\"\n").replace(
    "   🔖 A-111,112\n",
    "   🔖 A-111,112\n   📲 Para o cliente *Ciclano* (📞 5594900000012):\n   \"Olá, Ciclano! ⟨completar⟩\"\n")
ras = s.rascunhos_cliente(RESUMO_CLI)
assert ras["1"] == {"nome": "Fulano", "tel": "5594900000011",
                    "texto": "Olá, Fulano! Saiu uma intimação no seu processo e já estamos cuidando."}
assert "2" not in ras and ras["A1"]["tel"] == "5594900000012"
assert s.itens_do_resumo(RESUMO_CLI)["1"]["ref"] == ("P", "7925421011")  # o 📲 não atrapalha o LIDA
assert s.classificar_linha("Cliente 1 e A1")[0] == "CLIENTE"
assert s.classificar_linha("CLIENTE T TODOS")[0] == "CLIENTE"
assert s.classificar_linha("cliente 2: Olá, Beltrana!")[0] == "CLIENTE_TEXTO"
assert s.classificar_linha("cliente ligou hoje") is None
s._feitos.clear()
z, ej = rodar_resumo([msg(1, "AGENT", RESUMO_CLI, "2026-10-19T10:36:00.000Z"),
                      msg(30, "CONTACT", "CLIENTE 1 A1\nLIDA 2", "2026-10-19T13:00:00.000Z")])
assert z.enviadas[0] == ("5594900000011", "*Dra. Fernanda Mesquita*:\nOlá, Fulano! Saiu uma intimação no seu "
                                          "processo e já estamos cuidando.")
conf = z.enviadas[-1][1]
assert "✅ Cliente avisado: item 1 — Fulano" in conf and "❓ O rascunho do item A1 está incompleto" in conf
assert "✅ Lida: item 2" in conf and len(z.enviadas) == 2
# repetir CLIENTE 1 depois do envio não manda de novo
s._feitos.clear()
z, ej = rodar_resumo([msg(1, "AGENT", RESUMO_CLI, "2026-10-19T10:36:00.000Z"),
                      msg(31, "AGENT", conf, "2026-10-19T13:01:00.000Z"),
                      msg(32, "CONTACT", "cliente 1", "2026-10-19T13:30:00.000Z")])
assert len(z.enviadas) == 1 and "já foi enviado" in z.enviadas[0][1]
# texto do advogado, em duas linhas
s._feitos.clear()
z, ej = rodar_resumo([msg(1, "AGENT", RESUMO_CLI, "2026-10-19T10:36:00.000Z"),
                      msg(33, "CONTACT", "CLIENTE A1: Olá, Ciclano!\nO juiz marcou audiência.", "2026-10-19T13:00:00.000Z")])
assert z.enviadas[0] == ("5594900000012", "*Dra. Fernanda Mesquita*:\nOlá, Ciclano!\nO juiz marcou audiência.")
# item sem rascunho
s._feitos.clear()
z, ej = rodar_resumo([msg(1, "AGENT", RESUMO_CLI, "2026-10-19T10:36:00.000Z"),
                      msg(34, "CONTACT", "cliente 2", "2026-10-19T13:00:00.000Z")])
assert len(z.enviadas) == 1 and "não tem rascunho" in z.enviadas[0][1]
print("OK — CLIENTE a partir do resumo")

# ---- retorno mensal (itens T) no privado do Dr. Lucas: só CLIENTE é executado ali
import retorno as rt
proc = {"numero": "0810786-75.2026.8.14.0040", "ultimo_andamento": "10/09/2026 - Conclusos para julgamento"}
assert "está com o juiz" in rt.frase_processo(proc) and "10/09/2026" in rt.frase_processo(proc)
assert rt.frase_processo({"tipo_processo": "administrativo"}).startswith("o seu requerimento")
partes = rt.mensagens(rt.ADVOGADOS[344268], [("Maria Teste", "5594900000021", [proc])])
assert len(partes) == 1 and partes[0].startswith(s.INICIO_RETORNO)
ras = s.rascunhos_cliente(partes[0])
assert ras["T1"]["tel"] == "5594900000021" and ras["T1"]["texto"].startswith("Olá, Maria! Passando para dar notícias")
grande = rt.mensagens(rt.ADVOGADOS[344269], [(f"Cliente {i}", f"55949000001{i:02d}", [proc]) for i in range(20)])
assert len(grande) > 1 and all(len(p) < 3800 for p in grande) and "(1/" in grande[0]
assert len(s.rascunhos_cliente("\n".join(grande))) == 20
s._feitos.clear()
z = FakeZ()
conv = [msg(40, "AGENT", partes[0], "2026-10-19T12:00:00.000Z"),
        msg(41, "CONTACT", "CLIENTE T TODOS\nAGENDAR 22/10 14h teste", "2026-10-19T13:00:00.000Z")]
s.comandos_do_resumo(z, lambda: FakeEJ(), s.DR_LUCAS, conv, AGORA, {}, so_cliente=True)
assert z.enviadas[0][0] == "5594900000021" and z.enviadas[0][1].startswith("*Dr. Lucas*:\nOlá, Maria!")
assert "📅" not in z.enviadas[-1][1]  # o AGENDAR do Dr. Lucas fica para o Secretário com IA
# fatia: cada cliente cai em exatamente um dia a cada 20 dias úteis
from datetime import timedelta as _td
dias = [date(2026, 10, 19) + _td(days=i) for i in range(28)]
uteis = [d for d in dias if d.weekday() < 5]
assert sum(rt.da_fatia(686470823, d) for d in uteis[:20]) == 1
print("OK — retorno mensal")

# ---- retorno mensal de ponta a ponta (sistemas falsos)
HOJE_R = datetime(2026, 10, 20, 12, 30, tzinfo=timezone.utc)  # terça, 9h30 em Belém
idx = rt.dia_util_indice(date(2026, 10, 20)) % rt.CICLO
cid_sim, cid_nao, cid_contato = 1000 * rt.CICLO + idx, 1000 * rt.CICLO + (idx + 1) % rt.CICLO, 2000 * rt.CICLO + idx


class EJR(FakeEJ):
    def chamar(self, f, **a):
        self.chamadas.append((f, a))
        if f == "list_processos":
            return {"data": [{"id_cliente": c, "nome_cliente": n, "id_advogado": adv, "numero": "0001-1",
                              "ultimo_andamento": "01/09/2026 - Juntada de petição"}
                             for c, n, adv in ((cid_sim, "JOANA TESTE", 378457), (cid_nao, "PEDRO", 344269),
                                               (cid_contato, "RITA TESTE", 354290))],
                    "meta": {"total_pages": 1}}
        if f == "get_pessoa":
            return {"data": {"celular": "(94) 99000-%04d" % (a["pessoa_id"] // 1000)}}
        return super().chamar(f, **a)


class ZR(FakeZ):
    def chamar(self, f, **a):
        if f == "buscar_conversa_por_telefone":
            return {"conversa": {"id": a["telefone"], "lastMessageAt": "2026-10-15T12:00:00Z"}}
        if f == "ler_conversa":
            if a["conversaId"].endswith("%04d" % (cid_contato // 1000)):  # Rita recebeu mensagem da advogada
                return {"messages": [msg(50, "USER", "*Dra Danielle Esteves*: Olá!", "2026-10-10T12:00:00Z")]}
            return {"messages": []}
        return super().chamar(f, **a)


rt._estado["feito"] = None
z, ej = ZR(), EJR()
rt.rodada(z, lambda: ej, HOJE_R, {})
assert len(z.enviadas) == 1 and z.enviadas[0][0] == "5594991742534"   # só a Joana, para a Dra. Fernanda
assert "*Joana Teste*" in z.enviadas[0][1] and "foram juntados documentos" in z.enviadas[0][1]
assert sum(1 for c in ej.chamadas if c[0] == "get_pessoa") == 2          # Pedro nem é consultado hoje
n_antes = len(ej.chamadas)
rt.rodada(z, lambda: ej, HOJE_R, {})                                    # segunda chamada no mesmo dia: nada
assert len(ej.chamadas) == n_antes and len(z.enviadas) == 1
print("OK — retorno mensal de ponta a ponta")

# ---- número do item com zero na frente (caso real 21/10: "lida 01", "Lida 03")
assert s.num_item("01") == "1" and s.num_item("a02") == "A2" and s.num_item("10") == "10" and s.num_item("0") == "0"
s._feitos.clear()
z, ej = rodar_resumo([msg(1, "AGENT", RESUMO, "2026-10-19T10:36:00.000Z"),
                      msg(60, "CONTACT", "lida 01\n\nLida 02\nLIDA A01", "2026-10-19T13:00:00.000Z")])
conf = z.enviadas[0][1]
assert "✅ Lida: item 1" in conf and "✅ Lida: item 2" in conf and "✅ Lida: item A1" in conf and "❓" not in conf, conf
print("OK — item com zero na frente")

# ---- resumo com assinatura "*Annie*:" na 1ª linha (caso real 21/10: caía no resumo da véspera)
ONTEM = RESUMO.replace("0000137-11.2026.5.08.0114", "0000720-41.2025.5.08.0131")
HOJE = "*Annie*:\n" + RESUMO_CLI
s._feitos.clear()
z, ej = rodar_resumo([msg(1, "AGENT", ONTEM, "2026-10-18T10:36:00.000Z"),
                      msg(2, "AGENT", HOJE, "2026-10-19T10:36:00.000Z"),
                      msg(70, "CONTACT", "Lida 01, lida 02 e lida 07\nCLIENTE 1", "2026-10-19T13:00:00.000Z")])
conf = z.enviadas[-1][1]
assert "✅ Lida: item 1 — 0000137-11" in conf and "0000720-41" not in conf, conf
assert "❓ Não achei o item 7 no resumo de 19/10. Os itens dele são: 1, 2, A1, A2." in conf and "*LIDA 1 2*" in conf, conf
assert "✅ Cliente avisado: item 1 — Fulano" in conf
assert s.sem_assinatura("*Annie*:\n*Bom dia, Dra. X!* ☀️") == "*Bom dia, Dra. X!* ☀️"
assert s.sem_assinatura("*Bom dia, Dra. X!* ☀️") == "*Bom dia, Dra. X!* ☀️"
print("OK — resumo com assinatura da Annie e erro que ensina o formato")

# ---- sem resumo: explica para que servem os comandos
s._feitos.clear()
z, ej = rodar_resumo([msg(71, "CONTACT", "LIDA 2", "2026-10-19T13:00:00.000Z")])
assert "valem para o resumo das 7h30" in z.enviadas[0][1]
print("OK — aviso quando não há resumo")

# ---- retorno mensal enviado com assinatura: reconhecido como já enviado hoje e contato do advogado
class ZA(FakeZ):
    def chamar(self, f, **a):
        if f == "buscar_conversa_por_telefone":
            return {"conversa": {"id": "x", "lastMessageAt": "2026-10-20T12:00:00Z"}}
        if f == "ler_conversa":
            return {"messages": [msg(80, "AGENT", "*Annie*:\n" + s.INICIO_RETORNO + " aos clientes*\nT1...",
                                     "2026-10-20T12:40:00Z"),
                                 msg(81, "AGENT", "*Annie*:\n*Dra. Fernanda Mesquita:*\nOlá!", "2026-10-20T12:45:00Z")]}
        return super().chamar(f, **a)
assert rt.ja_enviado_hoje(ZA(), rt.ADVOGADOS[378457], date(2026, 10, 20))
assert rt.teve_contato(ZA(), "5594900000099", HOJE_R)
print("OK — retorno mensal reconhece mensagens com assinatura")

# ---- mensagem ao cliente em nome do advogado: sem "Annie" e sem reenvio no timeout (casos de 22/10)
class ZAssinatura:
    def __init__(self, timeout=False):
        self.timeout, self.envios = timeout, []

    def chamar(self, f, **a):
        if f == "enviar_mensagem":
            self.envios.append(a)
            if self.timeout:
                raise RuntimeError("Za.Ia: sem conexão — The read operation timed out")
        return {}


z = ZAssinatura()
assert s.enviar_ao_cliente(z, "5594900000099", s.DR_LUCAS["assinatura"], "Olá!") is True
assert z.envios[0]["assinatura"] == "nenhuma" and z.envios[0]["texto"] == "*Dr. Lucas*:\nOlá!"
z = ZAssinatura(timeout=True)
assert s.enviar_ao_cliente(z, "5594900000099", s.DR_LUCAS["assinatura"], "Olá!") is False
assert len(z.envios) == 1  # um envio só: nada de reenviar quando a Za.Ia demora
fonte = open("secretaria.py", encoding="utf-8").read()
assert 'assinatura="ia", numero=r["tel"]' not in fonte and 'assinatura="ia", numero=it["tel"]' not in fonte
print("OK — mensagem ao cliente sai só com a assinatura do advogado e não é reenviada no timeout")

# ---- 05/11: timeout no envio ao cliente: confere sozinho, reenvia uma vez depois de 15 min, só então avisa
from datetime import datetime as _D, timedelta as _T, timezone as _TZ
class _ZC:
    def __init__(s, aparece): s.env, s.aparece = [], aparece
    def chamar(s, f, **a):
        s.env.append((f, a))
        if f == "buscar_conversa_por_telefone":
            return {"conversa": {"id": "cv"}}
        if f == "ler_conversa":
            return {"messages": [{"sender": "USER", "content": "*Dr. Lucas*\nSeu processo foi distribuído.",
                                  "createdAt": "2026-11-05T15:01:00.000Z"}] if s.aparece else []}
        return {}
_t0 = _D(2026, 11, 5, 15, 0, tzinfo=_TZ.utc)
s._estado["a_conferir"] = []
s.conferir_depois("5594900000099", "*Dr. Lucas*", "Seu processo foi distribuído.", "5594900000001", "a mensagem do item 3 (Teste)", _t0)
_z = _ZC(True)
s.conferir_envios(_z, _t0 + _T(minutes=1))
assert not _z.env  # cedo demais
s.conferir_envios(_z, _t0 + _T(minutes=4))
assert [a["texto"] for f, a in _z.env if f == "enviar_mensagem"] == ["✅ Confirmado: a mensagem do item 3 (Teste) chegou ao cliente."]
assert s._estado["a_conferir"] == []
# não apareceu: não reenvia nunca; aos 15 min avisa o advogado
s.conferir_depois("5594900000099", "*Dr. Lucas*", "Seu processo foi distribuído.", "5594900000001", "a mensagem do item 4 (Teste)", _t0)
_z = _ZC(False)
s.conferir_envios(_z, _t0 + _T(minutes=4))
assert not [1 for f, a in _z.env if f == "enviar_mensagem"]
s.conferir_envios(_z, _t0 + _T(minutes=16))
_env = [a for f, a in _z.env if f == "enviar_mensagem"]
assert len(_env) == 1 and _env[0]["numero"] == "5594900000001" and _env[0]["texto"].startswith("⚠️"), _env
assert s._estado["a_conferir"] == []
print("OK — timeout no envio ao cliente: confere sozinho e avisa ✅; sem reenvio")


# ---- OK n: prazo pelo workflow sugerido (modo oficial, 28/11). As datas vêm do EasyJur, nunca do programa.
RESUMO_WF = RESUMO.replace("   🔖 P-7925421099\n",
                           "   🔖 P-7925421099\n   ⚙️ Workflow sugerido: CONTESTACAO CIVEL - 15 dias uteis (161625)\n")


class EJWorkflow(FakeEJ):
    def __init__(self, ja_tem=None):
        super().__init__()
        self.agendas = list(ja_tem or [])

    def chamar(self, f, **a):
        if f == "list_agenda" and "cod_publicacao" in a:
            self.chamadas.append((f, a))
            return {"data": [x for x in self.agendas if x["cod"] == a["cod_publicacao"]]}
        if f == "create_agenda" and a.get("subtipo"):
            self.chamadas.append((f, a))
            # o EasyJur calcula as datas pelo workflow e devolve a agenda
            self.agendas.append({"id": 9100, "cod": a["codigo_publicacao"], "status": "A", "data": "2026-11-04",
                                 "data_fim": "2026-11-06", "descricao": a["descricao"]})
            return {"data": {"id": 9100}}
        if f == "update_agenda":
            self.chamadas.append((f, a))
            return {"data": {}}
        return super().chamar(f, **a)


it = s.itens_do_resumo(RESUMO_WF)
assert it["2"]["workflow"] == (161625, "CONTESTACAO CIVEL - 15 dias uteis") and it["1"]["workflow"] is None
assert s.classificar_linha("OK 2") == ("OK", "2") and s.classificar_linha("ok 1 3 e 2")[0] == "OK"
assert s.classificar_linha("OK 2 161669") == ("OK", "2 161669")
for conversa in ("Ok", "ok obrigada", "ok 2 minutos", "OK, 15h"):
    assert s.classificar_linha(conversa) is None, conversa

s._feitos.clear()
z, ej = FakeZ(), EJWorkflow()
s.comandos_do_resumo(z, lambda: ej, FERN, [msg(1, "AGENT", RESUMO_WF, "2026-10-19T10:36:00.000Z"),
                                           msg(60, "CONTACT", "OK 2 1", "2026-10-19T13:00:00.000Z")], AGORA, {})
ag = [c[1] for c in ej.chamadas if c[0] == "create_agenda"]
assert len(ag) == 1, ag  # o item 1 não tem workflow: não cria
ag = ag[0]
assert ag["subtipo"] == 161625 and ag["data_publicacao"] == "2026-10-16" and ag["codigo_publicacao"] == "7925421099"
assert ag["tipo"] == "PRAZO" and ag["id_advogado"] == 378457 and "id_advogado2" not in ag and ag["processo"] == 777
assert "data" not in ag and "data_fim" not in ag  # quem calcula é o EasyJur
d = s.texto_da_descricao(ag["descricao"])  # pedido do Dr. Lucas (02/12): cliente, processo, o que fazer, por quê e a origem
assert d.splitlines()[0] == "CONTESTACAO CIVEL | Fulano de Tal x Empresa Teste Ltda | Proc. 0000137-11.2026.5.08.0114", d
assert "O que fazer: CONTESTACAO CIVEL (CONTESTACAO CIVEL - 15 dias uteis)" in d and "cliente é autor" in d
assert "Por quê (publicação de 16/10 no TRT8DJN)" in d and "Fica V. Sa. intimado para apresentar contrarrazoes" in d
assert "PODER JUDICIARIO" not in d and "comunicacao_id" not in d and "https://pje.exemplo/doc/1" in d
assert "OK pelo WhatsApp (Dra. Fernanda, item 2 do resumo)" in d
assert ag["cliente"] == 55 and ag["contrario"] == 66
texto = z.enviadas[0][1]
assert "✅ Prazo cadastrado: item 2" in texto and "fatal 06/11, interno 04/11" in texto and "CONTESTACAO CIVEL" in texto
assert not [c for c in ej.chamadas if c[0] == "update_agenda"] and "contei a menos" not in texto   # sem dúvida
assert "❓ O item 1" in texto and "sem workflow sugerido" in texto
assert not any(c[0] == "atualizar_leitura_publicacao" for c in ej.chamadas)  # OK não marca como lida (D104)
print("OK — OK n cadastra pelo workflow sugerido, com cliente, processo e motivo na descrição")

# ---- "Na dúvida, conta a menos" (Dr. Lucas, 04/12/2026): nunca sugerir data posterior à correta
from datetime import date as _d


class EJSemFeriado:
    def chamar(self, f, **a):
        assert f == "e_feriado", f
        return {"data": {"e_feriado": False}}


s._feriados.clear()
ejf = EJSemFeriado()
assert s.feriado_duvidoso(_d(2026, 12, 8)) and s.feriado_duvidoso(_d(2027, 2, 10))   # Dia da Justiça; Cinzas 2027
assert s.feriado_duvidoso(_d(2027, 5, 27)) and not s.feriado_duvidoso(_d(2026, 12, 9))  # Corpus Christi 2027
# interno contado para trás: 08/12 (duvidoso) não conta como dia útil → interno mais cedo (07/12, e não 08/12)
assert s.dias_uteis_antes(ejf, _d(2026, 12, 10), 2, _d(2026, 12, 1)) == _d(2026, 12, 7)
assert s.dias_uteis_antes(ejf, _d(2026, 12, 18), 2, _d(2026, 12, 1)) == _d(2026, 12, 16)   # sem dúvida: igual
# início da contagem: a mais cedo entre a publicação e o 1º dia útil depois da disponibilização
assert s.referencia_segura(ejf, {"dataPublicacao": "2026-12-04", "dataDisponibilizacao": "2026-12-03"}) == (_d(2026, 12, 4), "")
r, motivo = s.referencia_segura(ejf, {"dataPublicacao": "2026-12-08", "dataDisponibilizacao": "2026-12-03"})
assert r == _d(2026, 12, 4) and "a mais cedo" in motivo, (r, motivo)
r, motivo = s.referencia_segura(ejf, {"dataDisponibilizacao": "2026-12-04"})   # sexta: sem publicação, vale a própria
assert r == _d(2026, 12, 4) and "disponibilização" in motivo
assert s.referencia_segura(ejf, {}) == (None, "")


class EJDuvida(EJWorkflow):
    """O EasyJur dá interno 08/12 (conta 08/12 como útil); o robô puxa para 07/12 e avisa."""
    def chamar(self, f, **a):
        if f == "create_agenda" and a.get("subtipo"):
            self.chamadas.append((f, a))
            self.agendas.append({"id": 9200, "cod": a["codigo_publicacao"], "status": "A", "data": "2026-12-08",
                                 "data_fim": "2026-12-10", "descricao": a["descricao"]})
            return {"data": {"id": 9200}}
        return super().chamar(f, **a)


s._feitos.clear()
s._feriados.clear()
zd, ejd = FakeZ(), EJDuvida()
s.comandos_do_resumo(zd, lambda: ejd, FERN, [msg(1, "AGENT", RESUMO_WF, "2026-10-19T10:36:00.000Z"),
                                             msg(63, "CONTACT", "OK 2", "2026-10-19T13:00:00.000Z")], AGORA, {})
upd = [c[1] for c in ejd.chamadas if c[0] == "update_agenda"]
assert upd == [{"agenda_id": 9200, "data": "2026-12-07", "data_fim": "2026-12-10"}], upd
td = zd.enviadas[0][1]
assert "interno 07/12" in td and "Na dúvida, contei a menos" in td, td
print("OK — na dúvida, conta a menos: interno antes do feriado duvidoso e início da contagem mais cedo")

# trecho da publicação: tira o cabeçalho e começa na ordem do juízo
t = s.trecho_da_publicacao("Publicacao Processo: 1 Conteudo: PODER JUDICIARIO 2ª VARA Acao: MONITORIA Requerente: "
                           "AAA LTDA Requerido: BBB LTDA Nos termos do Provimento nº 006/2009-CJCI, fica a parte "
                           "autora, INTIMADA a apresentar manifestacao quanto aos embargos. Prazo da Lei.")
assert t.startswith("…Nos termos do Provimento") and "INTIMADA a apresentar" in t, t
assert len(s.trecho_da_publicacao("Conteudo: intimado. " + "x" * 5000)) <= 1202
# processo fora do EasyJur: as partes vêm da publicação
d = s.texto_da_descricao(s.descricao_prazo("Recurso", {}, {"numProcesso": "1", "conteudoPublicacao": PUB_FAKE},
                                           "Origem: teste"))
h = s.descricao_prazo("A", {"nome_cliente": "X & Y"}, {}, "o")
assert h.startswith("<p>A | X &amp; Y | Proc.") and h.endswith("<p>o</p>"), h
assert d.startswith("RECURSO | FULANO DE TAL x EMPRESA TESTE LTDA | Proc. 1"), d
assert s._acao_do_workflow("RECURSO ORDINARIO - 8 dias uteis (CLT 895)") == "RECURSO ORDINARIO"
print("OK — trecho da publicação e partes sem processo cadastrado")

# OK de novo no mesmo item: não duplica
s._feitos.clear()
z2 = FakeZ()
s.comandos_do_resumo(z2, lambda: ej, FERN, [msg(1, "AGENT", RESUMO_WF, "2026-10-19T10:36:00.000Z"),
                                            msg(61, "CONTACT", "OK 2", "2026-10-19T13:05:00.000Z")], AGORA, {})
assert len([c for c in ej.chamadas if c[0] == "create_agenda"]) == 1 and "Não cadastrei de novo" in z2.enviadas[0][1]

# PRAZO depois do OK corrige o mesmo prazo, sem criar outro
s._feitos.clear()
z3 = FakeZ()
s.comandos_do_resumo(z3, lambda: ej, FERN, [msg(1, "AGENT", RESUMO_WF, "2026-10-19T10:36:00.000Z"),
                                            msg(62, "CONTACT", "PRAZO 2 fatal 09/11 interno 05/11",
                                                "2026-10-19T13:10:00.000Z")], AGORA, {})
up = [c[1] for c in ej.chamadas if c[0] == "update_agenda"]
assert up == [{"agenda_id": 9100, "data": "2026-11-05", "data_fim": "2026-11-09"}], up
assert len([c for c in ej.chamadas if c[0] == "create_agenda"]) == 1 and "✅ Prazo corrigido" in z3.enviadas[0][1]

# OK com outro workflow escolhido pelo advogado; andamento não tem data de publicação
s._feitos.clear()
z4, ej4 = FakeZ(), EJWorkflow()
s.comandos_do_resumo(z4, lambda: ej4, FERN, [msg(1, "AGENT", RESUMO_WF, "2026-10-19T10:36:00.000Z"),
                                             msg(63, "CONTACT", "OK 2 161669\nOK A1", "2026-10-19T13:00:00.000Z")],
                     AGORA, {})
ag = [c[1] for c in ej4.chamadas if c[0] == "create_agenda"][0]
assert ag["subtipo"] == 161669 and ("workflow 161669" in z4.enviadas[0][1] or "Manifestação sobre documentos ou laudo" in z4.enviadas[0][1])
assert "item A1" in z4.enviadas[0][1] and "não é publicação" in z4.enviadas[0][1]
print("OK — OK não duplica, PRAZO corrige o mesmo prazo, workflow escolhido e andamento")


# ---- base de decisões da controladoria (03/12): cada reação vira uma linha, sem dado de cliente
import json as _json
import controladoria_decisoes as cd

RESUMO_DEC = ("*Bom dia, Dra. Fernanda!* ☀️\n_Resumo de 16/10/2026_\n\n*📌 Publicações (3)*\n"
              "1. *0000137-11.2026.5.08.0114* — 2ª Vara do Trabalho\n   Fulano x Empresa\n   Mero expediente\n"
              "   🔖 P-7925421011\n   ℹ️ só ciência\n"
              "2. *0814563-68.2026.8.14.0040* — 1ª Vara Cível\n   Beltrana x Banco\n   Prazo de 15 dias\n"
              "   🔖 P-7925421099\n   ⚙️ Workflow sugerido: CONTESTACAO CIVEL - 15 dias uteis (161625)\n"
              "3. *0814563-68.2026.8.14.0041* — 1ª Vara Cível\n   Beltrana x Banco\n   Prazo fixado pelo juiz\n"
              "   🔖 P-7925421077\n   ⚠️ sem workflow — lançar com PRAZO manual\n\n"
              "*📂 Andamentos (1)*\nA1. *0001261-22.2026.5.08.0130* — Ciclano: juntada de petição\n   🔖 A-111,112\n"
              "A2. *0809623-10.2026.8.14.0040* — Sicrano: audiência redesignada\n   📨 só no PJe\n"
              "   🔖 E-0809623-10.2026.8.14.0040\n")
it = s.itens_do_resumo(RESUMO_DEC)
assert it["1"]["sugestao"] == "so_ciencia" and it["3"]["sugestao"] == "sem_workflow" and "sugestao" not in it["2"]
assert it["2"]["workflow"][0] == 161625


class EJCalc(EJWorkflow):
    def chamar(self, f, **a):
        if f == "calcular_datas_workflow":
            self.chamadas.append((f, a))
            return {"data": {"data_interna": "2026-11-05", "data_fatal": "2026-11-06"}}
        return super().chamar(f, **a)


def decidir(texto, ej, i):
    s._feitos.clear()
    cd._pendentes.clear()
    z = FakeZ()
    s.comandos_do_resumo(z, lambda: ej, FERN, [msg(1, "AGENT", RESUMO_DEC, "2026-10-19T10:36:00.000Z"),
                                               msg(i, "CONTACT", texto, "2026-10-19T13:00:00.000Z")], AGORA, {})
    return list(cd._pendentes), z


ej = EJCalc()
regs, z = decidir("OK 2", ej, 80)
assert len(regs) == 1, regs
r = regs[0]
assert r["reacao"] == "aceitou" and r["sugerido"] == 161625 and r["cod_pub"] == "7925421099" and r["adv"] == "fernanda"
assert r["id_processo"] == 777 and r["fatal_easyjur"] == "2026-11-06" and r["interno_easyjur"] == "2026-11-04"
assert r["resultado"] == "cadastrado" and r["item"] == "2" and r["tipo"] == "P" and r["resumo"] == "2026-10-19"
assert r["em"] == "2026-10-19T11:00-03:00" and r["sugerido_nome"] == "CONTESTACAO CIVEL - 15 dias uteis"
assert "✅ Prazo cadastrado: item 2" in z.enviadas[0][1]  # a resposta à advogada não muda
regs, _ = decidir("PRAZO 2 fatal 09/11 interno 05/11", ej, 81)
assert [x["reacao"] for x in regs] == ["divergencia"], regs
assert regs[0]["fatal"] == "2026-11-09" and regs[0]["fatal_easyjur"] == "2026-11-06" and regs[0]["dif_fatal_dias"] == 3
regs, _ = decidir("OK 2 161669", EJCalc(), 82)
assert regs[0]["reacao"] == "trocou" and regs[0]["escolhido"] == 161669 and regs[0]["sugerido"] == 161625
regs, _ = decidir("OK 2 161625", EJCalc(), 83)
assert regs[0]["reacao"] == "aceitou" and "escolhido" not in regs[0]
ejp = EJCalc()
regs, _ = decidir("PRAZO 2 fatal 10/11 interno 06/11 contestar", ejp, 84)
assert regs[0]["reacao"] == "prazo_manual" and regs[0]["fatal"] == "2026-11-10" and regs[0]["interno"] == "2026-11-06"
assert regs[0]["fatal_easyjur"] == "2026-11-06" and regs[0]["dif_fatal_dias"] == 4
assert ("calcular_datas_workflow", {"workflow_id": 161625, "referencia": "2026-10-16"}) in ejp.chamadas
ejm = EJCalc()
regs, _ = decidir("PRAZO 3 fatal 10/11", ejm, 85)
assert regs[0]["reacao"] == "prazo_manual" and regs[0]["sugerido"] == "sem_workflow" and "fatal_easyjur" not in regs[0]
assert not any(c[0] == "calcular_datas_workflow" for c in ejm.chamadas)
regs, _ = decidir("LIDA 1 A1 A2\nMANTER 3\nTAREFA 2 25/10 ligar", EJCalc(), 86)
por = {x["item"]: x for x in regs}
assert por["1"]["reacao"] == "so_ciencia" and por["A1"]["reacao"] == "lida" and por["A1"]["andamento"] == "111,112"
assert por["A2"]["reacao"] == "lida" and por["A2"]["tipo"] == "E" and "cod_pub" not in por["A2"]
assert por["3"]["reacao"] == "manter" and por["2"]["reacao"] == "tarefa"
regs, _ = decidir("OK 3", EJCalc(), 87)   # sem workflow: o OK não age, então não vira decisão
assert regs == [], regs
regs, _ = decidir("LIDA TODAS", EJCalc(), 88)
assert len(regs) == 5
# nenhum dado de cliente: nada de nome, número CNJ, telefone nem texto da publicação
todos = []
for t, i in (("OK 2", 90), ("PRAZO 3 fatal 10/11", 91), ("LIDA 1 A1 A2", 92), ("MANTER 3", 93), ("OK 2 161669", 94)):
    todos += decidir(t, EJCalc(), i)[0]
bruto = _json.dumps(todos, ensure_ascii=False)
for proibido in ("Fulano", "FULANO", "Empresa", "Beltrana", "Ciclano", "Sicrano", "0000137", "0814563", "0809623",
                 "5594", "contrarrazoes", "Vara", "Banco"):
    assert proibido not in bruto, proibido
assert all(cd.seguro(x) for x in todos) and not cd.RE_CNJ.search(bruto)
assert not cd.seguro({"item": "1", "nota": "0000137-11.2026.5.08.0114"})
cd._pendentes.clear()
print("OK — decisões da controladoria: aceitou, trocou, prazo manual, divergência, só ciência, lida, manter, tarefa; sem dado de cliente")


# ---- Vínculo com processo (D105, Dr. Lucas 08/12): número da publicação que é de desdobramento também vincula
class EJDesdobramento:
    def __init__(self):
        self.chamadas = []

    def chamar(self, f, **a):
        self.chamadas.append((f, a))
        if f == "get_publicacao":
            return {"data": {"numProcesso": "0000001-11.2026.5.08.0001", "processo": None}}
        if f == "list_processos" and "numero" in a:
            return {"data": []}
        if f == "list_processos" and "n_desdobramento" in a:
            return {"data": [{"id_processo": 4242, "id_cliente": 55}]}
        raise AssertionError(f)



_ejd = EJDesdobramento()
exe = s.Execucao(lambda: _ejd, FERN, None, {})
pid, pub, proc = exe.processo_do_item({"ref": ("P", "999")})
assert pid == 4242 and proc["id_cliente"] == 55, (pid, proc)
print("OK — prazo vinculado ao processo também quando o número é de desdobramento")
