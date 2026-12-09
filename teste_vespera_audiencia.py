"""Teste do lembrete da véspera de audiência (05/12/2026, plano da distribuição, passo 4; D100, opção B).
Dados inventados; não acessa nenhum sistema. Rodar: python teste_vespera_audiencia.py"""
import os
from datetime import datetime, timezone

os.environ["SIMULACAO_WHATSAPP"] = "1"  # D108: simulação só vai ao WhatsApp com esta chave; o teste confere o texto
os.environ.setdefault("TELEFONES_EQUIPE", "5594992048054,5594991742534,5524992432455")
for k in ("SUPABASE_URL", "PLANTAO_LOCAL", "ESTADO_DIR", "VESPERA_AUDIENCIA", "VESPERA_ADVOGADAS", "MATINAL"):
    os.environ.pop(k, None)
import despachante as d
import estado_robo
import matinal
import porteiro
import secretaria
import vespera_audiencia as v

CLIENTE_TEL = "5594900000001"
LINK = "https://trt8-jus-br.zoom.us/j/80000000000?pwd=abc"


def ag(i, data="2026-12-08", hora="09:30:00", proc=77, **kw):
    return dict({"id": i, "tipo": "AUDIENCIA", "status": "A", "data": data, "hora_inicio": hora, "processo": proc,
                 "local": LINK, "descricao": "Audiência UNA", "nome_cliente": "Fulana Teste da Silva"}, **kw)


class EJ:
    def __init__(s, itens, proc=None, pessoa=None):
        s.env, s.itens = [], list(itens)
        s.proc = proc or {"id_processo": 77, "numero": "0000123-45.2026.5.08.0130", "id_cliente": 5, "area": 6,
                          "segredo_justica": 0, "nome_cliente": "Fulana Teste da Silva"}
        s.pessoa = pessoa or {"id": 5, "nome": "FULANA TESTE DA SILVA", "fisica_juridica": "F",
                              "celular": "(94) 90000-0001"}

    def chamar(s, f, **k):
        s.env.append((f, k))
        if f == "list_agenda":
            if k.get("id_agendamento"):
                return {"data": [i for i in s.itens if i["id"] == k["id_agendamento"]]}
            return {"data": s.itens, "meta": {"total_pages": 1}}
        if f == "get_processo":
            return {"data": s.proc}
        if f == "get_pessoa":
            return {"data": s.pessoa}
        return {}


class Z:
    def __init__(s, conversa=()):
        s.env, s.conv = [], list(conversa)

    def chamar(s, f, **k):
        s.env.append((f, k))
        if f == "buscar_conversa_por_telefone":
            return {"conversa": {"id": "c1", "contact": {"id": "k1"}}}
        if f == "ler_conversa":
            return {"messages": s.conv}
        if f == "listar_agendamentos":
            return {"agendamentos": []}
        return {}

    def para(s, tel):
        return [k for f, k in s.env if f == "enviar_mensagem" and k["numero"] == tel]

    def agendados(s):
        return [k for f, k in s.env if f == "agendar_mensagem"]


def limpar(modo=None):
    v._estado["ultima"] = None
    estado_robo._mem.clear()
    if modo is None:
        os.environ.pop("VESPERA_AUDIENCIA", None)
    else:
        os.environ["VESPERA_AUDIENCIA"] = modo


d.DRY_RUN = False
os.environ["VESPERA_ADVOGADAS"] = "danielle"   # o padrão inclui a Dra. Fernanda desde 08/12 (D110)
os.environ["VESPERA_AUTOMATICO"] = "0"         # estes testes cobrem a opção B; o automático (D110) vai no fim
SEXTA_7H = datetime(2026, 12, 4, 10, 30, tzinfo=timezone.utc)   # sex 04/12, 7h30 em Belém
SEG_7H = datetime(2026, 12, 7, 10, 30, tzinfo=timezone.utc)     # seg 07/12, 7h30

# dias: sexta pega sábado, domingo e segunda; segunda pega só terça
from datetime import date
assert v.dias_alvo(date(2026, 12, 4)) == [date(2026, 12, 5), date(2026, 12, 6), date(2026, 12, 7)]
assert v.dias_alvo(date(2026, 12, 7)) == [date(2026, 12, 8)]

