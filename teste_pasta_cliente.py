"""Testes dos arquivos do cliente para a pasta do Drive, sem pergunta ao advogado (dados fictícios; 28/11/2026)."""
import json
import os
from datetime import datetime, timedelta, timezone

for _v in ("SUPABASE_URL", "ESTADO_DIR", "PLANTAO_LOCAL"):
    os.environ.pop(_v, None)

import agenda_google
import aviso_documento as ad
import despachante as d
import pasta_cliente as pc
import porteiro

AGORA = datetime(2026, 11, 29, 15, 0, tzinfo=timezone.utc)   # 12h em Belém
CLI = "5500000000011"
LOG = []
d.log = LOG.append


class Ponte:
    """Faz o papel da ponte do Google (Apps Script)."""
    def __init__(self, pastas=(), midias=None):
        self.pastas = list(pastas)
        self.midias = midias if midias is not None else [{"id": "a1", "nome": "RG de Ana Souza Lima.jpg"},
                                                         {"id": "a2", "nome": "CTPS Ana Souza Lima.pdf"}]
        self.docs, self.conferidos, self.chamadas, self.criadas = {}, [], [], []

    def procurar(self, nome, area=None):
        return [p for p in self.pastas if all(w in p["caminho"].lower() for w in nome.split())]

    def guardar(self, tel, de, ate, nome, area=None, escolha=None, criar=False, nome_pasta="", pasta_id="",
                caminho=""):
        self.chamadas.append(dict(tel=tel, nome=nome, area=area, criar=criar, nome_pasta=nome_pasta,
                                  pasta_id=pasta_id))
        if criar:
            pasta_id, caminho = "nova", f"Processos › {area} › {nome_pasta}"
            self.criadas.append(caminho)
        movidos, self.midias = self.midias, []
        self.docs.setdefault(pasta_id, []).extend(movidos)
        return {"status": "movido", "caminho": caminho + " › Docs de Prova", "n": len(movidos), "criada": criar,
                "pasta_id": pasta_id, "arquivos": movidos}

    def listar(self, pasta_id):
        return {"arquivos": list(self.docs.get(pasta_id, []))}

    def conferir(self, pasta_id, itens):
        self.conferidos.extend(itens)
        ids = {i["id"] for i in itens}
        self.docs[pasta_id] = [a for a in self.docs.get(pasta_id, []) if a["id"] not in ids]
        return {"n": len(itens)}


def liga(ponte):
    agenda_google.configurado = lambda: True
    agenda_google.procurar_pasta = ponte.procurar
    agenda_google.guardar_arquivos = ponte.guardar
    agenda_google.listar_docs = ponte.listar
    agenda_google.conferir = ponte.conferir
    return ponte


class IA:
    """Faz o papel do revisor (Haiku): marca como de outra pessoa o arquivo com 'Maria' no nome."""
    def __init__(self):
        self.textos = []
        self.messages = self

    def create(self, **k):
        texto = k["messages"][0]["content"]
        self.textos.append((texto, "SEGUNDA" in k["system"][0]["text"]))
        lista = texto.split("ARQUIVOS PARA REVISAR:\n")[1].splitlines()
        sai = [{"n": i, "situacao": "outra_pessoa" if "Maria" in l else "ok", "motivo": "nome de outra pessoa"}
               for i, l in enumerate(lista, 1)]

        class B:
            type, text = "text", json.dumps({"arquivos": sai})

        class R:
            content = [B()]
        return R()


class Z:
    def __init__(self, privado=()):
        self.privado, self.env = list(privado), []

    def chamar(self, f, **a):
        self.env.append((f, a))
        if f == "buscar_conversa_por_telefone":
            return {"conversa": {"id": "priv-" + a["telefone"]}}
        if f == "ler_conversa":
            return {"messages": self.privado if a["conversaId"] == "priv-" + d.DANIELLE["tel"] else []}
        return {}

    def enviados(self):
        return [a for f, a in self.env if f == "enviar_mensagem"]


