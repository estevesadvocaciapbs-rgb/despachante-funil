"""Teste do aviso de caso criminal à Dra. Fernanda, com dados inventados (não acessa nenhum sistema)."""
import despachante as d


class Z:
    def __init__(self):
        self.env = []

    def chamar(self, f, **a):
        self.env.append(a)


class Conv:
    def __init__(self, msgs=()):
        self.msgs, self.leituras = list(msgs), 0

    def de(self, tel):
        self.leituras += 1
        return {}, self.msgs


def lead(tel, texto):
    return {"tel": tel, "nome": "Fulana", "texto": texto}


AG = "‼️NOVA OPORTUNIDADE‼️\nÁREA: Família — Partilha\nFulana relata agressões do ex-companheiro."
d.DRY_RUN = False
d._criminais.clear()

# lead de Família com agressão no relato: avisa, uma vez só
z, c = Z(), Conv()
d.avisar_criminal(z, c, lead("5594000000001", AG), "familia")
d.avisar_criminal(z, c, lead("5594000000001", AG), "familia")
assert len(z.env) == 1 and c.leituras == 1
a = z.env[0]
assert a["numero"] == d.FERNANDA["tel"] and a["assinatura"] == "ia"
assert "🚨 *CASO CRIMINAL — Fulana (5594000000001)*" in a["texto"]
print("OK — agressão em lead de Família avisa a Dra. Fernanda uma vez")

# área criminal e violência doméstica avisam mesmo sem palavra-chave; trabalhista comum não
z, c = Z(), Conv()
d.avisar_criminal(z, c, lead("5594000000002", "ÁREA: Criminal"), "criminal")
d.avisar_criminal(z, c, lead("5594000000003", "sem palavra"), "vd")
d.avisar_criminal(z, c, lead("5594000000004", "ÁREA: Trabalhista\nHoras extras e FGTS atrasado."), "trabalhista")
assert [x["texto"].split("(")[1][:13] for x in z.env] == ["5594000000002", "5594000000003"]
print("OK — criminal e VD avisam; trabalhista comum não")

# plantão reiniciado: o aviso já está na conversa, não repete
d._criminais.clear()
z, c = Z(), Conv([{"content": "*Annie*:\n🚨 *CASO CRIMINAL — Fulana (5594000000001)*"}])
d.avisar_criminal(z, c, lead("5594000000001", AG), "familia")
assert not z.env
print("OK — não repete depois de reiniciar o plantão")

# lead trabalhista: as palavras do assédio moral não avisam mais (falsos alarmes de 03 a 20/11/2026)
d._criminais.clear()
falsos = [
    "ÁREA: Trabalhista\nAssédio do coordenador; era ameaçado de demissão quando reclamava.",
    "ÁREA: Trabalhista\nFalou ao patrão que ia na delegacia denunciar a humilhação.",
    "ÁREA: Trabalhista\nA chefe foi agressiva e gritou; tentou registrar boletim de ocorrência e o delegado recusou.",
    "ÁREA: Trabalhista\nNunca roubei nada, cumpro meus horários. Desvio de função e sem insalubridade.",
    "ÁREA: Trabalhista\nAcusado de furto e demitido por justa causa; quer reverter.",
    "ÁREA: Previdenciário — BPC\nRelata ameaça de corte do benefício pelo INSS.",
]
z, c = Z(), Conv()
for i, texto in enumerate(falsos):
    d.avisar_criminal(z, c, lead(f"55940000001{i:02d}", texto), "previdenciario" if "Previd" in texto else "trabalhista")
assert not z.env, [x["texto"][:60] for x in z.env]
print("OK — ameaça de demissão, delegacia, chefe agressiva, BO do assédio e acusação de furto não avisam no trabalhista")

# sinal forte de matéria penal em lead trabalhista continua avisando
fortes = [
    "ÁREA: Trabalhista\nO gerente cometeu estupro contra a funcionária no depósito.",
    "ÁREA: Trabalhista\nFui preso no serviço e respondo a processo criminal por isso.",
    "ÁREA: Trabalhista\nAbriram inquérito contra mim depois da demissão.",
]
z, c = Z(), Conv()
for i, texto in enumerate(fortes):
    d.avisar_criminal(z, c, lead(f"55940000002{i:02d}", texto), "trabalhista")
assert len(z.env) == 3
print("OK — estupro, prisão/processo criminal e inquérito em lead trabalhista avisam a Dra. Fernanda")

# nas outras áreas segue a lista larga (agressão em Família, ameaça em cível)
z, c = Z(), Conv()
d.avisar_criminal(z, c, lead("5594000000301", "ÁREA: Cível\nO vizinho fez ameaças de morte."), "civel")
assert len(z.env) == 1
print("OK — fora do trabalhista e do previdenciário a lista larga continua")
