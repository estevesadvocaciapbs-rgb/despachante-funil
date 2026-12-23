"""Quadro "DISTRIBUIÇÕES PENDENTES" do Trello para o Secretário (23/12/2026): ver, criar, mover, mudar e comentar cartão.
Nunca apaga nem arquiva. Chave e token (TRELLO_CHAVE, TRELLO_TOKEN) vão no cabeçalho, nunca no endereço nem no log."""
import json
import os
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://api.trello.com/1"
QUADRO = os.environ.get("TRELLO_QUADRO", "bYj0uGtQ")


class ErroTrello(RuntimeError):
    pass


def configurado():
    return bool(os.environ.get("TRELLO_CHAVE") and os.environ.get("TRELLO_TOKEN"))


def _chamar(metodo, caminho, campos=None, abrir=None):
    if not configurado():
        raise ErroTrello("o Trello ainda não foi ligado (falta a chave de acesso)")
    req = urllib.request.Request(
        BASE + caminho, method=metodo, data=json.dumps(campos).encode() if campos is not None else None,
        headers={"Content-Type": "application/json", "Accept": "application/json", "Authorization":
                 f'OAuth oauth_consumer_key="{os.environ["TRELLO_CHAVE"]}", oauth_token="{os.environ["TRELLO_TOKEN"]}"'})
    try:
        with (abrir or urllib.request.urlopen)(req, timeout=30) as r:
            return json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        motivo = {401: "a chave do Trello não foi aceita (vencida ou sem acesso ao quadro)", 404: "não achei isso no quadro",
                  429: "o Trello pediu para esperar um pouco"}.get(e.code, f"o Trello recusou (erro {e.code})")
        raise ErroTrello(motivo) from None
    except (urllib.error.URLError, OSError) as e:
        raise ErroTrello(f"sem conexão com o Trello ({type(e).__name__})") from None


def listas():
    """Listas abertas do quadro, cada uma com os cartões abertos."""
    q = urllib.parse.urlencode({"fields": "name", "cards": "open", "card_fields": "name,desc,due,shortUrl"})
    return _chamar("GET", f"/boards/{QUADRO}/lists?{q}")


def criar(lista_id, nome, descricao="", prazo=None):
    return _chamar("POST", "/cards", {"idList": lista_id, "name": nome, "desc": descricao, "due": prazo, "pos": "bottom"})


def mudar(cartao_id, **campos):
    return _chamar("PUT", f"/cards/{urllib.parse.quote(cartao_id)}", campos)


def comentar(cartao_id, texto):
    return _chamar("POST", f"/cards/{urllib.parse.quote(cartao_id)}/actions/comments", {"text": texto})
