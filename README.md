# Cloud Infrastructure Setup for an Agentic AI System

BSIT Part IV (System and Network Administration) assignment deployed on Google Cloud Platform using a custom VPC, Ubuntu Server Linux VM, Nginx reverse proxy, FastAPI Agentic AI backend, and PostgreSQL database.

## Architecture Overview

```text
Internet (Client Browser / curl)
        |
        |  HTTP (TCP 80) [VPC Firewall + UFW]
        v
+---------------------------------------------------+
| Google Cloud VPC: agentic-ai-vpc (10.0.1.0/24)    |
|  VM: agentic-ai-vm (e2-micro, Ubuntu 22.04.5 LTS) |
|                                                   |
|   Nginx Reverse Proxy (0.0.0.0:80)                |
|        |                                          |
|        |  Internal Proxy (127.0.0.1:8000)         |
|        v                                          |
|   FastAPI Agentic AI (systemd, user: agenticapp)  |
|     |-- Tool 1: get_server_status (psutil)        |
|     |-- Tool 2: calculate_math (AST safe eval)    |
|     |-- Tool 3: save_note (PostgreSQL write)      |
|     |-- Tool 4: list_notes (PostgreSQL read)      |
|        |                                          |
|        +--> Outbound HTTPS -> Gemini / Groq API   |
|        |                                          |
|        v  Localhost Only (127.0.0.1:5432)         |
|   PostgreSQL (agentic_db, user: agentic_user)     |
+---------------------------------------------------+
```

## API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/` | Web interface for interacting with the Agentic AI |
| `GET` | `/api/health` | Service health check |
| `POST` | `/api/ask` | Submit a natural language instruction to the AI agent |
| `GET` | `/api/history` | Retrieve execution logs stored in PostgreSQL |
| `GET` | `/api/notes` | Retrieve saved notes stored in PostgreSQL |

## Security Practices Applied

* Custom VPC (`agentic-ai-vpc`) and subnet (`10.0.1.0/24`) with tagged ingress firewall rules (`22`, `80`, `443` only).
* Host-level UFW firewall blocking all other incoming ports (`8000` and `5432` stay strictly localhost-only).
* SSH key-based authentication (`ed25519`) with project-wide SSH keys blocked.
* Dedicated non-root Linux user (`agenticapp`) running the FastAPI service via `systemd`.
* Restricted PostgreSQL application user (`agentic_user`) with least-privilege access to `agentic_db`.
* Secrets kept exclusively in `.env` (excluded from Git via `.gitignore`). Only `.env.example` is tracked.
* Automated PostgreSQL backups via `deploy/backup_db.sh`.

## Deployment Summary

```bash
# 1. Clone repo on the VM into /opt/agentic-ai
sudo -u agenticapp git clone <YOUR_GITHUB_REPO_URL> /opt/agentic-ai
cd /opt/agentic-ai

# 2. Set up Python virtual environment
sudo -u agenticapp python3 -m venv venv
sudo -u agenticapp ./venv/bin/pip install -r requirements.txt

# 3. Configure environment variables
sudo -u agenticapp cp .env.example .env
sudo -u agenticapp nano .env
sudo chmod 600 .env

# 4. Enable systemd service and Nginx reverse proxy
sudo cp deploy/agentic-ai.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now agentic-ai
sudo cp deploy/nginx-agentic.conf /etc/nginx/sites-available/agentic-ai
sudo ln -sf /etc/nginx/sites-available/agentic-ai /etc/nginx/sites-enabled/agentic-ai
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx
```
