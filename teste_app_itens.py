"""Testes do app_itens e do app_push (sem rede). Dados inventados."""
import json
import struct
from datetime import datetime, timedelta, timezone

import app_itens as ai
import app_push as ap

AG = datetime(2026, 12, 23, 15, 0, tzinfo=timezone.utc)

# ---- telas
P = {"easyjur_em": "2026-12-21 19:55",
     "abertos": [
         {"id": "1", "tipo": "AUDIENCIA", "id_advogado": "378457", "advogado": "Fernanda", "data": "2027-01-21", "fatal": "",
          "nome_cliente": "Fulano", "processo": "000", "descricao": "x", "hora_inicio": "09:30:00"},
         {"id": "2", "tipo": "PRAZO", "id_advogado": "999", "advogado": "Lucas Homônimo", "data": "2027-01-22", "fatal": "2027-01-25"},
         {"id": "3", "tipo": "PRAZO", "data": "2027-01-22"}],               # planilha antiga: sem advogado, espera a nova
     "prazos": [{"id": "1", "advogado": "Fernanda", "status": "A", "data": "2027-01-21"},   # repetido
                {"id": "4", "advogado": "DRA. DIVA", "status": "A", "data": "2027-01-23", "fatal": "0000-00-00"},
                {"id": "5", "advogado": "Danielle", "status": "C", "data": "2026-12-20"}],
     "publicacoes": [{"responsavel": "Dra. Danielle", "processo": "1", "cadastro": "2026-12-18", "dias": "3"},
                     {"responsavel": "sem dono (nome não monitorado)", "processo": "2", "cadastro": "2026-12-18", "dias": "3"}],
     "protocolo": [{"id": "7", "responsavel": "Dra. Fernanda", "concluido": "2026-12-18"}],
     "parados": [{"id": "50", "cliente": "Sicrano", "ultima": "sem registro", "dias": "", "situacao": "parado"}],
     "donos": {"50": 344269}}
r = ai.itens_da_planilha(P)
ag = {l["chave"]: l for l in r["agenda"]}
assert set(ag) == {"1", "2", "4"}, ag
assert ag["1"]["advogado"] == "fernanda" and ag["1"]["quando"] == "2027-01-21T09:30:00-03:00"
assert ag["2"]["advogado"] == "lucas" and ag["2"]["dados"]["sem_dono"], "homônimo não pode virar o Dr. Lucas em silêncio"
assert ag["4"]["advogado"] == "diva" and ag["4"]["dados"]["fatal"] == "2027-01-23"
assert [l["advogado"] for l in r["publicacao"]] == ["danielle", "lucas"] and r["publicacao"][1]["dados"]["sem_dono"]
assert r["protocolo"][0]["advogado"] == "fernanda" and r["parado"][0]["advogado"] == "danielle" and r["parado"][0]["quando"] is None
assert ai.POR_ID["372515"] == "diva"

# ---- o que vem do painel: prova na pasta, concluídos e o que só a controladoria viu
_pz = lambda i, st, adv, fatal, concl="", novos=0: [fatal, st, adv, "Cli", "Desc", "", "sim" if novos else "", novos, "", "", "https://drive.google.com/x" if novos else "javascript:alert(1)", fatal, concl, "000", i]
_ct = lambda i, adv, fatal: ["venceu", adv, "Cli", "000", "Recurso", fatal, fatal, i]
PN = {"prazos": [_pz("4", "A", "Dra. Diva", "2027-01-23", "", 2), _pz("5", "C", "Danielle", "2026-12-20", "2026-12-19", 1), _pz("6", "C", "Lucas", "2026-12-20", "2026-12-20")],
      "parados": [["Sicrano", "", "", "", 1, "2026-12-01", "https://drive.google.com/p", "parado", "", 0, "", "50"]],
      "ctrl": {"em": {"vencidos": "2026-12-17 15:01", "prazos": "2026-12-17 15:01"},
               "vencidos": [_ct("5", "Dra. Danielle", "2026-12-20"), _ct("80", "Dra. Fernanda", "2026-11-02"), _ct("81", "Colaborador", "2026-11-02")],
               "prazos": [_ct("80", "Dra. Fernanda", "2026-11-02")]}}
