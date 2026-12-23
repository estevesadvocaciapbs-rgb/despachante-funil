"""Testes do publicacoes_djen.py (sem rede). Dados inventados."""
from datetime import datetime, timezone

import publicacoes_djen as p

assert p.prazos_citados("Manifeste-se no prazo de 15 (quinze) dias úteis. Prazo comum de 5 dias; prazo de 15 (quinze) dias úteis.") == "15 dias úteis e 5 dias"
assert p.prazos_citados("O contrato tem 30 dias. Sem prazo. Há 10 dias.") == "", "número solto não é prazo"
assert p.trecho("Vistos os autos deste processo judicial. Intime-se a parte autora para manifestação. Assinado por alguém em Belém nesta data.").startswith("Intime-se")
B0 = {"id": 1, "advogado": "danielle", "dia": "2026-12-22", "processo": "0000001-11.2026.5.08.0000", "tribunal": "TRT8", "texto": "Intime-se. Prazo de 5 dias.", "link": "https://x.jus.br/1", "partes": "A x B", "ativo": True}
P = [B0, dict(B0, id=2, texto="Intime-se.  PRAZO de 5 dias.", partes="A x B, C"), dict(B0, id=3, advogado="diva"), dict(B0, id=4, dia="2026-12-23", link="javascript:alert(1)"),
     dict(B0, id=5, processo="2", ativo=False), dict(B0, id=6, advogado="outro"), dict(B0, id=7, processo="3", texto="")]
j = p.juntar(P)
assert len(j) == 2, j
a = next(x for x in j.values() if x["dia"] == "2026-12-22")
assert a["advogados"] == ["danielle", "diva"] and a["ids"] == [1, 2, 3] and a["partes"] == "A x B, C" and a["prazos"] == "5 dias"
assert next(x for x in j.values() if x["dia"] == "2026-12-23")["link"] == ""


class Banco:
    def __init__(self):
        self.pub, self.est, self.itens, self.avisos = {}, {}, {}, {}

    def ler_estado(self, k):
        return self.est.get(k)

    def gravar_estado(self, k, v):
        self.est[k] = v

    def _req(self, m, c, corpo=None, extra=None):
        if m == "GET":
            return [x for x in self.pub.values() if "dia=eq." not in c or x["dia"] == c.split("dia=eq.")[1][:10]]
        t = {"app_publicacoes": self.pub, "app_itens": self.itens, "app_avisos": self.avisos}[c.split("?")[0]]
        for l in corpo if isinstance(corpo, list) else [corpo]:
            k = l["chave"] if t is not self.itens else l["advogado"]
            if "ignore" in extra["Prefer"]:
                t.setdefault(k, l)
            else:
                t.setdefault(k, {}).update(l)


b, AG = Banco(), datetime(2026, 12, 23, 14, 0, tzinfo=timezone.utc)
D = {"em": "2026-12-23 07:20", "de": "2026-12-21", "falhas": [], "advogados": ["danielle", "diva"], "pubs": P}
assert p.receber(b, D, AG) == 2
b.pub[a["chave"]]["lida_em"] = "x"
assert p.receber(b, dict(D, pubs=[B0], falhas=["diva"], em="2026-12-23 12:20"), AG) == 0
assert b.pub[a["chave"]]["advogados"] == ["danielle", "diva"] and b.pub[a["chave"]]["lida_em"] == "x", "falha de uma OAB não tira o advogado, nem o lida"
assert b.itens["lucas"]["dados"]["falta"].startswith("A sua OAB") and "falhou" in b.itens["diva"]["dados"]["falta"] and b.itens["danielle"]["dados"]["falta"] == ""
# conferente: completa hoje não avisa; dia sem busca avisa uma vez; fim de semana não
assert not p.conferir(b, AG)
assert p.conferir(b, AG.replace(day=24)) and p.conferir(b, AG.replace(day=24, hour=19)) and len(b.avisos) == 1 and "desligado" in b.avisos["djen:2026-12-24"]["texto"]
assert not p.conferir(b, AG.replace(day=26))
b.est["app_djen"].update(em="2026-12-28 07:20", falhas=["diva"]); p.conferir(b, AG.replace(day=28)); assert "Dra. Diva" in b.avisos["djen:2026-12-28"]["texto"]


class EJ:
    def chamar(self, f, **k):
        d = {"2026-12-22": ["0000001-11.2026.5.08.0000", "0000009-99.2026.5.08.0000"]}.get(k["data_disponibilizacao_inicio"], [])
        return {"data": [{"numProcesso": n} for n in d], "meta": {"total_pages": 1}}


b.est["app_djen"]["completa_em"] = "2026-12-25 07:20"
assert p.comparar(EJ(), b, AG.replace(day=26)) == 4
c = b.itens["lucas"]["dados"]["comparacao"]
assert c["dias"] == 4 and c["faltou"] == 1 and c["processos"] == [["2026-12-22", "00000099920265080000"]] and c["a_mais"] == 1, c
assert b.itens["diva"]["dados"]["comparacao"] is None and p.comparar(EJ(), b, AG.replace(day=26)) == 0
print("publicacoes_djen: ok")
