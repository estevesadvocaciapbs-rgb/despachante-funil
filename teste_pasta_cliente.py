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
                caminho="", audios=None, ptts=None, docs_cli=None, docs_esc=None):
        self.chamadas.append(dict(tel=tel, nome=nome, area=area, criar=criar, nome_pasta=nome_pasta,
                                  pasta_id=pasta_id, audios=audios, ptts=ptts, docs_cli=docs_cli, docs_esc=docs_esc))
        if criar:
            pasta_id, caminho = "nova", f"Processos › {area} › {nome_pasta}"
            self.criadas.append(caminho)
        movidos, self.midias = self.midias, []
        self.docs.setdefault(pasta_id, []).extend(movidos)
        return {"status": "movido", "caminho": caminho + " › Docs de Prova", "n": len(movidos), "criada": criar,
                "pasta_id": pasta_id, "arquivos": movidos}

    def pelo_telefone(self, tel):
        return [p for p in self.pastas if tel in (p.get("descricao") or "")]

    def marcar(self, pasta_id, tel):
        self.marcadas = getattr(self, "marcadas", []) + [(pasta_id, tel)]
        return {"ok": True}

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
    agenda_google.pastas_do_telefone = ponte.pelo_telefone
    agenda_google.marcar_telefone = ponte.marcar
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


class EJ:
    """Faz o papel do EasyJur: pessoas por telefone e por nome, e oportunidades fechadas (status 4)."""
    quebrado = False

    def __init__(self):
        self.por_tel, self.por_nome, self.fechadas, self.chamadas, self.cai = {}, {}, set(), [], False
        self.cadastros, self.gravados = {}, []

    def chamar(self, f, **a):
        self.chamadas.append((f, a))
        if self.cai:
            raise RuntimeError("EasyJur fora")
        if f == "list_pessoas":
            return {"data": self.por_tel.get(a["telefone"], []) if "telefone" in a else self.por_nome.get(a["nome"], [])}
        if f == "get_pessoa":
            return {"data": self.cadastros.get(a["pessoa_id"], {})}
        if f == "update_pessoa":
            self.gravados.append(a)
            return {}
        if f == "list_oportunidades":
            n = 0 if a["arquivado"] else len(set(a["cliente"]) & self.fechadas)
            return {"data": [{}] * n, "meta": {"total": n}}
        return {}


EJ_ = EJ()
pc._easyjur = lambda d: EJ_


def zera(tipos=("cliente",)):
    """Estado limpo; por padrão o telefone é de um CLIENTE confirmado no EasyJur."""
    pc._estado["ultima"] = None
    pc._mem.clear()
    pc._nomes_ej.clear()
    pc._pessoas_ej.clear()
    pc._ligar.clear()
    EJ_.__init__()
    EJ_.por_tel[CLI] = [{"id": 1, "nome": "Ana Souza Lima", "tipos": list(tipos)}]
    LOG.clear()


def cadastro(nomes, tipos=("cliente",)):
    """O que o EasyJur tem para o telefone do cliente (nomes e tipos)."""
    pc._nomes_ej[CLI] = list(nomes)
    pc._pessoas_ej[CLI] = [(1, list(tipos))]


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
cadastro([])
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
cadastro(["ANA SOUZA LIMA"])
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
cadastro(["ANA SOUZA LIMA"])
lote(nome="Ana")
roda(Z(), AGORA)
assert p.criadas == ["Processos › TRABALHISTA › Ana Souza Lima"] and not p.conferidos, (p.criadas, p.conferidos)
zera()
p = liga(Ponte([]))
cadastro([])
lote(nome="Ana Cliente Fernanda")
roda(Z(), AGORA)
assert p.criadas == [f"Processos › TRABALHISTA › Ana ({CLI})"] and len(p.conferidos) == 2, (p.criadas, p.conferidos)
assert "primeiro nome" in p.conferidos[0]["motivo"]
print("OK — sem pasta: cria (com o telefone quando só há o primeiro nome) e marca para conferir")

# 6b) caso de 28/11: só o primeiro nome, mas já existe pasta com ele: usa a existente e marca para conferir
zera()
p = liga(Ponte([{"id": "juci", "caminho": "Processos › PREVIDENCIÁRIO › Jucilene Prado Matos",
                 "area": "PREVIDENCIÁRIO"}]))
