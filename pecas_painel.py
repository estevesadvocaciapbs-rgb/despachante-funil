"""Painel "Criador de peças" (Dr. Lucas, 23/12/2026): em que etapa está cada reclamação, o que trava e com quem. Sem IA.

Roda no VPS nos dias úteis, de meia em meia hora. Junta três fontes, só com leitura:
  1. os cartões da coluna TRABALHISTA do Trello (trello.py);
  2. a pasta de cada cliente no Drive (ponte v16, "pecas_ler"): nomes de arquivos e os textos de controle do Redator;
  3. a fila da revisão dos blocos (ponte v16, "pecas_fila") e as respostas já recebidas (ramo `sinal`).
Grava no Painel de Gestão pela mesma porta da Controladoria: partes "pecas", "pecas_fila" e "pecas_saude".
Repositório PÚBLICO: o log leva só contagens, nunca nome de cliente.

Rodar: python pecas_painel.py [--seco]
"""
import json
import re
import sys
import unicodedata
import urllib.request
from datetime import date, datetime, timedelta, timezone

import agenda_google
import controladoria_painel
import trello

BELEM = timezone(timedelta(hours=-3))
INICIO_REDATOR = date(2026, 12, 4)          # cartão anterior é trabalho manual
AUDIO = re.compile(r"\.(m4a|mp3|ogg|opus|wav|aac)$", re.I)
RESPOSTAS = "https://raw.githubusercontent.com/estevesadvocaciapbs-rgb/despachante-funil/sinal/"
NAO_INICIAL = re.compile(r"\b(recurso|contesta|r[ée]plica|contraminuta|contrarraz|embargos)", re.I)
ETAPAS = ["Pasta", "Relato", "Documentos", "Briefing", "Decisão", "Rascunho", "Completa"]
COLUNAS = {
    "pecas": ["cliente", "responsavel", "entrada", "situacao", "motivo", "com_quem", "dias", "etapas", "itens", "nota",
              "revisor", "link", "movimento"],
    "pecas_fila": ["bloco", "area", "situacao", "dias", "pergunta", "casos"],
    "pecas_saude": ["item", "situacao", "detalhe"],
}
VAZIAS = {"pedido", "valor", "fundamento", "de", "do", "da", "dos", "das", "e", "em", "a", "o", "no", "na"}


def _log(msg):
    print(f"[pecas] {msg}", flush=True)


def normal(s):
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def quando(iso):
    return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(BELEM)


# ------------------------------------------------------------------ cartão
def ler_cartao(c):
    nome, desc = c.get("name") or "", c.get("desc") or ""
    criado = datetime.fromtimestamp(int(c["id"][:8], 16), BELEM).date()
    entrada, m = criado, re.search(r"\((\d{1,2})/(\d{1,2})\)", nome)
    if m:
        try:
            entrada = date(criado.year, int(m[2]), int(m[1]))
            if entrada > criado + timedelta(days=60):
                entrada = entrada.replace(year=criado.year - 1)
        except ValueError:
            pass
    d = re.search(r"Advogad[oa](?: respons[áa]vel)?\s*:\**\s*([^\n]+)", desc)
    fim = re.findall(r"\(([^()]*)\)", nome)
    adv = normal(d[1]) if d else normal(fim[-1]) if fim else ""
    resp = ("Danielle" if "dani" in adv else "Fernanda" if adv.startswith("fe") or "fernanda" in adv
            else "Lucas" if "lucas" in adv else "Diva" if "diva" in adv else "")
    pasta = re.search(r"/folders/([\w-]{10,})", desc)
    limpo = re.sub(r"\([^()]*\)", " ", nome)
    limpo = re.sub(r"^\s*(RT|TRAB\w*)\s*-\s*", "", limpo, flags=re.I)
    return {"cliente": " ".join(limpo.split()).strip(" -"), "responsavel": resp, "entrada": max(entrada, criado),
            "pasta": pasta[1] if pasta else "", "link": c.get("shortUrl") or "", "manual": max(entrada, criado) < INICIO_REDATOR,
            "outra": bool(NAO_INICIAL.search(nome))}


