#!/usr/bin/env bash
# Updates the CODE of existing Lambda functions (nagalakshmi-<service>) — does
# NOT touch their configuration, IAM role, VPC, env vars, or anything else.
# Each service's deployment package = its own app/ + a copy of the shared
# api/utils/ (as a sibling "utils" package) + dependencies installed for the
# Lambda runtime (Python 3.12, arm64 — see requirements.txt per service).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
API_DIR="$SCRIPT_DIR/api"
BUILD_DIR="$SCRIPT_DIR/.build"
SERVICES=(auth-service customer-service order-service)
LAMBDA_PREFIX="nagalakshmi-"
PYTHON_VERSION="3.12"
LAMBDA_PLATFORM="manylinux2014_aarch64"  # Python 3.12, arm64

rm -rf "$BUILD_DIR"
mkdir -p "$BUILD_DIR"

for svc in "${SERVICES[@]}"; do
  echo "=== Building $svc ==="
  pkg_dir="$BUILD_DIR/$svc"
  mkdir -p "$pkg_dir"

  pip install \
    --quiet \
    --platform "$LAMBDA_PLATFORM" \
    --target "$pkg_dir" \
    --python-version "$PYTHON_VERSION" \
    --only-binary=:all: \
    --upgrade \
    -r "$API_DIR/services/$svc/requirements.txt"

  # App code + shared utils, both at the zip root (mirrors local dev's
  # PYTHONPATH setup — see README.md — so `from utils.x import y` resolves
  # identically in both environments).
  cp -r "$API_DIR/services/$svc/app" "$pkg_dir/app"
  cp -r "$API_DIR/utils" "$pkg_dir/utils"

  zip_path="$BUILD_DIR/$svc.zip"
  (cd "$pkg_dir" && zip -r -q "$zip_path" .)

  function_name="${LAMBDA_PREFIX}${svc}"
  echo "Deploying $svc -> Lambda function: $function_name"
  aws lambda update-function-code \
    --function-name "$function_name" \
    --zip-file "fileb://$zip_path" \
    --output text \
    --query "LastUpdateStatus"
done

echo ""
echo "All services deployed. Function configuration (env vars, IAM role, VPC, etc.) was not touched —"
echo "set/update those once via the console or 'aws lambda update-function-configuration' separately."
