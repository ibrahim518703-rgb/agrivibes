#!/usr/bin/env bash
# One-time setup of an Ubuntu 24.04 EC2 instance for AgriVibe. See docs/deployment.md.
# Usage: bash ec2-setup.sh https://github.com/<your-github-user>/agrivibes.git
set -euo pipefail

REPO="${1:?Usage: bash ec2-setup.sh <your fork's git URL>}"

# Docker, the Compose v2 plugin and git, from Ubuntu's own repositories.
sudo apt-get update -y
sudo apt-get install -y docker.io docker-compose-v2 git
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER"

if [ ! -d "$HOME/agrivibes" ]; then
  git clone "$REPO" "$HOME/agrivibes"
fi

echo
echo "Done. Next:"
echo "  1. Log out and back in (docker group)."
echo "  2. cd ~/agrivibes && cp .env.example .env && nano .env && chmod 600 .env"
echo "  3. docker compose up -d --build"