# ------------------------------------------------------------------ blocos
def fichas_bloco(ident):
    return {t for t in normal(ident).split() if t not in VAZIAS}


# linha do sem_bloco.txt escrita pelo mapa do Redator (D136): "[tese.peca] texto" ou "[tese.peca: id-do-bloco] texto".
# Lista fechada: a chave vai para o ramo público, então nada fora dela passa.
CHAVE = re.compile(r"^\[((?:verbas_rescisorias|horas_extras_jornada|insalubridade|periculosidade|acumulo_desvio_funcao|rescisao_indireta|"
                   r"vinculo_sem_registro|pejotizacao|acidente_doenca_ocupacional|assedio_moral|assedio_sexual|dispensa_discriminatoria|"
                   r"gestante|geral)\.(?:fundamento|pedido|pericia|fgts_fundamento|fgts_pedido|intervalo_fundamento|intervalo_pedido|"
                   r"conversao|responsabilidade|estabilidade|pedido_estabilidade|pedido_dano|empregador_pessoa_fisica|quitacao))"
                   r"(?:: ([\w-]+))?\]\s*")


def achar_bloco(linha, fila):
    """Item da fila que trata do mesmo tema da linha do sem_bloco.txt (metade das palavras do id, no mínimo)."""
    k = CHAVE.match(linha)
    if k:
        return next((i for i in fila if i["id"] == k[2] or i.get("cobre") == k[1]), None)
    alvo, melhor, nota = set(normal(linha).split()), None, 0
    for i in fila:
        t = fichas_bloco(i["id"])
        n = len(t & alvo) / len(t) if t else 0
        if n >= 0.5 and i["id"].startswith("pedido-") == ("pedido" in alvo):   # pedido casa com pedido, tópico com tópico
            n += 0.1
        if n >= 0.5 and n > nota:
            melhor, nota = i, n
    return melhor


def ler_fila(texto, respostas):
    import yaml
    d = yaml.safe_load(texto) or {}
    nr = {r.get("bloco") for r in respostas.get("respostas") or [] if respostas.get("rodada") == d.get("rodada_atual")}
    fila, pos = [], 0
    for i in d.get("itens") or []:
        i = dict(i)
        if i.get("rodada") == d.get("rodada_atual"):
            pos += 1
            if i.get("estado") == "enviado" and (i.get("bloco") or pos) in nr:
                i["estado"] = "respondido"
            elif i.get("estado") == "enviado" and i.get("decisao_lucas_em"):
                i["estado"] = "com_lucas"
        fila.append(i)
    return fila


ESTADO_BLOCO = {"enviado": "esperando a Dra. Danielle", "com_lucas": "esperando o Dr. Lucas", "respondido": "respondido, falta instalar", "aplicado": "aprovado",
                "ajustado_reconfirmar": "ajustado, volta para confirmar", "na_fila": "na fila", "descartado": "descartado"}


