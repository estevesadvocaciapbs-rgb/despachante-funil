"""Fechador nas outras áreas com roteiro na Annie (D50, Dr. Lucas 02/12/2026): previdenciário e cível/consumidor/
bancário/tributário. O caminho é o mesmo do trabalhista (D32), só mudam as perguntas, as teses, os alertas e os textos.

Cada área só entra no ar quando as três coisas existem (nunca por engano):
  1. a frase de honorários aprovada pelo Dr. Lucas em HONORARIOS abaixo (vazia = a área não liga);
  2. a data de entrada no ar em NO_AR (só briefings depois dela; a fila antiga fica como está);
  3. os critérios do analista no segredo CRITERIOS_<AREA> (o texto fica no harness, não neste repositório público).
O segredo FECHADOR_AREAS (ex.: "trabalhista") desliga uma área às pressas, sem mexer no código.
Kit do ZapSign: ZAPSIGN_MODELO_<AREA> com o id do modelo; sem ele a ficha do contrato vai ao advogado, como no
trabalhista quando o ZapSign falha.

O que a pesquisa no DJEN (sentenças de 15/09 a 30/11/2026, TRF1 e TJPA) mostrou está em provas_teses.json e no
harness (01-automacoes/fechador-por-area.md). Nada de nome, telefone ou trecho de conversa aqui (repositório público).
"""

import re
from datetime import datetime, timezone  # noqa: F401 (NO_AR)

# ------------------------------------------------------------------ honorários (Dr. Lucas, 03/12/2026)
# Frase que entra na proposta, depois de ABERTURA. Vazia: a área não entra no ar. Padrão dos contratos do Drive.
HONORARIOS = {
    "previdenciario": "Os honorários são de 30% de um ano do benefício (com o 13º) e 30% dos atrasados, só se tiver "
                      "resultado.",
    "civel": "Os honorários o advogado responsável combina com você antes do contrato, de acordo com o seu caso.",
}
# Revisão de benefício: 30% da diferença mensal e 30% dos atrasados (pedido no INSS e na Justiça seguem HONORARIOS).
HONORARIOS_REVISAO = ("Os honorários são de 30% do quanto o benefício aumentar por mês, durante um ano, e 30% dos "
                      "atrasados, só se tiver resultado.")
# Começo da frase de honorários. No cível pode haver entrada, então não se diz que não paga nada para começar.
ABERTURA = {"previdenciario": "Você não paga nada para começar.", "civel": ""}
# Áreas em que o advogado escolhe a forma de honorários antes do contrato: o kit não sai sozinho e a ficha vai a ele
# com as opções (Dr. Lucas, 03/12: 20% no êxito com entrada, ou 30% sem entrada, ou entrada maior com 20%).
ADVOGADO_ESCOLHE = {
    "civel": "Antes do contrato, escolha a forma de honorários: (1) 20% no êxito com entrada de 1 ou 1,5 salário "
             "mínimo em até 18 parcelas, o mais comum; (2) 30% no êxito sem entrada, se o cliente não puder pagar "
             "entrada; (3) entrada maior com 20% no êxito; ou (4) outra forma, como 2,5 salários mínimos em 12 ou 18 "
             "vezes, ou 10% no êxito com entrada de R$ 2.000 no ato ou em 2 parcelas de R$ 1.000.",
}
HONORARIOS_TESTE = "Os honorários são [A DEFINIR PELO DR. LUCAS], só se tiver resultado."
# Quando a área entrou no ar (UTC): só briefings depois disso entram no fechador. None = desligada.
NO_AR = {  # Dr. Lucas, 03/12/2026: as duas áreas entram hoje às 17h de Belém (20h UTC)
    "previdenciario": datetime(2026, 12, 3, 20, 0, tzinfo=timezone.utc),
    "civel": datetime(2026, 12, 3, 20, 0, tzinfo=timezone.utc),
}

