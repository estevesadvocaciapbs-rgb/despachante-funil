"""Testes da ficha do cliente pelo contrato assinado no ZapSign (dados fictícios; 28/11/2026)."""
import os
from datetime import datetime, timedelta, timezone

for _v in ("SUPABASE_URL", "ESTADO_DIR", "PLANTAO_LOCAL"):
    os.environ.pop(_v, None)
os.environ["EASYJUR_TOKEN"] = "x"
os.environ["ZAPSIGN_TOKEN"] = "x"
os.environ["ZAPSIGN_AMBIENTE"] = "producao"

import despachante as d
import ficha_cliente as fc
import pasta_cliente as pc
import zapsign

AGORA = datetime(2026, 11, 29, 15, 0, tzinfo=timezone.utc)
LOG = []
d.log = LOG.append
TEL = "5500000000011"


def doc(token="t1", nome="Kit Trabalhista - Empregado/Reclamante", respostas=None, signers=None):
    r = {"NOME_COMPLETO": "ANA SOUZA LIMA", "CPF": "000.000.001-91", "RG": "1234567", "ORGAO_EMISSOR": "SSP/PA",
         "NACIONALIDADE": "brasileira", "ESTADO_CIVIL": "solteira", "PROFISSAO": "vendedora",
         "ENDERECO_COMPLETO": "Rua Fictícia, 10, Centro", "CIDADE": "Parauapebas", "UF": "PA", "CEP": "68500-000",
         "TELEFONE_CLIENTE": "(00) 00000-0011", "EMAIL_CLIENTE": "ana@exemplo.com"}
    if respostas is not None:
        r = respostas
    return {"token": token, "name": nome, "status": "signed", "created_at": "2026-11-26T10:00:00",
            "answers": [{"variable": k, "value": v} for k, v in r.items()],
            "signers": signers if signers is not None else [
                {"status": "signed", "name": "ANA SOUZA LIMA", "phone_country": "55", "phone_number": "00000000011",
                 "email": "ana@exemplo.com"}]}


class ZS:
    def __init__(self, docs):
        self.docs = {x["token"]: x for x in docs}

    def _chamar(self, metodo, caminho, corpo=None):
        if caminho.startswith("/docs/?page="):
            return {"count": len(self.docs), "results": [dict(x, answers=None) for x in self.docs.values()]}
        return self.docs[caminho.split("/")[2]]


class EJ:
    quebrado = False

    def __init__(self, pessoas):
        self.pessoas, self.gravados = {p["id"]: p for p in pessoas}, []

    def chamar(self, f, **a):
        if f == "list_pessoas":
            if "telefone" in a:
                return {"data": [{"id": p["id"], "nome": p["nome"], "tipos": p.get("tipos", [])}
                                 for p in self.pessoas.values() if fc._so_digitos(p.get("celular")) and
                                 a["telefone"].endswith(fc._so_digitos(p.get("celular")))]}
            return {"data": [{"id": p["id"], "nome": p["nome"], "tipos": p.get("tipos", [])}
                             for p in self.pessoas.values() if a["nome"].lower() in p["nome"].lower()]}
        if f == "get_pessoa":
            return dict(self.pessoas[a["pessoa_id"]])
        if f == "update_pessoa":
            self.gravados.append(a)
            self.pessoas[a["pessoa_id"]].update({k: v for k, v in a.items() if k != "pessoa_id"})
            return {}
        return {}


def prepara(docs, pessoas):
    fc._estado["ultima"] = None
    fc._mem.clear()
    ej = EJ(pessoas)
    pc._easyjur = lambda d: ej
    z = ZS(docs)
    zapsign._chamar = z._chamar
    LOG.clear()
    return ej


