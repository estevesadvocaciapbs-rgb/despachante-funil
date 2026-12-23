"""Publicações do escritório no Diário (DJEN), sem o EasyJur e sem IA (pedido do Dr. Lucas em 23/12/2026).

Quem busca é o computador do escritório (busca_djen.py, fora deste repositório): o DJEN recusa o servidor. Aqui:
  --receber    grava no banco o que o computador entregou (~/despachante/estado/djen_publicacoes.json). Repetir não duplica.
  --conferir   dias úteis, 10h30 e 16h de Belém: se a busca do dia não chegou ou veio com falha, avisa o Dr. Lucas no aplicativo.
               O dia perdido é buscado de novo sozinho pelo computador; o aviso é só para ele saber.
  --comparar   21h40: confere um a um com as publicações do EasyJur, dia por dia. Sem cota, espera a noite seguinte.
Em teste ao lado do EasyJur por 30 dias úteis comparados. Repositório PÚBLICO: o log leva só contagens.
"""
import hashlib
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone

BRT = timezone(timedelta(hours=-3))
PASTA = os.path.expanduser("~/despachante/estado")
ENTREGA, CONFIRMA = os.path.join(PASTA, "djen_publicacoes.json"), os.path.join(PASTA, "djen_publicacoes.ok")
ESTADO, COMPARA = "app_djen", "app_djen_comparacao"
ADVOGADOS = ("danielle", "fernanda", "diva", "lucas")
NOMES = {"danielle": "Dra. Danielle", "fernanda": "Dra. Fernanda", "diva": "Dra. Diva", "lucas": "Dr. Lucas"}
INICIO = date(2026, 12, 21)
META_DIAS, DIAS_POR_NOITE = 30, 8
RE_PRAZO = re.compile(r"\bprazo\b[^.;\n]{0,80}?\b(\d{1,3})\s*(?:\([^)\n]{1,30}\)\s*)?(dias?(?:\s+(?:[úu]teis|corridos))?|horas)\b", re.I)
RE_DECIDE = re.compile(r"julgo|homolog|design|intim[ae]|cite-se|defiro|determino|condeno|manifest|prazo|audi[êe]ncia", re.I)


def _log(msg):
    print(f"[publicacoes] {msg}", flush=True)


def prazos_citados(texto):
    """Só o que está escrito no texto; não calcula data."""
    return " e ".join(list(dict.fromkeys(f"{int(n)} {u.lower()}" for n, u in RE_PRAZO.findall(texto or "")))[:3])


def trecho(texto, tam=260):
    frases = [f for f in re.split(r"(?<=[.;])\s+|\n+", texto or "") if len(f) > 30]
    f = next((x for x in reversed(frases) if RE_DECIDE.search(x)), frases[-1] if frases else texto or "")
    return f[:tam] + ("…" if len(f) > tam else "")


def chave(p):
    return hashlib.sha256("|".join([re.sub(r"\D", "", p["processo"]), p["dia"], " ".join(p["texto"].lower().split())]).encode()).hexdigest()[:24]


def juntar(pubs, antes=None):
    """{chave: linha}. A mesma decisão vem uma vez por parte e por advogado: vira uma só, com todos os nossos advogados."""
    linhas = {}
    for p in pubs:
        if not p.get("ativo", True) or p.get("advogado") not in ADVOGADOS or not re.fullmatch(r"\d{4}-\d\d-\d\d", str(p.get("dia"))) or not p.get("texto"):
            continue
        k = chave(p)
        l = linhas.setdefault(k, {"chave": k, "advogados": set((antes or {}).get(k) or []), "ids": set(), "dia": p["dia"], "partes": "",
                                  "link": p["link"] if str(p.get("link")).startswith("https://") else "", "texto": p["texto"],
                                  "trecho": trecho(p["texto"]), "prazos": prazos_citados(p["texto"]),
                                  **{c: str(p.get(c) or "") for c in ("processo", "tribunal", "orgao", "classe", "tipo")}})
        l["advogados"].add(p["advogado"])
        l["ids"].add(int(p["id"]))
        l["partes"] = max(l["partes"], str(p.get("partes") or ""), key=len)
    for l in linhas.values():
        l["advogados"], l["ids"] = sorted(l["advogados"]), sorted(l["ids"])
    return linhas


def receber(banco, d, agora):
    de = d["de"]
    antes = {l["chave"]: l["advogados"] for l in banco._req("GET", f"app_publicacoes?select=chave,advogados&dia=gte.{de}&limit=1000") or []}
    linhas = juntar(d["pubs"], antes)
    ls = list(linhas.values())
    for i in range(0, len(ls), 50):       # só as colunas da publicação: o "lida" de quem já leu não é tocado
        banco._req("POST", "app_publicacoes?on_conflict=chave", ls[i:i + 50], {"Prefer": "resolution=merge-duplicates,return=minimal"})
    est = banco.ler_estado(ESTADO) or {}
    est.update(em=d["em"], falhas=d["falhas"], advogados=d["advogados"])
    if not d["falhas"]:
        est["completa_em"] = d["em"]
    banco.gravar_estado(ESTADO, est)
    _mostrar(banco, est, agora)
    novas = len([k for k in linhas if k not in antes])
    _log(f"{len(d['pubs'])} recebida(s), {len(linhas)} diferente(s), {novas} nova(s); {len(d['falhas'])} OAB(s) com falha")
    return novas