def zera():
    pc._estado["ultima"] = None
    pc._mem.clear()
    pc._nomes_ej.clear()
    LOG.clear()


def roda(z, quando, ia=None, cont=None):
    pc._estado["ultima"] = None
    pc.rodada(z, quando, {} if cont is None else cont, d, ia or IA())


def lote(nome="Ana Souza Lima Cliente", area="TRABALHISTA", esperados=2, agora=AGORA):
    return pc.enfileirar(CLI, nome, area, d.DANIELLE["curto"], agora - timedelta(minutes=40),
                         agora - timedelta(minutes=5), esperados, agora)


os.environ["EASYJUR_TOKEN"] = "x"

# 1) nome do contato vira as palavras do nome; respostas antigas "PASTA D3" continuam reconhecidas pelo porteiro
assert pc.nome_limpo("Wellington Souza Cliente Fernanda", d) == "wellington souza"
assert pc.nome_limpo("Rubemar Criminal Fernanda", d) == "rubemar"
assert porteiro.resolvido_pelo_codigo("NÃO PASTA D3", "dani") and porteiro.resolvido_pelo_codigo("Pasta D12 família", "lucas")
print("OK — nome limpo e respostas antigas")

# 2) uma pasta só: guarda sozinho, sem mensagem a ninguém, e a 1ª revisão separa o arquivo de outra pessoa
zera()
p = liga(Ponte([{"id": "p1", "caminho": "Processos › TRABALHISTA › Ana Souza Lima", "area": "TRABALHISTA"}],
               midias=[{"id": "a1", "nome": "RG de Ana Souza Lima.jpg"}, {"id": "a2", "nome": "CNH de Maria Pereira.jpg"}]))
pc._nomes_ej[CLI] = []
assert lote() and not lote()                     # o mesmo lote não entra duas vezes
z, cont = Z(), {}
roda(z, AGORA, cont=cont)
assert p.chamadas[0]["pasta_id"] == "p1" and not p.chamadas[0]["criar"], p.chamadas
assert [c["id"] for c in p.conferidos] == ["a2"] and "outra pessoa" in p.conferidos[0]["motivo"], p.conferidos
assert not z.enviados()
e = pc.ler_estado()
assert not e["fila"] and e["pastas"][CLI]["id"] == "p1" and e["revisar"][0]["pasta_id"] == "p1", e
assert cont["pastas_cliente"] == 1 and not any(CLI in l or "Ana" in l for l in LOG), LOG
print("OK — guarda sozinho, sem mensagem, e a 1ª revisão separa o que parece de outra pessoa")

# 3) lote seguinte do mesmo telefone vai para a mesma pasta sem procurar de novo
p.midias, p.pastas = [{"id": "a3", "nome": "Holerite.pdf"}], []
lote(esperados=1, agora=AGORA + timedelta(hours=1))
roda(z, AGORA + timedelta(hours=1))
assert p.chamadas[-1]["pasta_id"] == "p1" and not pc.ler_estado()["fila"]
print("OK — o telefone já tem pasta: usa a mesma")

# 4) Za.Ia salvo só com o primeiro nome: acha pelo cadastro do EasyJur
zera()
p = liga(Ponte([{"id": "p2", "caminho": "Processos › TRABALHISTA › Ana Souza Lima", "area": "TRABALHISTA"}]))
pc._nomes_ej[CLI] = ["ANA SOUZA LIMA"]
lote(nome="Ana")
roda(Z(), AGORA)
assert p.chamadas[0]["pasta_id"] == "p2" and not p.conferidos
print("OK — nome curto na Za.Ia acha a pasta pelo EasyJur")

# 5) várias pastas: ganha a da área do caso, sem dúvida; sem área que decida, escolhe e manda tudo para A conferir
zera()
duas = [{"id": "prev", "caminho": "Processos › PREVIDENCIÁRIO › Ana Souza Lima", "area": "PREVIDENCIÁRIO",
         "modificado": "2026-11-20T10:00:00Z"},
        {"id": "trab", "caminho": "Processos › TRABALHISTA › Ana Souza Lima", "area": "TRABALHISTA",
         "modificado": "2026-11-01T10:00:00Z"}]
