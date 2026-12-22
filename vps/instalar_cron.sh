#!/bin/bash
# Instala no VPS as cópias de plantao.sh e rotina.sh e as linhas do cron (plantão + rotinas), sem mexer nas
# linhas de outros sistemas. Desde 03/12/2026 o robô do EasyJur (plantão e vigia do runner) também está em
# crontab-rotinas.txt, que é a lista completa: linha posta à mão com crontab -e some aqui. Rodar de dentro do clone: bash vps/instalar_cron.sh
set -e
BASE=/home/escritorio/despachante
cd "$(dirname "$0")"
cp plantao.sh "$BASE/plantao.sh"; cp rotina.sh "$BASE/rotina.sh"; chmod 700 "$BASE/plantao.sh" "$BASE/rotina.sh"
{
  crontab -l 2>/dev/null | grep -v "despachante/plantao.sh\|despachante/rotina.sh\|^# Rotinas do despachante\|^# .*(.*Belém\|^# Funil da semana\|^# Parcelas do mês\|^# Painel de Gestão\|^# Story do dia\|^# Cópia da Za.Ia\|^# Contatos da Za.Ia\|^# Plantão do despachante\|robo/plantao.sh\|actions-runner/vigia.sh\|^# Robô do EasyJur\|^# Radar da reforma" || true
  echo "# Plantão do despachante (rodada a cada 60 s; o flock garante um só)"
  echo "@reboot sleep 45; $BASE/plantao.sh"
  echo "*/5 * * * * $BASE/plantao.sh"
  cat crontab-rotinas.txt
} | crontab -
crontab -l | grep -c "despachante/" | sed 's/^/linhas do despachante no cron: /'
crontab -l | grep -c "robo/plantao.sh\|actions-runner/vigia.sh" | sed 's/^/linhas do robô no cron: /'
