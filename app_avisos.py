"""Aplicativo do advogado, fase 1 (22/12/2026): cópia dos avisos do WhatsApp no banco privado. Sem IA.

Observa, dentro de MCP.chamar_cru, as leituras que o plantão JÁ faz do privado de cada advogado (o Secretário relê a
conversa sempre que chega mensagem). Toda mensagem de AUTOMAÇÃO ali vira uma linha em app_avisos (Supabase), venha
do despachante, de rotina na nuvem ou de agendamento. Não faz leitura extra na Za.Ia, não envia nada e não muda o que
sai no WhatsApp. A mensagem única da manhã e a do fim do dia são separadas por seção.

Só entra o que sai assinado como Annie: o que uma pessoa digitou (Thalyta, os próprios advogados) não tem essa
assinatura e fica fora, porque é conversa entre pessoas e não aviso.

Chave = id da mensagem + seção: reiniciar o plantão não duplica. Só os últimos DIAS dias.
Desligar: APP_AVISOS=0. Falha do banco nunca derruba o plantão: tenta de novo na leitura seguinte, depois da pausa.
Privacidade: CPF mascarado; o log só leva contagens.
"""
import os
import re
import threading
from datetime import datetime, timedelta, timezone

DIAS = 14
LOTE = 200
_conversas = {}          # id da conversa -> advogado
_gravadas = set()        # chaves já no banco (nesta execução)
_trava = threading.Lock()

RE_ASSINATURA = re.compile(r"^\s*\*(?:Annie|Automa[çc][ãa]o)[^*\n]*\*:?\s*", re.I)
RE_URGENTE = re.compile(r"⚠️|🚨|prazo fatal|fatal hoje|vence hoje|vencid[oa]|urgente|audi[êe]ncia designada|n[ãa]o consegui gravar a reuni", re.I)
RE_FATAL = re.compile(r"prazo fatal|fatal (?:é )?(?:hoje|amanh[ãa])|venc(?:e|em) hoje|vencid[oa]s?\b", re.I)
ASSUNTOS = [  # vale o título; a primeira que casar
    ("secretario", r"^🧭|^✅ Item"),
    ("resumo", r"^bom dia, dr|briefing|aprendizados|precedentes"),
    ("marketing", r"stories|marketing|instagram|\breels?\b|carrossel"),
    ("sistema", r"\berros?\b|falh|autocorre|cota da api|rob[ôo] do easyjur|chamado easyjur|fechador|confer[êe]ncia das|"
                r"conversas do"),
    ("pendencia", r"pend[êe]ncia|sem resposta"),
    ("prazo", r"\bprazos?\b|protocolo|controladoria"),
    ("audiencia", r"audi[êe]ncia"),
    ("andamento", r"publica[çc]|andamento|movimenta|fase processual|\bdjen\b|o que foi"),
    ("financeiro", r"financeir|receita|parcela|repasse|pagamento|comprovante"),
    ("documento", r"document|contrato|zapsign|assinatura|procura[çc]"),
    ("atendimento", r"reuni|atendimento|\blead\b|proposta|resgate|retorno mensal"),
    ("agenda", r"agenda|compromisso|lembrete"),
]


def ligado():
    return os.environ.get("APP_AVISOS", "1") != "0"


def fatal(texto):
    """Prazo fatal ou vencido no corpo do aviso ("nenhum prazo vence hoje" não conta)."""
    return any(RE_FATAL.search(l) and not re.search(r"\bnenhum|\bsem prazo|\bn[ãa]o h[áa]\b", l, re.I)
               for l in (texto or "").splitlines())


def titulo_de(texto):
    corpo = RE_ASSINATURA.sub("", texto or "", count=1)
    linha = next((l for l in corpo.splitlines() if re.search(r"\w", l)), "Aviso do escritório")
    return re.sub(r"[*_~]", "", linha).strip()[:140]


def assunto_de(titulo):
    return next((nome for nome, r in ASSUNTOS if re.search(r, titulo, re.I)), "outros")


def linhas(advogado, msgs, agora=None):
    """As mensagens do escritório viram linhas de app_avisos; o que foi digitado por pessoa fica de fora."""
    import copia_zaia
    import matinal
    corte = (agora or datetime.now(timezone.utc)) - timedelta(days=DIAS)
    saida = []
    for m in msgs or []:
        quando = m.get("createdAt")
        if not m.get("id") or not quando or str(m.get("sender") or "").upper() == "CONTACT":
            continue
        if not RE_ASSINATURA.match(m.get("content") or ""):
            continue   # digitada por pessoa
        if "Urgente ainda não aberto no aplicativo" in (m.get("content") or "")[:120]:
            continue   # segunda via que a rede de segurança mandou (app_desvio.py): já está no aplicativo
        if datetime.fromisoformat(quando.replace("Z", "+00:00")) < corte:
            continue
        for i, parte in enumerate(matinal.expandir([m])):
            texto, _ = copia_zaia.mascarar_cpf(RE_ASSINATURA.sub("", parte.get("content") or "", count=1).strip())
            if not texto:
                continue   # arquivo sem legenda
            titulo = titulo_de(texto)
            saida.append({"chave": f"zaia:{m['id']}:{i}", "advogado": advogado, "assunto": assunto_de(titulo),
                          "titulo": titulo, "texto": texto, "urgente": bool(RE_URGENTE.search(titulo)),
                          "criado_em": quando, "whatsapp_em": quando})
    return saida


def observar(ferramenta, args, resultado, advogados, log=print, banco=None):
    """advogados: telefone -> chave. Chamado depois de cada leitura da Za.Ia; devolve quantas linhas gravou."""
    if ferramenta not in ("buscar_conversa_por_telefone", "ler_conversa") or not ligado():
        return 0
    try:
        if not isinstance(resultado, dict):
            return 0
        if ferramenta == "buscar_conversa_por_telefone":
            adv = advogados.get("".join(c for c in str(args.get("telefone") or "") if c.isdigit()))
            conv = (resultado.get("conversa") or {}).get("id")
            if adv and conv:
                _conversas[conv] = adv
            return 0
        adv = _conversas.get(args.get("conversaId"))
        if not adv:
            return 0
        if banco is None:
            import banco
        if not banco.disponivel():
            return 0
        with _trava:
            novas = [l for l in linhas(adv, resultado.get("messages")) if l["chave"] not in _gravadas]
            for i in range(0, len(novas), LOTE):
                lote = novas[i:i + LOTE]
                banco._req("POST", "app_avisos?on_conflict=chave", lote,
                           {"Prefer": "resolution=ignore-duplicates,return=minimal"})
                _gravadas.update(l["chave"] for l in lote)
        if novas:
            log(f"app: {len(novas)} aviso(s) copiado(s) para o banco")
        return len(novas)
    except Exception as erro:  # noqa: BLE001 — a cópia nunca pode atrapalhar o plantão
        log(f"app: aviso não copiado ({type(erro).__name__})")
        return 0
