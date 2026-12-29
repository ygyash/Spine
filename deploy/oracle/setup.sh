#!/usr/bin/env bash
# One-command setup for the Spine server on a fresh Ubuntu server (Oracle Cloud Always Free ARM works well).
#   curl -fsSL https://raw.githubusercontent.com/ygyash/Spine/main/deploy/oracle/setup.sh | bash
# Safe to run again: it updates the code and restarts, keeping your books and token.
set -euo pipefail

REPO="${SPINE_REPO:-https://github.com/ygyash/Spine.git}"
DIR="${SPINE_DIR:-$HOME/spine}"

echo "==> Installing Docker and git"
sudo apt-get update -y
sudo apt-get install -y docker.io git curl openssl
if ! docker compose version >/dev/null 2>&1 && ! sudo docker compose version >/dev/null 2>&1; then
  sudo apt-get install -y docker-compose-v2 || sudo apt-get install -y docker-compose-plugin
fi
sudo systemctl enable --now docker

echo "==> Getting the Spine code"
if [ -d "$DIR/.git" ]; then
  git -C "$DIR" pull --ff-only
else
  git clone "$REPO" "$DIR"
fi
cd "$DIR"

echo "==> Settings"
IP="$(curl -fsS https://api.ipify.org || curl -fsS https://ifconfig.me)"
HOST="${SPINE_HOST:-${IP//./-}.sslip.io}"
touch .env
grep -q '^AUDIOBOOK_TOKEN=' .env || echo "AUDIOBOOK_TOKEN=$(openssl rand -hex 24)" >> .env
sed -i '/^SPINE_HOST=/d' .env
echo "SPINE_HOST=$HOST" >> .env
chmod 600 .env
mkdir -p library

echo "==> Opening ports 80 and 443 in the server's own firewall"
# Oracle's Ubuntu images block everything except SSH with iptables.
for port in 80 443; do
  sudo iptables -C INPUT -p tcp --dport "$port" -j ACCEPT 2>/dev/null || sudo iptables -I INPUT -p tcp --dport "$port" -j ACCEPT
done
if command -v netfilter-persistent >/dev/null 2>&1; then
  sudo netfilter-persistent save
else
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y iptables-persistent && sudo netfilter-persistent save
fi

echo "==> Building and starting (the first build takes 10 to 20 minutes on 2 ARM cores)"
sudo docker compose -f deploy/oracle/docker-compose.yml --env-file .env up -d --build

TOKEN="$(grep '^AUDIOBOOK_TOKEN=' .env | cut -d= -f2)"
echo
echo "Waiting for the server to answer at https://$HOST ..."
for _ in $(seq 1 60); do
  if curl -fsS "https://$HOST/healthz" >/dev/null 2>&1; then
    echo
    echo "Spine is running."
    echo "  Server address: https://$HOST"
    echo "  Token:          $TOKEN"
    echo "Enter both in the app under Settings."
    exit 0
  fi
  sleep 5
done
echo
echo "The server started, but https://$HOST doesn't answer yet."
echo "Check that ports 80 and 443 are open in the VCN security list (see README), then run:"
echo "  sudo docker compose -f $DIR/deploy/oracle/docker-compose.yml logs caddy"
echo "Token: $TOKEN"