liga(Ponte(duas))
esc = pc.escolher_pasta("Ana Souza Lima", CLI, "TRABALHISTA", "", d)
assert esc["id"] == "trab" and not esc["duvida"], esc
esc = pc.escolher_pasta("Ana Souza Lima", CLI, "CÍVEL", "", d)
assert esc["id"] == "prev" and "2 pastas possíveis" in esc["duvida"], esc    # empate: a mexida por último
p = liga(Ponte(duas))
lote(area="CÍVEL")
ia = IA()
roda(Z(), AGORA, ia)
assert len(p.conferidos) == 2 and all("Escolha da pasta" in c["motivo"] for c in p.conferidos) and not ia.textos
print("OK — várias pastas: área do caso decide; empate vai para A conferir")

# 6) sem pasta: cria com o nome do EasyJur; só primeiro nome e sem EasyJur: cria com o telefone e marca para conferir
zera()
p = liga(Ponte([]))
pc._nomes_ej[CLI] = ["ANA SOUZA LIMA"]
lote(nome="Ana")
roda(Z(), AGORA)
assert p.criadas == ["Processos › TRABALHISTA › Ana Souza Lima"] and not p.conferidos, (p.criadas, p.conferidos)
zera()
p = liga(Ponte([]))
pc._nomes_ej[CLI] = []
lote(nome="Ana Cliente Fernanda")
roda(Z(), AGORA)
assert p.criadas == [f"Processos › TRABALHISTA › Ana ({CLI})"] and len(p.conferidos) == 2, (p.criadas, p.conferidos)
assert "primeiro nome" in p.conferidos[0]["motivo"]
print("OK — sem pasta: cria (com o telefone quando só há o primeiro nome) e marca para conferir")

# 6b) caso de 28/11: só o primeiro nome, mas já existe pasta com ele: usa a existente e marca para conferir
zera()
p = liga(Ponte([{"id": "juci", "caminho": "Processos › PREVIDENCIÁRIO › Jucilene Prado Matos",
                 "area": "PREVIDENCIÁRIO"}]))
pc._nomes_ej[CLI] = []
pc._nomes_ej["1:jucilene"] = ["Jucilene Prado Matos"]
lote(nome="Jucilene")
roda(Z(), AGORA)
assert p.chamadas[0]["pasta_id"] == "juci" and not p.criadas and len(p.conferidos) == 2, (p.chamadas, p.criadas)
assert "primeiro nome" in p.conferidos[0]["motivo"]
# "Carlos": vários clientes com esse primeiro nome no EasyJur: não usa a pasta de outro, cria a dele com o telefone
zera()
p = liga(Ponte([{"id": "outro", "caminho": "Processos › TRABALHISTA › Antonio Carlos Neves"}]))
pc._nomes_ej[CLI] = []
pc._nomes_ej["1:carlos"] = ["Carlos Souza", "Carlos Lima"]
lote(nome="Carlos")
roda(Z(), AGORA)
assert p.criadas == [f"Processos › TRABALHISTA › Carlos ({CLI})"], p.criadas
# lead sem pasta não ganha pasta em Processos
zera()
p = liga(Ponte([]))
pc._nomes_ej[CLI] = []
lote(nome="Bruna Teles Lead Rj")
roda(Z(), AGORA)
assert not p.chamadas and not pc.ler_estado()["fila"], p.chamadas
assert pc.nome_limpo("Bruna Teles Lead Rj", d) == "bruna teles"
print("OK — primeiro nome usa a pasta que já existe; lead não ganha pasta")

# 7) a Za.Ia ainda não salvou todos os arquivos no Drive: tenta de novo, sem repetir os já guardados
zera()
p = liga(Ponte([{"id": "p1", "caminho": "Processos › TRABALHISTA › Ana Souza Lima"}],
               midias=[{"id": "a1", "nome": "RG.jpg"}]))
