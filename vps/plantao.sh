#!/bin/bash
# Plantão do despachante no VPS (28/11/2026). O cron chama a cada 5 min e no boot; o flock garante um só.
# Instalado em /home/escritorio/despachante/plantao.sh (cópia deste arquivo, fora do clone, para o git não
# trocar o script com ele rodando). Os segredos ficam em segredos.json (chmod 600), nunca no repositório.
BASE=/home/escritorio/despachante
exec 9>"$BASE/plantao.trava"
flock -n 9 || exit 0
[ -f "$BASE/segredos.json" ] || exit 0   # sem os segredos ainda, não sobe
mkdir -p "$BASE/logs"
export GITHUB_REPOSITORY=estevesadvocaciapbs-rgb/despachante-funil PLANTAO_LOCAL=vps PYTHONUNBUFFERED=1
export RAMO_GIT_CHAVE=$BASE/chaves/deploy_ed25519   # chave de implantação: ramos sinal e plantao pelo git
cd "$BASE/repo" || exit 1
while true; do
  LOG="$BASE/logs/plantao-$(date +%F).log"
  # código sempre igual ao main, como no checkout do GitHub (arquivos de fora do git também saem)
  if git fetch -q origin main && git reset -q --hard FETCH_HEAD && git clean -fdq; then :; else
    echo "$(date -Is) git falhou, sigo com o código que já está aqui" >> "$LOG"
  fi
  "$BASE/venv/bin/python" vps/com_segredos.py despachante.py --vigia >> "$LOG" 2>&1
  find "$BASE/logs" -name 'plantao-*.log' -mtime +30 -delete
  sleep 5
done
