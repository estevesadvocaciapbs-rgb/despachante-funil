"""Story do dia (pedido do Dr. Lucas em 27/11/2026): ideia pronta de story leve no WhatsApp dele.

Ele quer postar mais nos Stories, de forma leve e pessoal, e nunca sabe o que gravar na hora. O despachante manda
uma ideia por horário: dias úteis 7h30, 14h e 19h; sábado e domingo 9h e 19h (Belém). Cada ideia traz o que
gravar, o texto na tela e o sticker. Sem IA: o banco de ideias é fixo e roda por data (a mesma ideia só volta
depois de passar pelas outras). Repositório PÚBLICO: aqui não entra dado de cliente.

Rodar: python story_do_dia.py [--simular] [--periodo manha|tarde|noite]
"""
import os
import sys
from datetime import date, datetime, timedelta, timezone

BRT = timezone(timedelta(hours=-3))
LUCAS_TEL = "5524992432455"

# (o que gravar, texto na tela, sticker)
MANHA = [
    ("Foto da xícara de café na mesa.", "Primeiro café do dia. E o seu?", "Enquete: Já tomei / Nem tomei ainda"),
    ("Vídeo de 10 s da rua a caminho do escritório (com o carro parado ou a pé).", "Bom dia, Volta Redonda",
     "Localização"),
    ("Selfie de 15 s dizendo em uma frase o que vem pela frente hoje.", "Bora",
     "Emoji deslizante: Nível de animação para hoje"),
    ("Foto do céu agora.", "Hoje o dia vai ser de quê?", "Enquete: Sol forte / Chuva"),
    ("Celular na mesa tocando a música que você ouviu vindo para cá.", "Trilha de hoje",
     "Música + caixinha: Manda a sua"),
    ("Foto do livro que você está lendo, em cima da mesa.", "Lendo agora", "Caixinha: Me indica um livro"),
    ("Timelapse de 10 s arrumando a mesa antes de começar.", "Começando", "Enquete: Mesa arrumada / Caos criativo"),
    ("Foto do café da manhã ou da padaria.", "Café da manhã de hoje", "Enquete: Tapioca / Pão na chapa"),
    ("Selfie andando até a sala, falando bom dia como quem fala com um amigo.", "Bom dia",
     "Caixinha: Como começou o seu dia?"),
    ("Foto do treino ou da caminhada, se teve.", "Antes do trabalho", "Enquete: Treina de manhã / À noite"),
    ("Foto da lista de 3 coisas do dia escrita à mão (sem nome de cliente).", "As 3 de hoje",
     "Caixinha: Qual a sua prioridade de hoje?"),
    ("Vídeo de 10 s no treino (o exercício, o tênis ou o relógio com o tempo).", "Treino antes do expediente",
     "Enquete: Treinou hoje? Sim / Amanhã eu vou"),
    ("Sequência de 3 stories: o treino, o banho de suor e você já pronto para o trabalho, em selfie contando por "
     "que treina cedo.", "Por que eu treino de manhã", "Caixinha: O que te faz levantar cedo?"),
    ("Foto do café da manhã com a família ou de quem acordou com você (só se ficar à vontade; criança de costas "
     "ou sem rosto).", "Antes de sair de casa", "Emoji deslizante: Nível de saudade até a noite"),
    # personalizadas (01/12/2026): treino, nutrição, livros, Volta Redonda
    ("Foto do pré-treino ou do café da manhã montado (ovos, fruta, café), sem marca de suplemento em destaque.",
     "Combustível de hoje", "Enquete: Treina em jejum / Come antes"),
    ("Vídeo de 10 s da série mais pesada do treino de hoje.", "A série que eu menos gosto",
     "Caixinha: Qual exercício você odeia?"),
    ("Foto da página do livro com uma frase curta sublinhada.", "10 páginas antes do celular",
     "Caixinha: Que livro mudou a sua cabeça?"),
    ("Selfie de 15 s contando que livro não paga imposto, porque a Constituição protege, e perguntando se a pessoa sabia.",
     "Livro não paga imposto", "Quiz: Sabia / Não sabia"),
    ("Vídeo de 10 s do caminho com o Rio Paraíba do Sul ou a paisagem da cidade.", "Volta Redonda acordando",
     "Localização"),
]
TARDE = [
    ("Foto do prato do almoço.", "Almoço de hoje", "Enquete: Marmita / Restaurante"),
    ("Foto da tela com o assunto que você está estudando, desfocada (nenhum nome ou processo legível).",
     "Adivinha o que estou estudando", "Quiz: Imposto de Renda / Reforma tributária / MEI"),
    ("Celular apoiado gravando timelapse de 1 hora de trabalho.", "Modo foco", "Emoji deslizante: Nível de foco"),
    ("Selfie de 15 s contando uma coisa que você aprendeu hoje (de trabalho ou não).", "Coisa que aprendi hoje",
     "Caixinha: E você, aprendeu o quê?"),
    ("Foto do café ou do lanche da tarde.", "Pausa das 15h", "Enquete: Café / Açaí"),
    ("Foto da janela ou da vista de onde você está.", "Vista de quem está trabalhando",
     "Enquete: Trabalha em casa / Fora"),
    ("Foto do caderno com anotações à mão (sem nome de cliente).", "Ainda anoto tudo no papel",
     "Enquete: Papel / Celular"),
    ("Selfie com uma pergunta rápida.", "Pix ou dinheiro?", "Enquete: Pix / Dinheiro"),
    ("Foto da pilha de livros ou do material da tarde.", "Material de hoje",
     "Emoji deslizante: Peso da leitura de hoje"),
    ("Selfie com cara de quem pensa.", "Mito ou verdade? Advogado só trabalha de terno",
     "Quiz: Mito / Verdade"),
    ("Foto da sala vazia antes de uma reunião (sem pessoas e sem papéis à vista).", "Preparando a próxima conversa",
     "Emoji deslizante: Cafés até agora"),
    # personalizadas (01/12/2026): marmita, franquia, IA, imposto do dia a dia
    ("Foto da marmita do dia, com os potes da semana se tiver.", "Marmita de quem treina",
     "Enquete: Faz marmita / Come na rua"),
    ("Selfie de 15 s depois de uma chamada com a equipe da franquia de Maceió (sem telas nem números).",
     "Reunião com Maceió", "Caixinha: Você toca mais de um negócio?"),
    ("Tela do computador com um robô ou automação rodando (só a parte técnica, nada de cliente).",
     "Meu estagiário que não dorme", "Enquete: Usa IA no trabalho? Sim / Ainda não"),
    ("Selfie de 15 s respondendo em uma frase o que é mais difícil, ser dono de franquia ou advogado.",
     "Dos dois lados do balcão", "Enquete: Ser dono / Ser funcionário"),
    ("Foto de uma guia de imposto qualquer em cima da mesa, desfocada (sem nome nem valor legível).",
     "Adivinha que imposto é esse", "Quiz: ITBI / IPTU / IPVA"),
    ("Foto do lanche da tarde pensado na dieta.", "Lanche que cabe na dieta", "Caixinha: Me manda o seu"),
]
NOITE = [
    ("Vídeo de 5 s apagando a luz ou fechando a porta do escritório.", "Encerrado por hoje",
     "Enquete: Já encerrei / Ainda não"),
    ("Foto do jantar.", "Janta de hoje", "Caixinha: Sugestão de janta para amanhã?"),
    ("Foto da TV com a série ou o filme da noite.", "Assistindo agora", "Enquete: Já vi / Não conheço"),
    ("Selfie resumindo o dia em 3 palavras.", "Meu dia em 3 palavras", "Caixinha: E o seu?"),
    ("Responda em selfie 1 ou 2 perguntas que chegaram na caixinha (se chegou alguma).", "Vocês perguntaram",
     "Caixinha nova: Pergunta qualquer coisa"),
    ("Foto do céu no fim da tarde.", "Fim de dia em Volta Redonda", "Localização"),
    ("Foto do livro de cabeceira.", "Leitura da noite", "Caixinha: O que você está lendo?"),
    ("Foto ou vídeo curto do treino da noite, se teve.", "Treino feito", "Emoji deslizante: Cansaço"),
    ("Celular tocando a música do fim do dia.", "Para fechar o dia", "Música"),
    ("Selfie com uma pergunta leve.", "Você é de dormir cedo ou tarde?", "Enquete: Cedo / Tarde"),
    ("Selfie de 10 s contando uma coisa boa que aconteceu hoje.", "A melhor parte de hoje",
     "Caixinha: E a sua?"),
    ("Chegando em casa: vídeo de 5 s abrindo a porta ou do pet vindo receber.", "A melhor hora do dia",
     "Emoji deslizante: Saudade de casa"),
    ("Foto do jantar em família ou da mesa posta (sem rosto de criança).", "Jantar com quem importa",
     "Caixinha: Qual o prato preferido aí na sua casa?"),
    ("Sequência de 3 stories: o que deu certo hoje, o que deu errado e o que você leva para amanhã, em selfie.",
     "O dia de verdade", "Caixinha: Como foi o seu?"),
    ("Vídeo de 10 s do treino da noite e selfie de 10 s dizendo como encaixa o treino na rotina de trabalho.",
     "Treino depois do expediente", "Enquete: Treina de manhã / À noite"),
    # personalizadas (01/12/2026): leitura, pós-treino, jantar, gestão, IA
    ("Foto do livro da semana com o marcador na página em que você parou.", "Onde eu parei",
     "Emoji deslizante: Vontade de ler mais um capítulo"),
    ("Selfie pós-treino de 10 s dizendo qual foi o treino.", "Treino pago", "Enquete: Peito / Perna"),
    ("Foto do prato do jantar montado na dieta.", "Jantar dentro do plano", "Enquete: Conta macros / Come no olho"),
    ("Selfie de 15 s contando uma lição de gestão que a franquia te ensinou e que serve para o escritório.",
     "O que a franquia me ensinou", "Caixinha: Qual a lição do seu negócio?"),
    ("Selfie de 10 s contando uma coisa que a IA fez por você hoje.", "Hoje a IA fez por mim",
     "Caixinha: E por você?"),
]
FIM_DE_SEMANA = [
    ("Foto do café da manhã de sábado ou domingo, sem pressa.", "Sem despertador hoje",
     "Enquete: Acordou cedo / Dormiu até tarde"),
    ("Vídeo de 10 s do passeio, da feira ou do lugar onde você está.", "Fim de semana", "Localização"),
    ("Foto da comida que você está fazendo ou vai comer.", "Cozinhando hoje", "Caixinha: Me passa uma receita"),
    ("Selfie sem terno, roupa de fim de semana.", "Versão sábado", "Emoji deslizante: Nível de descanso"),
    ("Foto do jogo, do esporte ou do que você está vendo.", "Hoje é dia de", "Enquete: Assiste / Pratica"),
    ("Foto da rede, do sofá ou do lugar preferido da casa.", "Modo descanso", "Enquete: Descansar / Sair"),
    ("Selfie com uma pergunta leve.", "O que você mais gosta de fazer no fim de semana?", "Caixinha"),
    ("Vídeo de 10 s do treino de fim de semana (corrida, academia, bola, bicicleta).", "Sábado também tem treino",
     "Enquete: Treina no fim de semana? Sim / Descanso"),
    ("Foto ou vídeo curto de um momento com a família: almoço, passeio, brincadeira (criança de costas ou sem "
     "rosto, se preferir).", "Fim de semana é deles", "Caixinha: O que vocês fazem juntos no domingo?"),
    ("Sequência de 3 stories: o lugar em que você está, quem está com você (do jeito que ficar à vontade) e uma "
     "selfie dizendo por que esse momento importa.", "O que me recarrega", "Caixinha: E o que te recarrega?"),
    # personalizadas (01/12/2026)
    ("Foto da preparação das marmitas da semana.", "Domingo de marmita", "Enquete: Prepara no domingo / Dia a dia"),
    ("Foto da pilha de livros do mês ou da livraria.", "Livros do mês", "Caixinha: Me indica o próximo"),
    ("Vídeo de 10 s de um lugar de Volta Redonda ou da região que você gosta.", "Um lugar que eu gosto aqui",
     "Caixinha: Qual o seu lugar preferido na cidade?"),
    ("Foto de casa ou de prédio em construção visto no passeio (sem endereço).", "Quem compra imóvel paga ITBI",
     "Quiz: Sabe o que é ITBI? Sei / Não sei"),
]
DATAS = {  # (mês, dia) -> ideia da noite no lugar da rotação
    (12, 24): ("Foto da mesa da ceia ou da decoração.", "Feliz Natal", "Emoji deslizante: Fome"),
    (12, 25): ("Foto do almoço de Natal.", "Natal em família", "Caixinha: O que teve aí?"),
    (12, 31): ("Selfie contando uma coisa boa de 2026.", "O melhor do ano", "Caixinha: E o seu?"),
    (1, 1): ("Foto do céu do primeiro dia do ano.", "Começando 2027", "Caixinha: Uma meta para este ano"),
}
TITULO = {"manha": "da manhã", "tarde": "da tarde", "noite": "da noite"}


