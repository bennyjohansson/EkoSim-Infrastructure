#!/usr/bin/env bash
set -euo pipefail
fail() { echo "EkoSim release stopped: $*" >&2; exit 1; }
[[ $# == 4 ]] || fail 'manifest, approval, canonical directory, private Docker config required'
release_dir=$(readlink -f -- "$(dirname -- "$0")/../..")
cd -- "$3"
[[ $PWD == /opt/ekosim && -f .env && ! -L .env ]] || fail 'canonical existing secret file missing'
[[ $4 == "$release_dir/docker-config" && -d $4 && ! -L $4 ]] || fail 'private registry config differs'
export DOCKER_CONFIG="$4"
trap 'rm -rf -- "$DOCKER_CONFIG"' EXIT
exec 9>/var/lock/ekosim-platform-deploy.lock
flock -n 9 || fail 'another EkoSim operation is active'
mapfile -t release < <(python3 "$release_dir/scripts/platform/release_manifest.py" "$1" "$2")
[[ ${#release[@]} == 10 ]] || fail 'invalid manifest'
assert_environment() {
  [[ -f .env && ! -L .env && $(sha256sum .env | cut -d ' ' -f1) == "${release[7]}" ]] || fail 'environment changed'
}
assert_environment
python3 - "$release_dir/platform/sources.json" "${release[1]}" "${release[2]}" <<'PY'
import json,sys
assert json.load(open(sys.argv[1])) == {'engine':sys.argv[2], 'web':sys.argv[3]}, 'component source pins differ'
PY
export EKOSIM_ENGINE_IMAGE="${release[3]}" EKOSIM_API_IMAGE="${release[4]}"
export EKOSIM_FRONTEND_IMAGE="${release[5]}" EKOSIM_POSTGRES_IMAGE="${release[6]}"
compose() { docker compose --project-name ekosim --project-directory "$PWD" --env-file "$PWD/.env" -f "$release_dir/platform/compose.yml" "$@"; }
if [[ ${release[8]} == initial ]]; then
  [[ ! -e current-release.json ]] || fail 'initial activation has an existing release record'
  [[ -z $(docker ps -aq --filter label=com.docker.compose.project=ekosim) ]] || fail 'initial activation found existing containers'
  for name in ekosim-backend ekosim-api ekosim-frontend ekosim-postgres; do
    ! docker container inspect "$name" >/dev/null 2>&1 || fail 'initial activation found a pre-existing name'
  done
  ! docker volume inspect ekosim_postgres_data >/dev/null 2>&1 || fail 'initial activation found a pre-existing database'
  for network in ekosim_private ekosim_gateway; do
    ! docker network inspect "$network" >/dev/null 2>&1 || fail 'initial activation found a pre-existing app network'
  done
  [[ -z $(ss -H -ltn 'sport = :8083') ]] || fail 'initial frontend port is already used'
else
  current=()
  for name in ekosim-backend ekosim-api ekosim-frontend ekosim-postgres; do
    [[ $(docker inspect --format '{{.State.Status}}' "$name") == running ]] || fail 'existing app is not running'
    current+=("$(docker inspect --format '{{.Image}}' "$name")")
  done
  actual=$(IFS=,; echo "${current[*]}")
  [[ $actual == "${release[8]}" ]] || fail 'previous image identities changed'
  [[ $(docker inspect --format '{{range .Mounts}}{{.Name}}{{end}}' ekosim-postgres) == ekosim_postgres_data ]] || fail 'database volume changed'
  [[ -f current-release.json && ! -L current-release.json ]] || fail 'previous release record missing'
  previous_infra=$(python3 -c 'import json; print(json.load(open("current-release.json"))["infra_commit"])')
  [[ $previous_infra =~ ^[a-f0-9]{40}$ ]] || fail 'previous source identity invalid'
  git -c safe.directory="$PWD/repository" -C repository diff --quiet "$previous_infra" "${release[0]}" -- database/schema platform/003_production_seed.sql dockerfiles/platform-postgres.Dockerfile || fail 'database changes require separate review'
fi
neighbor_before=$(python3 "$release_dir/scripts/platform/neighbors.py")
archive_hash=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("archive_sha256", ""))' "$1")
if [[ -n $archive_hash ]]; then
  [[ -f $release_dir/images.tar.gz && ! -L $release_dir/images.tar.gz ]] || fail 'reviewed image archive missing'
  [[ $(sha256sum "$release_dir/images.tar.gz" | cut -d ' ' -f1) == "$archive_hash" ]] || fail 'reviewed image archive changed'
  docker load --input "$release_dir/images.tar.gz" >/dev/null
  mapfile -t image_ids < <(python3 -c 'import json,sys; m=json.load(open(sys.argv[1])); print("\n".join(m[k+"_image_id"] for k in ("engine","api","frontend","postgres")))' "$1")
  [[ ${#image_ids[@]} == 4 ]] || fail 'archive image identities missing'
  export EKOSIM_ENGINE_IMAGE="${image_ids[0]}" EKOSIM_API_IMAGE="${image_ids[1]}"
  export EKOSIM_FRONTEND_IMAGE="${image_ids[2]}" EKOSIM_POSTGRES_IMAGE="${image_ids[3]}"
fi
images=("$EKOSIM_ENGINE_IMAGE" "$EKOSIM_API_IMAGE" "$EKOSIM_FRONTEND_IMAGE" "$EKOSIM_POSTGRES_IMAGE")
components=(engine api frontend postgres)
for index in "${!images[@]}"; do
  image="${images[index]}"
  if [[ -z $archive_hash ]]; then docker pull "$image" >/dev/null; fi
  [[ $(docker image inspect --format '{{.Id}}' "$image") == "$image" || -z $archive_hash ]] || fail 'archive image ID differs'
  [[ $(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$image") == "${release[0]}" ]] || fail 'infrastructure image identity differs'
  [[ $(docker image inspect --format '{{index .Config.Labels "io.ekosim.engine.commit"}}' "$image") == "${release[1]}" ]] || fail 'engine source identity differs'
  [[ $(docker image inspect --format '{{index .Config.Labels "io.ekosim.web.commit"}}' "$image") == "${release[2]}" ]] || fail 'web source identity differs'
  [[ $(docker image inspect --format '{{index .Config.Labels "io.ekosim.component"}}' "$image") == "${components[index]}" ]] || fail 'component image identity differs'
done
compose config --format json | python3 "$release_dir/scripts/platform/verify_config.py" "$1"
assert_environment
compose up -d --no-build --pull never --wait --wait-timeout 300
compose config --format json | python3 "$release_dir/scripts/platform/verify_runtime.py"
curl -fsS --max-time 15 http://127.0.0.1:8083/ready >/dev/null
python3 "$release_dir/scripts/platform/smoke_auth.py" http://127.0.0.1:8083
for attempt in {1..60}; do
  if curl -fsS --max-time 5 http://127.0.0.1:8083/health/simulation >/dev/null; then break; fi
  sleep 2
done
curl -fsS --max-time 15 http://127.0.0.1:8083/health/simulation >/dev/null
[[ $(python3 "$release_dir/scripts/platform/neighbors.py") == "$neighbor_before" ]] || fail 'neighbor state changed'
[[ -z $(docker port ekosim-postgres) && -z $(docker port ekosim-api) && -z $(docker port ekosim-backend) ]] || fail 'private service published'
[[ $(docker port ekosim-frontend) == '80/tcp -> 127.0.0.1:8083' ]] || fail 'frontend is not loopback-only'
assert_environment
install -m 600 -- "$1" /opt/ekosim/current-release.json
echo "EkoSim release verified: ${release[9]}"
