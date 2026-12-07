"""Testes do encaminhamento de mídia pelo Secretário (04/12), sem Za.Ia, sem ponte e sem rede. Dados fictícios.
Rodar: python teste_encaminhar_midia.py"""
import base64
import os
import tempfile

os.environ.setdefault("ZAIA_TOKEN", "x")
os.environ.setdefault("EASYJUR_TOKEN", "x")
os.environ["ESTADO_DIR"] = tempfile.mkdtemp()
import despachante as d  # noqa: E402,F401
import encaminhar_midia as em  # noqa: E402
import secretario_ia as s  # noqa: E402

LUCAS, FERNANDA = s.ADVS["lucas"]["tel"], s.ADVS["fernanda"]["tel"]
CLI_TEL, CLI_ID, OUTRO_TEL = "5594900007777", "claude-contato-901", "5594900008888"
erros = []


def ok(cond, msg):
    if not cond:
        erros.append(msg)
        print("FALHOU:", msg)


class Zaia:
    def __init__(self, msgs):
        self.msgs, self.feito, self.quebrado = msgs, [], False

    def chamar(self, f, **a):
        self.feito.append((f, a))
        if f == "buscar_conversa_por_telefone":
            return {"conversa": {"id": "conv-1", "contact": {"id": CLI_ID}}}
        if f == "ler_conversa":
            return {"messages": list(self.msgs)}
        if f == "preparar_upload_midia":
            return {"uploadUrl": "https://upload.invalido/x", "uploadKey": "chave-1"}
        return {"ok": True}

    def chamadas(self, f):
        return [a for g, a in self.feito if g == f]


class Sis(s.Sistemas):
    def __init__(self, z):
        self._zf = z

    @property
    def zaia(self):
        return self._zf


OGG = b"OggS" + b"\0" * 60
msgs = [
    {"id": "claude-mensagem-500", "sender": "CONTACT", "contentType": "CHAT", "content": "bom dia",
     "createdAt": "2026-12-03T16:30:00.000Z"},
    {"id": "claude-mensagem-501", "sender": "CONTACT", "contentType": "PTT", "content": "é aquele endereço que eu falei",
     "createdAt": "2026-12-03T16:34:22.000Z", "mediaUrl": "/api/conexao/media/abc/123"},
    {"id": "claude-mensagem-502", "sender": "CONTACT", "contentType": "DOCUMENT", "content": "rg frente.pdf",
     "createdAt": "2026-12-03T16:40:00.000Z", "mediaUrl": "/api/conexao/media/abc/124"},
]
ponte_pedidos, puts = [], []


def ponte(corpo):
    ponte_pedidos.append(corpo)
    if corpo["tipo"] == "audio":
        return {"ok": True, "achou": True, "nome": f"Audio_{CLI_TEL}_1796315663597.ogg; codecs=opus",
                "mime": "audio/ogg", "tamanho": len(OGG), "base64": base64.b64encode(OGG).decode()}
    return {"ok": True, "achou": False}


s._PONTE = ponte
s._PUT = lambda url, dados, mime: puts.append((url, len(dados), mime))
z = Zaia(msgs)
S = Sis(z)
s._estado["contatos"][CLI_ID] = {"tel": CLI_TEL, "nome": "Fulano Fictício"}

# 1. a conversa mostra o midia_id das mensagens com mídia, sem o telefone
saida = s.f_conversa_do_contato(S, "lucas", {"contato_id": CLI_ID})
ok("(midia_id midia-501)" in saida and "(midia_id midia-502)" in saida, f"midia_id não apareceu: {saida}")
ok("bom dia" in saida and saida.count("midia_id") == 2, "mensagem de texto ganhou midia_id")
ok(CLI_TEL not in saida, "telefone do cliente apareceu para o modelo")

# 2. encaminhar o áudio: vai ao privado de quem pediu, com cabeçalho e transcrição, como mensagem de voz
r = s.f_encaminhar_midia(S, "lucas", {"midia_ids": ["midia-501"]}, {}, None)
ok("encaminhado" in r and "Dr. Lucas" in r, f"resposta errada: {r}")
ok(ponte_pedidos[-1] == {"acao": "midia_da_mensagem", "tel": CLI_TEL, "t": "2026-12-03T16:34:22.000Z",
                         "tipo": "audio"}, f"pedido à ponte errado: {ponte_pedidos[-1]}")
txt = z.chamadas("enviar_mensagem")
ok(len(txt) == 1 and txt[0]["numero"] == LUCAS and txt[0]["assinatura"] == "ia", f"cabeçalho errado: {txt}")
ok("Fulano Fictício" in txt[0]["texto"] and "03/12 às 13:34" in txt[0]["texto"]
   and "aquele endereço" in txt[0]["texto"], f"cabeçalho sem nome/hora/transcrição: {txt[0]['texto']!r}")
