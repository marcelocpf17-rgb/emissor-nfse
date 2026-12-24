#!/usr/bin/env bash
# Faz uma cópia do disco do site e prova que ela restaura (ver workflows/copia-seguranca.yml).
set -euo pipefail

FLY_APP=$(grep '^app' fly.toml | cut -d'"' -f2)
export FLY_APP
REGIAO=$(grep '^primary_region' fly.toml | cut -d'"' -f2)
MAQ_TESTE="" VOL_TESTE=""

limpar() {
  # só o que este teste criou, pelo ID
  if [ -n "$MAQ_TESTE" ]; then flyctl machine destroy "$MAQ_TESTE" --force || echo "::error::Apague a máquina $MAQ_TESTE"; fi
  if [ -n "$VOL_TESTE" ]; then
    for _ in 1 2 3 4 5 6; do
      if flyctl volumes destroy "$VOL_TESTE" --yes; then return; fi
      sleep 5
    done
    echo "::error::Apague o disco de teste $VOL_TESTE"
  fi
}
trap limpar EXIT

executar() {   # roda um comando na máquina; o flyctl sai com 0 mesmo quando o comando falha
  local r
  r=$(flyctl machine exec "$1" "$2" --timeout 60 --json)
  jq -r '(.stdout // "") + (.stderr // "")' <<<"$r"
  [ "$(jq -r '.exit_code // 0' <<<"$r")" = 0 ]
}

VOLUMES=$(flyctl volumes list --json | jq -r '.[] | select(.name == "dados") | .id')
[ "$(wc -w <<<"$VOLUMES")" = 1 ] || { echo "::error::Esperava um disco 'dados' e achei: $VOLUMES"; exit 1; }
VOL=$VOLUMES
MAQUINA=$(flyctl machine list --json | jq -r --arg v "$VOL" '.[] | select(any(.config.mounts[]?; .volume == $v)) | .id')
IMAGEM=$(flyctl machine list --json | jq -r --arg m "$MAQUINA" '.[] | select(.id == $m) | .config.image')

echo "== Cópias do disco que já existiam"
flyctl volumes snapshots list "$VOL"

echo "== Guardar por 30 dias"
flyctl volumes update "$VOL" --snapshot-retention 30 --scheduled-snapshots=true

echo "== Banco do site agora"
curl -fsS --retry 5 --retry-all-errors "https://$FLY_APP.fly.dev/api/sistema" >/dev/null   # acorda a máquina
executar "$MAQUINA" "sh -c 'cd /app/backend && python -m app.copia_seguranca'"

echo "== Nova cópia do disco"
ANTES=$(flyctl volumes snapshots list "$VOL" --json | jq -c '[.[]?.id]')
flyctl volumes snapshots create "$VOL"
COPIA=""
for _ in $(seq 60); do
  COPIA=$(flyctl volumes snapshots list "$VOL" --json |
    jq -r --argjson antes "$ANTES" 'map(select(.status == "created" and (.id as $i | $antes | index($i) | not))) | last | .id // ""')
  [ -n "$COPIA" ] && break
  sleep 10
done
[ -n "$COPIA" ] || { echo "::error::A cópia do disco não ficou pronta em 10 minutos"; exit 1; }

echo "== Restaurar num disco temporário"
TAMANHO=$(flyctl volumes list --json | jq -r --arg v "$VOL" '.[] | select(.id == $v) | .size_gb')
# Direto na API da Fly: o flyctl recusa regiões em encerramento (como gru, desde 12/2026) antes de perguntar ao
# servidor. A região é sempre a do site, para os dados não saírem do Brasil.
case "$FLY_API_TOKEN" in FlyV1*) AUT="$FLY_API_TOKEN" ;; *) AUT="Bearer $FLY_API_TOKEN" ;; esac
RESPOSTA=$(jq -n --arg copia "$COPIA" --arg regiao "$REGIAO" --argjson gb "$TAMANHO" \
    '{name: "teste_restauracao", region: $regiao, size_gb: $gb, snapshot_id: $copia, encrypted: true, auto_backup_enabled: false}' |
  curl -sS -X POST "https://api.machines.dev/v1/apps/$FLY_APP/volumes" -H @<(printf 'Authorization: %s\n' "$AUT") \
    -H "Content-Type: application/json" --data-binary @-)
VOL_TESTE=$(jq -r '.id // ""' <<<"$RESPOSTA")
[ -n "$VOL_TESTE" ] || { echo "::error::A Fly não criou o disco de teste: $RESPOSTA"; exit 1; }
[ "$(jq -r .region <<<"$RESPOSTA")" = "$REGIAO" ] || { echo "::error::O disco de teste saiu em outra região"; exit 1; }
NOME="teste-restauracao-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
flyctl machine run "$IMAGEM" sleep 900 --name "$NOME" --region "$REGIAO" --volume "$VOL_TESTE:/data" \
  --vm-size shared-cpu-1x --vm-memory 512 --restart no --autostart=false --skip-dns-registration || CRIOU=nao
MAQ_TESTE=$(flyctl machine list --json | jq -r --arg n "$NOME" '.[] | select(.name == $n) | .id')
[ -n "$MAQ_TESTE" ] && [ "${CRIOU:-sim}" = sim ] || { echo "::error::A máquina de teste não subiu"; exit 1; }

echo "== Banco restaurado (os números devem ser os mesmos do site)"
executar "$MAQ_TESTE" "sh -c 'cd /app/backend && python -m app.copia_seguranca --conferir /data/emissor.db'"
echo "::notice::A cópia do disco foi restaurada e o banco está íntegro."
