#!/bin/bash
# Instala no VPS as cópias de plantao.sh e rotina.sh e as linhas do cron (plantão + rotinas), sem mexer nas
# outras linhas do crontab (runner do robô do EasyJur). Rodar de dentro do clone: bash vps/instalar_cron.sh
set -e
BASE=/home/escritorio/despachante
cd "$(dirname "$0")"
cp plantao.sh "$BASE/plantao.sh"; cp rotina.sh "$BASE/rotina.sh"; chmod 700 "$BASE/plantao.sh" "$BASE/rotina.sh"
{
  crontab -l 2>/dev/null | grep -v "despachante/plantao.sh\|despachante/rotina.sh\|^# Rotinas do despachante\|^# .*(.*Belém\|^# Funil da semana\|^# Parcelas do mês\|^# Painel de Gestão\|^# Story do dia\|^# Cópia da Za.Ia\|^# Contatos da Za.Ia\|^# Plantão do despachante" || true
  echo "# Plantão do despachante (rodada a cada 60 s; o flock garante um só)"
  echo "@reboot sleep 45; $BASE/plantao.sh"
  echo "*/5 * * * * $BASE/plantao.sh"
  cat crontab-rotinas.txt
} | crontab -
crontab -l | grep -c "despachante/" | sed 's/^/linhas do despachante no cron: /'