med = z.chamadas("enviar_midia")
ok(len(med) == 1 and med[0]["numero"] == LUCAS and med[0]["uploadKey"] == "chave-1"
   and med[0]["mimetype"] == "audio/ogg; codecs=opus" and med[0]["nomeArquivo"].endswith(".ogg")
   and "grupoId" not in med[0], f"envio da mídia errado: {med}")
ok(puts == [("https://upload.invalido/x", len(OGG), "audio/ogg; codecs=opus")], f"upload errado: {puts}")
ordem = [f for f, _ in z.feito if f in ("enviar_mensagem", "enviar_midia")]
ok(ordem == ["enviar_mensagem", "enviar_midia"], f"ordem errada: {ordem}")

# 3. arquivo que não está no Drive: não envia nada e explica
n = len(z.feito)
r = s.f_encaminhar_midia(S, "lucas", {"midia_ids": ["midia-502"]}, {}, None)
ok("não está no Google Drive" in r and not any(f.startswith("enviar") for f, _ in z.feito[n:]),
   f"documento ausente mal tratado: {r}")

# 4. midia_id inventado: recusa sem chamar a ponte
n = len(ponte_pedidos)
r = s.f_encaminhar_midia(S, "lucas", {"midia_ids": ["midia-999"]}, {}, None)
ok("desconhecido" in r and len(ponte_pedidos) == n, "aceitou midia_id que não veio da conversa")

# 5. destino é fixo: quem pede é quem recebe (a Dra. Fernanda pedindo recebe no privado dela)
n = len(z.feito)
s.f_encaminhar_midia(S, "fernanda", {"midia_ids": ["midia-501"]}, {}, None)
ok(all(a["numero"] == FERNANDA for f, a in z.feito[n:] if f in ("enviar_mensagem", "enviar_midia")),
   "foi para outro número que não o de quem pediu")

# 6. a regra do destino está no código: cliente e grupo são recusados antes de qualquer envio
for destino in (CLI_TEL, "120363000000000000@g.us"):
    n = len(z.feito)
    try:
        em.encaminhar(z, destino, set(s.QUEM_POR_TEL), [s._estado["midias"]["midia-501"]], ponte, put=s._PUT)
        ok(False, f"encaminhou para {destino[:6]}…")
    except ValueError:
        pass
    ok(len(z.feito) == n, "chamou a Za.Ia antes de recusar o destino")

# 7. arquivo grande: avisa sem mandar
grande = lambda c: {"ok": True, "achou": True, "grande": True, "tamanho": 9 * 1048576}  # noqa: E731
n = len(z.feito)
r = em.encaminhar(z, LUCAS, set(s.QUEM_POR_TEL), [s._estado["midias"]["midia-501"]], grande, put=s._PUT)
ok("5 MB" in r[0] and len(z.feito) == n, f"arquivo grande mal tratado: {r}")

# 8. a guarda de envio está no caminho: o MCP da Za.Ia passa enviar_midia por guarda_envio.filtrar
import guarda_envio  # noqa: E402
ok("enviar_midia" in guarda_envio.FERRAMENTAS, "enviar_midia fora da guarda de envio")

# 9. o modelo enxerga a ferramenta e a regra
nomes = [f["name"] for f in s.FERRAMENTAS]
ok("encaminhar_midia" in nomes, "ferramenta encaminhar_midia não foi oferecida ao modelo")
ok("ENCAMINHAR MÍDIA" in s.INSTRUCOES, "instrução de encaminhar mídia ausente")

# 10. nome do arquivo e cabeçalho do documento
m = {"tel": CLI_TEL, "nome": "Ana", "t": "2026-12-03T16:40:00.000Z", "tipo": "document", "conteudo": "rg frente.pdf",
     "de_cliente": True}
ok(em.nome_arquivo(m, {"mime": "application/pdf", "nome": "x"}) == "rg frente.pdf", "nome do documento errado")
m2 = dict(m, tipo="image", conteudo="")
ok(em.nome_arquivo(m2, {"mime": "image/jpeg", "nome": "x"}) == "image-ana-0312-1340.jpg", "nome da imagem errado")

# 10b. para outra advogada: vai ao privado dela, dizendo quem mandou e o recado; quem pediu não recebe o arquivo
n = len(z.feito)
r = s.f_encaminhar_midia(S, "lucas", {"midia_ids": ["midia-501"], "para": "fernanda",
                                      "recado": "veja se dá para usar como prova"}, {}, None)
