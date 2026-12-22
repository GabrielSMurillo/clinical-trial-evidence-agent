#!/usr/bin/env bash
set -euo pipefail

PROJECT_ID="${PROJECT_ID:?Set PROJECT_ID to your personal GCP project ID}"
REGION="${REGION:-us-central1}"
AR_REPO="${AR_REPO:-clinical-trial-agent}"
TAG="${TAG:-$(git rev-parse --short HEAD)}"
DEPLOY_FRONTEND="${DEPLOY_FRONTEND:-false}"
USE_GEMINI_SECRET="${USE_GEMINI_SECRET:-false}"
DAILY_BUDGET_USD="${DAILY_BUDGET_USD:-1.00}"
RUNTIME_SA_NAME="${RUNTIME_SA_NAME:-clinical-trial-api}"

# Outside CI, never deploy with whichever gcloud account happens to be active: prefer the
# "personal" configuration when it exists, and require its project to match PROJECT_ID.
if [[ "${CI:-false}" != "true" ]]; then
  if [[ -z "${CLOUDSDK_ACTIVE_CONFIG_NAME:-}" ]] &&
    gcloud config configurations describe personal >/dev/null 2>&1; then
    export CLOUDSDK_ACTIVE_CONFIG_NAME=personal
  fi
  ACTIVE_PROJECT="$(gcloud config get-value project 2>/dev/null || true)"
  if [[ "${ACTIVE_PROJECT}" != "${PROJECT_ID}" ]]; then
    echo "ERROR: active gcloud project is '${ACTIVE_PROJECT:-unset}', not '${PROJECT_ID}'." >&2
    echo "Set CLOUDSDK_ACTIVE_CONFIG_NAME to the configuration that owns '${PROJECT_ID}'." >&2
    echo "Change the active project only if that account is the right one." >&2
    exit 1
  fi
  echo "==> Deploying as $(gcloud config get-value account 2>/dev/null) to ${PROJECT_ID}"
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
CLEANUP_POLICY_PATH="${SCRIPT_DIR}/ar-cleanup-policy.json"

BACKEND_SERVICE="clinical-trial-evidence-api"
FRONTEND_SERVICE="clinical-trial-evidence-web"
RUNTIME_SA="${RUNTIME_SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"
BACKEND_IMAGE="${REGION}-docker.pkg.dev/${PROJECT_ID}/${AR_REPO}/backend:${TAG}"
FRONTEND_IMAGE="${REGION}-docker.pkg.dev/${PROJECT_ID}/${AR_REPO}/frontend:${TAG}"

APIS=(
  "run.googleapis.com"
  "artifactregistry.googleapis.com"
  "cloudbuild.googleapis.com"
)
if [[ "${USE_GEMINI_SECRET}" == "true" ]]; then
  APIS+=("secretmanager.googleapis.com")
fi

echo "==> Enabling required GCP APIs on ${PROJECT_ID}..."
gcloud services enable "${APIS[@]}" --project="${PROJECT_ID}"

echo "==> Ensuring Artifact Registry repo '${AR_REPO}' exists in ${REGION}..."
if ! gcloud artifacts repositories describe "${AR_REPO}" \
  --location="${REGION}" \
  --project="${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud artifacts repositories create "${AR_REPO}" \
    --repository-format=docker \
    --location="${REGION}" \
    --description="Clinical Trial Evidence Agent containers (Free-Tier capped)" \
    --project="${PROJECT_ID}"
fi

echo "==> Applying Artifact Registry cleanup policy (stay under 0.5 GB Always Free)..."
gcloud artifacts repositories set-cleanup-policies "${AR_REPO}" \
  --location="${REGION}" \
  --project="${PROJECT_ID}" \
  --policy="${CLEANUP_POLICY_PATH}" \
  --no-dry-run

echo "==> Ensuring runtime service account '${RUNTIME_SA}' exists (no project roles)..."
if ! gcloud iam service-accounts describe "${RUNTIME_SA}" \
  --project="${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud iam service-accounts create "${RUNTIME_SA_NAME}" \
    --display-name="clinical-trial-evidence-api runtime" \
    --project="${PROJECT_ID}"
fi

echo "==> Building backend image: ${BACKEND_IMAGE}..."
gcloud builds submit "${REPO_ROOT}/backend" \
  --tag "${BACKEND_IMAGE}" \
  --project="${PROJECT_ID}"

DEPLOY_ARGS=(
  "${BACKEND_SERVICE}"
  --image "${BACKEND_IMAGE}"
  --region "${REGION}"
  --project "${PROJECT_ID}"
  --platform managed
  --service-account "${RUNTIME_SA}"
  --allow-unauthenticated
  --min-instances=0
  --max-instances=1 # the daily FinOps ledger is in memory, so one instance keeps one ledger
  --cpu=1
  --memory=512Mi
  --concurrency=20
  --timeout=60
  --cpu-throttling
  --port=8080
  --set-env-vars "AGENT_MODE=auto,USE_LIVE_APIS=true,DEFAULT_MAX_COST_USD=0.05,DAILY_BUDGET_USD=${DAILY_BUDGET_USD}"
)

if [[ "${USE_GEMINI_SECRET}" == "true" ]]; then
  DEPLOY_ARGS+=(--set-secrets "GEMINI_API_KEY=gemini-api-key:latest")
fi

echo "==> Deploying Cloud Run service '${BACKEND_SERVICE}'..."
gcloud run deploy "${DEPLOY_ARGS[@]}"

BACKEND_URL="$(gcloud run services describe "${BACKEND_SERVICE}" \
  --region "${REGION}" \
  --project "${PROJECT_ID}" \
  --format='value(status.url)')"

echo "==> Verifying backend health endpoint: ${BACKEND_URL}/health"
curl -fsS "${BACKEND_URL}/health"
echo ""

FRONTEND_URL=""
if [[ "${DEPLOY_FRONTEND}" == "true" ]]; then
  echo "==> Building frontend image: ${FRONTEND_IMAGE}..."
  gcloud builds submit "${REPO_ROOT}/frontend" \
    --tag "${FRONTEND_IMAGE}" \
    --project="${PROJECT_ID}"

  echo "==> Deploying Cloud Run service '${FRONTEND_SERVICE}'..."
  gcloud run deploy "${FRONTEND_SERVICE}" \
    --image "${FRONTEND_IMAGE}" \
    --region "${REGION}" \
    --project "${PROJECT_ID}" \
    --platform managed \
    --allow-unauthenticated \
    --min-instances=0 \
    --max-instances=2 \
    --cpu=1 \
    --memory=512Mi \
    --concurrency=40 \
    --timeout=30 \
    --cpu-throttling \
    --port=3000 \
    --set-env-vars "BACKEND_API_URL=${BACKEND_URL}"

  FRONTEND_URL="$(gcloud run services describe "${FRONTEND_SERVICE}" \
    --region "${REGION}" \
    --project "${PROJECT_ID}" \
    --format='value(status.url)')"
fi

echo ""
echo "=================================================================="
echo "Deployment complete"
echo "  Backend API URL : ${BACKEND_URL}"
echo "  Health Check    : ${BACKEND_URL}/health"
echo "  Swagger Docs    : ${BACKEND_URL}/docs"
if [[ -n "${FRONTEND_URL}" ]]; then
  echo "  Frontend Web URL: ${FRONTEND_URL}"
else
  echo "  Next step (Hybrid Vercel Hobby frontend):"
  echo "    Import repo on Vercel with Root Directory = frontend"
  echo "    Set runtime env var: BACKEND_API_URL=${BACKEND_URL}"
fi
echo "=================================================================="