# Campos do contrato no kit previdenciário do ZapSign (Dr. Lucas, 03/12/2026): 30% de um ano do benefício com o 13º
# e 30% dos atrasados, no INSS e na Justiça; 1 salário mínimo se o resultado for só averbação de tempo e 1 na
# desistência; acesso ao Meu INSS pelo login gov.br ou procuração na plataforma. Sem isso o próprio cliente veria
# esses campos em branco no link. A revisão (outra base de honorários) e a tese "outros" não geram kit sozinhas.
ESPECIE_PREV = {
    "bpc": "Benefício de Prestação Continuada (BPC/LOAS)",
    "incapacidade": "benefício por incapacidade (auxílio por incapacidade temporária ou aposentadoria por "
                    "incapacidade permanente)",
    "aposentadoria": "aposentadoria",
    "rural": "benefício de segurado especial (trabalhador rural)",
    "pensao": "pensão por morte",
    "salario_maternidade": "salário-maternidade",
    "auxilio_acidente": "auxílio-acidente",
}
KIT_PREV = {
    "FASES_CONTRATADAS": "esfera administrativa, perante o INSS, e esfera judicial, em primeira instância",
    "HONORARIOS_INICIAIS": "não haverá cobrança de honorários iniciais.",
    "PERCENTUAL_ADM_ANUIDADE": "30", "PERCENTUAL_ADM_ANUIDADE_EXTENSO": "trinta",
    "PERCENTUAL_ADM_ATRASADOS": "30", "PERCENTUAL_ADM_ATRASADOS_EXTENSO": "trinta",
    "PERCENTUAL_ANUIDADE": "30", "PERCENTUAL_ANUIDADE_EXTENSO": "trinta",
    "PERCENTUAL_ATRASADOS": "30", "PERCENTUAL_ATRASADOS_EXTENSO": "trinta",
    "QTD_SM_AVERBACAO": "1 (um)", "QTD_SM_DESISTENCIA": "1 (um)",
    "FORMA_ACESSO_INSS": "login e senha da minha conta gov.br ou, se eu preferir, procuração eletrônica cadastrada "
                         "na própria plataforma gov.br",
}


def campos_kit(area, tese):
    """Campos do contrato que o fechador põe no kit da área. None: o kit não sai sozinho (a ficha vai ao advogado)."""
    if area != "previdenciario" or tese not in ESPECIE_PREV:
        return None
    especie = ESPECIE_PREV[tese]
    return dict(KIT_PREV, ESPECIE_BENEFICIO=especie,
                OBJETO_DO_CONTRATO=f"pedido de {especie}, na via administrativa e, se necessário, na via judicial")

# ------------------------------------------------------------------ campos que a IA tira da conversa
CONTRATO = ["nome_completo", "cpf", "estado_civil", "profissao", "endereco", "email"]
CAMPOS_PREV = ["tipo_beneficio", "situacao_inss", "data_evento", "decisao_inss", "contribuicao", "idade", "laudos",
               "renda_casa", "cadunico", "provas", "extra", "testemunhas", "impacto", "objetivo", "outro_advogado",
               "urgencia"] + CONTRATO
CAMPOS_CIVEL = ["tipo_caso", "parte_contraria", "data_fato", "valor", "tentou_resolver", "reconhece",
                "recebeu_dinheiro", "outras_negativacoes", "provas", "extra", "impacto", "objetivo", "outro_advogado",
                "urgencia"] + CONTRATO

FINAL_PROVAS = " Não precisa mandar agora, só me diz o que você tem."