# 1) cadastro só com o primeiro nome e sem nada: achado pelo nome completo? não (nome curto); pelo telefone? não há.
#    Cadastro com o nome completo e sem telefone: achado pelo nome, só os vazios são preenchidos e vira cliente
ej = prepara([doc()], [{"id": 7, "nome": "Ana Souza Lima", "tipos": ["lead"], "profissao": "comerciante"}])
fc.rodada(AGORA, {}, d)
g = ej.gravados[0]
assert g["pessoa_id"] == 7 and g["cpf"] == "000.000.001-91" and g["rg"] == "1234567" and g["estado"] == "PA", g
assert "profissao" not in g, "não troca o que a equipe cadastrou"
assert g["celular"] == "(00) 00000-0011" and g["tipos"] == ["lead", "cliente"], g
assert g["endereco"] == "Rua Fictícia, 10, Centro, Parauapebas" and "nome" not in g, g
assert not any("Ana" in l or "000" in l for l in LOG), LOG
# a mesma rodada seguinte não grava de novo
fc._estado["ultima"] = None
fc.rodada(AGORA + timedelta(hours=1), {}, d)
assert len(ej.gravados) == 1
print("OK — contrato completa só os campos vazios e marca como cliente")

# 2) cadastro curto ("Ana") com o telefone: achado pelo telefone, o nome vira o completo do contrato
ej = prepara([doc()], [{"id": 8, "nome": "Ana", "tipos": ["lead", "cliente"], "celular": "(00) 00000-0011"}])
fc.rodada(AGORA, {}, d)
g = ej.gravados[0]
assert g["nome"] == "Ana Souza Lima" and "celular" not in g and "tipos" not in g, g
print("OK — nome curto vira o nome completo; telefone e tipos que já existem ficam")

# 3) telefone de outra pessoa (primeiro nome diferente) não liga; dois cadastros com o mesmo nome também não
ej = prepara([doc()], [{"id": 9, "nome": "Bruno Teles", "celular": "(00) 00000-0011"}])
fc.rodada(AGORA, {}, d)
assert not ej.gravados
ej = prepara([doc()], [{"id": 10, "nome": "Ana Souza Lima"}, {"id": 11, "nome": "ANA SOUZA LIMA"}])
fc.rodada(AGORA, {}, d)
assert not ej.gravados
e = fc.ler_estado()
assert "t1" in e["espera"] and "t1" not in e["feitos"]
fc._estado["ultima"] = None
fc.rodada(AGORA + timedelta(days=8), {}, d)
assert "t1" in fc.ler_estado()["feitos"] and not ej.gravados
print("OK — sem ligação segura não grava nada; desiste em 7 dias")

# 4) contrato avulso (sem modelo) com o advogado também assinando: usa só o signatário cliente
adv = {"status": "signed", "name": "Dr. Lucas", "phone_country": "55", "phone_number": d.LUCAS["tel"][2:],
       "email": "x@esteves.adv.br"}
cli = {"status": "signed", "name": "Ana Souza Lima", "phone_country": "55", "phone_number": "00000000011",
       "email": "ana@exemplo.com", "cpf": "00000000191"}
ej = prepara([doc(nome="CONTRATO HONORÁRIOS - ANA", respostas={}, signers=[adv, cli])],
             [{"id": 12, "nome": "Ana Souza Lima"}])
fc.rodada(AGORA, {}, d)
g = ej.gravados[0]
assert g["cpf"] == "000.000.001-91" and g["email"] == "ana@exemplo.com" and g["celular"] == "(00) 00000-0011", g
# documento que não é contrato (requerimento) é ignorado
ej = prepara([doc(nome="REQUERIMENTO INSS.pdf")], [{"id": 13, "nome": "Ana Souza Lima"}])
fc.rodada(AGORA, {}, d)
assert not ej.gravados
print("OK — contrato avulso usa o signatário cliente; requerimento não conta")

# 5) e-mail de outra pessoa no contrato não entra na ficha
r = {"NOME_COMPLETO": "ANA SOUZA LIMA", "EMAIL_CLIENTE": "maria.pereira@exemplo.com"}
ej = prepara([doc(respostas=r, signers=[dict(cli, email="maria.pereira@exemplo.com", cpf="")])],
             [{"id": 14, "nome": "Ana Souza Lima"}])
fc.rodada(AGORA, {}, d)
assert "email" not in ej.gravados[0], ej.gravados
assert fc._maiusculas("MARIA DAS DORES LIMA") == "Maria das Dores Lima"
print("OK — nome em maiúsculas fica com as iniciais certas")

