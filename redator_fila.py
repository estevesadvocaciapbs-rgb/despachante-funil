"""Gatilho do Redator trabalhista (agente 3), lado do despachante (Dr. Lucas, 04/12/2026, D80).

Contrato assinado + documentação conferida -> rascunho da reclamação na pasta do cliente -> aviso à Dra. Danielle.
O despachante cuida das duas pontas que só ele vê; o meio (conferir, montar, revisar) é a tarefa local do PC, que
tem o Drive e o montador de teses:

1. Contrato assinado (ficha_cliente._ligar, já ligado à pasta do cliente): se a pasta é de TRABALHISTA, o caso
   entra na fila `estado/redator_fila.json` do VPS (só o VPS: tem o nome da pasta; nunca vai ao ramo sinal).
2. O PC lê a fila pelo SSH (`python3 redator_fila.py listar`), confere a documentação, monta o rascunho e marca
   `python3 redator_fila.py marcar <token> pronto --nota 8.4` (ou `aguardando --motivo "..."`).
3. Aqui, a cada plantão: caso "pronto" e ainda não avisado -> mensagem ao privado da Dra. Danielle pela Za.Ia,
   assinatura "ia", com o link da pasta do cliente. Nada vai ao cliente, nada é protocolado.

Desliga com REDATOR_GATILHO=0 (a fila continua sendo gravada; só o aviso para). O log não leva nome nem telefone.
"""
import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone

INTERVALO = timedelta(minutes=10)
GUARDAR_POR = timedelta(days=120)
AREA = "TRABALHISTA"
MARCA = "📝"
_estado = {"ultima": None}
_mem = {}


def _arquivo():
    pasta = os.environ.get("ESTADO_DIR") or (os.path.expanduser("~/despachante/estado")
                                             if os.environ.get("PLANTAO_LOCAL") == "vps"
                                             or os.path.isdir(os.path.expanduser("~/despachante/estado")) else "")
    return os.path.join(pasta, "redator_fila.json") if pasta else ""


def ler():
    arq = _arquivo()
    if arq and os.path.exists(arq):
        try:
            with open(arq, encoding="utf-8") as f:
                return dict({"casos": {}}, **json.load(f))
        except (OSError, ValueError):
            pass
    return dict({"casos": {}}, **json.loads(json.dumps(_mem)))


def gravar(e):
    _mem.clear()
    _mem.update(json.loads(json.dumps(e)))
    arq = _arquivo()
    if arq:
        os.makedirs(os.path.dirname(arq), exist_ok=True)
        with open(arq + ".tmp", "w", encoding="utf-8") as f:
            json.dump(e, f, ensure_ascii=False)
        os.replace(arq + ".tmp", arq)


def area_da_pasta(caminho):
    partes = (caminho or "").split(" › ")
    return partes[1].strip().upper() if len(partes) > 2 else ""


def enfileirar(token, pasta, agora):
    """Contrato assinado e ligado à pasta. Só a área trabalhista entra; repetido não muda nada.
    Devolve True quando o caso entrou agora."""
    if not token or not pasta or area_da_pasta(pasta.get("caminho")) != AREA:
        return False
    e = ler()
    if token in e["casos"]:
        return False
    e["casos"][token] = {"pasta_id": pasta.get("id", ""), "caminho": pasta.get("caminho", ""),
                         "assinado_em": agora.isoformat(), "status": "aguardando", "motivo": "",
                         "nota": None, "pronto_em": "", "avisado_em": ""}
    gravar(e)
    return True


def marcar(token, status, nota=None, motivo="", agora=None):
    agora = agora or datetime.now(timezone.utc)
    if status not in ("aguardando", "pronto", "descartado"):
        raise ValueError("status inválido")
    e = ler()
    c = e["casos"].get(token)
    if not c:
        return False
    c["status"] = status
    c["motivo"] = (motivo or "")[:300]
    if status == "pronto":
        c["nota"] = nota
        c["pronto_em"] = agora.isoformat()
        c["avisado_em"] = ""
    gravar(e)
    return True


def link(pasta_id):
    return f"https://drive.google.com/drive/folders/{pasta_id}" if pasta_id else ""


def mensagem(c):
    nome = (c.get("caminho") or "").split(" › ")[-1].strip() or "cliente"
    nota = c.get("nota")
    linhas = [f"{MARCA} *Redator trabalhista — rascunho pronto*",
              f"Cliente: *{nome}*",
              "O rascunho da reclamação está na pasta do cliente, em *RT - rascunho* (DOCX, relatório do Revisor "
              "e pendências)."]
    if nota is not None:
        linhas.append(f"Nota do Revisor: {str(nota).replace('.', ',')} de 10.")
    linhas.append("Campos sem dado ficam como [a completar] e os valores como [valor a calcular no PJe-Calc].")
    if c.get("pasta_id"):
        linhas.append(f"Pasta: {link(c['pasta_id'])}")
    linhas.append("Nada foi protocolado nem enviado ao cliente.")
    return "\n".join(linhas)


def rodada(zaia, agora, contagem, d):
    if _estado["ultima"] and agora - _estado["ultima"] < INTERVALO:
        return
    _estado["ultima"] = agora
    e = ler()
    antes = json.dumps(e, sort_keys=True)
    limite = (agora - GUARDAR_POR).isoformat()
    e["casos"] = {k: v for k, v in e["casos"].items() if (v.get("assinado_em") or "") >= limite}
    if os.environ.get("REDATOR_GATILHO", "1") != "0" and not d.DRY_RUN:
        for tok, c in e["casos"].items():
            if c.get("status") != "pronto" or c.get("avisado_em"):
                continue
            try:
                zaia.chamar("enviar_mensagem", numero=d.DANIELLE["tel"], texto=mensagem(c), assinatura="ia")
            except Exception as erro:
                d.log(f"redator: aviso do rascunho não enviado ({type(erro).__name__}); tenta de novo")
                continue
            c["avisado_em"] = agora.isoformat()
            contagem["redator_avisos"] = contagem.get("redator_avisos", 0) + 1
            d.log("redator: rascunho da reclamação avisado à Dra. Danielle")
    if json.dumps(e, sort_keys=True) != antes:
        gravar(e)


def main(argv=None):
    """Usado pelo PC pelo SSH. `listar` imprime os casos que ainda não têm rascunho (com o caminho da pasta)."""
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    ls = sub.add_parser("listar")
    ls.add_argument("--todos", action="store_true")
    m = sub.add_parser("marcar")
    m.add_argument("token")
    m.add_argument("status", choices=["aguardando", "pronto", "descartado"])
    m.add_argument("--nota", type=float)
    m.add_argument("--motivo", default="")
    a = ap.parse_args(argv)
    if a.cmd == "listar":
        casos = ler()["casos"]
        saida = [dict(v, token=k) for k, v in casos.items() if a.todos or v.get("status") == "aguardando"]
        print(json.dumps(saida, ensure_ascii=False))
        return 0
    ok = marcar(a.token, a.status, a.nota, a.motivo)
    print("ok" if ok else "token desconhecido")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