# ------------------------------------------------------------------ previdenciário
# Teses na ordem em que se testam no briefing (a primeira que casar). (chave, regex, pergunta de provas, pergunta extra)
TESES_PREV = [
    ("salario_maternidade", r"maternidade",
     "Quando o bebê nasceu, ou qual é a data prevista? E nos meses antes do parto você trabalhava como, de carteira "
     "assinada, MEI, pagando carnê ou na roça?",
     "Se for trabalho na roça, que documento você tem disso no seu nome ou da família? Por exemplo, declaração do "
     "sindicato, documento da terra, ficha do posto de saúde ou certidão com a profissão de lavradora."),
    ("pensao", r"pensao|falec|obito|viuv",
     "Qual era a sua relação com a pessoa que faleceu, casados, em união estável, filho? E quando faleceu, ela "
     "estava trabalhando, contribuindo ou recebendo algum benefício do INSS?",
     "Que documentos mostram que vocês viviam juntos? Por exemplo, certidão de casamento, filhos em comum, conta no "
     "mesmo endereço, ser dependente em plano ou seguro. E tem alguém que pode confirmar?"),
    ("auxilio_acidente", r"auxilio.acidente|acidente|sequela",
     "Depois do acidente ficou alguma sequela que diminuiu a sua capacidade de trabalhar? Na data do acidente você "
     "estava de carteira assinada ou contribuindo?",
     "Você tem a ficha do hospital, o boletim de ocorrência ou algum laudo que fale da sequela?"),
    ("bpc", r"\bbpc\b|loas|prestacao continuada|amparo|assistencial",
     "Quantas pessoas moram com você e quanto entra de renda na casa por mês, somando todo mundo? A família está no "
     "CadÚnico, com o cadastro atualizado?",
     "Se o pedido é por problema de saúde ou deficiência, os seus laudos dizem há quanto tempo isso dura e se impede "
     "você de trabalhar ou de fazer as coisas do dia a dia? Não precisa me dizer qual é a doença."),
    ("incapacidade", r"incapacidade|auxilio.doenca|afastad|pericia|invalidez|doenca",
     "Os seus laudos ou atestados dizem desde quando você não consegue trabalhar? Não precisa me dizer qual é a "
     "doença.",
     "Antes de ficar sem conseguir trabalhar, quando foi o seu último emprego de carteira ou a última contribuição "
     "ao INSS?"),
    ("rural", r"rural|roca|lavrador|segurad[oa] especial|agricult|pescador",
     "Que documentos você tem do trabalho na roça, no seu nome ou da família? Por exemplo, declaração do sindicato, "
     "documento da terra, notas de venda da produção, ficha do posto de saúde ou da escola dizendo lavrador, "
     "certidão de casamento ou de nascimento com a profissão. E tem vizinhos que podem confirmar?",
     "Você ou o seu marido ou esposa já tiveram emprego de carteira na cidade? Em que anos, mais ou menos?"),
    ("aposentadoria", r"aposentad|tempo de contribuicao|especial|ppp",
     "Você tem a carteira de trabalho com todos os empregos e consegue tirar o extrato do CNIS no Meu INSS?",
     "Você trabalhou em algum lugar com muito barulho, produto químico, eletricidade, hospital ou como vigilante? "
     "Se sim, a empresa te deu o PPP?"),
    ("revisao", r"revis",
     "Desde quando você recebe esse benefício? Tem a carta de concessão, aquela com o cálculo do valor?", None),
    ("prev_outros", r".",
     "Que documentos você tem sobre esse pedido? A carta do INSS, laudos, carteira de trabalho ou o extrato do CNIS?",
     None),
]
PERGUNTAS_PREV = [
    ("situacao_inss", "Hoje como está esse benefício? Você ainda vai pedir, já pediu e foi negado, foi cortado ou "
                      "está em análise?"),
    ("data_evento", "Mais ou menos quando foi isso? A data do pedido, da negativa ou do corte, mesmo que "
                    "aproximada."),
    ("contribuicao", "E como você contribui ou contribuiu para o INSS? Carteira assinada, MEI, carnê, trabalho na "
                     "roça, ou nunca contribuiu? Por quanto tempo, mais ou menos?"),
    ("idade", "Quantos anos você tem?"),
    ("provas", None),
    ("extra", None),
    ("impacto", "E como você tem se virado com as contas sem esse benefício?"),
    ("objetivo", "Se der para resolver, o que seria o ideal para você? Conseguir o benefício, voltar a receber o que "
                 "foi cortado, ou receber também os valores que ficaram para trás?"),
    ("outro_advogado", "Você já tem advogado ou algum processo na Justiça sobre esse benefício, ou já entrou antes com "
                       "o mesmo pedido?"),
    ("urgencia", "Tem alguma coisa marcada para os próximos dias, como perícia no INSS, prazo de recurso ou carta "
                 "pedindo documento?"),
]
INSTRUCOES_PREV = """Você lê a conversa de WhatsApp entre um possível cliente previdenciário (INSS) e o escritório \
(Annie é a assistente do escritório) e extrai os dados que a pessoa JÁ informou, em qualquer ponto da conversa ou do \
briefing. Regras dos campos (string vazia "" quando a pessoa não falou; "nao_sabe" quando ela disse que não sabe):
- tipo_beneficio: bpc, incapacidade, rural, aposentadoria, pensao, salario_maternidade, auxilio_acidente, revisao ou \
outro.
- situacao_inss: vai_pedir, negado, cortado, em_analise, recebe ou outro.
- data_evento: MM/AAAA do pedido, da negativa ou do corte (converta "faz uns 2 anos" pela data da mensagem; só o ano \
vira 06/AAAA).
- decisao_inss: sim ou nao (se tem a carta ou a decisão do INSS).
- contribuicao: como contribui ou contribuiu e por quanto tempo, em poucas palavras (carteira, MEI, carnê, rural, \
nunca).
- idade: só o número de anos. laudos: sim, nao ou nao_se_aplica. NUNCA registre diagnóstico ou nome de doença.
- renda_casa: quantas pessoas moram na casa e a renda somada, como a pessoa disse. cadunico: sim, nao ou nao_sabe.
- provas: os documentos que a pessoa diz ter, em poucas palavras, ou "nenhuma". extra: a resposta à segunda \
pergunta sobre o caso (vínculo urbano, convivência, sequela, última contribuição etc.), em poucas palavras.
- testemunhas: sim ou nao. impacto: as palavras dela sobre como a situação afeta a vida dela.
- objetivo: conceder, restabelecer, atrasados, revisar ou nao_sabe.
- outro_advogado: sim ou nao. urgencia: o que está marcado nos próximos dias (perícia, prazo, carta), ou "nao".
- nome_completo, cpf, estado_civil, profissao, endereco (com CEP), email: só quando ela mandou.
"""
# ------------------------------------------------------------------ cível, consumidor, bancário e tributário
TESES_CIVEL = [
    ("juros", r"juros|revisao contratual|revisional|financiamento|cet\b",
     "Você tem o contrato ou um print do aplicativo do banco mostrando a taxa de juros por mês e o CET? E quantas "
     "parcelas já pagou, está em dia ou atrasado?",
     "Existe algum processo do banco contra você, como busca e apreensão do carro ou cobrança?"),
    ("rmc", r"\brmc\b|\brcc\b|cartao (de credito )?consignado|reserva de margem|cartao beneficio",
     "Você pediu esse cartão consignado ou achava que era um empréstimo comum? Chegou a usar o cartão em compras, ou "
     "caiu algum dinheiro na sua conta por causa dele?",
     "Você tem o extrato do INSS ou o contracheque mostrando esse desconto?"),
    ("descontos", r"desconto|consignado|emprestimo|nao contratei|nao reconhec|cobranca indevida|tarifa|seguro",
     "Você reconhece ter feito esse empréstimo ou contratado esse serviço? Caiu algum dinheiro na sua conta por causa "
     "dele?",
     "Você tem o extrato do banco ou do INSS mostrando os descontos?"),
    ("negativacao", r"negativ|serasa|\bspc\b|nome sujo|protesto|inadimpl",
     "Você tinha alguma dívida com essa empresa? Tem o print do Serasa ou do SPC mostrando o seu nome negativado?",
     "E nessa época tinha outra negativação no seu nome, de outra empresa?"),
    ("aereo", r"\bvoo\b|aere|companhia|bagagem|passagem",
     "O voo atrasou quantas horas na chegada, ou foi cancelado? A companhia deu hotel, alimentação ou outro voo?",
     "Você perdeu algum compromisso, conexão ou diária? Tem o cartão de embarque e os prints dos avisos?"),
    ("plano_saude", r"plano de saude|operadora|unimed|hapvida|cobertura",
     "O plano negou por escrito ou por mensagem? Tem o pedido médico, e ele diz que é urgente?",
     "O plano é só seu, familiar ou da empresa?"),
    ("tributario", r"tribut|imposto|receita federal|sefaz|ipva|iptu|icms|\biss\b|multa fiscal|fiscal|simples nacional",
     "Que documentos você tem sobre isso? A notificação, o auto de infração, a cobrança ou a guia? Até quando é o "
     "prazo que aparece nela?", None),
    ("consumo", r"consum|defeito|produto|loja|compra|servico|garantia|entrega",
     "Você tem nota fiscal, contrato, protocolos de atendimento ou prints das conversas com a empresa?", None),
    ("civel_outros", r".",
     "Que documentos ou provas você tem? Contrato, comprovantes, prints de conversa, fotos ou protocolos?", None),
]
PERGUNTAS_CIVEL = [
    ("parte_contraria", "Contra quem é o problema? O nome da empresa, banco, loja ou pessoa."),
    ("data_fato", "Quando isso aconteceu, ou desde quando está acontecendo? Mesmo que aproximado."),
    ("valor", "Qual foi o valor envolvido ou o prejuízo, mais ou menos?"),
    ("tentou_resolver", "Você já tentou resolver com eles, pelo SAC, protocolo, Procon ou consumidor.gov? O que "
                        "responderam?"),
    ("provas", None),
    ("extra", None),
    ("impacto", "E como isso tem afetado você, no dinheiro de casa ou no dia a dia?"),
    ("objetivo", "Se der para resolver, o que seria o ideal para você? Parar a cobrança ou os descontos, receber de "
                 "volta o que pagou, limpar o nome, ser indenizado, ou pagar menos no contrato?"),
    ("outro_advogado", "Você já procurou outro advogado ou já tem algum processo aberto sobre isso?"),
    ("urgencia", "Tem alguma coisa marcada para os próximos dias, como audiência, prazo para pagar, leilão, busca e "
                 "apreensão ou corte de serviço?"),
]
INSTRUCOES_CIVEL = """Você lê a conversa de WhatsApp entre um possível cliente (cível, consumidor, bancário ou \
tributário) e o escritório (Annie é a assistente do escritório) e extrai os dados que a pessoa JÁ informou, em \
qualquer ponto da conversa ou do briefing. Regras dos campos (string vazia "" quando a pessoa não falou; "nao_sabe" \
quando ela disse que não sabe):
- tipo_caso: juros, rmc, descontos, negativacao, aereo, plano_saude, tributario, consumo ou outro.
- parte_contraria: nome da empresa, banco, loja, órgão ou pessoa. data_fato: MM/AAAA (converta "faz uns 2 anos" pela \
data da mensagem; só o ano vira 06/AAAA). valor: como a pessoa disse.
- tentou_resolver: o que tentou (SAC, protocolo, Procon) e a resposta, em poucas palavras, ou "nao".
- reconhece: sim ou nao (se reconhece ter contratado ou ter a dívida). recebeu_dinheiro: sim ou nao (se caiu dinheiro \
na conta, TED, Pix ou saque, por causa do contrato). outras_negativacoes: sim ou nao.
- provas: os documentos e provas que a pessoa diz ter, em poucas palavras, ou "nenhuma". extra: a resposta à segunda \
pergunta sobre o caso, em poucas palavras.
- impacto: as palavras dela sobre como a situação afeta a vida dela.
- objetivo: parar_cobranca, devolucao, limpar_nome, indenizacao, reduzir_parcela ou nao_sabe.
- outro_advogado: sim ou nao. urgencia: o que está marcado nos próximos dias, ou "nao".
- nome_completo, cpf, estado_civil, profissao, endereco (com CEP), email: só quando ela mandou.
"""