cadastro([])
pc._nomes_ej["1:jucilene"] = ["Jucilene Prado Matos"]
lote(nome="Jucilene")
roda(Z(), AGORA)
assert p.chamadas[0]["pasta_id"] == "juci" and not p.criadas and len(p.conferidos) == 2, (p.chamadas, p.criadas)
assert "primeiro nome" in p.conferidos[0]["motivo"]
# "Carlos": vários clientes com esse primeiro nome no EasyJur: não usa a pasta de outro, cria a dele com o telefone
zera()
p = liga(Ponte([{"id": "outro", "caminho": "Processos › TRABALHISTA › Antonio Carlos Neves"}]))
cadastro([])
pc._nomes_ej["1:carlos"] = ["Carlos Souza", "Carlos Lima"]
lote(nome="Carlos")
roda(Z(), AGORA)
assert p.criadas == [f"Processos › TRABALHISTA › Carlos ({CLI})"], p.criadas
# lead (o EasyJur diz lead) sem pasta não ganha pasta em Processos: espera a confirmação e, sem ela, fica em Mídias
zera(tipos=("lead",))
p = liga(Ponte([]))
cadastro([], tipos=("lead",))
lote(nome="Bruna Teles Lead Rj")
roda(Z(), AGORA)
roda(Z(), AGORA + timedelta(days=4))
assert not p.chamadas and len(pc.ler_estado()["fila"]) == 1, p.chamadas
roda(Z(), AGORA + timedelta(days=29))
assert not p.chamadas and not pc.ler_estado()["fila"], p.chamadas
assert pc.nome_limpo("Bruna Teles Lead Rj", d) == "bruna teles"
# a pasta "... Lead ..." criada por engano não serve para o mesmo nome sem "Lead"
zera()
p = liga(Ponte([{"id": "lead", "caminho": "Processos › TRABALHISTA › Bruna Teles Lead Rj"}]))
assert pc.escolher_pasta("Bruna Teles", CLI, "TRABALHISTA", "", d, confirmado=True)["criar"]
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
import teste_aviso_documento  # noqa: E402
zera()
zera_ad()
pc.enfileirar = teste_aviso_documento._original
za = ZA(nome="Ana Souza Cliente Fernanda", privado=[])
ad.rodada(za, AG, {}, d, [])
assert not [a for f, a in za.env if f == "enviar_mensagem"], za.env
fila = pc.ler_estado()["fila"]
assert len(fila) == 1 and fila[0]["esperados"] == 2 and fila[0]["area"] == "FAMÍLIA", fila
pc._estado["ultima"] = None
ad._estado["ultima"] = None
ad._vistos.clear()
ad._avisado.clear()   # plantão reiniciado: esquece o que viu, mas o lote já guardado não volta para a fila
roda(Z(), AG)
assert not pc.ler_estado()["fila"]
ad.rodada(ZA(nome="Ana Souza Cliente Fernanda", privado=[]), AG, {}, d, [])
assert not pc.ler_estado()["fila"]
print("OK — aviso de documento sem mensagem ao advogado, lote na fila uma vez só")

# 11) confirmação de cliente no EasyJur (pedido do Dr. Lucas, 28/11: a etiqueta Cliente da Za.Ia não basta)
zera(tipos=("lead",))
assert pc.cliente_confirmado("Ana Souza Lima", CLI, d) is False
zera(tipos=("lead",))
EJ_.fechadas.add(1)                       # contrato assinado: oportunidade fechada, cadastro ainda como lead
assert pc.cliente_confirmado("Ana Souza Lima", CLI, d) is True
zera()
EJ_.por_tel = {}                          # telefone fora do EasyJur: vale o nome completo
EJ_.por_nome["Ana Souza Lima"] = [{"id": 7, "nome": "ANA SOUZA LIMA", "tipos": ["cliente"]}]
assert pc.cliente_confirmado("Ana Souza Lima Cliente Fernanda", CLI, d) is True
zera()
EJ_.por_tel = {}
EJ_.por_nome["Ana Souza Lima"] = [{"id": 8, "nome": "Ana Souza Lima Pereira", "tipos": ["cliente"]}]
assert pc.cliente_confirmado("Ana Souza Lima", CLI, d) is False     # outra pessoa (nome diferente) não vale
zera()
EJ_.cai = True
assert pc.cliente_confirmado("Ana Souza Lima", CLI, d) is None
# não confirmado, mas já tem pasta: espera 3 dias (de 2 em 2 h), depois guarda e manda tudo para A conferir
zera(tipos=("lead",))
p = liga(Ponte([{"id": "p1", "caminho": "Processos › TRABALHISTA › Ana Souza Lima", "area": "TRABALHISTA"}]))
lote()
roda(Z(), AGORA)
roda(Z(), AGORA + timedelta(hours=1))
assert not p.chamadas and len(pc.ler_estado()["fila"]) == 1
assert sum(1 for f, _ in EJ_.chamadas if f == "list_pessoas") <= 2      # 1 h depois: ainda não pergunta de novo
roda(Z(), AGORA + timedelta(days=3, hours=1))
assert p.chamadas and len(p.conferidos) == 2 and "não mostra esta pessoa como cliente" in p.conferidos[0]["motivo"]
# não confirmado no 1º dia, confirmado no 2º (a oportunidade foi fechada): guarda normalmente
zera(tipos=("lead",))
p = liga(Ponte([{"id": "p1", "caminho": "Processos › TRABALHISTA › Ana Souza Lima", "area": "TRABALHISTA"}]))
lote()
roda(Z(), AGORA)
assert not p.chamadas
EJ_.fechadas.add(1)
pc._pessoas_ej.clear()
pc._nomes_ej.clear()
roda(Z(), AGORA + timedelta(days=1))
assert p.chamadas and not p.conferidos and not pc.ler_estado()["fila"], (p.chamadas, p.conferidos)
# EasyJur fora do ar: não guarda nada e tenta de novo
zera()
p = liga(Ponte([{"id": "p1", "caminho": "Processos › TRABALHISTA › Ana Souza Lima", "area": "TRABALHISTA"}]))
EJ_.cai = True
lote()
roda(Z(), AGORA)
assert not p.chamadas and len(pc.ler_estado()["fila"]) == 1
print("OK — só ganha pasta quem o EasyJur confirma como cliente (tipo cliente ou oportunidade fechada)")

