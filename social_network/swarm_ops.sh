#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="${ENV_FILE:-${SCRIPT_DIR}/nodes.env}"

if [[ ! -f "${ENV_FILE}" ]]; then
  echo "[ERROR] Missing env file: ${ENV_FILE}"
  echo "Copy ${SCRIPT_DIR}/nodes.env.example to ${SCRIPT_DIR}/nodes.env first."
  exit 1
fi

# shellcheck disable=SC1090
source "${ENV_FILE}"

: "${SSH_USER:?SSH_USER is required}"
: "${MANAGER_IP:?MANAGER_IP is required}"
: "${SOCIALNET_SRC:?SOCIALNET_SRC is required}"
: "${STACK_FILE:?STACK_FILE is required}"
: "${STACK_NAME:=socialnet}"

WORKER_IPS=("${WORKER_IPS[@]:-}")

ssh_run() {
  local host="$1"
  shift
  ssh -o StrictHostKeyChecking=no "${SSH_USER}@${host}" "$@"
}

check_docker_local() {
  if ! command -v docker >/dev/null 2>&1; then
    echo "[ERROR] docker not found on local host"
    exit 1
  fi
}

check_tools_local() {
  check_docker_local
  if ! command -v rsync >/dev/null 2>&1; then
    echo "[ERROR] rsync not found on local host"
    exit 1
  fi
}

check_sed_local() {
  if ! command -v sed >/dev/null 2>&1; then
    echo "[ERROR] sed not found on local host"
    exit 1
  fi
}

init_manager() {
  check_docker_local
  local state
  state="$(docker info --format '{{.Swarm.LocalNodeState}}' 2>/dev/null || true)"
  if [[ "${state}" == "active" || "${state}" == "pending" ]]; then
    echo "[INFO] Swarm already initialized on this node (state=${state})."
    docker node ls || true
    return
  fi
  echo "[INFO] Initializing swarm manager at ${MANAGER_IP} ..."
  docker swarm init --advertise-addr "${MANAGER_IP}"
}

worker_join_cmd() {
  check_docker_local
  local token
  token="$(docker swarm join-token -q worker)"
  echo "docker swarm join --token ${token} ${MANAGER_IP}:2377"
}

join_workers() {
  check_docker_local
  local join
  join="$(worker_join_cmd)"
  for ip in "${WORKER_IPS[@]}"; do
    [[ -z "${ip}" ]] && continue
    echo "[INFO] Joining worker ${ip} ..."
    ssh_run "${ip}" "docker info --format '{{.Swarm.LocalNodeState}}' 2>/dev/null | grep -qE '^active$|^pending$' && echo '[INFO] already in swarm' || (${join})"
  done
  docker node ls
}

sync_project() {
  check_tools_local
  if [[ ! -d "${SOCIALNET_SRC}" ]]; then
    echo "[ERROR] SOCIALNET_SRC does not exist: ${SOCIALNET_SRC}"
    exit 1
  fi

  for ip in "${WORKER_IPS[@]}"; do
    [[ -z "${ip}" ]] && continue
    echo "[INFO] Syncing source to ${ip}:${SOCIALNET_SRC} ..."
    ssh_run "${ip}" "mkdir -p '${SOCIALNET_SRC}'"
    rsync -az --delete --exclude '.git' --exclude 'wrk2' "${SOCIALNET_SRC}/" "${SSH_USER}@${ip}:${SOCIALNET_SRC}/"
  done
}

deploy_stack() {
  check_docker_local
  if [[ ! -f "${STACK_FILE}" ]]; then
    echo "[ERROR] STACK_FILE does not exist: ${STACK_FILE}"
    exit 1
  fi
  echo "[INFO] Deploying stack ${STACK_NAME} using ${STACK_FILE} ..."
  docker stack deploy --compose-file "${STACK_FILE}" "${STACK_NAME}"
  echo "[INFO] Services:"
  docker stack services "${STACK_NAME}"
}

validate_sampling_rate() {
  local rate="$1"
  if [[ ! "${rate}" =~ ^0(\.[0-9]+)?$|^1(\.0+)?$ ]]; then
    echo "[ERROR] Invalid sampling rate: ${rate}"
    echo "Use a decimal between 0 and 1, e.g. 0.01 or 0.2 or 1.0"
    exit 1
  fi
}

update_normal_sampling_files() {
  check_sed_local
  local rate="$1"
  local yaml_file="${SOCIALNET_SRC}/config/jaeger-config.yml"
  local json_file="${SOCIALNET_SRC}/nginx-web-server/jaeger-config.json"

  if [[ ! -f "${yaml_file}" ]]; then
    echo "[ERROR] Missing file: ${yaml_file}"
    exit 1
  fi
  if [[ ! -f "${json_file}" ]]; then
    echo "[ERROR] Missing file: ${json_file}"
    exit 1
  fi

  sed -i -E "s/^([[:space:]]*param:[[:space:]]*).*/\1${rate}/" "${yaml_file}"
  sed -i -E "s/(\"param\"[[:space:]]*:[[:space:]]*)[0-9]+(\.[0-9]+)?/\1${rate}/" "${json_file}"

  echo "[INFO] Updated normal sampling files to ${rate}:"
  echo "  - ${yaml_file}"
  echo "  - ${json_file}"
}