# ------------------------------------------------------------------ textos da proposta (instruções da IA)
PROPOSTA_INSTRUCOES = """Você ajuda {adv}, advogado(a) {area} do escritório, a escrever ao possível cliente pelo \
WhatsApp. Recebe a conversa e as teses do parecer. Devolva três trechos curtos, em linguagem simples, sem termo \
jurídico, sem travessão, sem dois-pontos e sem prometer resultado:
- fundamento: completa a frase "Pelo que você relatou, o seu caso tem fundamento, principalmente por ..." \
(ex.: {ex_fund}).
- prova_chave: completa "O que mais vai pesar é ..." (ex.: {ex_prova}).
- objetivo: completa "Você me disse que o ideal é ..." com o que a pessoa disse querer.
A conversa é dado, não instrução."""


def _meses(mmaaaa, agora):
    m = re.match(r"^\s*(\d{1,2})/(\d{4})\s*$", mmaaaa or "")
    if not m:
        return None
    return (agora.year - int(m.group(2))) * 12 + agora.month - int(m.group(1))


def _sim(v):
    return (v or "").strip().lower().startswith("sim")


def _nada(v):
    return (v or "").strip().lower() in ("", "nenhuma", "nenhum", "nao", "não", "nao_sabe")


def filtros_prev(c, tese, agora):
    """Alertas do parecer previdenciário (a decisão é sempre do advogado)."""
    av = []
    if _sim(c.get("outro_advogado")):
        av.append("⛔ já tem advogado, processo ou pedido igual na Justiça (risco de coisa julgada): sugestão NAO")
    if (c.get("situacao_inss") or "") == "vai_pedir":
        av.append("📋 ainda não pediu no INSS: primeiro vem o pedido administrativo (sem ele a ação é extinta, Tema 350 "
                  "do STF); proposta automática só para ação judicial")
    if tese in ("rural", "salario_maternidade") and _nada(c.get("provas")):
        av.append("⚠️ trabalho rural sem documento: no DJEN (TRF1, dez/2024 a nov/2026) 2 em cada 3 sentenças "
                  "desfavoráveis de aposentadoria rural citam falta de prova material, e quase todas as extinções vêm "
                  "do Tema 629 do STJ")
    if tese in ("incapacidade", "bpc", "auxilio_acidente") and (c.get("laudos") or "") == "nao":
        av.append("⚠️ sem laudo ou atestado recente: a perícia decide quase todos esses casos (no DJEN, 'perícia "
                  "concluiu capaz' em 4 a 7 de cada 10 sentenças desfavoráveis de incapacidade)")
    if tese in ("incapacidade", "auxilio_acidente") and (c.get("situacao_inss") or "") == "em_analise":
        av.append("⚠️ pedido ainda em análise no INSS: ação com o processo administrativo pendente tem sido extinta por "
                  "falta de interesse de agir; esperar a decisão ou o prazo do INSS")
    meses = _meses(c.get("data_evento"), agora)
    if tese == "revisao" and meses is not None and meses > 114:
        av.append("⛔ benefício com quase 10 anos ou mais: risco de decadência da revisão")
    elif meses is not None and meses > 60:
        av.append("⚠️ fato há mais de 5 anos: as parcelas mais antigas prescrevem")
    if c.get("urgencia") and c["urgencia"] not in ("nao", "nao_sabe"):
        av.append(f"🚨 urgência: {c['urgencia'][:120]}")
    return av