# 12) telefone do WhatsApp vai para o cadastro do EasyJur só quando a ligação é segura (pedido de 28/11)
zera()
EJ_.por_tel = {}
EJ_.por_nome["Ana Souza Lima"] = [{"id": 7, "nome": "ANA SOUZA LIMA", "tipos": ["cliente"]}]
EJ_.cadastros[7] = {"id": 7, "celular": ""}
p = liga(Ponte([{"id": "p1", "caminho": "Processos › TRABALHISTA › Ana Souza Lima", "area": "TRABALHISTA"}]))
lote()
roda(Z(), AGORA)
assert EJ_.gravados == [{"pessoa_id": 7, "celular": "(00) 00000-0011"}], EJ_.gravados
# cadastro que já tem telefone não é trocado
zera()
EJ_.por_tel = {}
EJ_.por_nome["Ana Souza Lima"] = [{"id": 7, "nome": "ANA SOUZA LIMA", "tipos": ["cliente"]}]
EJ_.cadastros[7] = {"id": 7, "celular": "(94) 99999-0000"}
assert pc.cliente_confirmado("Ana Souza Lima", CLI, d) and not pc.completar_telefone(CLI, d) and not EJ_.gravados
# só o primeiro nome: grava só se o nome completo aparece no que a Za.Ia leu dos documentos
zera()
EJ_.por_tel = {}
EJ_.por_nome["Jucilene"] = [{"id": 9, "nome": "Jucilene Prado Matos", "tipos": ["cliente"]}]
EJ_.cadastros[9] = {"id": 9}
assert pc.cliente_confirmado("Jucilene", CLI, d, ["Foto: CNH de Maria Pereira"]) and not pc.completar_telefone(CLI, d)
pc._nomes_ej.clear()
pc._pessoas_ej.clear()
assert pc.cliente_confirmado("Jucilene", CLI, d, ["Foto: RG de JUCILENE PRADO MATOS, frente"])
assert pc.completar_telefone(CLI, d) and EJ_.gravados[-1]["pessoa_id"] == 9
# a fila guarda o que a Za.Ia leu de cada arquivo
zera()
pc.enfileirar(CLI, "Ana", "TRABALHISTA", "", AGORA, AGORA, 1, AGORA, textos=["RG de Ana Souza Lima"])
assert pc.ler_estado()["fila"][0]["textos"] == ["RG de Ana Souza Lima"]
print("OK — telefone vai para o EasyJur só com ligação segura e sem trocar número existente")

