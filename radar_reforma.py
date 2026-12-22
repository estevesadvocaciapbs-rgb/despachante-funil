"""Radar da reforma tributária ao WhatsApp do Dr. Lucas (pedido dele em 21/12/2026). Sem IA: não gasta tokens.

Lê fontes públicas (oficiais primeiro, depois imprensa jurídica), filtra por palavra-chave e manda SÓ ao
Dr. Lucas o que ainda não foi mandado. Nada aqui muda skill nem a Base viva: ele lê, e só ele aprova.

  - dias úteis, uma vez de manhã, dentro da mensagem única (matinal.entregar, seção "Radar da reforma");
  - sem novidade não manda nada; na segunda-feira manda uma linha dizendo que está funcionando;
  - fonte que falhar 3 vezes seguidas aparece no aviso, para o silêncio não parecer "sem novidade";
  - o que já foi mandado fica no banco privado (chave "radar_reforma"): só hash do título e data.

Rodar: python radar_reforma.py --simular   (mostra a mensagem, não envia nem grava)
Privacidade: só notícia e publicação pública. Do DJEN sai número do processo e tribunal, nunca nome de parte.
"""
import csv
import hashlib
import html
import io
import json
import os
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

BRT = timezone(timedelta(hours=-3))
LUCAS_TEL = "5524992432455"
CHAVE = "radar_reforma"
SECAO = "Radar da reforma"
JANELA = timedelta(days=5)          # notícia mais antiga que isso não entra
FALHAS_ALERTA = 3
MAX_ITENS = 10                      # por mensagem; o resto vira contagem e volta no dia seguinte
TERMOS = '("reforma tributária" OR "CBS" OR "IBS" OR "Imposto Seletivo" OR "Tema 118")'


def _news(site):
    """Órgão que bloqueia robô: busca do Google Notícias restrita ao domínio dele."""
    return ("https://news.google.com/rss/search?hl=pt-BR&gl=BR&ceid=BR:pt-419&q="
            + urllib.parse.quote(f"site:{site} {TERMOS} when:5d"))


GOV = "https://www.gov.br/"
STJ = "https://dadosabertos.web.stj.jus.br/api/3/action/package_show?id=precedentes-qualificados"
FONTES = [
    {"nome": "Comitê Gestor do IBS", "tipo": "rss", "tudo": True, "url": "https://www.cgibs.gov.br/rss"},
    {"nome": "Receita Federal", "tipo": "rss", "url": GOV + "receitafederal/pt-br/assuntos/noticias/ultimas-noticias/RSS"},
    {"nome": "Ministério da Fazenda", "tipo": "rss", "url": GOV + "fazenda/RSS"},
    {"nome": "AGU", "tipo": "rss", "url": GOV + "agu/RSS"},
    {"nome": "Agência Senado", "tipo": "rss", "url": "https://www12.senado.leg.br/noticias/feed/todasnoticias/RSS"},
    {"nome": "Agência Câmara", "tipo": "rss", "url": "https://www.camara.leg.br/noticias/rss/ultimas-noticias"},
    {"nome": "Agência Brasil", "tipo": "rss", "url": "https://agenciabrasil.ebc.com.br/rss/justica/feed.xml"},
    {"nome": "Agência Brasil (economia)", "tipo": "rss", "url": "https://agenciabrasil.ebc.com.br/rss/economia/feed.xml"},
    {"nome": "Calculadora da Receita", "tipo": "versao",
     "url": "https://piloto-cbs.tributos.gov.br/servico/calculadora-consumo/api/calculadora/dados-abertos/versao"},
    {"nome": "STF", "tipo": "rss", "site": "stf.jus.br", "vazio_ok": True, "url": _news("noticias.stf.jus.br")},
    {"nome": "STJ", "tipo": "rss", "site": "stj.jus.br", "vazio_ok": True, "url": _news("stj.jus.br")},
    {"nome": "Diário Oficial", "tipo": "rss", "site": "in.gov.br", "vazio_ok": True, "url": _news("in.gov.br")},
    {"nome": "STJ, temas repetitivos", "tipo": "stj", "url": STJ},
    {"nome": "Conjur", "imprensa": True, "tipo": "rss", "url": "https://www.conjur.com.br/feed/"},
    {"nome": "JOTA", "imprensa": True, "tipo": "rss", "url": "https://www.jota.info/feed"},
    {"nome": "Migalhas", "imprensa": True, "tipo": "rss", "site": "migalhas.com.br", "vazio_ok": True, "max": 4,
     "url": _news("migalhas.com.br")},
]
# Tribunais onde o escritório atua: Pará e Rio de Janeiro (Dr. Lucas, 22/12/2026)
FONTES += [{"nome": f"DJEN ({t})", "tipo": "djen", "tribunal": t, "frase": "IBS e CBS", "max": 2}
           for t in ("TJPA", "TJRJ", "TRF1", "TRF2")]
