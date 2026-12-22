#!/usr/bin/env bash
set -euo pipefail

PROJECT_ID="${PROJECT_ID:?Set PROJECT_ID to your GCP project ID}"
REGION="${REGION:-us-central1}"
AR_REPO="${AR_REPO:-clinical-trial-agent}"
TAG="${TAG:-$(git rev-parse --short HEAD)}"

BACKEND_IMAGE="${REGION}-docker.pkg.dev/${PROJECT_ID}/${AR_REPO}/backend:${TAG}"
FRONTEND_IMAGE="${REGION}-docker.pkg.dev/${PROJECT_ID}/${AR_REPO}/frontend:${TAG}"

gcloud artifacts repositories describe "${AR_REPO}" --location="${REGION}" --project="${PROJECT_ID}" >/dev/null 2>&1 || \
  gcloud artifacts repositories create "${AR_REPO}" \
    --repository-format=docker \
    --location="${REGION}" \
    --project="${PROJECT_ID}"

gcloud builds submit ./backend --tag "${BACKEND_IMAGE}" --project="${PROJECT_ID}"

gcloud run deploy clinical-trial-evidence-api \
  --image "${BACKEND_IMAGE}" \
  --region "${REGION}" \
  --project "${PROJECT_ID}" \
  --platform managed \
  --allow-unauthenticated \
  --set-env-vars "AGENT_MODE=auto,USE_LIVE_APIS=true,DAILY_BUDGET_USD=5.00" \
  --set-secrets "GEMINI_API_KEY=gemini-api-key:latest"

BACKEND_URL="$(gcloud run services describe clinical-trial-evidence-api --region "${REGION}" --project "${PROJECT_ID}" --format='value(status.url)')"

gcloud builds submit ./frontend \
  --tag "${FRONTEND_IMAGE}" \
  --project="${PROJECT_ID}"

gcloud run deploy clinical-trial-evidence-web \
  --image "${FRONTEND_IMAGE}" \
  --region "${REGION}" \
  --project "${PROJECT_ID}" \
  --platform managed \
  --allow-unauthenticated \
  --set-env-vars "NEXT_PUBLIC_API_URL=${BACKEND_URL}"

echo "Backend deployed:  ${BACKEND_URL}"
echo "Frontend deployed: $(gcloud run services describe clinical-trial-evidence-web --region "${REGION}" --project "${PROJECT_ID}" --format='value(status.url)')"