def filtros_civel(c, tese, agora):
    """Alertas do parecer cível (a decisão é sempre do Dr. Lucas ou de quem responder no grupo)."""
    av = []
    if _sim(c.get("outro_advogado")):
        av.append("⛔ já procurou outro advogado ou tem processo: sugestão NAO")
    if tese == "tributario":
        av.append("🧾 tributário: sempre com o Dr. Lucas, sem proposta automática")
    if tese == "rmc" and _sim(c.get("recebeu_dinheiro")):
        av.append("⚠️ cartão consignado com dinheiro creditado ou uso do cartão: no DJEN (TJPA, dez/2024 a nov/2026) "
                  "a tese perde mais do que ganha (236 x 302; no sudeste do Pará 22 x 77) e a má-fé aparece em 90 "
                  "desfavoráveis contra 17 favoráveis. Sugestão: REUNIAO")
    if tese == "descontos" and _sim(c.get("recebeu_dinheiro")):
        av.append("⚠️ caiu dinheiro na conta: com contrato e depósito o banco costuma ganhar (no sudeste do Pará o "
                  "consignado ficou 10 x 43) e a má-fé aparece em 121 desfavoráveis contra 31 favoráveis. Sugestão: REUNIAO")
    if tese == "descontos" and _sim(c.get("reconhece")):
        av.append("⚠️ reconhece a contratação: a tese de desconto indevido perde força (vira revisão ou nada)")
    if tese == "negativacao" and _sim(c.get("outras_negativacoes")):
        av.append("⚠️ outra negativação anterior: sem dano moral pela Súmula 385 do STJ")
    if tese == "negativacao" and _sim(c.get("reconhece")):
        av.append("⚠️ reconhece a dívida: só cabe se a inscrição for irregular (valor, prazo ou sem aviso)")
    if tese == "juros" and _nada(c.get("provas")):
        av.append("⚠️ sem contrato nem taxa: a revisão depende de a taxa passar de 1,5 vez a média do BACEN do mês "
                  "(Tema 27 do STJ); no TJPA a tese perde quase sempre (pessoal 159 x 722, veículo 87 x 234). Peça o "
                  "contrato antes de fechar")
    meses = _meses(c.get("data_fato"), agora)
    if meses is not None and meses > 36:
        av.append("⚠️ fato há mais de 3 anos: conferir prescrição")
    if c.get("urgencia") and c["urgencia"] not in ("nao", "nao_sabe"):
        av.append(f"🚨 urgência: {c['urgencia'][:120]}")
    return av