# ------------------------------------------------------------------ caso
def itens_do_caso(c, resp, fila):
    """Tudo que falta: [tipo, texto, com quem]."""
    t, itens = c.get("textos") or {}, []
    adv = f"{'Dr.' if resp == 'Lucas' else 'Dra.'} {resp}" if resp else "advogado (sem responsável no cartão)"
    m = re.search(r"\*\*Decisões do advogado\*\*\n(.*?)(?:\n\*\*|\n## |\Z)", t.get("PENDENCIAS.md", ""), re.S)
    for l in (m[1].splitlines() if m else []):
        if l.startswith("- "):
            itens.append(["decisão", l[2:].replace("**", ""), adv])
    try:
        lacunas = json.loads(t.get("fatos.json") or "{}").get("lacunas") or []
    except ValueError:
        lacunas = []
        itens.append(["defeito", "a ficha de fatos (fatos.json) está ilegível", "sistema"])
    for l in lacunas:
        calc = re.search(r"pje.?calc|^valores", str(l), re.I)
        itens.append(["cálculo" if calc else "fato", str(l), "PJe-Calc" if calc else "cliente"])
    for l in (t.get("sem_bloco.txt") or "").splitlines():
        if not l.strip():
            continue
        b = achar_bloco(l, fila)
        est = b["estado"] if b else ""
        quem = {"aplicado": "Redator (entra na próxima montagem)", "respondido": "sistema (instalar a resposta)", "com_lucas": "Dr. Lucas"}.get(
            est, "Dra. Danielle" if b and est != "descartado" else "revisão (cria a proposta)" if CHAVE.match(l) and not b else "sem dono: criar o texto")
        itens.append(["texto", CHAVE.sub("", l.strip()).split(": bloco na fila")[0], quem])
    for l in (t.get("conferencia.md") or "").splitlines():
        p = [x.strip() for x in l.strip().strip("|").split("|")]
        if l.startswith("|") and len(p) >= 3 and re.search(r"n[ãa]o recebid|n[ãa]o enviad|problema|ileg[íi]vel|n[ãa]o consegui ler", l, re.I):
            itens.append(["documento", f"{p[0]}: {next((x for x in p[:1:-1] if x and x != '—'), 'não recebido')}", "cliente"])
    for l in (t.get("blocos_fora.txt") or "").splitlines():
        if l.strip():
            itens.append(["defeito", l.strip(), "sistema"])
    return itens


def achados_revisor(texto):
    return [[m[1], m[2].strip()] for m in re.finditer(r"^\d+\. \*\*\[(CRÍTICO|ALTO)\]\*\*\s*(.+)$", texto or "", re.M)]


def nota_revisor(t):
    m = re.search(r"\*\*Revisor:\*\* nota ([\d.,]+)", t.get("PENDENCIAS.md") or "")
    return m[1].replace(".", ",") if m else ""


