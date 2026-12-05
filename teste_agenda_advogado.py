"""Teste do espelho no Google Agenda do advogado (agenda_advogado.py), sem rede: ponte e Za.Ia falsas."""
import os
from datetime import date

import agenda_advogado as aa
import agenda_google
import agenda_robo

chamadas = []


def ponte_falsa(corpo, timeout=60, url=None):
    chamadas.append(corpo)
    if corpo["op"] == "criar":
        return {"ok": True, "feito": "criado", "modo": "convite" if corpo["modo"] == "convite" else "direto"}
    return {"ok": True, "feito": "movido" if corpo["op"] == "mover" else "cancelado"}


class Zaia:
    def chamar(self, nome, **_k):
        assert nome == "listar_membros"
        return {"membros": [{"id": "claude-usuario-2", "email": "lucas@gmail.com"},
                            {"id": "claude-usuario-1", "email": "dani@outlook.com"},
                            {"id": "claude-usuario-3", "email": "fe@gmail.com"}]}


agenda_google.configurado = lambda: True
agenda_google._chamar = ponte_falsa
for k in ("AGENDA_ADVOGADO", "AGENDA_ADVOGADO_MODO", "AGENDA_GOOGLE_EMAILS"):
    os.environ.pop(k, None)
z = Zaia()
f = {"op": "AGENDA", "tipo": "REUNIAO", "advogado": 378457, "data": date(2026, 12, 10), "hora": "14:00",
     "fim": "14:30", "desc": "Reunião com perito [IA7 #1]", "local": "Escritório"}

# 1. chave desligada: nada acontece
os.environ["AGENDA_ADVOGADO"] = "0"
assert aa.depois_da_ficha(f, "agenda nº 900 (10/12 14:00)", "fernanda", z, log=lambda *_: None, google=True) == ""
assert not chamadas

# 2. ligada: cria na agenda de quem pediu, com a marca do nº da agenda do EasyJur
os.environ["AGENDA_ADVOGADO"] = "1"
r = aa.depois_da_ficha(f, "agenda nº 900 (10/12 14:00)", "fernanda", z, log=lambda *_: None, google=True)
c = chamadas[-1]
assert r == " · também no seu Google Agenda", r
assert c["calendario"] == "fe@gmail.com" and c["marca"] == "ej900" and c["op"] == "criar" and c["modo"] == "auto"
assert c["inicio"] == "2026-12-10T14:00:00" and c["fim"] == "2026-12-10T14:30:00"
assert c["titulo"] == "Reunião com perito" and "[IA7" not in c["titulo"] and c["local"] == "Escritório"

# 3. quem pediu manda, não o responsável: Dr. Lucas marcou para a Dra. Fernanda -> agenda do Dr. Lucas
aa.depois_da_ficha(f, "agenda nº 901 (10/12 14:00)", "lucas", z, log=lambda *_: None, google=True)
assert chamadas[-1]["calendario"] == "lucas@gmail.com"

# 4. Dra. Danielle: e-mail da Za.Ia não é Gmail -> sem agenda, sem chamada; com AGENDA_GOOGLE_EMAILS -> vai
n = len(chamadas)
assert aa.depois_da_ficha(f, "agenda nº 902", "danielle", z, log=lambda *_: None, google=True) == "" and len(chamadas) == n
os.environ["AGENDA_GOOGLE_EMAILS"] = "danielle=dani@gmail.com, lucas=outro@gmail.com"
aa.depois_da_ficha(f, "agenda nº 902", "danielle", z, log=lambda *_: None, google=True)
assert chamadas[-1]["calendario"] == "dani@gmail.com"
os.environ.pop("AGENDA_GOOGLE_EMAILS")

# 5. modo convite e sem solicitante (canal de grupo): vale o advogado da ficha
os.environ["AGENDA_ADVOGADO_MODO"] = "convite"
r = aa.depois_da_ficha(f, "agenda nº 903", None, z, log=lambda *_: None, google=True)
assert chamadas[-1]["calendario"] == "fe@gmail.com" and r.endswith("(convite)")
os.environ.pop("AGENDA_ADVOGADO_MODO")