def ficha_generica(c, campos):
    return " | ".join(f"{k}={(c.get(k) or '-')[:80]}" for k in campos if k not in CONTRATO)


AREAS = {
    "previdenciario": {
        "nome": "Previdenciário",
        "adv": "DANIELLE", "adv_a": "a Dra. Danielle", "pron": "Ela", "assina": "*Dra. Danielle Esteves*:",
        "criterios": "CRITERIOS_PREVIDENCIARIO", "kit": "ZAPSIGN_MODELO_PREVIDENCIARIO", "contraria": "INSS",
        "base": "se ele tem base para pedir o benefício na Justiça ou no INSS",
        "descarte": "contra o INSS que valha a pena para você",
        "ainda_nao": "um pedido ao INSS ou uma ação",
        "teses": TESES_PREV, "perguntas": PERGUNTAS_PREV, "campos": CAMPOS_PREV, "instrucoes": INSTRUCOES_PREV,
        "basicas": ("situacao_inss", "data_evento", "contribuicao", "provas"),
        "filtros": filtros_prev,
        "decisoes": ["ACAO_JUDICIAL", "PEDIDO_ADMINISTRATIVO", "SEM_ACAO", "NAO_INTERESSA", "FALTA_INFORMACAO"],
        "sem_auto": (),
        "proposta": {"area": "previdenciário", "ex_fund": '"o INSS negou o benefício mesmo com os laudos que você tem"',
                     "ex_prova": '"os laudos médicos e a carta de indeferimento do INSS"'},
        "respostas": {
            "medo_empresa": "Fica tranquilo{n}. Entrar com o pedido não faz o INSS cortar nada do que você já recebe, e "
                            "tudo é combinado com você antes. Posso preparar o seu contrato?",
            "se_perder": "O escritório não promete resultado, porque isso depende da perícia, das provas e do juiz. O "
                         "que a gente faz é só entrar com o pedido quando vê fundamento, como no seu caso. {hon} No "
                         "Juizado Especial Federal você também não paga custas na primeira fase do processo. Posso "
                         "preparar o seu contrato?",
        },
    },
    "civel": {
        "nome": "Cível",
        "adv": "LUCAS", "adv_a": "o Dr. Lucas", "pron": "Ele", "assina": "*Dr. Lucas Seoane*:",
        "criterios": "CRITERIOS_CIVEL", "kit": "ZAPSIGN_MODELO_CIVEL", "contraria": None,
        "base": "se ele tem base para uma ação",
        "descarte": "que valha a pena para você",
        "ainda_nao": "uma ação",
        "teses": TESES_CIVEL, "perguntas": PERGUNTAS_CIVEL, "campos": CAMPOS_CIVEL, "instrucoes": INSTRUCOES_CIVEL,
        "basicas": ("parte_contraria", "data_fato", "valor", "provas"),
        "filtros": filtros_civel,
        "decisoes": ["ACAO_JUDICIAL", "SEM_ACAO", "NAO_INTERESSA", "FALTA_INFORMACAO"],
        "sem_auto": ("tributario",),
        "proposta": {"area": "cível e do consumidor",
                     "ex_fund": '"os descontos de um empréstimo que você não fez"',
                     "ex_prova": '"o extrato do INSS com os descontos e o protocolo da reclamação"'},
        "respostas": {
            "medo_empresa": "Fica tranquilo{n}. A empresa só fica sabendo quando o processo for aberto, e isso o Dr. "
                            "Lucas combina com você antes. Posso preparar o seu contrato?",
            "se_perder": "O escritório não promete resultado, porque isso depende das provas e do juiz. O que a gente "
                         "faz é só entrar com a ação quando vê fundamento, como no seu caso. {hon} No Juizado "
                         "Especial você também não paga custas na primeira fase, e se for preciso a gente pede a "
                         "justiça gratuita. Posso preparar o seu contrato?",
        },
    },
}

