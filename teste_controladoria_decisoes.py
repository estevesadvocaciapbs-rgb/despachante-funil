"""Teste da base de decisões da controladoria e do relatório mensal, com dados inventados (não acessa nenhum sistema)."""
import json
import urllib.error
from datetime import datetime, timezone

import controladoria_decisoes as cd

ADV = {"chave": "danielle"}
AGORA = datetime(2026, 11, 10, 14, 0, tzinfo=timezone.utc)


def item(cod, wf=None, sugestao=None):
    it = {"ref": ("P", cod), "processo": "0000137-11.2026.5.08.0114", "workflow": wf}
    if sugestao:
        it["sugestao"] = sugestao
    return it


# ---- registro: só códigos e datas; o número CNJ do item nunca entra
r = cd.registro(ADV, "2", item("111", (161638, "RECURSO ORDINARIO - 8 dias uteis")), "aceitou", AGORA,
                id_processo=777, fatal_easyjur=datetime(2026, 11, 20).date(), nada=None)
assert r == {"em": "2026-11-10T11:00-03:00", "adv": "danielle", "item": "2", "tipo": "P", "cod_pub": "111",
             "id_processo": 777, "sugerido": 161638, "sugerido_nome": "RECURSO ORDINARIO - 8 dias uteis",
             "reacao": "aceitou", "fatal_easyjur": "2026-11-20"}, r
e = cd.registro(ADV, "A2", {"ref": ("E", "0809623-10.2026.8.14.0040"), "processo": "x"}, "lida", AGORA)
assert "0809623" not in json.dumps(e) and e["sugerido"] == "nenhum" and cd.seguro(e)
print("OK — registro sem dado de cliente")

# ---- gravação no ramo: acrescenta ao arquivo do mês; falha mantém na fila; erro de leitura não sobrescreve
arquivos, gravacoes = {"controladoria_decisoes_2026-11.jsonl": '{"reacao":"lida"}\n'}, []


def ler(nome):
    return arquivos.get(nome, "")


def gravar(nome, conteudo, msg):
    gravacoes.append((nome, msg))
    arquivos[nome] = conteudo
    return True


cd._pendentes.clear()
cd.anotar([r, e, {"item": "1", "cnj": "0000137-11.2026.5.08.0114"}], log=lambda m: None)  # o 3º é recusado
assert len(cd._pendentes) == 2
assert cd.gravar_pendentes(ler, gravar, log=lambda m: None) == 2 and cd._pendentes == []
linhas = arquivos["controladoria_decisoes_2026-11.jsonl"].splitlines()
assert len(linhas) == 3 and json.loads(linhas[1])["cod_pub"] == "111" and gravacoes[0][1].startswith("controladoria:")
cd.anotar([r], log=lambda m: None)
assert cd.gravar_pendentes(ler, lambda *a: False, log=lambda m: None) == 0 and len(cd._pendentes) == 1


def ler_quebrado(nome):
    raise urllib.error.HTTPError(nome, 500, "erro", {}, None)


assert cd.gravar_pendentes(ler_quebrado, gravar, log=lambda m: None) == 0 and len(cd._pendentes) == 1
assert len(arquivos["controladoria_decisoes_2026-11.jsonl"].splitlines()) == 3   # nada sobrescrito
cd._pendentes.clear()
print("OK — gravação no ramo sinal, um arquivo por mês")

# ---- relatório mensal
regs = []
for i in range(21):   # 21 publicações com RO sugerido: 20 aceitas e 1 trocada
    reacao = "trocou" if i == 0 else "aceitou"
    regs.append(cd.registro(ADV, str(i), item(f"R{i}", (161638, "RECURSO ORDINARIO - 8 dias uteis")), reacao,
                            AGORA, escolhido=161669 if i == 0 else None))
for i in range(4):    # manifestação: 2 aceitas, 1 vira prazo manual, 1 aceita e depois corrigida (divergência)
    regs.append(cd.registro({"chave": "fernanda"}, str(i), item(f"M{i}", (161669, "MANIFESTACAO")),
                            "prazo_manual" if i == 2 else "aceitou", AGORA))
regs.append(cd.registro({"chave": "fernanda"}, "3", item("M3", (161669, "MANIFESTACAO")), "divergencia", AGORA,
                        dif_fatal_dias=2))
