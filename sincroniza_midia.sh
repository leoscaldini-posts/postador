#!/bin/zsh
# Espelha as imagens (jpg) de slides/ no repositório público leoscaldini-posts/midia (GitHub Pages),
# de onde o TikTok busca as fotos. Rodar no Mac depois de gerar slides novos.
set -e
ORIG=${0:A:h}; M=~/postador-ig-midia
rsync -a --include='*/' --include='*.jpg' --exclude='*' "$ORIG/slides" "$M/"
cd "$M"; git add -A
git diff --cached --quiet && { echo "midia: nada novo"; exit 0; }
git commit -qm "Imagens novas $(date +%F)"
T=$(cat ~/postador-ig/.gh_token)
git -c http.extraHeader="Authorization: Basic $(printf 'x-access-token:%s' "$T" | base64)" push -q origin main
echo "midia: enviado"