lote(esperados=2)
roda(Z(), AGORA)
assert len(pc.ler_estado()["fila"]) == 1
p.midias = [{"id": "a2", "nome": "CTPS.pdf"}]
roda(Z(), AGORA + timedelta(minutes=5))      # antes da próxima tentativa: espera
assert len(p.chamadas) == 1
roda(Z(), AGORA + timedelta(minutes=11))
assert len(p.chamadas) == 2 and not pc.ler_estado()["fila"]
print("OK — arquivo que ainda não estava no Drive é guardado na volta seguinte")

# 8) 2ª revisão: uma vez por dia depois das 7h, com a pasta inteira
zera()
p = liga(Ponte([{"id": "p1", "caminho": "Processos › TRABALHISTA › Ana Souza Lima"}]))
lote()
ia = IA()
roda(Z(), AGORA, ia)
p.docs["p1"].append({"id": "a9", "nome": "Certidão de Maria Pereira.pdf"})
cedo = AGORA.replace(hour=9) + timedelta(days=1)     # 6h em Belém: ainda não
roda(Z(), cedo, ia)
assert not any(seg for _, seg in ia.textos)
roda(Z(), cedo + timedelta(hours=2), ia)
assert [seg for _, seg in ia.textos].count(True) == 1 and p.conferidos[-1]["id"] == "a9", p.conferidos
assert "2ª revisão" in p.conferidos[-1]["motivo"] and not pc.ler_estado()["revisar"]
roda(Z(), cedo + timedelta(hours=3), ia)
assert [seg for _, seg in ia.textos].count(True) == 1
print("OK — 2ª revisão uma vez por dia, com a pasta inteira")

# 9) avisos antigos com código D sem resposta entram na fila; guardados (✅) e recusados (NÃO PASTA) não
zera()
p = liga(Ponte([{"id": "p1", "caminho": "Processos › TRABALHISTA › Ana Souza Lima"}]))


def aviso(cod, quando):
    return {"sender": "AI", "createdAt": quando.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "content": f"📎 *DOCUMENTO DE CLIENTE — Ana Souza Lima ({CLI})*\nChegaram 2 arquivos pelo WhatsApp em "
                       f"27/11 10:00 a 10:05:\n• Foto: RG\n(último às 27/11 10:05)\n\n📂 *D{cod}* — não achei a pasta"}


t = datetime(2026, 11, 27, 13, 20, tzinfo=timezone.utc)
priv = [aviso(1, t), aviso(2, t), {"sender": "AI", "createdAt": "2026-11-27T14:00:00.000Z", "content": "✅ *D2* guardado"},
        aviso(3, t), {"sender": "CONTACT", "createdAt": "2026-11-27T14:00:00.000Z", "content": "NÃO PASTA D3"},
        aviso(4, t - timedelta(days=9))]
assert [a["codigo"] for a in pc.avisos_antigos(priv, AGORA, d)] == ["1"]
z = Z(priv)
roda(z, AGORA)
assert len(p.chamadas) == 1 and p.chamadas[0]["pasta_id"] == "p1" and not z.enviados()
roda(z, AGORA + timedelta(minutes=10))
assert len(p.chamadas) == 1                                   # não entra de novo
print("OK — avisos antigos sem resposta são guardados sozinhos, uma vez")

# 10) o aviso de documento põe o lote na fila e não leva mais código D
liga(Ponte([{"id": "p1", "caminho": "Processos › FAMÍLIA › Ana Souza Lima"}]))
from teste_aviso_documento import Z as ZA, zera as zera_ad, AGORA as AG
zera()
zera_ad()
za = ZA(nome="Ana Souza Cliente Fernanda", privado=[])
ad.rodada(za, AG, {}, d, [])
txt = [a["texto"] for f, a in za.env if f == "enviar_mensagem"][0]
assert "📂" not in txt and "PASTA" not in txt, txt
fila = pc.ler_estado()["fila"]
assert len(fila) == 1 and fila[0]["esperados"] == 2 and fila[0]["area"] == "FAMÍLIA", fila
print("OK — aviso de documento sem pergunta, lote na fila")
