#!/usr/bin/env bash
# Prepare a fresh Ubuntu server (22.04 or 24.04, amd64 or arm64) for Hadith Check.
#
#   sudo bash bootstrap.sh [--webhook] [--deploy-user deploy] [--ssh-key "ssh-ed25519 ..."]
#
# What it does (idempotent; safe to run again):
#   1. installs security updates and enables unattended security upgrades;
#   2. installs Docker Engine and the compose plugin from Docker's apt repository;
#   3. creates a non-root deploy user (member of the docker group) with your SSH key;
#   4. configures the firewall: SSH only, plus 80/443 in webhook mode;
#   5. adds a swap file when the server has less than 8 GB of RAM;
#   6. creates /opt/hadith-check and a nightly database backup job (keeps 7).
# It does not start the application: see docs/RUNBOOK.md.
set -euo pipefail

WEBHOOK=0
DEPLOY_USER=deploy
SSH_KEY=""
APP_DIR=/opt/hadith-check

while [[ $# -gt 0 ]]; do
  case "$1" in
    --webhook) WEBHOOK=1; shift ;;
    --deploy-user) DEPLOY_USER="$2"; shift 2 ;;
    --ssh-key) SSH_KEY="$2"; shift 2 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

[[ $EUID -eq 0 ]] || { echo "run as root (sudo)" >&2; exit 1; }
# shellcheck source=/dev/null
. /etc/os-release
[[ "${ID}" == "ubuntu" ]] || { echo "this script supports Ubuntu only" >&2; exit 1; }
export DEBIAN_FRONTEND=noninteractive

log() { printf '\n==> %s\n' "$*"; }

log "System updates and unattended security upgrades"
apt-get update -q
apt-get -y -q upgrade
apt-get install -y -q ca-certificates curl gnupg ufw unattended-upgrades
cat > /etc/apt/apt.conf.d/20auto-upgrades <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
APT::Periodic::AutocleanInterval "7";
EOF

log "Docker Engine and compose plugin"
if ! command -v docker >/dev/null 2>&1; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] \
https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -q
  apt-get install -y -q docker-ce docker-ce-cli containerd.io docker-buildx-plugin \
    docker-compose-plugin
fi
# Keep container logs bounded even outside compose.
if [[ ! -f /etc/docker/daemon.json ]]; then
  cat > /etc/docker/daemon.json <<'EOF'
{ "log-driver": "json-file", "log-opts": { "max-size": "10m", "max-file": "3" } }
EOF
  systemctl restart docker
fi
systemctl enable --now docker

log "Deploy user: ${DEPLOY_USER}"
if ! id "${DEPLOY_USER}" >/dev/null 2>&1; then
  adduser --disabled-password --gecos "" "${DEPLOY_USER}"
fi
usermod -aG docker "${DEPLOY_USER}"
if [[ -n "${SSH_KEY}" ]]; then
  install -d -m 700 -o "${DEPLOY_USER}" -g "${DEPLOY_USER}" "/home/${DEPLOY_USER}/.ssh"
  touch "/home/${DEPLOY_USER}/.ssh/authorized_keys"
  grep -qxF "${SSH_KEY}" "/home/${DEPLOY_USER}/.ssh/authorized_keys" \
    || echo "${SSH_KEY}" >> "/home/${DEPLOY_USER}/.ssh/authorized_keys"
  chown "${DEPLOY_USER}:${DEPLOY_USER}" "/home/${DEPLOY_USER}/.ssh/authorized_keys"
  chmod 600 "/home/${DEPLOY_USER}/.ssh/authorized_keys"
fi

log "Firewall"
ufw default deny incoming
ufw default allow outgoing
ufw allow OpenSSH
if [[ ${WEBHOOK} -eq 1 ]]; then
  ufw allow 80/tcp
  ufw allow 443/tcp
fi
ufw --force enable
# Oracle Cloud images also ship iptables rules; the cloud security list must allow the
# same ports (see docs/RUNBOOK.md).

log "Swap"
mem_kb=$(awk '/MemTotal/ {print $2}' /proc/meminfo)
if (( mem_kb < 8 * 1024 * 1024 )) && ! swapon --show | grep -q /swapfile; then
  fallocate -l 4G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
  sysctl -w vm.swappiness=10 >/dev/null
  echo 'vm.swappiness=10' > /etc/sysctl.d/90-hadith-check.conf
fi

log "Application directory and nightly backups"
install -d -m 750 -o "${DEPLOY_USER}" -g "${DEPLOY_USER}" "${APP_DIR}" "${APP_DIR}/backups"
cat > /etc/cron.d/hadith-check-backup <<EOF
# Nightly PostgreSQL backup at 02:17, keeping the last 7 (see deploy/backup.sh).
17 2 * * * ${DEPLOY_USER} cd ${APP_DIR} && ./backup.sh >> ${APP_DIR}/backups/backup.log 2>&1
EOF
chmod 644 /etc/cron.d/hadith-check-backup

log "Done. Next: copy compose.yaml, Caddyfile, postgres/, backup.sh and .env to ${APP_DIR}"
log "(the deploy workflow does this), then follow docs/RUNBOOK.md, 'First deployment'."
