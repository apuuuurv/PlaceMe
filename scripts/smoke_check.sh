#!/usr/bin/env bash
set -euo pipefail

BACKEND_URL="${BACKEND_URL:-http://localhost:8000}"
FRONTEND_URL="${FRONTEND_URL:-http://localhost:5173}"

echo "Checking backend liveness at ${BACKEND_URL}/health/live..."
curl -fsS "${BACKEND_URL}/health/live"
echo ""

echo "Checking backend readiness at ${BACKEND_URL}/health/ready..."
curl -fsS "${BACKEND_URL}/health/ready"
echo ""

echo "Checking frontend proxy readiness at ${FRONTEND_URL}/health/ready..."
curl -fsS "${FRONTEND_URL}/health/ready"
echo ""

echo "All foundation smoke checks passed."