# texto fixo (sem IA), do arquivo próprio
t = v.texto_cliente("Fulana", date(2026, 12, 8), "09:30", date(2026, 12, 7), "video", LINK, 6, d.DIAS_SEMANA)
assert t.startswith("Olá, Fulana! Lembrete: sua audiência no processo trabalhista é amanhã, terça-feira, 08/12, às 09h30")
assert ", por videoconferência." in t and f"Link da sala: {LINK}" in t and "É importante participar" in t
t = v.texto_cliente("Fulana", date(2026, 12, 7), "10:00", date(2026, 12, 4), "", "", 2, d.DIAS_SEMANA)
assert "no seu processo é na segunda-feira, 07/12, às 10h00." in t and "Link" not in t
assert not any(p in t.lower() for p in ("ganh", "valor", "r$", "prazo"))  # sem promessa, valor ou prazo

# comandos: reconhecidos, e o Secretário com IA não acorda
for c in ("CLIENTE V1", "cliente v1 v2", "CLIENTE V TODAS", "NÃO V2", "Véspera 123456", "SIM, avise na véspera 123456"):
    assert v.e_comando(c), c
    assert porteiro.resolvido_pelo_codigo(c, "danielle"), c
    assert secretaria.classificar_linha(c) is None or not c.lower().startswith("cliente"), c  # a secretaria não pega
for c in ("cliente 2", "não sei", "véspera de quê?"):
    assert not v.e_comando(c), c

# 1) SIMULAÇÃO (padrão): seção montada, vai só ao Dr. Lucas, nada à advogada nem ao cliente
limpar()
ej, z = EJ([ag(101, data="2026-12-08")]), Z()
v.rodada(z, lambda: ej, SEG_7H, {}, d)
ags = z.agendados()
assert len(ags) == 1 and "Simulação: véspera de audiência" in ags[0]["mensagem"] and "🧪" in ags[0]["mensagem"]
assert "*V1*" in ags[0]["mensagem"] and "Olá, Fulana!" in ags[0]["mensagem"]
assert not z.para(d.DANIELLE["tel"]) and not z.para(CLIENTE_TEL)
# comando em simulação não é executado
z = Z([{"id": "m1", "sender": "CONTACT", "content": "CLIENTE V1", "createdAt": "2026-12-07T11:00:00Z"}])
v._estado["ultima"] = None
v.rodada(z, lambda: ej, datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc), {}, d)
assert not z.para(CLIENTE_TEL) and not z.para(d.DANIELLE["tel"])

# 2) LIGADO: seção na mensagem das 8h15 da advogada; motivos de "sem lembrete"
limpar("1")
itens = [ag(101), ag(102, hora="00:00:00"), ag(103, proc=0), ag(104, descricao="Audiência redesignada para março"),
         ag(105, status="S"), ag(106, data="2026-12-08", hora="14:00:00", local="", descricao="presencial no fórum")]
ej, z = EJ(itens), Z()
v.rodada(z, lambda: ej, SEG_7H, {}, d)
sec = z.agendados()[0]["mensagem"]
assert sec.startswith("🌅 MANHÃ · Audiências de amanhã") and z.agendados()[0]["contatoId"] == "k1"
assert "*V1*" in sec and "*V2*" in sec and "*V3*" not in sec and "CLIENTE V1" in sec
assert "\n   - Audiência: " in sec and "\n👉 *NÃO V1* dispensa" in sec, "em tópicos, um dado por linha (08/12)"
assert "sem hora na agenda" in sec and "sem processo ligado" in sec and "redesignação ou cancelamento" in sec
assert "local não informado" in sec  # V2 sem link nem videoconferência: avisa a advogada
assert not z.para(CLIENTE_TEL)
mapa = estado_robo.ler(v.CHAVE)["dias"]["2026-12-07"]["adv"]["danielle"]
assert mapa["V1"]["agenda"] == "101" and mapa["V2"]["agenda"] == "106"
assert "Fulana" not in str(estado_robo.ler(v.CHAVE))  # estado sem nome de cliente

