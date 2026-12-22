# Production Deployment Guide (December 2026)

This repository ships a **$0/month**, scale-to-zero, production-hardened deployment architecture optimized for low-to-moderate traffic, strict cost caps, and zero static secrets.

## Recommended Architecture — Hybrid (Vercel Hobby + Cloud Run Always Free)

```text
Browser ──► Vercel Hobby (Next.js 15 Workbench)
                │  same-origin /api/backend/* (runtime BFF proxy, allowlisted paths)
                ▼
            GCP Cloud Run Always Free (FastAPI + Google ADK 2.x)
                ├─ Artifact Registry (cleanup policy keeps repo < 0.5 GB)
                ├─ Optional Secret Manager (GEMINI_API_KEY, DAILY_BUDGET_USD=1.00)
                └─ Public APIs: ClinicalTrials.gov v2 · PubMed E-utilities
```

### Why this architecture?
- **$0/month baseline:**
  - **Vercel Hobby:** Free edge hosting, zero frontend cold starts, instant PR previews, and automatic Git deployments.
  - **Cloud Run (`us-central1` Always Free):** 2M requests/month, 180k vCPU-seconds, and 360k GiB-seconds. Configured with `min-instances=0`, `max-instances=1`, `1 vCPU`, `512Mi`, and CPU throttling.
  - **Artifact Registry cleanup policy (`deploy/cloudrun/ar-cleanup-policy.json`):** Automatically deletes untagged images older than 1 day, tagged images older than 7 days, and keeps only the 2 most recent versions — staying permanently under the 0.5 GB free tier.
  - **LLM FinOps:** Works live at **$0 in token spend** without `GEMINI_API_KEY` (live ClinicalTrials.gov v2 + PubMed + deterministic guardrails/FinOps/eligibility). Optional Gemini live ADK mode enforces `DAILY_BUDGET_USD=1.00` per UTC day. That ledger is in memory and resets on restart, so use an API key from a project **without billing** (or set a spend cap in AI Studio) as the real limit.
- **Clean security & zero CORS pain:** The browser calls same-origin `/api/backend/*` on the Next.js server, which validates every path against a strict allowlist before forwarding to `BACKEND_API_URL` at runtime. No rebuilds are needed when changing backend URLs.
- **No static JSON keys:** Optional CI/CD in `.github/workflows/deploy-cloudrun.yml` uses keyless **Workload Identity Federation (OIDC)**.

---

## Step A — Deploy Backend to Personal GCP Cloud Run (~5 min)

Use a **personal GCP account** (never a corporate account). Open **Google Cloud Shell** (`>_` icon in the top-right of [console.cloud.google.com](https://console.cloud.google.com)) and run:

```bash
# 1. Create a dedicated personal project and set it active
export PROJECT_ID="clinical-agent-demo-$(date +%y%m%d)"
export REGION="us-central1"
gcloud projects create "${PROJECT_ID}" --name="Clinical Trial Agent Demo"
gcloud config set project "${PROJECT_ID}"

# 2. Link your billing account in Console (Billing -> Link project)
#    AND set a Budget Alert of $2-$5 USD/month before deploying.

# 3. Clone repository and run the Free-Tier-hardened deploy script
git clone https://github.com/GabrielSMurillo/clinical-trial-evidence-agent.git
cd clinical-trial-evidence-agent
./deploy/cloudrun/deploy.sh
```

Outside CI, the script uses the gcloud configuration named `personal` if you have one, and stops before changing anything if the active project is not `PROJECT_ID`.

The script creates one service account per job, so nothing runs as the default compute service account:

| Account | Used by | Roles |
|---|---|---|
| `clinical-trial-api` | Cloud Run service | None on the project; read access to the `gemini-api-key` secret only if you enable Gemini |
| `clinical-trial-build` | Cloud Build | `roles/storage.objectViewer` on the `<PROJECT_ID>_cloudbuild` source bucket, `roles/artifactregistry.writer` on the image repository, `roles/logging.logWriter` on the project |

Build logs go to Cloud Logging only. To read them, open the build link the script prints, or run `gcloud beta builds log <BUILD_ID>`.

At the end of the script, copy the printed **`Backend API URL`** (e.g., `https://clinical-trial-evidence-api-xxxxx-uc.a.run.app`).

---

## Step B — Deploy Frontend Workbench to Vercel Hobby (~2 min)

1. Go to [vercel.com/new](https://vercel.com/new) and import `GabrielSMurillo/clinical-trial-evidence-agent`.
2. Set **Root Directory** to `frontend` (Framework Preset: **Next.js**).
3. Under **Environment Variables**, add:
   - `BACKEND_API_URL` = `<your Backend API URL from Step A>` (no trailing slash).
4. Click **Deploy**.

> The Next.js BFF route (`frontend/src/app/api/backend/[...path]/route.ts`) reads `BACKEND_API_URL` at runtime, so no `NEXT_PUBLIC_API_URL` build arg is required.

---

## Optional Modes

### 1. Enable Live Gemini ADK Mode (Secret Manager)
```bash
gcloud services enable secretmanager.googleapis.com --project="${PROJECT_ID}"

# Paste the key at the hidden prompt so it never reaches your shell history.
read -rs GEMINI_KEY && printf '%s' "${GEMINI_KEY}" | gcloud secrets create gemini-api-key \
  --replication-policy=automatic --data-file=- --project="${PROJECT_ID}"; unset GEMINI_KEY

# Skip the create command if the runtime service account already exists.
gcloud iam service-accounts create clinical-trial-api --project="${PROJECT_ID}"
gcloud secrets add-iam-policy-binding gemini-api-key \
  --member="serviceAccount:clinical-trial-api@${PROJECT_ID}.iam.gserviceaccount.com" \
  --role=roles/secretmanager.secretAccessor --project="${PROJECT_ID}"

USE_GEMINI_SECRET=true DAILY_BUDGET_USD=1.00 ./deploy/cloudrun/deploy.sh
```

### 2. Deploy Both Backend & Frontend on Cloud Run (100% GCP)
```bash
DEPLOY_FRONTEND=true ./deploy/cloudrun/deploy.sh
```

### 3. Optional Keyless OIDC CD via GitHub Actions
Configure Workload Identity Federation in GCP and add these **GitHub Repository Variables** (Settings → Secrets and variables → Actions → Variables):
- `GCP_PROJECT_ID`
- `GCP_REGION` (optional, defaults to `us-central1`)
- `GCP_WORKLOAD_IDENTITY_PROVIDER`
- `GCP_SERVICE_ACCOUNT`

The deployer service account (`GCP_SERVICE_ACCOUNT`) needs `roles/iam.serviceAccountUser` on both `clinical-trial-api` and `clinical-trial-build`. Run `deploy.sh` once as a project owner first: it creates the accounts and grants their roles. CI then uses them without needing permission to change IAM.

Then trigger **Actions → Deploy Cloud Run (OIDC) → Run workflow** manually without storing any service-account JSON keys.