def _log(msg):
    print(f"[story-do-dia] {msg}", flush=True)


def periodo(local):
    if local.hour < 11:
        return "manha"
    return "tarde" if local.hour < 17 else "noite"


def ideia(dia, per):
    fds = dia.weekday() >= 5
    if per == "noite" and (dia.month, dia.day) in DATAS:
        return DATAS[(dia.month, dia.day)]
    if fds and per == "manha":
        banco = FIM_DE_SEMANA
    else:
        banco = {"manha": MANHA, "tarde": TARDE, "noite": NOITE}[per]
    return banco[dia.toordinal() % len(banco)]


def texto(dia, per):
    gravar, tela, sticker = ideia(dia, per)
    return (f"📱 *Story {TITULO[per]}*\n"
            f"Grave: {gravar}\n"
            f"Texto na tela: {tela}\n"
            f"Sticker: {sticker}\n\n"
            "Celular na mão, sem arte e sem edição. Se não der agora, pule.")


def texto_do_dia(dia):
    """D108 (08/12): uma mensagem só, de manhã, com as ideias de manhã, tarde e noite (antes eram 3 mensagens)."""
    blocos = []
    for per in ("manha", "tarde", "noite"):
        gravar, tela, sticker = ideia(dia, per)
        blocos.append(f"*{TITULO[per].capitalize()}*\nGrave: {gravar}\nTexto na tela: {tela}\nSticker: {sticker}")
    return ("📱 *Stories de hoje*\n\n" + "\n\n".join(blocos)
            + "\n\nCelular na mão, sem arte e sem edição. O que não der, pule.")


def main(argv):
    agora = datetime.now(timezone.utc).astimezone(BRT)
    if "--periodo" in argv:
        msg = texto(agora.date(), argv[argv.index("--periodo") + 1])
    elif periodo(agora) != "manha":
        _log("D108: a ideia da tarde e da noite já foi na mensagem da manhã; nada enviado")
        return
    else:
        msg = texto_do_dia(agora.date())
    per = "dia"
    if "--simular" in argv:
        print(msg)
        return
    import despachante
    from funil_semanal import _z
    zaia = despachante.MCP(despachante.ZAIA_URL, os.environ.get("ZAIA_TOKEN"), "Za.Ia")
    _z(zaia, "enviar_mensagem", assinatura="ia", numero=LUCAS_TEL, texto=msg)
    _log(f"enviada a ideia {per} de {agora:%d/%m}")


if __name__ == "__main__":
    main(sys.argv[1:])
