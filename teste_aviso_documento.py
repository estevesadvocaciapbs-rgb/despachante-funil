"""Testes do aviso de documento de cliente (dados fictícios; caso de 04/11)."""
from datetime import datetime, timezone

import aviso_documento as ad
import despachante as d

AGORA = datetime(2026, 11, 4, 21, 0, tzinfo=timezone.utc)
CLI = "5500000000011"


def iso(h, mi):
    return datetime(2026, 11, 4, h, mi, tzinfo=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


class Z:
    def __init__(self, nome="Ana Cliente Fernanda", etiquetas=(), msgs=None, privado=()):
        self.env, self.nome, self.etiquetas = [], nome, etiquetas
        self.msgs = msgs if msgs is not None else [
            {"sender": "CONTACT", "contentType": "DOCUMENT", "content": "PRONTUARIO.pdf", "createdAt": iso(20, 40)},
            {"sender": "CONTACT", "contentType": "IMAGE", "content": "Foto de cartão de ponto", "createdAt": iso(20, 41)},
            {"sender": "CONTACT", "contentType": "CHAT", "content": "mandei", "createdAt": iso(20, 42)},
            {"sender": "AGENT", "contentType": "CHAT", "content": "*Annie*: recebi", "createdAt": iso(20, 43)}]
        self.privado = list(privado)

    def chamar(self, f, **a):
        self.env.append((f, a))
        if f == "listar_conversas":
            return {"atendimentos": [{"phone": CLI, "name": self.nome, "lastMessageAt": iso(20, 43),
                                      "conversa": {"id": "conv-1", "status": "OPEN"}}]}
        if f == "buscar_contatos":
            return {"contatos": [{"id": "c1", "name": self.nome, "phone": CLI,
                                  "labels": [{"name": e} for e in self.etiquetas]}]}
        if f == "ler_conversa":
            return {"messages": self.privado if a["conversaId"] == "priv" else self.msgs}
        if f == "buscar_conversa_por_telefone":
            return {"conversa": {"id": "priv"}}
        return {}


FILA = []


def _enfileirar(tel, nome, area, adv_curto, de, ate, esperados, agora, origem="aviso", textos=(), audios=None):
    chave = (tel, ate)
    if any(x["chave"] == chave for x in FILA):
        return False
    FILA.append({"chave": chave, "tel": tel, "adv": adv_curto, "esperados": esperados, "audios": audios})
    return True


import pasta_cliente  # noqa: E402
_original = pasta_cliente.enfileirar


def zera():
    ad._estado["ultima"] = None
    ad._vistos.clear()
    ad._avisado.clear()
    FILA.clear()
    pasta_cliente.enfileirar = _enfileirar


def enviados(z):
    return [a for f, a in z.env if f == "enviar_mensagem"]


if __name__ == "__main__":
    # caso Wellington: cliente salvo "... Cliente Fernanda" manda PDF e foto -> um lote só na fila da pasta, da advogada
    # dela; desde 28/11 nenhuma mensagem ao advogado por arquivo (ele só sabe quando a documentação fica completa)
    zera(); z = Z(); cont = {}
    ad.rodada(z, AGORA, cont, d, [])
    assert not enviados(z) and len(FILA) == 1 and FILA[0]["esperados"] == 2, (enviados(z), FILA)
    assert FILA[0]["adv"] == d.FERNANDA["curto"] and cont["documentos_na_fila"] == 1, (FILA, cont)
    # a mesma rajada não entra de novo
    ad._estado["ultima"] = None
    ad.rodada(Z(), AGORA, {}, d, []); assert len(FILA) == 1
    # rajada ainda chegando (último arquivo há menos de 15 min): espera
    zera(); ad.rodada(Z(msgs=[{"sender": "CONTACT", "contentType": "IMAGE", "content": "foto", "createdAt": iso(20, 58)}]),
                      AGORA, {}, d, []); assert not FILA
    # lead (sem etiqueta Cliente, nome sem advogada) não entra; lead "Pedro Lucas" também não
    zera(); ad.rodada(Z(nome="Pedro Silva"), AGORA, {}, d, []); assert not FILA
    zera(); ad.rodada(Z(nome="Pedro Lucas"), AGORA, {}, d, []); assert not FILA
    # cliente sem advogada no nome: etiqueta PENDÊNCIA DANI -> Dra. Danielle
    zera(); ad.rodada(Z(nome="Pedro Silva", etiquetas=("Cliente", "PENDÊNCIA DANI")), AGORA, {}, d, [])
    assert FILA[0]["adv"] == d.DANIELLE["curto"]
    # cliente com tarefa aberta no nome do Dr. Lucas -> Dr. Lucas; tarefa de briefing de lead não conta
    t = [{"contatoId": "c1", "completedAt": None, "assigneeId": "claude-usuario-2", "title": "Juntar CTPS",
          "description": ""}]
    zera(); ad.rodada(Z(nome="Pedro Silva", etiquetas=("Cliente",)), AGORA, {}, d, t)
    assert FILA[0]["adv"] == d.LUCAS["curto"]
    tb = [dict(t[0], title="🆕 NOVO LEAD · Trabalhista")]
    zera(); ad.rodada(Z(nome="Pedro Silva"), AGORA, {}, d, tb); assert not FILA
    # 04/12: áudio encaminhado (AUDIO) entra no lote como prova; a fala gravada pela cliente (PTT) sozinha não
    zera(); ad.rodada(Z(msgs=[
        {"sender": "CONTACT", "contentType": "PTT", "content": "doutora, vou mandar", "createdAt": iso(20, 38)},
        {"sender": "CONTACT", "contentType": "AUDIO", "content": "recado do banco", "createdAt": iso(20, 40)},
        {"sender": "CONTACT", "contentType": "IMAGE", "content": "print", "createdAt": iso(20, 41)}]), AGORA, {}, d, [])
    assert FILA[0]["esperados"] == 2 and FILA[0]["audios"] == ([iso(20, 40)], [iso(20, 38)], [iso(20, 41)], []), FILA
    # 04/12: o que o escritório manda (comprovante de Pix, áudio) vai marcado como do escritório, nunca como prova
    zera(); ad.rodada(Z(msgs=[
        {"sender": "CONTACT", "contentType": "IMAGE", "content": "print", "createdAt": iso(20, 38)},
        {"sender": "USER", "contentType": "IMAGE", "content": "", "createdAt": iso(20, 40)},
        {"sender": "AGENT", "contentType": "PTT", "content": "explicação", "createdAt": iso(20, 41)},
        {"sender": "CONTACT", "contentType": "DOCUMENT", "content": "rg.pdf", "createdAt": iso(20, 42)}]), AGORA, {}, d, [])
    assert FILA[0]["audios"] == ([], [iso(20, 41)], [iso(20, 38), iso(20, 42)], [iso(20, 40)]), FILA
    zera(); ad.rodada(Z(msgs=[{"sender": "CONTACT", "contentType": "PTT", "content": "oi", "createdAt": iso(20, 38)}]),
                      AGORA, {}, d, []); assert not FILA
    pasta_cliente.enfileirar = _original
    print("OK — documento de cliente vai para a fila da pasta, sem aviso por arquivo ao advogado (28/11)")
