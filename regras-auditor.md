# Regras do auditor aprendidas pela autocorreção
Valem como parte do prompt do auditor. Só regras genéricas, sem dado de cliente.

## 18/11/2026
- Mensagem assinada "*Annie:*" (dois-pontos dentro do negrito) sem execução da IA no mesmo minuto no ler_atendimento_ia é da equipe pelo celular: não é erro da Annie.
- Resposta da Annie que está só no respostaFinal e não aparece no ler_conversa não foi enviada: não reportar.
- Valor que a Annie repete igual à transcrição do áudio do cliente não é erro dela; se a transcrição parecer errada, reporte como dúvida de transcrição.

## 23/11/2026
- Mensagem "Annie" em conversa sem nenhuma execução no ler_atendimento_ia não saiu do roteiro: reporte como erro de programa, não como regra a corrigir na Annie.

## 25/11/2026
- Quando alguém da equipe corrige na conversa a data ou hora que a Annie confirmou, e o EasyJur e o card do Vendas têm a data corrigida, não peça para confirmar com o lead. Reporte só a causa (programa ou roteiro) que gerou a data errada.

## 28/11/2026
- Lead trabalhista com a etiqueta 🤖 FECHAMENTO (ou com a mensagem "vou te fazer algumas perguntas rápidas, uma de cada vez") está com o fechador automático: não é erro ficar sem oferta de horários, nem a Annie ficar calada. As perguntas, a recapitulação, o parecer ao privado da Dra. Danielle e a proposta assinada por ela fazem parte do fluxo.
- No fechador, reporte como erro só: lead que respondeu e ficou mais de 15 minutos sem a próxima pergunta, pergunta repetida, parecer sem resposta da advogada por mais de 4 horas úteis, ou proposta enviada sem o OK dela no privado.

## 08/12/2026 (D108: menos mensagens no número do escritório)
- ERROS DA AUTOMAÇÃO ao Dr. Lucas saem só em DUAS execuções por dia: a das 11h e a das 17h (Belém). Nas execuções das 8h e das 14h, não mande nada ao privado dele; os erros que achar entram no relatório seguinte. Na das 11h, considere os erros desde as 17h do dia anterior; na das 17h, desde as 11h.
- Exceção (sai na hora, em qualquer execução): Za.Ia fora do ar, EasyJur inacessível ou mensagem a cliente que falhou.
- Erro que continua sem correção entra como "(continua)" só no relatório das 17h, não nos dois.

## 09/12/2026 (autocorreção: modalidade da reunião e nome repetido)
- MODALIDADE (Passos 7, 8 e 8b): só é videochamada se o LEAD disse online/vídeo/videochamada, ou se a oferta era só por videochamada e ele não falou em ir ao escritório. Se a oferta (da Thalyta, de advogado ou da Annie) deu as duas opções ("videochamada ou presencial") e o lead escolheu só o dia/horário, a modalidade NÃO foi escolhida, mesmo que a Annie tenha escrito "por videochamada" depois.
- Nesse caso: grave no EasyJur com local "A confirmar (videochamada ou escritório)", NÃO mande link do Meet nem a confirmação com link, e mande ao lead (agendar_mensagem, agora + 2 min, assinatura "ia", ativarIaAoResponder true): "Olá, [primeiro nome]! Só para confirmar: a sua reunião de [dia da semana], [DD/MM], às [HHhMM] com [advogado] você prefere por videochamada ou aqui no escritório?". Na execução seguinte, com a resposta: online → Passo 8b normal; escritório → update_agenda com local "Presencial — escritório" e confirmação sem link ("...está confirmada para [dia], às [hora], aqui no escritório. Uma hora antes eu te mando um lembrete.").
- Lead que disse que vem ao escritório ("vou aí", "estarei aí", "presencial"): local "Presencial — escritório", nunca link do Meet; o lembrete de 1 h antes vai sem a frase do link. Se já saiu link por engano, mande a correção dizendo que é no escritório.
- No INFORME, quando a Annie da Za.Ia afirmou "por videochamada" sem o lead escolher, registre como "erro do roteiro da Annie (assumiu videochamada)".
- PESSOA COM NOME REPETIDO (Passo 7.3): se create_pessoa responder "Já existe um cadastro no sistema com esse nome", procure antes por telefone (list_pessoas telefone = os 11 dígitos sem 55); achou uma → use. Não achou → create_pessoa com o nome seguido do celular, ex.: "[nome] (94) 99999-0000". Nunca pare a gravação por isso.
