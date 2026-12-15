"""Tempo de trabalho medido no computador do advogado (15/12/2026), sem IA e sem gastar tokens.

Roda no próprio PC (Agendador de Tarefas do Windows, 1 vez por dia) e manda ao Painel de Gestão quanto tempo a pessoa
ficou ATIVA (teclado/mouse, pelo ActivityWatch em localhost:5600) em cada coisa:
- janelas do Word, Excel, PowerPoint, PDF, Explorador de Arquivos (pasta do cliente) e, no navegador, Drive, Docs,
  PJe/tribunais e EasyJur: o título da janela traz o nome do arquivo/pasta;
- o aplicativo do Claude: cada minuto com o Claude na frente vai para a conversa do Claude Code que estava em uso
  naquele minuto (transcrições em ~/.claude/projects), com o título e o que a pessoa escreveu nela naquele dia.

Aqui NÃO se decide o cliente: a ponte (painel.gs, aba oculta _ctrl_computador) procura a pasta do cliente pelo texto
e só conta quando acha UM cliente; o resto fica como trabalho geral. Nada de cliente passa pelo GitHub (este arquivo
é público e não guarda dado nenhum). Manda sempre os últimos DIAS dias inteiros (a aba é trocada a cada envio).

Uso: python tempo_computador.py [--mostrar] [--pessoa "Nome no EasyJur"]
Segredos: GOOGLE_PLANILHA_URL e GOOGLE_PLANILHA_CHAVE no ambiente ou em ~/robo-py/segredos-ponte.json."""
import bisect
import collections
import datetime as dt
import glob
import json
import os
import re
import socket
import sys
import urllib.request

AW = "http://localhost:5600/api/0"
DIAS = 35
PESSOA = "Lucas Seoane"
JANELA_CLAUDE = 10 * 60          # minuto com o Claude na frente vai para a conversa com atividade nos 10 min antes
APPS = {"winword.exe": "Word", "excel.exe": "Excel", "powerpnt.exe": "PowerPoint", "acrobat.exe": "PDF",
        "acrord32.exe": "PDF", "explorer.exe": "Pasta", "chatgpt.exe": "ChatGPT"}
NAVEGADORES = {"chrome.exe", "msedge.exe", "firefox.exe"}
SITES = [("PJe/tribunal", re.compile(r"pje|tribunal|\btrt|\btj[a-z]{2}\b|\btrf|esaj|eproc|projudi", re.I)),
         ("EasyJur", re.compile(r"easyjur", re.I)),
         ("Drive", re.compile(r"google drive|documentos google|google docs|planilhas google", re.I))]
FIM_TITULO = re.compile(r"\s+[-–]\s+(word|excel|powerpoint|adobe acrobat.*|google chrome|microsoft edge|"
                        r"mozilla firefox|google drive)\s*$", re.I)


def local(ts):
    return dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone()


def consulta(inicio, fim):
    h = socket.gethostname()
    q = {"timeperiods": [f"{inicio.isoformat()}/{fim.isoformat()}"],
         "query": [f'afk = flood(query_bucket("aw-watcher-afk_{h}"));',
                   'ativo = filter_keyvals(afk, "status", ["not-afk"]);',
                   f'win = flood(query_bucket("aw-watcher-window_{h}"));',
                   'RETURN = filter_period_intersect(win, ativo);']}
    req = urllib.request.Request(AW + "/query/", data=json.dumps(q).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)[0]


def origem(app, titulo):
    app = app.lower()
    if app in APPS:
        return APPS[app]
    if app in NAVEGADORES:
        for nome, rx in SITES:
            if rx.search(titulo):
                return nome
    return None


def texto_usuario(msg):
    c = (msg or {}).get("content")
    if isinstance(c, str):
        partes = [c]
    else:
        partes = [b.get("text", "") for b in (c or []) if isinstance(b, dict) and b.get("type") == "text"]
    return " ".join(p for p in partes if p and not p.lstrip().startswith("<")).strip()


def conversas_claude(desde):
    """{sessao: {'titulo', 'dias': {dia: [textos]}}} e a lista ordenada (instante, sessao) da atividade."""
    sess, marcas = {}, []
    for arq in glob.glob(os.path.expanduser("~/.claude/projects/*/*.jsonl")):
        if dt.datetime.fromtimestamp(os.path.getmtime(arq)).astimezone() < desde:
            continue
        with open(arq, encoding="utf-8", errors="replace") as f:
            for linha in f:
                if '"customTitle"' not in linha and '"timestamp"' not in linha:
                    continue
                try:
                    o = json.loads(linha)
                except ValueError:
                    continue
                sid = o.get("sessionId")
                if not sid:
                    continue
                s = sess.setdefault(sid, {"titulo": "", "dias": collections.defaultdict(list)})
                if o.get("type") == "custom-title":
                    s["titulo"] = o.get("customTitle") or s["titulo"]
                    continue
                if o.get("type") not in ("user", "assistant") or o.get("isSidechain") or not o.get("timestamp"):
                    continue
                t = local(o["timestamp"])
                if t < desde:
                    continue
                marcas.append((t.timestamp(), sid))
                if o["type"] == "user":
                    tx = texto_usuario(o.get("message"))
                    if tx:
                        s["dias"][t.date().isoformat()].append(tx)
    marcas.sort()
    return sess, marcas