def montar_caso(card, c, fila, hoje):
    """(linha do painel). c = resposta da ponte para a pasta, ou None quando a pasta não foi achada."""
    resp = card["responsavel"]
    adv = f"{'Dr.' if resp == 'Lucas' else 'Dra.'} {resp}" if resp else "definir responsável"
    est, itens, revisor, nota = {e: "" for e in ETAPAS}, [], [], ""
    mov = datetime.combine(card["entrada"], datetime.min.time(), BELEM)
    link = card["link"]
    if not c or c.get("erro"):
        est["Pasta"] = "trava"
        sit, motivo, quem = "travado", "Não achei a pasta do cliente: falta o link no cartão do Trello.", adv
        if c and c.get("erro") and c["erro"] != "fora de Processos":
            motivo, quem = "O Drive não abriu a pasta do cliente nesta leitura.", "sistema"
    else:
        t = c.get("textos") or {}
        ras, cas = c.get("rascunho") or [], {n for n, _ in c.get("caso") or []}
        nomes = [n for n, _ in ras]
        link = c.get("link_rascunho") or c.get("link") or link
        datas = [quando(q) for _, q in ras + (c.get("caso") or []) + (c.get("relato") or [])]
        mov = max(datas + [mov])
        est["Pasta"] = "ok"
        audio = [n for n, _ in c.get("relato") or [] if AUDIO.search(n)]
        texto = any(n.lower().endswith((".txt", ".md")) for n, _ in c.get("relato") or [])
        est["Relato"] = "ok" if texto or any(n.startswith(("conversa", "atendimento")) for n in cas) else "anda" if audio else "falta"
        v = re.search(r"veredito\W*:?\W*(.+)", t.get("conferencia.md") or "", re.I)
        v = normal(v[1]) if v else ""
        est["Documentos"] = "falta" if v.startswith("nao") else "parcial" if "ressalva" in v else "ok" if v else ""
        briefing = any(n.startswith("RT - briefing") for n in nomes)
        docx = any(re.match(r"RT - rascunho( \(atualizado.*\))?\.docx$", n) for n in nomes)
        est["Briefing"] = "ok" if briefing else ""
        est["Decisão"] = "ok" if "aprovacao.md" in cas else ""
        est["Rascunho"] = "ok" if docx else ""
        itens = itens_do_caso(c, resp, fila)
        trav = t.get("travado.md") or ""
        if "recusado.md" in cas:
            sit, motivo, quem = "encerrado", "O advogado decidiu não montar.", ""
        elif trav and "resolvido em" not in trav.lower():
            m = re.search(r"motivo\W*:?\W*(.+)", trav, re.I)
            sit, motivo, quem = "travado", (m[1] if m else trav.strip().splitlines()[0])[:240], adv
        elif docx:
            revisor, nota = achados_revisor(t.get("RT - rascunho.revisor.md")), nota_revisor(t)
            crit = sum(1 for g, _ in revisor if g == "CRÍTICO")
            dito = re.search(r"\*\*Situação:\*\* (.+)", t.get("PENDENCIAS.md") or "")   # o Redator decide (D135)
            if dito and dito[1].startswith("PRONTO"):
                sit, motivo, quem, est["Completa"] = "pronto", "Rascunho completo: falta o cálculo e a revisão final do advogado.", adv, "ok"
            elif itens or crit:
                cont = {}
                for _, _, q in itens:
                    cont[q] = cont.get(q, 0) + 1
                sit, est["Completa"] = "incompleto", "falta"
                motivo = f"Rascunho pronto, mas faltam {len(itens)} itens" + (f" e o Revisor apontou {crit} ponto{'s' if crit > 1 else ''} crítico{'s' if crit > 1 else ''}." if crit else ".")
                quem = ", ".join(sorted(cont, key=lambda q: -cont[q])[:3]) or "Redator"
            else:
                sit, motivo, quem, est["Completa"] = "pronto", "Rascunho completo: falta a revisão final do advogado.", adv, "ok"
        elif "aprovacao.md" in cas:
            sit, motivo, quem = "andando", "Aprovado para montar: sai na próxima rodada do Redator (10h30 ou 15h30).", "Redator"
        elif briefing:
            est["Decisão"] = "espera"
            sit, motivo, quem = "decisao", "O briefing espera a resposta do advogado.", adv
        elif card["manual"]:
            sit, motivo, quem = "manual", "Cartão anterior ao Redator: a peça é feita à mão.", adv
        elif est["Relato"] == "falta":
            sit, motivo, quem = "travado", "Não há relato do cliente na pasta (áudio, transcrição ou conversa).", adv
        else:
            sit, motivo, quem = "andando", "Na fila do Redator para o briefing (10h30 ou 15h30).", "Redator"
    if card["manual"] and sit == "travado":
        sit, motivo = "manual", "Cartão anterior ao Redator: a peça é feita à mão."
    dias = max(0, (hoje - mov.date()).days)
    return [card["cliente"], resp, card["entrada"].isoformat(), sit, motivo, quem, str(dias),
            json.dumps([[e, est[e]] for e in ETAPAS], ensure_ascii=False), json.dumps(itens, ensure_ascii=False)[:45000],
            nota, json.dumps(revisor, ensure_ascii=False)[:45000], link, mov.strftime("%Y-%m-%d %H:%M")]


def linhas_fila(fila, casos, hoje):
    """Só o que ainda está aberto; primeiro o que segura peça."""
    segura = {}
    for linha in casos:
        for tipo, texto, _ in json.loads(linha[8]):
            b = achar_bloco(texto, fila) if tipo == "texto" else None
            if b:
                segura.setdefault(b["id"], []).append(linha[0])
    saida = []
    for i in fila:
        if i.get("estado") in ("aplicado", "descartado"):
            continue
        dias = (hoje - quando(i["enviado_em"]).date()).days if i.get("estado") in ("enviado", "respondido", "com_lucas") and i.get("enviado_em") else ""
        nome = i["id"].replace("-", " ").replace(" fundamento", "").replace(" valor", "")
        saida.append([nome, i.get("area") or "trabalhista", ESTADO_BLOCO.get(i.get("estado"), i.get("estado")), str(dias),
                      str(i.get("pergunta") or "")[:600], ", ".join(sorted(set(segura.get(i["id"], []))))])
    return sorted(saida, key=lambda l: (not l[5], l[2] == "na fila"))