FONTES += [{"nome": f"Código da Receita ({r})", "tipo": "rss", "tudo": True, "vazio_ok": True, "max": 2,
            "prefixo": f"Nova versão do código {r}: ",
            "url": f"https://github.com/ReceitaFederal/calculadora-rtc-{r}/releases.atom"}
           for r in ("regime-regular", "simples-nacional", "gerador-danfse")]

REFORMA = re.compile(r"\b(CBS|IBS|CGIBS|CGSN)\b|reforma tribut|imposto seletivo|split payment|"
                     r"lei complementar n?[º°.]* ?(214|227)|ADI n?[º°.]* ?8\.?0(53|71)|CNPJ.{0,40}pessoas? f[ií]sica", re.I)
LIGADOS = re.compile(r"simples nacional|tema 118\b|(pis|cofins).{0,80}(cr[eé]dito|base|monof|exclu)|monof[aá]sic|ITCMD", re.I)
URGENTE = re.compile(r"\bSTF\b|liminar|homolog|adia|prorrog|prazo|san[cç][aã]o|sancion|promulg|decreto|"
                     r"resolu[cç][aã]o|ato conjunto", re.I)


def _log(msg):
    print(f"[radar-reforma] {msg}", flush=True)


def limpa(s):
    s = re.sub(r"<!\[CDATA\[|\]\]>", "", str(s or ""))
    s = re.sub(r"<[^>]+>", " ", html.unescape(s))
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def chave(titulo):
    t = unicodedata.normalize("NFD", titulo.lower())
    t = re.sub(r"[^a-z0-9]", "", t)[:90]
    return hashlib.sha256(t.encode()).hexdigest()[:16]


def _data(s):
    s = (s or "").strip()
    for ler in (lambda: datetime.fromisoformat(s.replace("Z", "+00:00")), lambda: parsedate_to_datetime(s)):
        try:
            d = ler()
            return d if d.tzinfo else d.replace(tzinfo=BRT)
        except (ValueError, TypeError, IndexError):
            continue
    return None


def ler_rss(xml):
    def campo(b, t):
        m = re.search(rf"<{t}(?:\s[^>]*)?>([\s\S]*?)</{t}>", b, re.I)
        return limpa(m.group(1)) if m else ""
    saida = []
    for m in re.finditer(r"<(item|entry)[\s>][\s\S]*?</\1>", xml, re.I):
        b = m.group(0)
        link = campo(b, "link")
        if not link:
            a = re.search(r'<link[^>]*href="([^"]+)"', b, re.I)
            link = html.unescape(a.group(1)) if a else ""
        origem = re.search(r'<source url="([^"]+)"', b, re.I)
        saida.append({"titulo": campo(b, "title"), "link": link,
                      "resumo": (campo(b, "description") or campo(b, "summary"))[:280],
                      "origem": origem.group(1) if origem else "",
                      "data": campo(b, "pubDate") or campo(b, "dc:date") or campo(b, "published") or campo(b, "updated")})
    return saida