velha = dict(P, abertos=[{"id": "3", "tipo": "PRAZO"}])        # lista do EasyJur ainda incompleta: a controladoria completa
q = ai.com_painel(ai.itens_da_planilha(velha), velha, PN)
aq = {l["chave"]: l for l in q["agenda"]}
assert set(aq) == {"1", "4", "80", "81"}, sorted(aq)
assert aq["80"]["advogado"] == "fernanda" and aq["80"]["dados"]["controladoria"] == "2026-12-17"
assert aq["81"]["advogado"] == "lucas" and aq["81"]["dados"]["sem_dono"] and aq["81"]["dados"]["responsavel"] == "Colaborador"
assert aq["4"]["dados"]["novos"] == 2 and aq["4"]["dados"]["pasta"].startswith("https://drive")
cc = {l["chave"]: l for l in q["concluido"]}
assert set(cc) == {"5", "6"} and cc["5"]["advogado"] == "danielle" and cc["6"]["dados"]["pasta"] == "" and not cc["6"]["dados"]["achou"]
assert q["parado"][0]["dados"]["mov12"] == 0 and q["parado"][0]["dados"]["pasta"]
q = ai.com_painel(ai.itens_da_planilha(P), P, PN)              # lista completa e mais nova: a controladoria velha não ressuscita nada
assert {l["chave"] for l in q["agenda"]} == {"1", "2", "4"}

m = lambda i, quem, t: {"createdAt": f"2026-12-23T1{i}:00:00Z", "sender": quem, "content": t}
s = ai.situacao_conversa([m(3, "CONTACT", "meu cpf"), m(0, "CONTACT", "oi"), m(1, "AGENT", "olá"), m(2, "CONTACT", "dúvida")],
                         lambda t: (t, 0))
assert s == {"texto": "dúvida\nmeu cpf", "desde": "2026-12-23T12:00:00Z", "respondido": False}, s
assert ai.situacao_conversa([m(1, "CONTACT", "oi"), m(2, "USER", "olá")], lambda t: (t, 0))["respondido"]
assert ai.situacao_conversa([m(1, "AGENT", "oi")], None) == {}


class Banco:
    def __init__(self, itens=None):
        self.pedidos, self.itens, self.estado, self.tabelas = [], itens or [], None, {}

    def _req(self, metodo, caminho, corpo=None, extra=None):
        self.pedidos.append((metodo, caminho, corpo))
        t = caminho.split("?")[0]
        if metodo == "GET":
            return self.itens if t == "app_itens" else self.tabelas.get(t, [])

    def ler_estado(self, _):
        return self.estado

    def gravar_estado(self, _, v):
        self.estado = v


b = Banco()
assert ai.trocar(b, "agenda", r["agenda"] + r["agenda"][:1], AG) == 3
assert [p[0] for p in b.pedidos] == ["POST", "DELETE"] and "tipo=eq.agenda&atualizado_em=lt.2026-12-23T15" in b.pedidos[1][1]
assert "+" not in b.pedidos[1][1]


def ruim(_):
    raise RuntimeError("planilha fora")


b = Banco()
assert ai.rodada(b, ponte=ruim, agora=AG) == 1 and not b.pedidos, "fonte fora não apaga nada"


class Zaia:
    lidas = 0

    def chamar(self, f, **k):
        if f == "listar_contatos":
            return {"contatos": [{"name": "Beltrano", "phone": "5500900000001", "labels": []}]} if "LUCAS" in k["etiqueta"] else {}
        if f == "buscar_conversa_por_telefone":
            return {"conversa": {"id": "c1", "lastMessageAt": "2026-12-23T12:00:00Z"}}
        Zaia.lidas += 1
        return {"messages": [m(2, "CONTACT", "e aí?")]}