def montar(eventos, sess, marcas, pessoa):
    grupos = {}

    def soma(chave, ini, seg, base):
        g = grupos.setdefault(chave, dict(base, seg=0, ini=ini, fim=ini))
        g["seg"] += seg
        g["ini"] = min(g["ini"], ini)
        g["fim"] = max(g["fim"], ini + dt.timedelta(seconds=seg))

    instantes = [m[0] for m in marcas]
    for e in eventos:
        app, tit = e["data"].get("app", ""), (e["data"].get("title") or "").strip()
        ini, dur = local(e["timestamp"]), float(e["duration"] or 0)
        if dur <= 0:
            continue
        if app.lower() == "claude.exe":
            t, fim = ini, ini + dt.timedelta(seconds=dur)
            while t < fim:                                   # minuto a minuto, para a conversa em uso
                passo = min(60.0, (fim - t).total_seconds())
                i = bisect.bisect_right(instantes, t.timestamp() + 60) - 1
                if i >= 0 and t.timestamp() - instantes[i] <= JANELA_CLAUDE:
                    sid = marcas[i][1]
                    soma((t.date(), "Claude", sid), t, passo, {"origem": "Claude", "sid": sid})
                t += dt.timedelta(seconds=passo)
            continue
        o = origem(app, tit)
        if o and tit:
            tit = FIM_TITULO.sub("", tit)[:200]
            soma((ini.date(), o, tit), ini, dur, {"origem": o, "texto": tit})
    linhas = []
    for (dia, o, _), g in sorted(grupos.items(), key=lambda kv: (kv[0][0], kv[1]["ini"])):
        minutos = round(g["seg"] / 60)
        if minutos < 1:
            continue
        if o == "Claude":
            s = sess.get(g["sid"], {})
            texto = ((s.get("titulo") or "") + " | " + " ".join(s.get("dias", {}).get(dia.isoformat(), [])))[:1500]
        else:
            texto = g["texto"]
        linhas.append([dia.isoformat(), g["ini"].strftime("%H:%M"), g["fim"].strftime("%H:%M"), str(minutos), o,
                       pessoa, re.sub(r"\s+", " ", texto).strip()])
    return linhas


COLUNAS = ["dia", "inicio", "fim", "minutos", "origem", "pessoa", "texto"]


def segredos():
    url, chave = os.environ.get("GOOGLE_PLANILHA_URL"), os.environ.get("GOOGLE_PLANILHA_CHAVE")
    if not (url and chave):
        with open(os.path.expanduser("~/robo-py/segredos-ponte.json"), encoding="utf-8") as f:
            d = json.load(f)
        url, chave = d["GOOGLE_PLANILHA_URL"], d["GOOGLE_PLANILHA_CHAVE"]
    return url, chave


def enviar(linhas):
    url, chave = segredos()
    corpo = {"acao": "painel_controladoria", "parte": "computador", "colunas": COLUNAS, "linhas": linhas, "chave": chave}
    req = urllib.request.Request(url, data=json.dumps(corpo).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        resp = json.loads(r.read().decode("utf-8", "replace") or "{}")
    if not resp.get("ok"):
        raise RuntimeError(f"planilha recusou: {str(resp.get('erro'))[:150]}")
    return resp


def main(argv):
    pessoa = argv[argv.index("--pessoa") + 1] if "--pessoa" in argv else PESSOA
    agora = dt.datetime.now().astimezone()
    desde = (agora - dt.timedelta(days=DIAS)).replace(hour=0, minute=0, second=0, microsecond=0)
    eventos = consulta(desde, agora)
    sess, marcas = conversas_claude(desde)
    linhas = montar(eventos, sess, marcas, pessoa)
    por = collections.Counter()
    for l in linhas:
        por[l[4]] += int(l[3])
    resumo = ", ".join(f"{k} {v // 60}h{v % 60:02d}" for k, v in por.most_common())
    if "--mostrar" in argv:
        print(f"{len(linhas)} linha(s) desde {desde.date()}: {resumo}")
        return
    r = enviar(linhas)
    log = os.path.expanduser("~/robo-py/tempo_computador.log")
    with open(log, "a", encoding="utf-8") as f:
        f.write(f"{agora:%Y-%m-%d %H:%M} enviado {r.get('linhas')} linha(s): {resumo}\n")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Exception as e:  # noqa: BLE001 — registra e sai com erro, sem mostrar dado
        with open(os.path.expanduser("~/robo-py/tempo_computador.log"), "a", encoding="utf-8") as f:
            f.write(f"{dt.datetime.now():%Y-%m-%d %H:%M} ERRO {type(e).__name__}: {str(e)[:200]}\n")
        sys.exit(1)
