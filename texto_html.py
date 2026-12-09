"""Descrição legível no EasyJur (pedido do Dr. Lucas, 09/12/2026).

O EasyJur mostra a descrição de agenda, tarefa, andamento, despesa e receita como HTML: as quebras de linha do texto
puro somem e tudo vira um parágrafo só. Aqui o texto puro vira HTML com parágrafos, títulos e tópicos:
- linha em branco separa parágrafos;
- linha que começa com "- ", "• " ou "* " vira item de lista;
- linha curta toda em maiúsculas ou terminada em ":" vira título em negrito.
Texto que já tem HTML passa sem mudança.
"""

import html
import re

CAMPOS = ("descricao", "resolucao", "observacao", "texto")
FERRAMENTAS = re.compile(r"^(create|update)_(agenda|andamento|despesa|receita|comentario_agenda|processo_notificacao)")
RE_HTML = re.compile(r"<(p|br|ul|li|b|strong|div)\b", re.I)
RE_ITEM = re.compile(r"^\s*(?:[-•*]|\d+[.)])\s+")


def _titulo(linha):
    return len(linha) <= 80 and (linha.endswith(":") or (linha.upper() == linha and re.search(r"[A-ZÀ-Ú]", linha)))


def para_html(texto):
    if not isinstance(texto, str) or "\n" not in texto or RE_HTML.search(texto):
        return texto
    partes, lista = [], []

    def fecha_lista():
        if lista:
            partes.append("<ul>" + "".join(f"<li>{i}</li>" for i in lista) + "</ul>")
            lista.clear()

    for linha in texto.splitlines():
        linha = linha.strip()
        if not linha:
            fecha_lista()
            continue
        if RE_ITEM.match(linha):
            lista.append(html.escape(RE_ITEM.sub("", linha), quote=False))
            continue
        fecha_lista()
        seguro = html.escape(linha, quote=False)
        partes.append(f"<p><b>{seguro}</b></p>" if _titulo(linha) else f"<p>{seguro}</p>")
    fecha_lista()
    return "\n".join(partes)


def ajustar(ferramenta, args):
    if FERRAMENTAS.match(ferramenta or ""):
        for c in CAMPOS:
            if c in args:
                args[c] = para_html(args[c])
    return args