regs.append(cd.registro(ADV, "9", item("C1", sugestao="so_ciencia"), "so_ciencia", AGORA))
regs.append(cd.registro(ADV, "9", item("S1", sugestao="sem_workflow"), "manter", AGORA))
regs.append(cd.registro(ADV, "9", item("S1", sugestao="sem_workflow"), "prazo_manual", AGORA))
est = cd.estatisticas(regs)
ro, mf, sw = est[161638], est[161669], est["sem_workflow"]
assert ro["n"] == 21 and ro["aceitas"] == 20 and ro["trocas"] == {161669: 1}
assert mf["n"] == 4 and mf["aceitas"] == 2 and mf["prazo_manual"] == 1 and mf["divergencias"] == 1 and mf["fatal_diferente"] == 1
assert sw["n"] == 1 and sw["aceitas"] == 1  # sem workflow → PRAZO manual é o que se sugeriu
assert [s for s, _ in cd.candidatos(est)] == [161638]  # 20/21 = 95,2%; manifestação e só ciência têm < 20
texto = cd.mensagem("2026-11", regs)
assert texto.startswith("📊 *Controladoria · decisões de novembro/2026* (11/2026)"), texto
assert "• *Recurso ordinário trabalhista*: 21 vezes, 95% aceito como veio; trocado por manifestação sobre documentos ou laudo (1 vez)." in texto, texto
assert "• *Manifestação sobre documentos ou laudo*: 4 vezes, 50% aceito como veio; 1 lançado com datas à mão; data corrigida 1 vez (1 com fatal diferente)" in texto, texto
assert "• *Só ciência*: 1 vez, 100%" in texto and "• *Sem prazo sugerido*: 1 vez, 100%" in texto
assert "🤖 *Prazos com aceite alto:* recurso ordinário trabalhista (21 decisões, 95% aceitas)" in texto
assert "só liga para a advogada que pedir expressamente" in texto   # decisão de 04/12: nada liga sozinho
assert "161638" not in texto and "161669" not in texto   # sem código (04/12)
assert "0000137" not in texto and "Dra. Danielle 23 · Dra. Fernanda 4" in texto
assert cd.mensagem("2026-11", []) is None
assert "Ainda nenhum prazo com aceite alto" in cd.mensagem("2026-11", regs[21:])
# reação vinda do EasyJur (04/12): canal gravado e contado no relatório
r_ej = dict(regs[0], canal="easyjur", cod_pub="9990001")
assert cd.seguro(r_ej) and "tratada direto no EasyJur" in cd.mensagem("2026-11", regs + [r_ej])
print("OK — relatório: aceite, trocas, prazo manual, divergência e candidatos a automático")


# ---- envio: dia 1 a partir das 9h, uma vez; sem decisões, sem relatório
class Z:
    def __init__(self, ja=False):
        self.enviadas, self.ja = [], ja

    def chamar(self, f, **a):
        if f == "enviar_mensagem":
            self.enviadas.append(a)
        if f == "buscar_conversa_por_telefone":
            return {"conversa": {"id": "c1"}}
        if f == "ler_conversa":
            return {"messages": [{"sender": "AGENT", "content": "*Annie*:\n📊 *Controladoria · decisões de novembro/2026* (11/2026)"}]
                    if self.ja else []}
        return {}


base = {"controladoria_decisoes_2026-11.jsonl": "".join(json.dumps(x) + "\n" for x in regs)}
lerb = lambda nome: base.get(nome, "")
cd._estado["mes"] = None
z = Z()
assert cd.rodada(z, datetime(2026, 12, 1, 11, 59, tzinfo=timezone.utc), ler=lerb) is None and not z.enviadas  # 8h59
t = cd.rodada(z, datetime(2026, 12, 1, 12, 5, tzinfo=timezone.utc), ler=lerb)
assert len(z.enviadas) == 1 and z.enviadas[0]["numero"] == cd.LUCAS_TEL and z.enviadas[0]["texto"] == t
cd.rodada(z, datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc), ler=lerb)
assert len(z.enviadas) == 1   # uma vez por mês
cd._estado["mes"] = None
z2 = Z(ja=True)              # plantão reiniciado: a mensagem do mês já está no privado
cd.rodada(z2, datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc), ler=lerb)
assert not z2.enviadas
cd._estado["mes"] = None
z3 = Z()
assert cd.rodada(z3, datetime(2027, 1, 1, 13, 0, tzinfo=timezone.utc), ler=lerb) is None and not z3.enviadas  # sem decisões
cd._estado["mes"] = None
assert cd.rodada(z3, datetime(2026, 12, 2, 13, 0, tzinfo=timezone.utc), ler=lerb) is None  # fora do dia 1
assert cd.mes_anterior(datetime(2027, 1, 1, 12, tzinfo=timezone.utc)) == "2026-12"
print("OK — relatório mensal ao Dr. Lucas: dia 1 a partir das 9h, uma vez, e só se houver decisões")
