"""Testes da voz da Annie (28/11), sem chamar o Gemini nem a Za.Ia (falsos). Dados fictícios.
Rodar: python teste_voz.py"""
import base64
import io
import os

os.environ.setdefault("ZAIA_TOKEN", "x")
os.environ.setdefault("EASYJUR_TOKEN", "x")
os.environ.setdefault("ANTHROPIC_API_KEY", "teste")
os.environ.setdefault("CRITERIOS_TRIAGEM", "CRITÉRIOS FICTÍCIOS")
import despachante as d  # noqa: E402
import fechador as f  # noqa: E402
import voz  # noqa: E402

erros = []


def ok(cond, msg):
    if not cond:
        erros.append(msg)
        print("FALHOU:", msg)


def m(sender, content="", tipo="TEXT"):
    return {"sender": sender, "content": content, "contentType": tipo, "createdAt": "2026-11-30T13:00:00.000Z"}


# 1) quando a Annie passa a falar por áudio
ok(not voz.prefere_audio([m("CONTACT", "oi"), m("CONTACT", "trabalhei 3 anos")]), "texto puro não é áudio")
ok(not voz.prefere_audio([m("CONTACT", "fui demitido", "PTT"), m("CONTACT", "ok")]), "um áudio só não basta")
ok(voz.prefere_audio([m("CONTACT", "fui demitido", "PTT"), m("AGENT", "*Annie*: oi"),
                      m("CONTACT", "sem receber nada", "PTT")]), "dois áudios do cliente ligam o modo áudio")
ok(voz.prefere_audio([m("CONTACT", "eu nao sei ler direito, pode mandar audio")]), "quem não lê recebe áudio")
ok(voz.prefere_audio([m("CONTACT", "prefiro áudio")]), "quem prefere áudio recebe áudio")
ok(not voz.prefere_audio([m("AGENT", "mande um áudio", "PTT"), m("USER", "x", "PTT")]), "áudio do escritório não conta")
antigos = [m("CONTACT", "a", "PTT"), m("CONTACT", "b", "PTT")] + [m("CONTACT", f"t{i}") for i in range(6)]
ok(not voz.prefere_audio(antigos), "só contam as últimas 6 mensagens do cliente")
dois = [m("CONTACT", "fui demitido", "PTT"), m("CONTACT", "sem receber", "PTT")]
for frase in ("pode ser por escrito", "prefiro escrito", "não precisa mandar áudio", "não consigo ouvir agora",
              "melhor mensagem escrita", "só texto"):
    ok(not voz.prefere_audio(dois + [m("CONTACT", frase)]), f"'{frase}' desliga o áudio")
ok(not voz.prefere_audio(dois + [m("CONTACT", "prefiro escrito", "PTT")]), "pedido de escrito por áudio também vale")
ok(voz.prefere_audio([m("CONTACT", "prefiro escrito"), m("CONTACT", "na verdade manda áudio")]), "vale o último pedido")
ok(not voz.ja_ofereceu(dois) and voz.ja_ofereceu(dois + [m("AGENT", "*Annie*: " + voz.TEXTO_AVISO)]),
   "a oferta de escrito vira marca")
ok(not voz.ja_ofereceu([m("CONTACT", voz.AVISO)]), "frase do cliente não conta como oferta")

# 2) texto que se fala
t = voz.falavel("*Annie*:\nOi, *Maria*! 😊\n1. Primeiro ponto\n- Segundo ponto\nVeja https://x.com/a?b=1")
ok(t.startswith("Oi, Maria!"), f"tira assinatura e asteriscos: {t!r}")
ok("😊" not in t and "*" not in t and "http" not in t, f"tira emoji, asterisco e link: {t!r}")
ok("Primeiro ponto" in t and "1." not in t and "- " not in t, f"tira marcador de lista: {t!r}")
longo = voz.falavel("Frase completa aqui. " * 200)
ok(len(longo) <= voz.MAX_CARACTERES and longo.endswith("."), "texto longo é cortado na última frase inteira")