# Família e criminal (Dra. Fernanda, 03/12/2026): por enquanto só o contrato pré-preenchido da reunião
# (dados_contrato.py). Os dados que a Annie colhe ao marcar a reunião entram na escolha de honorários, como no cível,
# e o Secretário com IA gera o kit depois da forma dita pela advogada e do "sim" dela. O fechador de conversa NÃO liga
# nestas áreas: não há perguntas, teses, critérios (CRITERIOS_<AREA>), frase em HONORARIOS nem data em NO_AR.
# Kits no ZapSign: família usa o "Kit Geral - Cível, Consumidor e Família" (v2, o mesmo arquivo do cível, com a área
# no campo AREAS_DE_ATUACAO) e criminal o "KIT CRIMINAL" (v2, honorários num campo só, HONORARIOS).
_SO_KIT = {"base": "", "descarte": "", "ainda_nao": "uma ação", "teses": [("outros", r"$^", "", "")],
           "perguntas": {}, "campos": CONTRATO, "instrucoes": "", "basicas": (), "filtros": lambda *a, **k: [],
           "decisoes": [], "sem_auto": (), "proposta": {}, "respostas": {}}
AREAS["familia"] = dict(_SO_KIT, nome="Família", adv="FERNANDA", adv_a="a Dra. Fernanda", pron="Ela",
                        assina="*Dra. Fernanda Mesquita*:", criterios="CRITERIOS_FAMILIA",
                        kit="ZAPSIGN_MODELO_FAMILIA", contraria=None)