# CLIENTE V1 → manda ao cliente pela guarda (tipo ativo) e confirma à advogada; repetir não manda de novo
z = Z([{"id": "m1", "sender": "CONTACT", "content": "CLIENTE V1", "createdAt": "2026-12-07T11:30:00Z"},
       {"id": "m2", "sender": "CONTACT", "content": "NÃO V2", "createdAt": "2026-12-07T11:31:00Z"}])
import guarda_envio
tipos = []
real = z.chamar


def espiao(f, **k):
    if f == "enviar_mensagem":
        tipos.append(guarda_envio.tipo_atual())
    return real(f, **k)


z.chamar = espiao
AS_9H = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
v._estado["ultima"] = None
v.rodada(z, lambda: ej, AS_9H, {}, d)
cli = z.para(CLIENTE_TEL)
assert len(cli) == 1 and cli[0]["texto"].startswith("Olá, Fulana!") and "ativo" in tipos
resp = z.para(d.DANIELLE["tel"])[0]["texto"]
assert "✅ Cliente avisado (véspera): V1" in resp and "🚫 V2" in resp
v._estado["ultima"] = None
v.rodada(z, lambda: ej, AS_9H, {}, d)
assert len(z.para(CLIENTE_TEL)) == 1
# 15h: V2 foi dispensado e V1 enviado → nenhum lembrete à advogada
z15 = Z()
v._estado["ultima"] = None
v.rodada(z15, lambda: ej, datetime(2026, 12, 7, 18, 0, tzinfo=timezone.utc), {}, d)
assert not z15.para(d.DANIELLE["tel"])

# 15h sem resposta: um lembrete só à advogada, uma vez
limpar("1")
ej = EJ([ag(201)])
v.rodada(Z(), lambda: ej, SEG_7H, {}, d)
for _ in range(2):
    z15 = Z()
    v._estado["ultima"] = None
    v.rodada(z15, lambda: ej, datetime(2026, 12, 7, 18, 5, tzinfo=timezone.utc), {}, d)
    if _ == 0:
        assert "V1 ainda sem OK" in z15.para(d.DANIELLE["tel"])[0]["texto"] and not z15.para(CLIENTE_TEL)
    else:
        assert not z15.para(d.DANIELLE["tel"])

# audiência mudou de hora desde cedo: não manda
limpar("1")
ej = EJ([ag(301)])
v.rodada(Z(), lambda: ej, SEG_7H, {}, d)
ej.itens = [ag(301, hora="11:00:00")]
z = Z([{"id": "m9", "sender": "CONTACT", "content": "cliente v1", "createdAt": "2026-12-07T11:30:00Z"}])
v._estado["ultima"] = None
v.rodada(z, lambda: ej, AS_9H, {}, d)
assert not z.para(CLIENTE_TEL) and "mudou" in z.para(d.DANIELLE["tel"])[0]["texto"]

# OK antecipado no cadastro (VÉSPERA <agenda>): sai sozinho às 8h20 da véspera
limpar("1")
assert "VÉSPERA 401" in v.linha_pre_ok(401, "danielle") and v.linha_pre_ok(401, "fernanda") == ""
z = Z([{"id": "p1", "sender": "CONTACT", "content": "VÉSPERA 401", "createdAt": "2026-12-06T23:00:00Z"}])
ej = EJ([ag(401)])
v.rodada(z, lambda: ej, SEG_7H, {}, d)
assert "Combinado" in z.para(d.DANIELLE["tel"])[0]["texto"]
assert "já autorizou no cadastro" in z.agendados()[0]["mensagem"] and not z.para(CLIENTE_TEL)
z = Z()
v._estado["ultima"] = None
v.rodada(z, lambda: ej, datetime(2026, 12, 7, 11, 21, tzinfo=timezone.utc), {}, d)  # 8h21
assert len(z.para(CLIENTE_TEL)) == 1 and "Cliente avisado" in z.para(d.DANIELLE["tel"])[0]["texto"]