# 3) leitura da resposta do Gemini (formato novo e antigo)
b64 = base64.b64encode(b"RIFFabc").decode()
novo = {"steps": [{"type": "model_output", "content": [{"type": "audio", "data": b64, "mime_type": "audio/wav"}]}]}
ok(voz._achar_audio(novo) == (b64, "audio/wav"), "acha áudio no formato interactions")
antigo = {"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "audio/L16;rate=24000", "data": b64}}]}}]}
ok(voz._achar_audio(antigo)[0] == b64, "acha áudio no formato generateContent")


# 4) envio: sem chave não faz nada; com chave sobe e manda como Annie, pela guarda
class Zaia:
    def __init__(self):
        self.chamadas = []

    def chamar(self, ferramenta, **a):
        self.chamadas.append((ferramenta, a))
        if ferramenta == "preparar_upload_midia":
            return {"uploadUrl": "http://teste", "uploadKey": "k1"}
        return {}


z = Zaia()
os.environ.pop("GEMINI_API_KEY", None)
ok(voz.enviar(z, "5594900001234", "oi") is False and not z.chamadas, "sem chave: não manda nada e devolve False")

os.environ["GEMINI_API_KEY"] = "teste"
voz.ffmpeg = lambda: "ffmpeg"
voz.gerar_ogg = lambda texto, v=None, e=None: b"OggS-falso"
voz.urllib.request.urlopen = lambda req, timeout=0: io.BytesIO(b"")
ok(voz.enviar(z, "5594900001234", "oi", guarda="ativo") is True, "com chave: manda")
nomes = [c[0] for c in z.chamadas]
ok(nomes == ["preparar_upload_midia", "enviar_midia"], f"sobe e envia: {nomes}")
envio = z.chamadas[-1][1]
ok(envio["assinatura"] == "ia" and envio["_guarda"] == "ativo" and envio["mimetype"].startswith("audio/ogg"),
   f"envio como Annie, pela guarda, em ogg: {envio}")


def explode(*a, **k):
    raise RuntimeError("Gemini fora do ar")


voz.gerar_ogg = explode
z2 = Zaia()
ok(voz.enviar(z2, "5594900001234", "oi") is False and not z2.chamadas, "falha do Gemini não derruba nada")

# 5) fechador: cliente que fala por áudio recebe a voz antes do texto; quem escreve recebe só o texto
voz.gerar_ogg = lambda texto, v=None, e=None: b"OggS-falso"
d.DRY_RUN = False
lead = {"tel": "5594900001234", "texto": "Área: trabalhista. Fui demitido sem receber.", "nome": "Maria"}
conv = {"contact": {"id": "c1", "name": "Maria Teste"}}
z3 = Zaia()
L = f.Lead(z3, d, lead, conv, [m("CONTACT", "fui demitido", "PTT"), m("CONTACT", "sem receber", "PTT")], None)
L.annie("Pergunta um?")
L.annie("Pergunta dois?")
nomes = [c[0] for c in z3.chamadas]
ok(nomes == ["preparar_upload_midia", "enviar_midia", "enviar_mensagem", "enviar_mensagem",
             "preparar_upload_midia", "enviar_midia", "enviar_mensagem"], f"áudio, oferta (1 vez) e texto: {nomes}")
textos = [c[1]["texto"] for c in z3.chamadas if c[0] == "enviar_mensagem"]
ok(textos == [voz.TEXTO_AVISO, "Pergunta um?", "Pergunta dois?"], f"oferta antes da pergunta, uma vez só: {textos}")
z5 = Zaia()
L3 = f.Lead(z5, d, lead, conv, dois + [m("AGENT", "*Annie*: " + voz.TEXTO_AVISO), m("CONTACT", "pode ser escrito")], None)
L3.annie("Pergunta três?")
ok([c[0] for c in z5.chamadas] == ["enviar_mensagem"], "depois de pedir escrito, só texto")
z6 = Zaia()
L4 = f.Lead(z6, d, lead, conv, dois + [m("AGENT", "*Annie*: " + voz.TEXTO_AVISO), m("CONTACT", "beleza", "PTT")], None)
L4.annie("Pergunta quatro?")
ok([c[0] for c in z6.chamadas] == ["preparar_upload_midia", "enviar_midia", "enviar_mensagem"],
   "oferta já feita não se repete")
z4 = Zaia()
L2 = f.Lead(z4, d, lead, conv, [m("CONTACT", "fui demitido")], None)
L2.annie("Pergunta um?")
ok([c[0] for c in z4.chamadas] == ["enviar_mensagem"], "quem escreve recebe só texto")

print("OK" if not erros else f"{len(erros)} falha(s)")
raise SystemExit(1 if erros else 0)