def baixar_respostas():
    """Respostas da Dra. Danielle mais as do Dr. Lucas, quando são da mesma rodada."""
    lidas = []
    for nome in ("revisao_blocos.json", "revisao_blocos_lucas.json"):
        try:
            with urllib.request.urlopen(f"{RESPOSTAS}{nome}?t={int(datetime.now().timestamp())}", timeout=30) as r:
                lidas.append(json.loads(r.read()))
        except (OSError, ValueError):
            lidas.append({})
    if lidas[1] and lidas[1].get("rodada") == lidas[0].get("rodada"):
        lidas[0]["respostas"] = (lidas[0].get("respostas") or []) + (lidas[1].get("respostas") or [])
    return lidas[0]


def prioritarios(fila, casos):
    """Ids dos textos em aberto que seguram petição (só o nome do texto: vai para o ramo público, sem dado de cliente)."""
    ids = set()
    for linha in casos:
        for tipo, texto, _ in json.loads(linha[8]):
            b = achar_bloco(texto, fila) if tipo == "texto" else None
            if b and b.get("estado") in ("na_fila", "ajustado_reconfirmar"):
                ids.add(b["id"])
    return sorted(ids)


def do_mapa(pastas, fila):
    """(ids na fila, chaves sem texto nenhum) que o mapa do Redator acusou nos casos em andamento."""
    ids, faltam = set(), set()
    for c in pastas.values():
        if any(n == "recusado.md" for n, _ in c.get("caso") or []):
            continue
        for l in ((c.get("textos") or {}).get("sem_bloco.txt") or "").splitlines():
            k = CHAVE.match(l)
            b = achar_bloco(l, fila) if k else None
            if b and b.get("estado") in ("na_fila", "ajustado_reconfirmar"):
                ids.add(b["id"])
            elif k and not b and not k[2]:
                faltam.add(k[1])
    return ids, sorted(faltam)


def publicar_prioridade(ids, faltam=()):
    """A revisão dos blocos (nuvem) lê esta lista e manda esses textos primeiro (D135). Só grava quando muda."""
    import os
    os.environ.setdefault("RAMO_GIT_CHAVE", os.path.expanduser("~/despachante/chaves/deploy_ed25519"))
    os.environ.setdefault("RAMO_GIT_PASTA", "~/despachante/ramos-pecas.git")   # à parte do plantão, que grava ao mesmo tempo
    import git_ramo
    novo = json.dumps({"ids": ids, "faltam": list(faltam)}) + "\n"
    if git_ramo.ler("sinal", "blocos_prioritarios.json") != novo:
        git_ramo.gravar("sinal", "blocos_prioritarios.json", novo, f"textos que seguram petição: {len(ids)}; a criar: {len(faltam)}")
        return True
    return False


PRIORIDADE = None