restart_sampling_services_normal() {
  check_docker_local
  local services=(
    compose-post-service
    home-timeline-service
    media-service
    post-storage-service
    social-graph-service
    text-service
    unique-id-service
    url-shorten-service
    user-mention-service
    user-service
    user-timeline-service
    nginx-web-server
  )

  for svc in "${services[@]}"; do
    local full_name="${STACK_NAME}_${svc}"
    if docker service ls --format '{{.Name}}' | grep -q "^${full_name}$"; then
      echo "[INFO] Force restart ${full_name} ..."
      docker service update --force "${full_name}" >/dev/null
    else
      echo "[WARN] Service not found, skip: ${full_name}"
    fi
  done

  echo "[INFO] Sampling rollout triggered for normal stack."
}

update_tracezip_sampling_files() {
  check_sed_local
  local rate="$1"
  local tracezip_json="${SCRIPT_DIR}/nginx-jaeger-config-tracezip.json"

  if [[ ! -f "${STACK_FILE}" ]]; then
    echo "[ERROR] Missing file: ${STACK_FILE}"
    exit 1
  fi
  if [[ ! -f "${tracezip_json}" ]]; then
    echo "[ERROR] Missing file: ${tracezip_json}"
    exit 1
  fi

  sed -i -E "s/(JAEGER_SAMPLER_PARAM=)[0-9]+(\.[0-9]+)?/\1${rate}/" "${STACK_FILE}"
  sed -i -E "s/(\"param\"[[:space:]]*:[[:space:]]*)[0-9]+(\.[0-9]+)?/\1${rate}/" "${tracezip_json}"

  echo "[INFO] Updated tracezip sampling files to ${rate}:"
  echo "  - ${STACK_FILE}"
  echo "  - ${tracezip_json}"
}

set_sampling() {
  local rate="$1"
  if [[ -z "${rate}" ]]; then
    echo "Usage: $0 set-sampling <rate>"
    echo "Example: $0 set-sampling 0.01"
    exit 1
  fi

  validate_sampling_rate "${rate}"

  if [[ "${STACK_FILE}" == *"tracezip"* ]]; then
    echo "[INFO] Detected tracezip stack by STACK_FILE path."
    update_tracezip_sampling_files "${rate}"
    deploy_stack
    echo "[INFO] Tracezip sampling updated to ${rate} and redeployed."
  else
    echo "[INFO] Detected normal stack by STACK_FILE path."
    update_normal_sampling_files "${rate}"
    sync_project
    restart_sampling_services_normal
    echo "[INFO] Normal sampling updated to ${rate}, synced and restarted."
  fi
}

stack_ps() {
  check_docker_local
  docker stack ps "${STACK_NAME}" --no-trunc
}

stack_logs() {
  check_docker_local
  local service="${1:-}"
  if [[ -z "${service}" ]]; then
    echo "Usage: $0 logs <service-name>"
    echo "Example: $0 logs ${STACK_NAME}_nginx-web-server"
    exit 1
  fi
  docker service logs --raw --timestamps "${service}"
}

remove_stack() {
  check_docker_local
  docker stack rm "${STACK_NAME}"
}

status_all() {
  check_docker_local
  echo "[INFO] Docker swarm nodes"
  docker node ls || true
  echo
  echo "[INFO] Stack services (${STACK_NAME})"
  docker stack services "${STACK_NAME}" || true
}

usage() {
  cat <<'EOF'
Usage:
  swarm_ops.sh init-manager
  swarm_ops.sh worker-join-cmd
  swarm_ops.sh join-workers
  swarm_ops.sh sync-project
  swarm_ops.sh deploy
  swarm_ops.sh set-sampling <rate>
  swarm_ops.sh ps
  swarm_ops.sh logs <service-name>
  swarm_ops.sh status
  swarm_ops.sh remove
EOF
}

cmd="${1:-}"
case "${cmd}" in
  init-manager)
    init_manager
    ;;
  worker-join-cmd)
    worker_join_cmd
    ;;
  join-workers)
    join_workers
    ;;
  sync-project)
    sync_project
    ;;
  deploy)
    deploy_stack
    ;;
  set-sampling)
    shift
    set_sampling "${1:-}"
    ;;
  ps)
    stack_ps
    ;;
  logs)
    shift
    stack_logs "${1:-}"
    ;;
  status)
    status_all
    ;;
  remove)
    remove_stack
    ;;
  *)
    usage
    exit 1
    ;;
esac