# 13) pasta criada com o telefone (28/11) não fica presa: achando a pasta do nome completo, passa a usar essa
zera()
p = liga(Ponte([{"id": "certa", "caminho": "Processos › TRABALHISTA › Ana Souza Lima", "area": "TRABALHISTA"}]))
cadastro(["ANA SOUZA LIMA"])
e = pc.ler_estado()
e["pastas"][CLI] = {"id": "tel", "caminho": "Processos › TRABALHISTA › Ana (5500000000011)"}
pc.gravar_estado(e)
lote(nome="Ana")
roda(Z(), AGORA)
assert p.chamadas[-1]["pasta_id"] == "certa" and pc.ler_estado()["pastas"][CLI]["id"] == "certa", p.chamadas
assert any("trocada" in l for l in LOG), LOG
# sem pasta do nome completo, continua na pasta do telefone (não cria outra)
zera()
p = liga(Ponte([]))
cadastro([])
e = pc.ler_estado()
e["pastas"][CLI] = {"id": "tel", "caminho": "Processos › TRABALHISTA › Ana (5500000000011)"}
pc.gravar_estado(e)
lote(nome="Ana")
roda(Z(), AGORA)
assert p.chamadas[-1]["pasta_id"] == "tel" and not p.criadas, p.chamadas
print("OK — pasta criada com o telefone é trocada pela do nome completo quando ela existe")

# 14) o que já estava na pasta do telefone vai junto para a pasta certa; sem lote novo, a varredura de 6 h acha sozinha
JUNTADAS = []
agenda_google.juntar_pastas = lambda de, para: JUNTADAS.append((de, para)) or {"ok": True, "n": 3, "origem_na_lixeira": True}
zera()
p = liga(Ponte([{"id": "certa", "caminho": "Processos › TRABALHISTA › Ana Souza Lima", "area": "TRABALHISTA"}]))
cadastro(["ANA SOUZA LIMA"])
e = pc.ler_estado()
e["pastas"][CLI] = {"id": "tel", "caminho": "Processos › TRABALHISTA › Ana (5500000000011)"}
pc.gravar_estado(e)
roda(Z(), AGORA)                                   # nenhum lote na fila: a varredura faz sozinha
assert JUNTADAS == [("tel", "certa")], JUNTADAS
e = pc.ler_estado()
assert e["pastas"][CLI]["id"] == "certa" and not e["juntar"] and any("levados" in l for l in LOG), (e, LOG)
# ponte antiga (sem a ação): fica pendente e tenta de novo na rodada seguinte
JUNTADAS.clear()
agenda_google.juntar_pastas = lambda de, para: {"ok": False, "erro": "ação desconhecida"}
zera()
p = liga(Ponte([{"id": "certa", "caminho": "Processos › TRABALHISTA › Ana Souza Lima", "area": "TRABALHISTA"}]))
cadastro(["ANA SOUZA LIMA"])
e = pc.ler_estado()
e["pastas"][CLI] = {"id": "tel", "caminho": "Processos › TRABALHISTA › Ana (5500000000011)"}
pc.gravar_estado(e)
roda(Z(), AGORA)
assert pc.ler_estado()["juntar"] == [{"de": "tel", "para": "certa", "desde": AGORA.isoformat()}]
agenda_google.juntar_pastas = lambda de, para: JUNTADAS.append((de, para)) or {"ok": True, "n": 1, "origem_na_lixeira": True}
roda(Z(), AGORA + timedelta(hours=1))
assert JUNTADAS == [("tel", "certa")] and not pc.ler_estado()["juntar"]
print("OK — pasta do telefone é juntada à pasta certa, com nova tentativa se a ponte recusar")

# 15) contrato assinado: o telefone fica ligado à pasta do cliente e tudo que ele mandou antes vai para lá
zera()
p = liga(Ponte([{"id": "fech", "caminho": "Processos › TRABALHISTA › Ana Souza Lima", "area": "TRABALHISTA"},
                {"id": "lead", "caminho": "Processos › TRABALHISTA › Ana Souza Lima Lead", "area": "TRABALHISTA"}],
               midias=[{"id": "m1", "nome": "RG de Ana Souza Lima.jpg"}]))