# segredo de justiça, família, sem celular, empresa, Push com sigilo/cancelamento: não monta rascunho
casos = [({"segredo_justica": 1}, {}, "segredo"), ({"area": 10}, {}, "família"), ({}, {"celular": ""}, "sem celular"),
         ({}, {"fisica_juridica": "J"}, "empresa")]
for pmud, pesmud, motivo in casos:
    limpar("1")
    e = EJ([ag(501)])
    e.proc = dict(e.proc, **pmud)
    e.pessoa = dict(e.pessoa, **pesmud)
    z = Z()
    v.rodada(z, lambda: e, SEG_7H, {}, d)
    sec = z.agendados()[0]["mensagem"]
    assert "*V1*" not in sec and motivo in sec, (motivo, sec)
for campo, motivo in (("bloqueio", "cancelamento ou redesignação"), ("sigilo", "sigiloso")):
    limpar("1")
    estado_robo.gravar("audiencias_push", {campo: {"77": "2026-12-05"}})
    z = Z()
    v.rodada(z, lambda: EJ([ag(601)]), SEG_7H, {}, d)
    assert motivo in z.agendados()[0]["mensagem"] and "*V1*" not in z.agendados()[0]["mensagem"]

# desligado: chave ou arquivo
limpar("0")
z = Z()
v.rodada(z, lambda: EJ([ag(701)]), SEG_7H, {}, d)
assert not z.env
import tempfile
limpar("1")
with tempfile.TemporaryDirectory() as pasta:
    os.environ["ESTADO_DIR"] = pasta
    open(os.path.join(pasta, "vespera_audiencia_desligada"), "w").close()
    assert v.modo() == "0"
    os.environ.pop("ESTADO_DIR")
# fim de semana: não roda
limpar("1")
z = Z()
v.rodada(z, lambda: EJ([ag(801)]), datetime(2026, 12, 5, 11, 0, tzinfo=timezone.utc), {}, d)
assert not z.env
# AUTOMÁTICO (D110, padrão desde 08/12): sai sozinho às 8h20, sem CLIENTE Vn; NÃO Vn barra; sem lembrete das 15h
os.environ.pop("VESPERA_AUTOMATICO")
assert v.automatico() and v.linha_pre_ok(123, "danielle") == ""
limpar("1")
ej = EJ([ag(901, data="2026-12-08")])
z = Z()
v.rodada(z, lambda: ej, SEG_7H, {}, d)
sec = z.agendados()[0]["mensagem"]
assert "sai sozinho às 8h20" in sec and "CLIENTE V1" not in sec and "*NÃO V1*" in sec, sec
assert not z.para(CLIENTE_TEL)
v._estado["ultima"] = None
z = Z()
v.rodada(z, lambda: ej, datetime(2026, 12, 7, 11, 25, tzinfo=timezone.utc), {}, d)   # 8h25
assert len(z.para(CLIENTE_TEL)) == 1 and "Olá, Fulana!" in z.para(CLIENTE_TEL)[0]["texto"]
v._estado["ultima"] = None
z = Z()
v.rodada(z, lambda: ej, datetime(2026, 12, 7, 18, 10, tzinfo=timezone.utc), {}, d)   # 15h10: nada de lembrete
assert not z.para(CLIENTE_TEL) and not any("ainda sem OK" in m["texto"] for m in z.para(d.DANIELLE["tel"]))
# audiência com reunião de alinhamento marcada pelo robô fica de fora (o lembrete da reunião já fala dela)
limpar("1")
estado_robo.gravar("alinhamento_audiencia", {"feitos": {"902": {"reuniao": "555", "aud": "2026-12-08"}}})
z = Z()
v.rodada(z, lambda: EJ([ag(902, data="2026-12-08")]), SEG_7H, {}, d)
sec = z.agendados()[0]["mensagem"]
assert "*V1*" not in sec and "reunião de alinhamento" in sec, sec
os.environ["VESPERA_AUTOMATICO"] = "0"
print("OK — véspera automática (D110): sai às 8h20 sem OK, NÃO Vn barra, sem lembrete das 15h, pula quem tem reunião")
print("OK — véspera de audiência: simulação, seção das 8h15, CLIENTE/NÃO Vn, OK antecipado, 15h e bloqueios")