def _mostrar(banco, est, agora):
    """A linha "última busca" na tela de cada um; quem não tem OAB na busca fica sabendo."""
    linhas = []
    for a in ADVOGADOS:
        falta = "" if a in est.get("advogados", []) else "A sua OAB ainda não está na busca."
        if a in est.get("falhas", []):
            falta = "A última busca da sua OAB falhou e será refeita."
        linhas.append({"advogado": a, "tipo": "fonte_diario", "chave": "djen", "atualizado_em": agora.astimezone(timezone.utc).isoformat(),
                       "dados": {"em": est.get("em") or "", "falta": falta, "comparacao": est.get("comparacao") if a == "lucas" else None}})
    banco._req("POST", "app_itens?on_conflict=advogado,tipo,chave", linhas, {"Prefer": "resolution=merge-duplicates,return=minimal"})


def conferir(banco, agora):
    """Um aviso por dia, e só se faltar alguma coisa."""
    a = agora.astimezone(BRT)
    est = banco.ler_estado(ESTADO) or {}
    if a.weekday() >= 5 or str(est.get("completa_em") or "")[:10] == a.date().isoformat():
        _log("busca de hoje em dia")
        return False
    if str(est.get("em") or "")[:10] == a.date().isoformat():
        quem = ", ".join(NOMES[x] for x in est.get("falhas") or [])
        texto = f"A busca de hoje no Diário falhou para {quem}. O computador do escritório tenta de novo sozinho e busca também os dias que faltaram."
    else:
        texto = ("A busca de hoje no Diário ainda não chegou. O mais comum é o computador do escritório estar desligado. Quando ele ligar, "
                 "a busca roda sozinha e pega também os dias que faltaram.")
    banco._req("POST", "app_avisos?on_conflict=chave", {"chave": f"djen:{a.date()}", "advogado": "lucas", "assunto": "andamento", "titulo": "Busca no Diário não rodou hoje",
               "texto": texto + "\nO EasyJur continua sendo o oficial para prazos.", "urgente": False, "criado_em": agora.astimezone(timezone.utc).isoformat()},
               {"Prefer": "resolution=ignore-duplicates,return=minimal"})
    _log("a busca de hoje falta: aviso no aplicativo")
    return True


def _num(t):
    return re.sub(r"\D", "", str(t or ""))


def comparar(ej, banco, agora):
    """Dia a dia, processo a processo. Falta = o EasyJur tem e a nossa busca não. Os números ficam só no banco."""
    hoje, c = agora.astimezone(BRT).date(), banco.ler_estado(COMPARA) or {"dias": {}}
    est = banco.ler_estado(ESTADO) or {}
    completo = str(est.get("completa_em") or "")[:10]
    d, feitos = INICIO, 0
    while d < hoje and feitos < DIAS_POR_NOITE:
        k = d.isoformat()
        # 2 dias de folga: o EasyJur às vezes cadastra no dia seguinte
        if d.weekday() < 5 and k not in c["dias"] and k < completo and d <= hoje - timedelta(days=2):
            deles, pagina = set(), 1
            while True:
                r = ej.chamar("list_publicacoes", data_disponibilizacao_inicio=k, data_disponibilizacao_fim=k, page=pagina, page_size=100) or {}
                deles |= {_num(p.get("numProcesso")) for p in r.get("data") or []} - {""}
                if pagina >= int((r.get("meta") or {}).get("total_pages") or 1):
                    break
                pagina += 1
            nossas = {_num(p["processo"]) for p in banco._req("GET", f"app_publicacoes?select=processo&dia=eq.{k}&limit=1000") or []}
            c["dias"][k] = {"easyjur": len(deles), "nossas": len(nossas), "faltou": sorted(deles - nossas), "a_mais": sorted(nossas - deles)}
            banco.gravar_estado(COMPARA, c)
            feitos += 1
        d += timedelta(days=1)
    dias = c["dias"].values()
    est["comparacao"] = {"dias": len(c["dias"]), "meta": META_DIAS, "faltou": sum(len(x["faltou"]) for x in dias), "a_mais": sum(len(x["a_mais"]) for x in dias),
                         "processos": [[k, p] for k, x in sorted(c["dias"].items(), reverse=True) for p in x["faltou"]][:20]}
    banco.gravar_estado(ESTADO, est)
    _mostrar(banco, est, agora)
    _log(f"comparação: {len(c['dias'])} dia(s), {est['comparacao']['faltou']} faltando na nossa busca, {est['comparacao']['a_mais']} só na nossa")
    return feitos


def main(argv):
    import banco
    agora = datetime.now(timezone.utc)
    if not banco.disponivel():
        _log("banco não configurado")
        return 1
    if "--receber" in argv:
        if os.path.exists(CONFIRMA):
            os.remove(CONFIRMA)
        with open(ENTREGA, encoding="utf-8") as f:
            d = json.load(f)
        receber(banco, d, agora)
        with open(CONFIRMA, "w", encoding="utf-8") as f:
            f.write("ok " + d["em"])
        os.remove(ENTREGA)           # o texto fica só no banco
    elif "--conferir" in argv:
        conferir(banco, agora)
    elif "--comparar" in argv:
        import despachante
        try:
            comparar(despachante.MCP(despachante.EASYJUR_URL, os.environ.get("EASYJUR_TOKEN"), "EasyJur"), banco, agora)
        except despachante.OrcamentoEasyJur:
            _log("comparação: sem cota no EasyJur, tento amanhã")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
