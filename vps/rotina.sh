#!/bin/bash
# Rotinas agendadas do despachante no VPS (28/11/2026): conversas do dia, funil semanal, recebimentos, painel do
# EasyJur e story do dia. O cron chama "rotina.sh NOME script.py [argumentos]" nos mesmos horários (UTC) dos
# workflows do GitHub, que ficaram de reserva (só rodam se o VPS estiver sem ponto há 10 min).
# Instalado em /home/escritorio/despachante/rotina.sh (cópia deste arquivo, fora do clone).
BASE=/home/escritorio/despachante
NOME=$1; shift
[ -n "$NOME" ] && [ -f "$BASE/segredos.json" ] || exit 0
mkdir -p "$BASE/logs"
LOG="$BASE/logs/rotinas-$(date +%F).log"
exec 8>"$BASE/rotina-$NOME.trava"
flock -n 8 || { echo "$(date -Is) [$NOME] a anterior ainda roda, pulo" >> "$LOG"; exit 0; }
REPO=$BASE/rotinas-repo
(
  flock 7   # um git por vez, mesmo com duas rotinas no mesmo minuto
  [ -d "$REPO/.git" ] || git clone -q https://github.com/estevesadvocaciapbs-rgb/despachante-funil.git "$REPO"
  cd "$REPO" && git fetch -q origin main && git reset -q --hard FETCH_HEAD && git clean -fdq
) 7>"$BASE/rotinas-git.trava" || echo "$(date -Is) [$NOME] git falhou, sigo com o código que já está aqui" >> "$LOG"
cd "$REPO" || exit 1
export GITHUB_REPOSITORY=estevesadvocaciapbs-rgb/despachante-funil PLANTAO_LOCAL=vps PYTHONUNBUFFERED=1
echo "$(date -Is) [$NOME] início" >> "$LOG"
timeout 30m "$BASE/venv/bin/python" vps/com_segredos.py "$@" 2>&1 | sed -u "s/^/[$NOME] /" >> "$LOG"
echo "$(date -Is) [$NOME] fim (código ${PIPESTATUS[0]})" >> "$LOG"
find "$BASE/logs" -name 'rotinas-*.log' -mtime +30 -delete