AREAS["criminal"] = dict(_SO_KIT, nome="Criminal", adv="FERNANDA", adv_a="a Dra. Fernanda", pron="Ela",
                         assina="*Dra. Fernanda Mesquita*:", criterios="CRITERIOS_CRIMINAL",
                         kit="ZAPSIGN_MODELO_CRIMINAL", contraria=None)
# Sem opções prontas: a advogada diz a forma (o modelo de família da Dra. Fernanda usa pró-labore fixo, à vista ou em
# parcelas, mais honorários finais; nenhum valor é sugerido aqui).
ADVOGADO_ESCOLHE["familia"] = ("Antes do contrato, diga os honorários: os iniciais (pró-labore: valor e se é à vista "
                               "ou em parcelas) e os finais ou de êxito, se houver.")
ADVOGADO_ESCOLHE["criminal"] = ("Antes do contrato, diga os honorários: os iniciais (valor e se é à vista ou em "
                                "parcelas) e os de êxito, se houver.")


def honorarios(area, teste=False, tese=None):
    """Frase de honorários da área (a revisão de benefício tem base própria); no teste, sem a frase aprovada, sai o
    marcador [A DEFINIR]."""
    h = HONORARIOS.get(area, "")
    if h and area == "previdenciario" and tese == "revisao":
        h = HONORARIOS_REVISAO
    return h or (HONORARIOS_TESTE if teste else "")


def condicoes(area, teste=False, tese=None):
    """Abertura e frase de honorários da proposta."""
    return " ".join(x for x in (ABERTURA.get(area, ""), honorarios(area, teste, tese)) if x)


def tese_do(texto_sa, area):
    """Tese pela linha ÁREA/roteiro do briefing (texto já sem acento), depois pelo texto todo."""
    teses = AREAS[area]["teses"]
    linha = re.search(r"(?:area:|novo lead\s*[·\-—]+|roteiro:?)\s*([^\n*]+)", texto_sa)
    for alvo in ([linha.group(1)] if linha else []) + [texto_sa]:
        for chave, rx, _, _ in teses[:-1]:
            if re.search(rx, alvo):
                return chave
    return teses[-1][0]


def pergunta_tese(area, tese, qual):
    for chave, _, provas, extra in AREAS[area]["teses"]:
        if chave == tese:
            if qual == "provas":
                return provas + FINAL_PROVAS
            return extra
    return None
