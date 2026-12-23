"""Recebe os segredos em JSON pela entrada (decifrados do envio do GitHub) e junta ao segredos.json do VPS.
Campo vazio mantém o valor que já estava. Só os NOMES aparecem na saída, nunca os valores."""
import json
import os
import sys

ARQUIVO = os.path.expanduser("~/despachante/segredos.json")
ESPERADOS = ["ZAIA_TOKEN", "EASYJUR_TOKEN", "ANTHROPIC_API_KEY", "CRITERIOS_TRIAGEM", "TELEFONES_EQUIPE",
             "GOOGLE_AGENDA_URL", "GOOGLE_AGENDA_CHAVE", "GOOGLE_GMAIL_URL",
             "GOOGLE_PLANILHA_URL", "GOOGLE_PLANILHA_CHAVE", "SUPABASE_URL", "SUPABASE_CHAVE_SERVICO", "ZAPSIGN_TOKEN",
             "GEMINI_API_KEY", "CPF_HMAC_CHAVE", "ROBO_DISPARO_TOKEN",
             "CRITERIOS_PREVIDENCIARIO", "CRITERIOS_CIVEL", "ZAPSIGN_MODELO_PREVIDENCIARIO", "ZAPSIGN_MODELO_CIVEL",
             "ZAPSIGN_MODELO_FAMILIA", "AGENDA_GOOGLE_EMAILS", "TRELLO_CHAVE", "TRELLO_TOKEN"]

novos = {k: v.strip() for k, v in json.load(sys.stdin).items() if k in ESPERADOS and v and v.strip()}
atual = {}
if os.path.exists(ARQUIVO):
    with open(ARQUIVO, encoding="utf-8") as f:
        atual = json.load(f)
atual.update(novos)
os.makedirs(os.path.dirname(ARQUIVO), exist_ok=True)
tmp = ARQUIVO + ".tmp"
fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w", encoding="utf-8") as f:
    json.dump(atual, f, ensure_ascii=False)
os.replace(tmp, ARQUIVO)
os.chmod(ARQUIVO, 0o600)
print("gravados agora: " + (", ".join(sorted(novos)) or "nenhum"))
faltam = [k for k in ESPERADOS if not atual.get(k)]
print("faltam: " + (", ".join(faltam) or "nenhum"))
