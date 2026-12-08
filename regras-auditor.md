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