cadastro([])
assert pc.ligar_pelo_contrato("ANA SOUZA LIMA", [CLI], AGORA, d) == "ligado"
e = pc.ler_estado()
assert e["pastas"][CLI]["id"] == "fech" and e["fila"][0]["origem"] == "contrato" and e["fila"][0]["confirmado"], e
assert e["fila"][0]["de"].startswith("2020-01-01"), e["fila"][0]
assert pc.ligar_pelo_contrato("ANA SOUZA LIMA", [CLI], AGORA, d) == "ja"
roda(Z(), AGORA)
assert p.chamadas[-1]["pasta_id"] == "fech" and not pc.ler_estado()["fila"], p.chamadas
assert ("fech", CLI) in p.marcadas and pc.ler_estado()["pastas"][CLI]["marcado"], getattr(p, "marcadas", None)
# número já ligado a outra pasta de cliente (outro caso): não troca
zera()
p = liga(Ponte([{"id": "nova", "caminho": "Processos › CÍVEL › Ana Souza Lima", "area": "CÍVEL"}]))
e = pc.ler_estado()
e["pastas"][CLI] = {"id": "velha", "caminho": "Processos › TRABALHISTA › Ana Souza Lima"}
pc.gravar_estado(e)
assert pc.ligar_pelo_contrato("Ana Souza Lima", [CLI], AGORA, d) == "ja"
# sem pasta ainda, ou só o primeiro nome: não liga
zera()
p = liga(Ponte([]))
assert pc.ligar_pelo_contrato("Ana Souza Lima", [CLI], AGORA, d) == "sem_pasta"
assert pc.ligar_pelo_contrato("Ana", [CLI], AGORA, d) == "sem_pasta"
# a pasta com o telefone na descrição ganha da busca pelo nome (vale para pasta criada à mão pela equipe)
zera()
p = liga(Ponte([{"id": "certa", "caminho": "Processos › FAMÍLIA › Ana S. Lima", "area": "FAMÍLIA",
                 "descricao": "WhatsApp: " + CLI},
                {"id": "outra", "caminho": "Processos › TRABALHISTA › Ana Souza Lima", "area": "TRABALHISTA"}]))
cadastro(["ANA SOUZA LIMA"])
esc = pc.escolher_pasta("Ana", CLI, "TRABALHISTA", "", d, {}, True)
assert esc["id"] == "certa" and not esc["criar"] and not esc["duvida"], esc
print("OK — contrato assinado liga o telefone à pasta, traz o que já foi mandado e grava o número na pasta")

# 16) áudios: o lote do aviso leva a hora dos encaminhados e dos gravados até a ponte; o do contrato lê a conversa toda
zera()
p = liga(Ponte([{"id": "fech", "caminho": "Processos › TRABALHISTA › Ana Souza Lima", "area": "TRABALHISTA"}],
               midias=[{"id": "m1", "nome": "Audio_1.ogg"}]))
cadastro(["ANA SOUZA LIMA"])
pc.enfileirar(CLI, "Ana Souza Lima", "TRABALHISTA", d.DANIELLE["curto"], AGORA - timedelta(minutes=40),
              AGORA - timedelta(minutes=5), 1, AGORA, audios=(["2026-11-28T20:30:00.000Z"], ["2026-11-28T20:29:00.000Z"]))
roda(Z(), AGORA)
assert p.chamadas[-1]["audios"] == ["2026-11-28T20:30:00.000Z"] and p.chamadas[-1]["ptts"] == ["2026-11-28T20:29:00.000Z"]
lote(esperados=1, agora=AGORA + timedelta(minutes=1))   # lote antigo, sem a lista: a ponte não recebe audios e não move áudio nenhum
p.midias = [{"id": "m2", "nome": "CTPS.pdf"}]
roda(Z(), AGORA + timedelta(minutes=10))
assert p.chamadas[-1]["audios"] is None, p.chamadas[-1]


class ZConversa(Z):
    def chamar(self, f, **a):
        if f == "ler_conversa" and a["conversaId"] == "priv-" + CLI:
            return {"messages": [
                {"sender": "CONTACT", "contentType": "AUDIO", "createdAt": "2026-10-01T10:00:00.000Z"},
                {"sender": "CONTACT", "contentType": "PTT", "createdAt": "2026-10-01T10:01:00.000Z"},
                {"sender": "AGENT", "contentType": "AUDIO", "createdAt": "2026-10-01T10:02:00.000Z"}]}
        return super().chamar(f, **a)


zera()
p = liga(Ponte([{"id": "fech", "caminho": "Processos › TRABALHISTA › Ana Souza Lima", "area": "TRABALHISTA"}],
               midias=[{"id": "m1", "nome": "RG.jpg"}]))
cadastro([])
assert pc.ligar_pelo_contrato("ANA SOUZA LIMA", [CLI], AGORA, d) == "ligado"
roda(ZConversa(), AGORA)
assert p.chamadas[-1]["audios"] == ["2026-10-01T10:00:00.000Z"], p.chamadas[-1]
# o áudio do escritório (AGENT) entra na lista do que NÃO é prova, com a fala gravada pelo cliente
assert p.chamadas[-1]["ptts"] == ["2026-10-01T10:01:00.000Z", "2026-10-01T10:02:00.000Z"], p.chamadas[-1]
print("OK — áudio encaminhado vai como prova; a fala gravada pelo cliente e o áudio do escritório ficam em Mídias")
