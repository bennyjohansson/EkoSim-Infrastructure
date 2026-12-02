#!/usr/bin/env bash
# Detached, deduplicated EkoSim release execution; token arrives only on stdin.
set -euo pipefail
umask 077
mode=${1:-}; shift || true
root=${EKOSIM_RELEASE_ROOT:-/var/lib/ekosim-platform-releases}
fail() { echo "EkoSim worker stopped: $*" >&2; exit 1; }
write_state() { printf '%s\n' "$2" > "$1.tmp.$$"; mv -f -- "$1.tmp.$$" "$1"; }
content_hash() {
  local stage=$1 path mode
  while IFS= read -r -d '' path; do
    [[ -f $path || -d $path ]] && [[ ! -L $path ]] || fail 'input contains a symlink or special file'
    [[ $(stat -c %u "$path") == "$(id -u)" ]] || fail 'protected input owner changed'
    mode=$(stat -c %a "$path")
    (( (8#$mode & 0022) == 0 )) || fail 'protected input is writable by another user'
  done < <(find "$stage/platform" "$stage/scripts/platform" -print0)
  (cd "$stage"; find platform scripts/platform -type f -print0 | sort -z | xargs -0 sha256sum) | sha256sum | cut -d ' ' -f1
}
worker_alive() {
  local pid started state actual
  pid=$(cat "$stage/worker.pid" 2>/dev/null || true)
  started=$(cat "$stage/worker.started" 2>/dev/null || true)
  [[ $pid =~ ^[0-9]+$ && -n $started ]] || return 1
  kill -0 "$pid" 2>/dev/null || return 1
  read -r state actual < <(awk '{print $3, $22}' "/proc/$pid/stat" 2>/dev/null || true)
  [[ $state != Z && $actual == "$started" ]]
}
interrupt_if_dead() {
  if ! worker_alive; then
    # A completed child can exit between reading status and checking its PID.
    local current
    current=$(cat "$stage/status")
    [[ $current == running ]] || return 0
    write_state "$stage/status" interrupted
    rm -rf -- "$stage/docker-config"
    fail 'worker no longer exists; refusing duplicate execution'
  fi
}

[[ $# == 4 ]] || fail 'stage, exact approval, canonical checkout, and request fingerprint required'
stage=$1 approval=$2 canonical=$3 fingerprint=$4
[[ $stage == "$root/"* && ${stage#"$root/"} =~ ^[0-9]+$ && -d $stage && ! -L $stage ]] || fail 'invalid protected release directory'
[[ $(stat -c %u "$stage") == "$(id -u)" && $(stat -c %a "$stage") == 755 ]] || fail 'release directory owner/mode differs'
[[ $fingerprint =~ ^[a-f0-9]{64}$ && $approval == "APPROVE $fingerprint" ]] || fail 'invalid request approval'
[[ -f $stage/release.json && ! -L $stage/release.json && $(stat -c %u "$stage/release.json") == "$(id -u)" ]] || fail 'protected manifest owner/type differs'
mapfile -t manifest < <(python3 "$stage/scripts/platform/release_manifest.py" "$stage/release.json" "$approval")
[[ ${#manifest[@]} == 10 && ${manifest[9]} == "$fingerprint" ]] || fail 'protected manifest differs'
hash=$(content_hash "$stage")
archive_hash=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("archive_sha256", ""))' "$stage/release.json")
if [[ -n $archive_hash ]]; then
  archive="$stage/images.tar.gz"
  [[ -f $archive && ! -L $archive && $(stat -c %u "$archive") == "$(id -u)" ]] || fail 'protected image archive owner/type differs'
  archive_mode=$(stat -c %a "$archive")
  (( (8#$archive_mode & 0022) == 0 )) || fail 'protected image archive is writable by another user'
  [[ $(sha256sum "$archive" | cut -d ' ' -f1) == "$archive_hash" ]] || fail 'protected image archive hash differs'
fi
case $mode in
  start)
    exec 7>"$root/start.lock"
    flock -x 7
    if [[ -f $stage/request.sha256 ]]; then
      [[ $(cat "$stage/request.sha256") == "$fingerprint" && $(cat "$stage/content.sha256") == "$hash" && $(cat "$stage/canonical") == "$canonical" ]] || fail 'existing run belongs to different protected inputs'
      cat >/dev/null
      state=$(cat "$stage/status")
      case $state in
        succeeded) echo "EkoSim release outcome: succeeded"; exit 0 ;;
        failed|interrupted) fail "recorded outcome is $state; inspect actual state before a new approved dispatch" ;;
        running)
          interrupt_if_dead ;;
        *) fail 'unknown outcome; refusing duplicate execution' ;;
      esac
    else
      [[ ! -e $stage/status && ! -e $stage/docker-config ]] || fail 'partial run requires diagnosis'
      install -d -m 700 "$stage/docker-config"
      launched=false
      trap 'if [[ $launched != true ]]; then rm -rf -- "$stage/docker-config"; fi' EXIT
      if [[ -n $archive_hash ]]; then
        cat >/dev/null
      else
        docker --config "$stage/docker-config" login ghcr.io --username bennyjohansson --password-stdin >/dev/null
      fi
      write_state "$stage/request.sha256" "$fingerprint"
      write_state "$stage/content.sha256" "$hash"
      write_state "$stage/canonical" "$canonical"
      write_state "$stage/status" running
      launched=true
      nohup setsid bash "$stage/scripts/platform/worker.sh" worker "$stage" "$approval" "$canonical" "$fingerprint" >"$stage/output.log" 2>&1 </dev/null 7>&- &
      pid=$!
      kill -0 "$pid" 2>/dev/null || { write_state "$stage/status" failed; fail 'detached worker did not start'; }
      write_state "$stage/worker.pid" "$pid"
      write_state "$stage/worker.started" "$(awk '{print $22}' "/proc/$pid/stat" 2>/dev/null || true)"
    fi
    flock -u 7
    for ((i=0; i<${EKOSIM_RELEASE_POLLS:-360}; i++)); do
      state=$(cat "$stage/status")
      case $state in
        succeeded) echo 'EkoSim release outcome: succeeded'; exit 0 ;;
        failed|interrupted) fail "release outcome is $state; inspect protected output.log" ;;
        running) interrupt_if_dead; sleep "${EKOSIM_RELEASE_POLL_SECONDS:-5}" ;;
        *) fail 'unknown release outcome' ;;
      esac
    done
    interrupt_if_dead
    [[ $(cat "$stage/status") == running ]] || { [[ $(cat "$stage/status") == succeeded ]] && exit 0; fail 'release reached a failed terminal state'; }
    echo 'EkoSim release worker remains running; rerun this exact workflow run to reconnect.' >&2
    exit 3 ;;
  worker)
    [[ $(cat "$stage/request.sha256") == "$fingerprint" && $(cat "$stage/content.sha256") == "$hash" && $(cat "$stage/canonical") == "$canonical" ]] || fail 'worker inputs changed'
    write_state "$stage/worker.pid" "$$"
    write_state "$stage/worker.started" "$(awk '{print $22}' "/proc/$$/stat")"
    trap 'rm -rf -- "$stage/docker-config"' EXIT
    trap 'write_state "$stage/status" interrupted; exit 1' TERM INT HUP
    set +e
    bash "$stage/scripts/platform/deploy.sh" "$stage/release.json" "$approval" "$canonical" "$stage/docker-config"
    result=$?
    set -e
    if [[ $result == 0 ]]; then write_state "$stage/status" succeeded; else write_state "$stage/status" failed; fi
    exit "$result" ;;
  *) fail 'mode must be start or worker' ;;
esac
