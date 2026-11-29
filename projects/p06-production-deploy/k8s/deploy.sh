#!/usr/bin/env bash
# Part 10: deploy the app to the local Kubernetes cluster (OrbStack). Run from anywhere:
#   projects/p06-production-deploy/k8s/deploy.sh
# Needs API_KEY in projects/p06-production-deploy/.env (or exported in your shell).
set -euo pipefail  # stop at the first error, or at an unset variable

P06_DIR="$(cd "$(dirname "$0")/.." && pwd)"
REPO_DIR="$(cd "$P06_DIR/../.." && pwd)"
NS=p06                       # everything goes in its own namespace: easy to see, easy to delete
TAG="${TAG:-v1}"
export KUBECONTEXT=orbstack  # never deploy to some other cluster by mistake
k() { kubectl --context "$KUBECONTEXT" -n "$NS" "$@"; }

# 1. Build the image. OrbStack's cluster sees local Docker images, so no registry is needed.
docker build -t "p06-agent:$TAG" -f "$P06_DIR/Dockerfile" "$REPO_DIR"

# 2. Namespace (create-or-keep: "apply" makes it safe to run this script again).
kubectl --context "$KUBECONTEXT" create namespace "$NS" --dry-run=client -o yaml \
  | kubectl --context "$KUBECONTEXT" apply -f -

# 3. Secret from .env. Created from the values on the fly, so no file holds them.
# A variable already set in the shell wins over .env. Quotes around a value in .env
# (KEY="abc") are removed, as python-dotenv does; otherwise they'd end up inside the secret.
from_env() {
  if [ -n "${!1:-}" ]; then echo "${!1}"; else
    grep "^$1=" "$P06_DIR/.env" 2>/dev/null | cut -d= -f2- | sed -e 's/^"\(.*\)"$/\1/' -e "s/^'\(.*\)'$/\1/"
  fi
}
k create secret generic p06-secrets \
  --from-literal=API_KEY="$(from_env API_KEY)" \
  --from-literal=LANGFUSE_PUBLIC_KEY="$(from_env LANGFUSE_PUBLIC_KEY)" \
  --from-literal=LANGFUSE_SECRET_KEY="$(from_env LANGFUSE_SECRET_KEY)" \
  --dry-run=client -o yaml | k apply -f -

# 4. The app: disk, Service, Deployment (with this folder's path and the image tag filled in).
k apply -f "$P06_DIR/k8s/storage.yaml" -f "$P06_DIR/k8s/service.yaml" \
  -f "$P06_DIR/k8s/prometheus.yaml"  # part 13: monitoring
sed -e "s|__P06_DIR__|$P06_DIR|g" -e "s|__REPO_DIR__|$REPO_DIR|g" -e "s|p06-agent:v1|p06-agent:$TAG|" \
  "$P06_DIR/k8s/deployment.yaml" | k apply -f -

# 5. Wait until the new pod is Ready (startup + readiness probes passed).
k rollout status deployment/p06-agent --timeout=300s
echo "Deployed. Reach it with: kubectl -n $NS port-forward svc/p06-agent 8010:80"
echo "Prometheus:              kubectl -n $NS port-forward svc/prometheus 9091:9090"
