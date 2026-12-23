"""Contrato trabalhista assinado e o atendimento não chegou à pasta do cliente (barreira 1 da blindagem, D136, 23/12/2026).

Roda no VPS nos dias úteis às 9h30 de Belém, sem Claude. No dia seguinte à assinatura, se a pasta do cliente não tem
áudio nem texto em Atendimento ou Reuniões (nem conversa salva pelo Redator), pergunta UMA vez ao advogado que atendeu
onde está o áudio. Se o Redator já travou o caso (caso/travado.md), quem cobra é ele. Só contratos assinados desde NO_AR.
Log e estado sem nome de cliente (repositório PÚBLICO; o estado guarda só o código do documento no ZapSign).

Rodar: python sem_relato.py [--seco]
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone

import agenda_google

BELEM = timezone(timedelta(hours=-3))
NO_AR = datetime(2026, 12, 23, tzinfo=BELEM)
POR_VEZ = 5
TITULO = "🎙️ *Onde está o áudio do atendimento?*"


def _log(msg):
    print(f"[sem-relato] {msg}", flush=True)


def _arquivo():
    return os.path.join(os.environ.get("ESTADO_DIR") or os.path.expanduser("~/despachante/estado"), "sem_relato.json")


def ler_estado():
    try:
        with open(_arquivo(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def gravar_estado(e):
    os.makedirs(os.path.dirname(_arquivo()), exist_ok=True)
    with open(_arquivo() + ".tmp", "w", encoding="utf-8") as f:
        json.dump(e, f)
    os.replace(_arquivo() + ".tmp", _arquivo())


def pastas(nome, tels):
    """Ids das pastas do cliente: a ligada ao telefone; senão, a única achada pelo nome."""
    import pasta_cliente
    ligadas = pasta_cliente.ler_estado()["pastas"]
    ids = [ligadas[t]["id"] for t in tels if (ligadas.get(t) or {}).get("id")]
    if not ids:
        ids = [p["id"] for t in tels for p in agenda_google.pastas_do_telefone(t) if p.get("id")]
    if not ids:
        ach = agenda_google.procurar_pasta(nome, "TRABALHISTA") or []
        ids = [ach[0]["id"]] if len(ach) == 1 else []
    return list(dict.fromkeys(ids))


def situacao(casos):
    """'tem' (há relato), 'redator' (ele já cobra), 'falta', 'erro' (o Drive não abriu) ou 'sem_pasta'."""
    if not casos:
        return "sem_pasta"
    bons = [c for c in casos if not c.get("erro")]
    if any(c.get("relato") or any(n.startswith(("conversa", "atendimento")) for n, _ in c.get("caso") or []) for c in bons):
        return "tem"
    if any(n == "travado.md" for c in bons for n, _ in c.get("caso") or []):
        return "redator"
    return "falta" if len(bons) == len(casos) else "erro"


def texto(adv_nome, nome, dia, sem_pasta):
    return (f"{TITULO}\n\n{adv_nome}, o contrato foi assinado e o relato do atendimento não está na pasta do cliente.\n\n"
            f"• *Cliente:* {nome}\n• *Contrato assinado em:* {dia:%d/%m}\n"
            + ("• *Pasta:* não achei a pasta do cliente em Processos › Trabalhista\n" if sem_pasta else "")
            + "\nO que fazer, o que for mais fácil:\n"
            "• pôr o áudio na subpasta *Atendimento* do cliente (ele vira texto sozinho às 10h e às 15h);\n"
            "• me contar aqui, por texto ou áudio, o que o cliente relatou;\n"
            "• se o atendimento foi todo pelo WhatsApp, responder *foi pelo WhatsApp*.\n\n"
            "Sem o relato, a petição não começa.")


def main(argv):
    seco = "--seco" in argv
    if not agenda_google.configurado():
        _log("sem a ponte do Google, nada a fazer")
        return 0
    import analise_documentacao as ad
    import despachante as d
    import ficha_cliente as fc
    import secretaria
    import secretario_ia as s
    import zapsign as zs
    from funil_semanal import _z
    if not zs.ativo() or zs.ambiente() != "producao":
        _log("ZapSign fora de produção, nada a fazer")
        return 0
    agora = datetime.now(BELEM)
    hoje, estado, cont, ej, zaia = agora.date(), ler_estado(), {}, None, None

    def soma(k):
        cont[k] = cont.get(k, 0) + 1

    for x in fc._recentes(zs, agora):
        tok = x["token"]
        if tok in estado or ad.area_do_kit(x.get("name"), d) != "trabalhista":
            continue
        try:
            doc = zs._chamar("GET", f"/docs/{tok}/") or {}
            quando = ad.assinado_em(doc)
            if not quando or quando < NO_AR:
                if quando and not seco:
                    estado[tok] = "antigo"
                continue
            if quando.astimezone(BELEM).date() >= hoje:
                soma("assinado hoje")
                continue
            dados = fc.dados_do_contrato(doc, d)
            if not dados or not dados["nome"]:
                soma("sem dados")
                continue
            ids = pastas(dados["nome"], dados["tels"])
            casos = agenda_google._chamar({"acao": "pecas_ler", "pastas": ids}, timeout=300)["casos"] if ids else {}
            sit = situacao(list(casos.values()))
            soma(sit)
            if seco or sit == "erro":
                continue
            if sit in ("falta", "sem_pasta"):
                if cont.get("perguntado", 0) >= POR_VEZ:
                    continue
                ej = ej or d.MCP(d.EASYJUR_URL, os.environ.get("EASYJUR_TOKEN"), "EasyJur")
                try:
                    feriado = secretaria.e_feriado(ej, hoje)
                except Exception:  # noqa: BLE001  (cota do EasyJur estourada: pergunta assim mesmo)
                    feriado = False
                if feriado:
                    _log("feriado, fica para o próximo dia útil")
                    break
                try:
                    pessoa, _ = fc.achar_pessoa(dados, d)
                except Exception:  # noqa: BLE001  (sem o cadastro, vai ao advogado da área)
                    pessoa = None
                adv, _ = ad.advogado_do_caso(ej, (pessoa or {}).get("id"), "trabalhista", d)
                adv = s.ADVS.get(adv) or s.ADVS["lucas"]
                zaia = zaia or d.MCP(d.ZAIA_URL, os.environ.get("ZAIA_TOKEN"), "Za.Ia")
                _z(zaia, "enviar_mensagem", assinatura="ia", numero=adv["tel"],
                   texto=texto(adv["nome"], dados["nome"], quando.astimezone(BELEM), sit == "sem_pasta"))
                soma("perguntado")
            estado[tok] = sit
            gravar_estado(estado)
        except Exception as e:  # noqa: BLE001  (um contrato com erro não segura os outros; tenta amanhã)
            soma(f"erro {type(e).__name__}")
    if not seco:
        gravar_estado(estado)
    _log(f"contratos trabalhistas novos: {cont or 'nenhum'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