# 6) CEP fora do formato é arrumado; estado civil longo demais fica de fora; campo recusado sai e o resto é gravado
r = {"NOME_COMPLETO": "ANA SOUZA LIMA", "CEP": "68.500 000", "ESTADO_CIVIL": "solteira, mas em união estável há anos",
     "PROFISSAO": "vendedora"}
ej = prepara([doc(respostas=r)], [{"id": 15, "nome": "Ana Souza Lima"}])
fc.rodada(AGORA, {}, d)
g = ej.gravados[0]
assert g["cep"] == "68500-000" and "estado_civil" not in g and g["profissao"] == "vendedora", g


class EJRecusa(EJ):
    def chamar(self, f, **a):
        if f == "update_pessoa" and "rg" in a:
            raise RuntimeError("HTTP error 422 - {'errors': [{'field': 'rg', 'message': 'inválido'}]}")
        return EJ.chamar(self, f, **a)


ej = EJRecusa([{"id": 16, "nome": "Ana Souza Lima"}])
pc._easyjur = lambda d: ej
feito = fc.gravar(16, {"rg": "x", "profissao": "vendedora"}, d)
assert feito == {"profissao": "vendedora"} and ej.gravados == [{"pessoa_id": 16, "profissao": "vendedora"}]
print("OK — CEP arrumado, campo longo de fora e campo recusado não trava o resto")

# 7) cadastro com acento ("José") e contrato sem acento: a busca pelo nome inteiro falha, a pelo sobrenome acha
r = {"NOME_COMPLETO": "MARIA JOSE FERNANDES MARTINS", "PROFISSAO": "vendedora"}
ej = prepara([doc(respostas=r, signers=[dict(cli, name="MARIA JOSE FERNANDES MARTINS", phone_number="00000000099", cpf="")])],
             [{"id": 17, "nome": "Maria José Fernandes Martins 082"}, {"id": 18, "nome": "Maria José Carvalho"}])
fc.rodada(AGORA, {}, d)
assert ej.gravados and ej.gravados[0]["pessoa_id"] == 17, ej.gravados
print("OK — acento no cadastro não impede achar a pessoa pelo sobrenome")

# 8) contrato assinado liga o telefone à pasta do cliente; sem pasta ainda, tenta de novo (até 7 dias do contrato)
CHAMADAS, RESP = [], ["sem_pasta"]
pc.ligar_pelo_contrato = lambda nome, tels, agora, d: CHAMADAS.append((nome, tels)) or RESP[0]
prepara([doc(token="t8")], [])
fc.rodada(AGORA, {}, d)
assert CHAMADAS == [("ANA SOUZA LIMA", [TEL])], CHAMADAS
e = fc.ler_estado()
assert "t8" in e["ligar_espera"] and "t8" not in e["ligados"], e
fc.rodada(AGORA + timedelta(minutes=30), {}, d)
assert len(CHAMADAS) == 1, "espera 2 h antes de tentar de novo"
RESP[0] = "ligado"
fc._estado["ultima"] = None
fc.rodada(AGORA + timedelta(hours=3), {}, d)
e = fc.ler_estado()
assert len(CHAMADAS) == 2 and "t8" in e["ligados"] and "t8" not in e["ligar_espera"], e
assert any("ligado à pasta" in l for l in LOG), LOG
fc._estado["ultima"] = None
fc.rodada(AGORA + timedelta(hours=6), {}, d)
assert len(CHAMADAS) == 2, "contrato já ligado não é lido de novo"
# contrato antigo (mais de 7 dias) sem pasta: desiste, não fica tentando para sempre
CHAMADAS.clear(); RESP[0] = "sem_pasta"
prepara([doc(token="t9")], [])
fc.rodada(AGORA + timedelta(days=10), {}, d)
assert len(CHAMADAS) == 1 and "t9" in fc.ler_estado()["ligados"], fc.ler_estado()
print("OK — contrato assinado liga o telefone à pasta do cliente, com nova tentativa enquanto a pasta não existe")
