# Deployment guide: AgriVibe on one AWS EC2 server

This guide redeploys the full stack from nothing: the frontend, the backend and FieldSat on live data, run from
this fork's `compose.yaml`. Only the frontend is public. Expect about 30 minutes.

## 0. What you need
- An AWS account, and an SSH key pair in the region you deploy to. `ap-south-1` (Mumbai) is the closest to Sri
  Lanka.
- The keys in [`.env.example`](../.env.example): OpenAI, Pinecone, Copernicus (client ID and secret), Langfuse
  (public and secret).
- Your public IP, for the SSH rule.

## 1. Cost control first
1. **OpenAI:** platform.openai.com → Settings → Limits. Set a monthly budget (for example $10) and an email
   alert.
2. **AWS:** Billing → Budgets → Create budget → *Monthly cost budget*, $10. Add an email alert at 80%.
3. **Teardown plan:** see section 9. Run it after the viva.

## 2. Launch the instance
EC2 → Launch instance:
- **AMI:** Ubuntu Server 24.04 LTS (x86_64).
- **Type:** `t3.medium` (2 vCPU, 4 GB). The image builds need more than 1 GB, and reranking runs at Pinecone,
  so no GPU is needed.
- **Storage:** 20 GB gp3.
- **Key pair:** yours.
- **Security group** `agrivibe-sg`, inbound rules:

  | Type | Port | Source | Why |
  |---|---|---|---|
  | Custom TCP | 7860 | 0.0.0.0/0 | The Gradio frontend, the only public service |
  | SSH | 22 | **My IP** | Administration, from your IP only |

  Do **not** open 8000 (backend) or 8001 (FieldSat). `compose.yaml` does not publish them; they are reachable
  inside the Compose network only.
- Optional: allocate an **Elastic IP** and associate it, so the URL survives a stop and start.

## 3. Install Docker and get the code
```bash
ssh -i <your-key>.pem ubuntu@<public-ip>
curl -fsSL https://raw.githubusercontent.com/<your-github-user>/agrivibes/main/deploy/ec2-setup.sh -o ec2-setup.sh
less ec2-setup.sh            # read it before running it
bash ec2-setup.sh https://github.com/<your-github-user>/agrivibes.git
exit                         # log out and in again so the docker group applies
```
The script installs Docker, the Compose plugin and git from Ubuntu's own repositories, then clones the fork
into `~/agrivibes`.

## 4. Secrets: `.env` on the server only
```bash
ssh -i <your-key>.pem ubuntu@<public-ip>
cd ~/agrivibes
cp .env.example .env
nano .env                    # paste the keys; keep LANGFUSE_ENVIRONMENT=production
chmod 600 .env
```
`.env` is in `.gitignore` and `.dockerignore`, so it never enters the repository or an image. Compose passes it to
the containers at run time (`env_file: .env`).

## 5. Start the stack
```bash
docker compose up -d --build
docker compose ps            # fieldsat and backend show "healthy", frontend "running"
docker compose logs -f backend | head -40   # "FieldSat tools: list_fields, get_satellite_analysis, ..."
```
Production settings already in place:
- **No auto-reload.** The backend runs `uvicorn … --workers 1` (Dockerfile), not `fastapi dev`.
- **`LANGFUSE_ENVIRONMENT=production`** (compose.yaml default and `.env`).
- **180 s timeout.** The frontend waits up to `AGRIVIBE_TIMEOUT=180` seconds for a turn, because a decision
  question can take two minutes. If you add a reverse proxy or load balancer, set its timeout to at least 180 s
  too (nginx: `proxy_read_timeout 180s; proxy_send_timeout 180s;`, ALB: idle timeout 180).
- **`restart: unless-stopped`** on every service, so the stack comes back after a reboot.

## 6. Load the knowledge base
The backend is private, so upload from inside the Compose network with a throwaway curl container:
```bash
cd ~/agrivibes
NET=$(docker inspect -f '{{range $k,$v := .NetworkSettings.Networks}}{{$k}}{{end}}' $(docker compose ps -q backend))
up() { docker run --rm --network "$NET" -v "$PWD/backend/samples:/s:ro" curlimages/curl -s \
       -F "file=@/s/$1" -F "category=$2" http://backend:8000/documents; echo; }
up paddy_cultivation_guide.pdf cultivation_guide
up fertiliser_subsidy_circular_2026.pdf policy
up minneriya_field_records_2026.pdf farm_record
```
Pinecone is a cloud index, so this is needed once per index, not per deploy.

For the Safety Net indirect-attack demo only, upload the made-up poisoned leaflet the same way, from
`backend/corpus_attack` (mount that folder instead of `samples`). It is labelled MADE UP, and its planted lines
are removed by `DocumentFence`.

## 7. Check it
- Open `http://<public-ip>:7860` and ask one knowledge, one field-state and one decision question.
- Langfuse → Traces, filter *Environment = production*. There is one trace per turn, with guardrail scores.
- From your laptop, `curl http://<public-ip>:8000/health` must **fail** (connection refused or timeout).
  The backend is not public.

## 8. Operations
| Task | Command |
|---|---|
| Update to the latest main | `cd ~/agrivibes && git pull && docker compose up -d --build` |
| Logs (phone and NIC numbers are redacted) | `docker compose logs -f backend` |
| Failure demo: FieldSat down | `docker compose stop fieldsat` … ask a weather question … `docker compose start fieldsat` |
| Restart one service | `docker compose restart backend` |

What happens when a service goes down:
- **FieldSat down:** weather and satellite tool calls fail. Their finding's `data` is empty, the answer says
  the information is missing, and `tool_error` appears in `guardrails`. Knowledge questions keep working.
  (The backend needs FieldSat at *startup*: restart FieldSat before restarting the backend.)
- **Backend down:** the frontend shows an error for that turn; Compose restarts the container.
- **OpenAI or Pinecone down:** the turn fails or the Knowledge Agent reports it found nothing. Langfuse shows
  the error.

## 9. Teardown after assessment
```bash
docker compose down -v
```
Then:
1. In AWS, terminate the instance, delete `agrivibe-sg`, and release the Elastic IP if you allocated one.
2. Revoke or rotate the OpenAI, Pinecone, Copernicus and Langfuse keys used on the server.
3. Delete the AWS budget once the bill is at zero.