# 6. remarcar e desmarcar usam a mesma marca
rem = {"op": "REMARCAR", "agenda": 900, "data": date(2026, 12, 11), "hora": "09:00", "fim": "09:30"}
assert aa.depois_da_ficha(rem, "agenda nº 900 remarcada para 11/12 09:00", "fernanda", z,
                          log=lambda *_: None) == " · Google Agenda atualizado"
assert chamadas[-1]["op"] == "mover" and chamadas[-1]["marca"] == "ej900" and "titulo" not in chamadas[-1]
aa.depois_da_ficha({"op": "DESMARCAR", "agenda": 900}, "agenda nº 900 desmarcada", "fernanda", z, log=lambda *_: None)
assert chamadas[-1]["op"] == "cancelar" and chamadas[-1]["marca"] == "ej900"

# 6b. regra de 05/12: compromisso novo sem pedido (google=False) não vai ao Google, mesmo com a chave ligada;
#     remarcar/desmarcar acima foram sem google e seguiram
n = len(chamadas)
assert aa.depois_da_ficha(f, "agenda nº 906", "fernanda", z, log=lambda *_: None) == "" and len(chamadas) == n

# 7. falha da ponte não derruba o EasyJur; ponte antiga (sem a ação) para de ser chamada
def ponte_quebrada(corpo, timeout=60, url=None):
    raise RuntimeError("Google Agenda recusou: timeout")
agenda_google._chamar = ponte_quebrada
assert aa.depois_da_ficha(f, "agenda nº 904", "fernanda", z, log=lambda *_: None, google=True) == " · ⚠️ Google Agenda não atualizado"
def ponte_antiga(corpo, timeout=60, url=None):
    raise RuntimeError("Google Agenda recusou: ação desconhecida")
agenda_google._chamar = ponte_antiga
assert aa.depois_da_ficha(f, "agenda nº 905", "fernanda", z, log=lambda *_: None, google=True) == ""
assert aa._cache["sem_ponte"]
aa._cache["sem_ponte"] = False
agenda_google._chamar = ponte_falsa


# 8. pelo agenda_robo.executar (caminho do Secretário com IA): frase do EasyJur + complemento do Google
class EJ:
    def chamar(self, nome, **k):
        if nome == "list_agenda":
            return {"data": []}
        if nome == "create_agenda":
            return {"data": {"id": 777}}
        raise AssertionError(nome)


ficha = agenda_robo.ler_ficha(1, "AGENDA · tipo REUNIAO · advogado 344268 · data 10/12/2026 · hora 10:00 · desc Teste")
ficha["ordem"] = 1
n = len(chamadas)   # ficha 🤖 S / sem "google" na ficha: só EasyJur
assert agenda_robo.executar(EJ(), "IA9", ficha, solicitante="lucas", zaia=z, log=lambda *_: None) ==     "agenda nº 777 (10/12 10:00)" and len(chamadas) == n
ficha["google"] = True   # o Secretário com IA marca quando o advogado pediu ou disse sim à pergunta
frase = agenda_robo.executar(EJ(), "IA9", ficha, solicitante="lucas", zaia=z, log=lambda *_: None)
assert frase == "agenda nº 777 (10/12 10:00) · também no seu Google Agenda", frase
assert chamadas[-1]["marca"] == "ej777" and chamadas[-1]["calendario"] == "lucas@gmail.com"

os.environ["AGENDA_ADVOGADO"] = "0"
n = len(chamadas)
assert agenda_robo.executar(EJ(), "IA9", ficha, log=lambda *_: None) == "agenda nº 777 (10/12 10:00)"
assert len(chamadas) == n
print("OK — agenda do advogado: só com pedido (05/12), chave, quem pediu, Danielle por variável, convite, remarcar/desmarcar, falhas")
