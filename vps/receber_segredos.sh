#!/bin/bash
# Busca os segredos cifrados do ramo segredos-vps, decifra com a chave privada do VPS, grava em segredos.json
# (chmod 600) e apaga o ramo. Mostra so os nomes, nunca os valores. (28/11/2026)
# O VPS nao busca sozinho: depois do workflow "Segredos para o VPS", rodar este script pelo SSH. O plantao so
# le os segredos novos quando recomeca (codigo novo no main ou a cada 6 h).
set -e
BASE=/home/escritorio/despachante
C=$BASE/chaves
umask 077
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
export GIT_SSH_COMMAND="ssh -i $C/deploy_ed25519 -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=$C/known_hosts"
URL=git@github.com:estevesadvocaciapbs-rgb/despachante-funil.git
git clone -q --depth 1 --branch segredos-vps "$URL" "$T/r"
openssl pkeyutl -decrypt -inkey "$C/segredos_rsa.pem" -pkeyopt rsa_padding_mode:oaep -pkeyopt rsa_oaep_md:sha256 -in "$T/r/chave.enc" -out "$T/k"
openssl enc -d -aes-256-cbc -pbkdf2 -pass "file:$T/k" -in "$T/r/segredos.enc" | "$BASE/venv/bin/python" "$BASE/repo/vps/gravar_segredos.py"
git -C "$T/r" push -q origin --delete segredos-vps
echo "ramo segredos-vps apagado"