b = Banco()
assert ai.rodada(b, zaia=Zaia(), agora=AG) == 0 and Zaia.lidas == 1
linha = next(p for p in b.pedidos if p[0] == "POST")[2][0]
assert linha["advogado"] == "lucas" and linha["dados"]["texto"] == "e aí?"
assert ai.rodada(Banco([linha]), zaia=Zaia(), agora=AG) == 0 and Zaia.lidas == 1, "conversa parada não é relida"

# ---- notificação
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# exemplo oficial da RFC 8291 (apêndice A): o resultado tem de sair idêntico
corpo = ap.cifrar("When I grow up, I want to be a watermelon",
                  "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4", "BTBZMqHH6r4Tts7J_aSIgg",
                  efemera=ap.chave_privada("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), sal=ap.deb64("DGv6ra1nlYgDCS1FRnbzlw"))
assert ap.b64(corpo) == ("DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_"
                         "yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")
priv = ec.generate_private_key(ec.SECP256R1())
t = ap.assinatura("https://fcm.googleapis.com/fcm/send/abc", priv, 1000).split("t=")[1].split(",")[0]
c, p, a = t.split(".")
assert json.loads(ap.deb64(p))["aud"] == "https://fcm.googleapis.com"
sig = ap.deb64(a)
priv.public_key().verify(encode_dss_signature(int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big")),
                         f"{c}.{p}".encode(), ec.ECDSA(hashes.SHA256()))
assert ap.permitido("https://web.push.apple.com/x") and ap.permitido("https://wns2-by3p.notify.windows.com/w/?token=1")
for ruim_ in ("http://fcm.googleapis.com/x", "https://localhost/x", "https://fcm.googleapis.com.mau.com/", "https://maunotify.windows.com/",
              "https://fcm.googleapis.com:8080/", "https://fcm.googleapis.com@10.0.0.1/", ""):
    assert not ap.permitido(ruim_), ruim_

av = lambda i, adv, ass, urg=False, h=0: {"id": i, "advogado": adv, "assunto": ass, "urgente": urg, "lido_em": None,
                                         "criado_em": (AG - timedelta(hours=h)).isoformat()}
assert ap.texto_de([av(1, "l", "prazo"), av(2, "l", "prazo"), av(3, "l", "documento", True)]) == {
    "titulo": "Aviso urgente", "corpo": "2 prazos e 1 documento", "abrir": "#avisos"}
mandados = []
manda = lambda ap_, msg, pr, urg: mandados.append((ap_["id"], msg["corpo"], urg)) or (410 if ap_["id"] == 2 else 201)
b = Banco()
b.tabelas = {"app_avisos": [av(10, "lucas", "prazo")], "app_usuarios": [{"id": "u1", "advogado": "lucas"}],
             "app_aparelhos": [{"id": 1, "usuario": "u1"}, {"id": 2, "usuario": "u1"}, {"id": 3, "usuario": "u9"}]}
assert ap.rodada(b, None, AG, manda) == 0 and b.estado == {"ultimo": 10} and not mandados, "primeira vez só marca o ponto"
b.tabelas["app_avisos"] = [av(11, "lucas", "secretario"), av(12, "lucas", "prazo", h=9), av(13, "lucas", "audiencia"), av(14, "fernanda", "prazo")]
assert ap.rodada(b, None, AG, manda) == 1 and b.estado["ultimo"] == 14
assert mandados == [(1, "1 audiência", False), (2, "1 audiência", False)], mandados
assert ("DELETE", "app_aparelhos?id=eq.2", None) in b.pedidos
# de noite: o comum espera até as 7h, o urgente sai
mandados.clear()
noite = AG.replace(hour=2) + timedelta(days=1)
b.tabelas["app_avisos"] = [dict(av(15, "lucas", "prazo"), criado_em=noite.isoformat()),
                           dict(av(16, "lucas", "audiencia", True), criado_em=noite.isoformat())]
ap.rodada(b, None, noite, manda)
assert [x[1] for x in mandados[:1]] == ["1 audiência"] and b.estado["espera"] == [15]
mandados.clear()
b.tabelas["app_avisos"] = []
ap.rodada(b, None, noite, manda)
assert b.estado["espera"] == [15] and not mandados
print("ok — telas e notificação do aplicativo")