def baixar(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (radar-reforma)", "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read().decode("utf-8", "replace")


def _do_site(item, site):
    h = (urllib.parse.urlparse(item["origem"]).hostname or "").lower()
    return h == site or h.endswith("." + site)


def _stj(f, ler):
    """Temas repetitivos do STJ em dados abertos: entra o tema tributário novo ou que mudou de situação."""
    recursos = [r for r in json.loads(ler(f["url"]))["result"]["resources"]
                if (r.get("name") or "").lower() == "temas.csv"]
    url = max(recursos, key=lambda r: r.get("last_modified") or "")["url"]     # há cópia antiga no mesmo pacote
    texto = ler(url).lstrip("\ufeff")
    csv.field_size_limit(10_000_000)
    saida = []
    for x in csv.DictReader(io.StringIO(texto), delimiter=";" if ";" in texto.split("\n")[0] else ","):
        x = {(k or "").strip(): limpa(v) for k, v in x.items() if isinstance(v, str)}
        questao = x.get("questaoSubmetidaAJulgamento") or ""
        tipo, numero = x.get("tipoPrecedente") or "Precedente", x.get("numeroPrecedente") or ""
        if numero and (REFORMA.search(questao) or LIGADOS.search(questao)):
            saida.append({"titulo": f"STJ, {tipo} {numero}, {x.get('situacao') or 'sem situação'}: {questao[:150]}",
                          "link": "https://processo.stj.jus.br/repetitivos/temas_repetitivos/", "resumo": "", "data": ""})
    if not saida:
        raise ValueError("nenhum tema lido")
    return saida


def _djen(f, ler, agora):
    q = urllib.parse.urlencode({"itensPorPagina": 50, "pagina": 1, "siglaTribunal": f["tribunal"], "texto": f["frase"],
                                "dataDisponibilizacaoInicio": (agora - JANELA).strftime("%Y-%m-%d"),
                                "dataDisponibilizacaoFim": agora.strftime("%Y-%m-%d")})
    itens = json.loads(ler("https://comunicaapi.pje.jus.br/api/v1/comunicacao?" + q)).get("items") or []
    saida, vistos = [], set()
    for i in itens:
        n = i.get("numeroprocessocommascara") or ""
        texto = limpa(i.get("texto"))
        # só o que é da reforma e com decisão dentro; intimação de rotina não interessa
        if n in vistos or not REFORMA.search(texto) or not re.search(
                r"\b(in)?defiro\b|concedo a (seguran|liminar|tutela)|denego a seguran|julgo (im)?procedente", texto, re.I):
            continue
        vistos.add(n)
        saida.append({"titulo": f"{f['tribunal']}, {i.get('tipoDocumento') or 'publicação'} que cita IBS e CBS: {n}",
                      "link": i.get("link") or "", "resumo": "", "data": i.get("data_disponibilizacao") or ""})
    return saida


def ler_fonte(f, agora, ler=baixar):
    if f["tipo"] == "stj":
        return _stj(f, ler)
    if f["tipo"] == "djen":
        return _djen(f, ler, agora)
    txt = ler(f["url"])
    if f["tipo"] == "versao":
        v = json.loads(txt)
        return [{"titulo": f"Calculadora da CBS/IBS: versão {v['versaoApp']}, base {v['versaoDb']}", "data": "",
                 "resumo": "", "link": "https://piloto-cbs.tributos.gov.br/servico/calculadora-consumo"}]
    itens = ler_rss(txt)
    if not itens and not (f.get("vazio_ok") and re.search(r"<(rss|feed)", txt, re.I)):
        raise ValueError("nenhum item lido")
    return [i for i in itens if not f.get("site") or _do_site(i, f["site"])]


def coletar(estado, agora, ler=baixar, fontes=None):
    """Devolve (novos, avisos) e atualiza `estado`: {"vistos": {hash: dia}, "falhas": {fonte: n}, "lidas": [fonte]}."""
    fontes = FONTES if fontes is None else fontes
    vistos, falhas = estado.setdefault("vistos", {}), estado.setdefault("falhas", {})
    lidas = estado.setdefault("lidas", [])
    hoje, novos, avisos = agora.date().isoformat(), [], []

    def tenta(f):
        try:
            return ler_fonte(f, agora, ler)
        except Exception as e:  # uma fonte fora do ar não derruba o radar
            return e
    with ThreadPoolExecutor(6) as ex:
        respostas = list(ex.map(tenta, fontes))
    for f, itens in zip(fontes, respostas):
        nome = f["nome"]
        if isinstance(itens, Exception):
            falhas[nome] = falhas.get(nome, 0) + 1
            _log(f"{nome}: falhou ({type(itens).__name__}), {falhas[nome]}x seguidas")
            # avisa quando completa 3 dias e depois só às segundas, para não repetir todo dia
            if falhas[nome] == FALHAS_ALERTA or (falhas[nome] > FALHAS_ALERTA and agora.astimezone(BRT).weekday() == 0):
                avisos.append(f"{nome} ({falhas[nome]} dias)")
            continue
        falhas.pop(nome, None)
        # 1ª leitura de lista sem data (temas do STJ, versão da calculadora): só decora o que existe
        so_decorar = f["tipo"] in ("stj", "versao") and nome not in lidas
        if nome not in lidas:
            lidas.append(nome)
        n = 0
        for i in itens:
            if not i["titulo"] or re.search(r"\.(png|jpe?g|pdf)$", i["titulo"], re.I):
                continue
            titulo = f.get("prefixo", "") + i["titulo"]
            texto = titulo + " " + i["resumo"]
            if f["tipo"] == "rss" and not f.get("tudo") and not (REFORMA.search(texto) or LIGADOS.search(texto)):
                continue
            d = _data(i["data"])
            if d and agora - d > JANELA:
                continue
            k = chave(titulo)
            if k in vistos:
                vistos[k] = hoje      # continua na fonte: não deixa a memória expirar
                continue
            if so_decorar or (f.get("max") and n >= f["max"]):
                vistos[k] = hoje
                continue
            n += 1
            vistos[k] = hoje
            novos.append({"fonte": nome, "oficial": not f.get("imprensa"), "titulo": titulo, "link": i["link"],
                          "urgente": f["tipo"] != "djen" and bool(URGENTE.search(texto)), "k": k})
    limite = (agora - timedelta(days=60)).date().isoformat()
    for k in [k for k, v in vistos.items() if v < limite]:
        del vistos[k]
    novos.sort(key=lambda n: (not n["oficial"], not n["urgente"]))
    return novos, avisos


def montar(novos, avisos, agora):
    """Texto da seção; '' quando não há o que dizer."""
    if not novos and not avisos and agora.astimezone(BRT).weekday() != 0:
        return ""
    partes = []
    for rotulo, lista in (("Fontes oficiais", [n for n in novos if n["oficial"]]),
                          ("Imprensa jurídica (conferir no ato oficial)", [n for n in novos if not n["oficial"]])):
        if lista:
            partes.append(f"*{rotulo}*\n\n" + "\n\n".join(
                f"{'🔴 ' if n['urgente'] else ''}{n['titulo'][:200]}\n_{n['fonte']}_\n{n['link'][:400]}" for n in lista))
    if not novos:
        partes.append("Nenhuma novidade. O radar está funcionando.")
    if avisos:
        partes.append("⚠️ Sem leitura: " + "; ".join(avisos) + ".")
    if novos:
        partes.append("Para aplicar, diga ao Claude: *atualiza a reforma*. Nada muda sem o seu OK.")
    return "⚖️ *Radar da reforma tributária*\n\n" + "\n\n".join(partes)


def dividir(novos):
    """Corta em MAX_ITENS e no tamanho da mensagem; devolve (vão hoje, ficam para amanhã)."""
    hoje, tam = [], 0
    for n in novos:
        tam += min(len(n["titulo"]), 200) + min(len(n["link"]), 400) + 40
        if len(hoje) >= MAX_ITENS or tam > 3000:
            break
        hoje.append(n)
    return hoje, novos[len(hoje):]


def main(argv):
    import banco
    agora = datetime.now(timezone.utc).astimezone(BRT)
    simular = "--simular" in argv
    if not simular and not banco.disponivel():
        _log("banco privado indisponível: sem memória do que já foi, não envio")
        return
    estado = {} if simular else (banco.ler_estado(CHAVE) or {})
    if estado.get("dia") == agora.date().isoformat():
        _log("já rodou hoje")
        return
    novos, avisos = coletar(estado, agora)
    hoje, ficam = dividir(novos)
    for n in ficam:
        estado["vistos"].pop(n["k"], None)
    texto = montar(hoje, avisos, agora)
    if texto and ficam:
        texto += f"\n\nMais {len(ficam)} no próximo aviso."
    if simular:
        print(texto or "(sem novidade: nada seria enviado)")
        return
    if texto:
        import despachante
        import matinal
        zaia = despachante.MCP(despachante.ZAIA_URL, os.environ.get("ZAIA_TOKEN"), "Za.Ia")
        matinal.entregar(zaia, LUCAS_TEL, SECAO, [texto])
    estado["dia"] = agora.date().isoformat()     # grava só depois do envio: se falhar, tenta de novo
    banco.gravar_estado(CHAVE, estado)
    _log(f"{len(hoje)} novidade(s), {len(ficam)} para depois, {len(avisos)} aviso(s)")


if __name__ == "__main__":
    main(sys.argv[1:])
