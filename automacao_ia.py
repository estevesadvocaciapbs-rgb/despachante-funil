"""Secretário com IA no grupo "AUTOMAÇÃO Firma" (claude-grupo-17), desde 03/12/2026 (D61).

O Auditor do funil publica ali o informe com as pendências de cliente e uma sugestão de resposta para cada uma, em
texto corrido, sem códigos. O advogado responde do jeito dele ("pode mandar a do Obedes", "na da Maria diz que a
audiência é dia 10"); o secretário lê, mostra o plano e só envia ao cliente depois do "sim" de um advogado.

Fica com as rotinas de sempre (o secretário não responde):
- os códigos antigos (OK R3, EDITAR R3: ..., NÃO E2, OK S4...), que a nuvem ainda trata por uns dias;
- os comandos de formato fixo do despachante (AGENDAR Fulano, GRAVAR Fulano 19/10 13h, OFERECER ...).
"""

import re
from datetime import timedelta

GRUPO = "claude-grupo-17"
CHAVE = "automacao"                                     # chave do plano esperando o "sim" (e["planos"])
RE_CODIGO_ANTIGO = re.compile(r"\b(ok|editar|nao)\s*[rsef]\s*\d")
RE_COMANDO_DESPACHANTE = re.compile(r"^\s*\*?(agendar|gravar|oferecer)\*?\s+\S", re.I)
RECENTE = timedelta(hours=24)                           # informe recente vai inteiro para o modelo
HISTORICO = 20


def de_outra_rotina(m):
    """Código antigo ou comando de formato fixo: não é do secretário."""
    import financeiro_ia as fin
    t = fin.sem_assinatura(m.get("content") or "")
    if RE_CODIGO_ANTIGO.search(fin.norm(t)):
        return True
    linhas = [l for l in t.splitlines() if l.strip()]
    return bool(linhas) and all(RE_COMANDO_DESPACHANTE.match(l) for l in linhas)


def contexto(msgs, novas, quem, e, agora):
    import secretario_ia as sec
    import financeiro_ia as fin
    a = agora.astimezone(sec.BRT)
    dias = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
    am = a + timedelta(days=1)
    linhas = [f"Agora: {dias[a.weekday()]}, {a:%d/%m/%Y %H:%M} (Belém). Amanhã: {dias[am.weekday()]}, {am:%d/%m/%Y}.",
              "CANAL: grupo de WhatsApp \"AUTOMAÇÃO Firma\" (os três advogados e os informes da automação). "
              "Qualquer um dos três aprova com 'sim'.",
              f"Quem escreveu: {sec.ADVS[quem]['nome']} (chave '{quem}').", ""]
    plano = e["planos"].get(CHAVE)
    if plano:
        sec.lembrar_contatos(plano)
        linhas += ["PLANO DO GRUPO ESPERANDO O 'SIM':", sec.render_plano(plano, quem).split("\n\n👉")[0], ""]
    linhas.append("CONVERSA RECENTE NO GRUPO (antigas primeiro; SISTEMA = informes e avisos da automação):")
    ids = {m.get("id") for m in novas}
    for m in [x for x in msgs if x.get("id") not in ids][-HISTORICO:]:
        k = fin.quem_no_grupo(m)
        q = sec.ler_iso(m["createdAt"]).astimezone(sec.BRT)
        texto = fin.sem_assinatura(sec.texto_msg(m))
        if not k:
            texto = sec.ligar_telefones(texto)
        corte = 4000 if not k and agora - sec.ler_iso(m["createdAt"]) < RECENTE else 600
        linhas.append(f"[{q:%d/%m %H:%M}] {sec.ADVS[k]['nome'] if k else 'SISTEMA'}: {sec.mascarar(texto)[:corte]}")
    linhas += ["", "MENSAGENS NOVAS (responda a estas):"]
    linhas += [f"- {sec.mascarar(fin.sem_assinatura(sec.texto_msg(m)))[:3000]}" for m in novas]
    return "\n".join(linhas)


def atender(s, cliente, quem, msgs, novas, e, agora):
    import secretario_ia as sec
    import financeiro_ia as fin
    texto = "\n".join(fin.sem_assinatura(sec.texto_msg(m)) for m in novas)
    plano = e["planos"].get(CHAVE)
    if plano and sec.plano_vencido(plano, agora):
        e["planos"].pop(CHAVE, None)
        plano = None
    sec.lembrar_contatos(plano)
    if plano and sec.so_sim(texto):
        e["planos"].pop(CHAVE, None)
        return sec.executar_plano(s, plano.get("pedido_de") or quem, plano, e, agora, aprovado_por=quem)
    if plano and sec.so_nao(texto):
        e["planos"].pop(CHAVE, None)
        return f"{sec.MARCA} Combinado, não fiz nada."
    if not plano and sec.so_sim(texto) and len(texto) <= 12:
        return None
    return sec.conversar(s, cliente, quem, msgs, novas, e, agora, canal=CHAVE,
                         contexto_pronto=contexto(msgs, novas, quem, e, agora))


def rodada_grupo(s, cliente, e, agora):
    """Lê o grupo AUTOMAÇÃO Firma a cada volta e atende os advogados."""
    import secretario_ia as sec
    import financeiro_ia as fin
    msgs = sorted((s.zaia.chamar("ler_grupo", grupoId=GRUPO, limit=40) or {}).get("mensagens", []),
                  key=lambda m: m["createdAt"])
    visto = e.get("visto_automacao")
    if visto is None:
        e["visto_automacao"] = sec.iso(agora)  # primeira volta: começa daqui, não responde o passado
        return
    novas = [m for m in msgs if sec.ler_iso(m["createdAt"]) > sec.ler_iso(visto)]
    dos_adv = [m for m in novas if fin.quem_no_grupo(m)]
    if dos_adv and agora - sec.ler_iso(dos_adv[-1]["createdAt"]) < sec.ESPERA_RAJADA:
        return  # ainda pode estar escrevendo
    if dos_adv and any(m.get("contentType") in ("PTT", "AUDIO") and not (m.get("content") or "").strip()
                       and agora - sec.ler_iso(m["createdAt"]) < timedelta(minutes=2) for m in dos_adv):
        return  # áudio ainda sem transcrição
    pedido = [m for m in dos_adv if not de_outra_rotina(m)]
    if pedido:
        quem = fin.quem_no_grupo(pedido[-1])
        resposta = atender(s, cliente, quem, msgs, pedido, e, agora)
        e["visto_automacao"] = pedido[-1]["createdAt"]  # só depois de atender: se falhar, tenta de novo
        if resposta:
            s.zaia.chamar("enviar_mensagem_grupo", assinatura="ia", grupoId=GRUPO, texto=resposta[:4000])
        sec.contar_pedido(e, agora)
        sec._log(f"grupo AUTOMAÇÃO: pedido atendido ({len(pedido)} msg)")
    if novas:
        e["visto_automacao"] = max(e["visto_automacao"], novas[-1]["createdAt"])
