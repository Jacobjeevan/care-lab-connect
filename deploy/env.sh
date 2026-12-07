# shellcheck shell=bash
# Dedicated, synthetic CARE environment. Source this from bash.
LC_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
export LC_ROOT
export LC_STATE="$LC_ROOT/.demo"
export CARE_SRC="${LC_UPSTREAM:-$LC_ROOT/../upstream}/care"
export CARE_FE_SRC="${LC_UPSTREAM:-$LC_ROOT/../upstream}/care_fe"
mkdir -p -m 700 "$LC_STATE"
(
    umask 077
    set -o noclobber
    if [[ ! -e "$LC_STATE/secrets.env" ]]; then
        python3 - <<'PY' > "$LC_STATE/secrets.env"
import secrets
for name in ("LABCONNECT_DB_PASSWORD", "DJANGO_SECRET_KEY"):
    print("export " + name + "=" + secrets.token_hex(32))
PY
    fi
)
source "$LC_STATE/secrets.env"
export PATH="$LC_ROOT/.venv/bin:$PATH"
export PYTHONPATH="$LC_ROOT:$CARE_SRC"
export DATABASE_URL="postgres://labconnect:$LABCONNECT_DB_PASSWORD@127.0.0.1:${LABCONNECT_PG_PORT:-55439}/labconnect"
export REDIS_URL="redis://127.0.0.1:${LABCONNECT_REDIS_PORT:-56389}/0"
export CELERY_BROKER_URL="$REDIS_URL"
export DJANGO_SETTINGS_MODULE="deploy.demo_settings"
export ADDITIONAL_PLUGS='[{"name":"labconnect","package_name":"care-labconnect","version":"==0.4.0"}]'
export LABCONNECT_TENANT=labconnect-synthetic
export LABCONNECT_DEMO=True
export CARE_URL="http://127.0.0.1:9000"
export CURRENT_DOMAIN="localhost:3000"
export BACKEND_DOMAIN="127.0.0.1:9000"
export AWS_EC2_METADATA_DISABLED=true
export ENABLE_PROMETHEUS_METRICS=False
export LC_DEMO_OWNER="$LC_ROOT"
export COMPOSE_PROJECT_NAME="labconnect$(python3 -c 'import hashlib,os;print(hashlib.sha256(os.fsencode(os.environ["LC_ROOT"])).hexdigest()[:12])')"
export COMPOSE_FILE="$LC_ROOT/deploy/compose.yaml"
export SNOWSTORM_DEPLOYMENT_URL=http://127.0.0.1:9015/fhir
export PATH="$LC_STATE/go/bin:$PATH"
export CARE_FE_DIR="$CARE_FE_SRC"
export LABCONNECT_LEGACY_UI="$LC_STATE/archived-ui/frontend"
export LAB_OPERATOR_FILE="$LC_STATE/operator.json"
export LAB_SEED_FILE="$LC_STATE/seed.json"
export LAB_UI_EVIDENCE="$LC_ROOT/evidence/frontend-operator.json"
