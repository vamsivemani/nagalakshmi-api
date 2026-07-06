#!/usr/bin/env bash
# Updates the CODE of existing Lambda functions (nagalakshmi-<service>) only.
# Does NOT touch configuration (memory, timeout, env vars, IAM role, VPC,
# architecture) — and can't touch architecture even if it wanted to: Lambda's
# instruction-set architecture is fixed at function creation and is not a
# settable field on UpdateFunctionConfiguration. All three functions are
# arm64 (verify with `aws lambda get-function-configuration --function-name
# X --query Architectures` — NOT `list-functions`, which can return stale
# cached Architectures data), so dependencies are built for arm64 to match.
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
LAMBDA_PLATFORM="manylinux2014_aarch64"  # Python 3.12, arm64 — matches the existing functions

AWS_CLI="${AWS_CLI:-aws}"

rm -rf "$BUILD_DIR"
mkdir -p "$BUILD_DIR"

for svc in "${SERVICES[@]}"; do
  echo "=== Building $svc ==="
  pkg_dir="$BUILD_DIR/$svc"
  mkdir -p "$pkg_dir"

  # Resolve/install into a throwaway venv, not whatever's on PATH. `pip install
  # --target` still checks the running interpreter's own site-packages when
  # resolving versions — if you have e.g. awscli installed globally (pinning
  # its own botocore), pip reports a spurious conflict against boto3 here even
  # though --target writes somewhere else entirely. A fresh venv has nothing
  # installed to conflict with, so resolution is clean regardless of what's on
  # your machine.
  venv_dir="$BUILD_DIR/venv-$svc"
  python3 -m venv "$venv_dir"

  "$venv_dir/bin/pip" install \
    --quiet \
    --platform "$LAMBDA_PLATFORM" \
    --target "$pkg_dir" \
    --python-version "$PYTHON_VERSION" \
    --only-binary=:all: \
    --upgrade \
    -r "$API_DIR/services/$svc/requirements.txt"

  # App code + shared utils, both at the zip root (mirrors local dev's
  # PYTHONPATH setup — see README.md — so `from utils.x import y` resolves
  # identically in both environments). rm -rf first: if $pkg_dir/app or
  # $pkg_dir/utils already existed as a directory, `cp -r src dst` copies
  # src INSIDE dst (nesting as dst/app) instead of replacing it — seen
  # intermittently, likely a race with something else touching .build/.
  # Forcing a clean target makes that structurally impossible either way.
  rm -rf "$pkg_dir/app" "$pkg_dir/utils"
  cp -r "$API_DIR/services/$svc/app" "$pkg_dir/app"
  cp -r "$API_DIR/utils" "$pkg_dir/utils"

  # Also strip any local __pycache__ picked up from running the service
  # locally under Python 3.11 — Lambda runs 3.12 and safely ignores/
  # recompiles mismatched .pyc anyway, but there's no reason to ship them.
  find "$pkg_dir/app" -name "__pycache__" -type d -exec rm -rf {} +
  find "$pkg_dir/utils" -name "__pycache__" -type d -exec rm -rf {} +
  find "$pkg_dir/app" -name ".DS_Store" -delete

  zip_path="$BUILD_DIR/$svc.zip"
  (cd "$pkg_dir" && zip -r -q "$zip_path" .)

  function_name="${LAMBDA_PREFIX}${svc}"

  echo "Deploying $svc -> Lambda function: $function_name"
  "$AWS_CLI" lambda update-function-code \
    --function-name "$function_name" \
    --zip-file "fileb://$zip_path" \
    --output text \
    --query "LastUpdateStatus"
  "$AWS_CLI" lambda wait function-updated --function-name "$function_name"
done

echo ""
echo "All services deployed (code only). Configuration — memory, timeout, env vars,"
echo "IAM role, VPC, architecture — was not touched; set/update those once via the"
echo "console or 'aws lambda update-function-configuration' separately."