env = [(f, a) for f, a in z.feito[n:] if f in ("enviar_mensagem", "enviar_midia")]
ok([f for f, _ in env] == ["enviar_mensagem", "enviar_midia"] and all(a["numero"] == FERNANDA for _, a in env),
   f"não foi ao privado da Dra. Fernanda: {env}")
ok("encaminhado por *Dr. Lucas*" in env[0][1]["texto"] and "veja se dá para usar como prova" in env[0][1]["texto"],
   f"cabeçalho sem quem mandou/recado: {env[0][1]['texto']!r}")
ok("Dra. Fernanda" in r, f"resposta não diz para quem foi: {r}")
# para si mesmo, o cabeçalho não diz "encaminhado por"
n = len(z.feito)
s.f_encaminhar_midia(S, "lucas", {"midia_ids": ["midia-501"], "para": "lucas", "recado": "x"}, {}, None)
t = [a for f, a in z.feito[n:] if f == "enviar_mensagem"][0]["texto"]
ok("encaminhado por" not in t and "💬" not in t, f"cabeçalho para si mesmo errado: {t!r}")
# destino fora da equipe: recusa sem chamar nada
n = len(z.feito)
r = s.f_encaminhar_midia(S, "lucas", {"midia_ids": ["midia-501"], "para": "thalyta"}, {}, None)
ok("destino inválido" in r and len(z.feito) == n, f"aceitou destino fora dos advogados: {r}")
ferr = next(f for f in s.FERRAMENTAS if f["name"] == "encaminhar_midia")
ok(ferr["input_schema"]["properties"]["para"]["enum"] == ["lucas", "danielle", "fernanda"], "para aceita qualquer um")

# 11. cartão de contato: aparece como cartao-N, vai a outra pessoa só pelo plano ("sim"), com texto + .vcf
VC = ("BEGIN:VCARD\nVERSION:3.0\nN:Mentorada;Beltrana;;;\nFN:Beltrana Mentorada\n"
      "TEL;type=CELL;type=VOICE;waid=556599990000:+55 65 9999-0000\nEND:VCARD")
linha = s.texto_msg({"id": "claude-mensagem-700", "contentType": "VCARD", "content": VC})
ok("contato_id cartao-700" in linha and "556599990000" not in linha, f"cartão mal mostrado: {linha}")
DEST_ID, DEST_TEL = "claude-contato-950", "5511988887777"
s._estado["contatos"][DEST_ID] = {"tel": DEST_TEL, "nome": "Sicrana Suporte"}
acao = {"tipo": "encaminhar_cartao", "cartao_id": "cartao-700", "contato_id": DEST_ID,
        "texto": "Ela quer testar o painel."}
s.validar_acao(S, acao, "lucas")
desc = s.descrever(acao, "lucas")
ok("Sicrana Suporte" in desc and "Beltrana Mentorada" in desc and "final 0000" in desc and "testar o painel" in desc,
   f"descrição do plano errada: {desc}")
for ruim, motivo in (({"cartao_id": CLI_ID}, "aceitou contato comum como cartão"),
                     ({"cartao_id": "cartao-999"}, "aceitou cartão inventado"),
                     ({"contato_id": "cartao-700"}, "aceitou mandar o cartão à própria pessoa")):
    try:
        s.validar_acao(S, dict(acao, **ruim), "lucas")
        ok(False, motivo)
    except ValueError:
        pass
n = len(z.feito)
r = s.executar_acao(S, acao, "lucas", 1, 1)
env = [(f, a) for f, a in z.feito[n:] if f.startswith("enviar")]
ok([f for f, _ in env] == ["enviar_mensagem", "enviar_midia"], f"envios do cartão errados: {env}")
ok(all(a["numero"] == DEST_TEL and a["assinatura"] in ("nenhuma", "usuario") for _, a in env), "cartão foi a outro número")
ok(env[0][1]["texto"].startswith("*Dr. Lucas*:\nEla quer testar o painel.") and "+55 (65) 9999-0000" in env[0][1]["texto"],
   f"texto do cartão errado: {env[0][1]['texto']!r}")
vcf = base64.b64decode(env[1][1]["arquivoBase64"]).decode()
ok(env[1][1]["mimetype"] == "text/vcard" and env[1][1]["nomeArquivo"] == "Beltrana Mentorada.vcf"
   and "FN:Beltrana Mentorada" in vcf and "waid=556599990000" in vcf, f"arquivo .vcf errado: {env[1][1]}")
ok("mandado a Sicrana" in r, f"resposta errada: {r}")

print("OK" if not erros else f"{len(erros)} falha(s)")
raise SystemExit(1 if erros else 0)