def coletar(hoje=None):
    hoje = hoje or datetime.now(BELEM).date()
    saude = []
    coluna = [l for l in trello.listas() if "TRABALH" in l["name"].upper()]
    cards = [x for l in coluna for x in map(ler_cartao, l.get("cards") or []) if not x["outra"]]
    saude.append(["Trello", "ok", f"{len(cards)} cartões na coluna Trabalhista"])
    falhas = 0
    for x in cards:
        if not x["pasta"]:
            try:
                ach = agenda_google.procurar_pasta(x["cliente"], "TRABALHISTA") or []
            except (OSError, RuntimeError, ValueError):
                ach, falhas = [], falhas + 1
            if len(ach) == 1:
                x["pasta"] = ach[0]["id"]
    ids, pastas = sorted({x["pasta"] for x in cards if x["pasta"]}), {}
    for i in range(0, len(ids), 8):
        pastas.update(agenda_google._chamar({"acao": "pecas_ler", "pastas": ids[i:i + 8]}, timeout=300)["casos"])
    erros = sum(1 for c in pastas.values() if c.get("erro"))
    saude.append(["Pastas no Drive", "atenção" if erros or falhas else "ok",
                  f"{len(pastas) - erros} pastas lidas" + (f", {erros + falhas} com erro" if erros or falhas else "")])
    fila = []
    try:
        f = agenda_google._chamar({"acao": "pecas_fila"}, timeout=120)
        fila = ler_fila(f["texto"], baixar_respostas())
        em = quando(f["em"])
        saude.append(["Fila de textos", "ok", f"cópia de {em:%d/%m às %H:%M}"])
    except Exception as e:  # noqa: BLE001  (sem a fila, o painel mostra os casos assim mesmo)
        saude.append(["Fila de textos", "erro", f"não consegui ler ({type(e).__name__})"])
    vistos, linhas = {}, []
    for x in sorted(cards, key=lambda x: (not x["responsavel"], x["entrada"])):   # cartão repetido do mesmo cliente
        if x["pasta"] and x["pasta"] in vistos:
            vistos[x["pasta"]] += 1
            continue
        if x["pasta"]:
            vistos[x["pasta"]] = 1
        linhas.append(montar_caso(x, pastas.get(x["pasta"]), fila, hoje))
    rep = sum(1 for n in vistos.values() if n > 1)
    if rep:
        saude.append(["Cartões repetidos", "atenção", f"{rep} cliente(s) com mais de um cartão na coluna"])
    aud = sum(1 for l in linhas if ["Relato", "anda"] in json.loads(l[7]))
    saude.append(["Transcrição de áudio", "atenção" if aud else "ok", f"{aud} caso(s) com áudio esperando texto (10h e 15h)"])
    global PRIORIDADE
    if fila:
        ids, faltam = do_mapa(pastas, fila)
        PRIORIDADE = sorted(ids | set(prioritarios(fila, linhas))), faltam
    else:
        PRIORIDADE = None
    return {"pecas": linhas, "pecas_fila": linhas_fila(fila, linhas, hoje), "pecas_saude": saude}


def main():
    try:
        partes = coletar()
    except Exception as e:  # noqa: BLE001
        _log(f"não coletei: {type(e).__name__}: {str(e)[:120]}")
        if "--seco" not in sys.argv:
            controladoria_painel.PARTES.update(COLUNAS)
            controladoria_painel.gravar("pecas_saude", [["Coleta", "erro", f"a última leitura falhou ({type(e).__name__}); os casos são da leitura anterior"]])
        return 1
    sit = {}
    for l in partes["pecas"]:
        sit[l[3]] = sit.get(l[3], 0) + 1
    _log(f"casos {len(partes['pecas'])} {sit}; textos na fila {len(partes['pecas_fila'])}")
    if "--seco" in sys.argv:
        return 0
    controladoria_painel.PARTES.update(COLUNAS)
    ok = [bool(controladoria_painel.gravar(p, l)) for p, l in partes.items()]
    _log(f"gravado: {sum(ok)}/{len(ok)}")
    if PRIORIDADE is not None:
        try:
            _log(f"prioridade: {len(PRIORIDADE[0])} texto(s), {len(PRIORIDADE[1])} a criar, {'publicada' if publicar_prioridade(*PRIORIDADE) else 'sem mudança'}")
        except Exception as e:  # noqa: BLE001  (a fila anda na ordem antiga)
            _log(f"prioridade não publicada: {type(e).__name__}: {str(e)[:120]}")
    return 0 if all(ok) else 1


if __name__ == "__main__":
    sys.exit(main())
