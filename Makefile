# =============================================================================
#  Palisade - a secure, self-hosted LLM inference platform
#  Run `make help` to see everything available.
# =============================================================================

SHELL := /bin/bash
.DEFAULT_GOAL := help

# --- configuration -----------------------------------------------------------
CLUSTER    ?= palisade
K3S_TAG    ?= v1.36.4-k3s1
K3S_IMAGE  ?= palisade/k3s-nvidia:$(K3S_TAG)
CTX        := k3d-$(CLUSTER)

# Colours (disabled when not a TTY)
ifneq (,$(findstring xterm,$(TERM)))
  C := \033[36m
  G := \033[32m
  Y := \033[33m
  R := \033[0m
else
  C :=
  G :=
  Y :=
  R :=
endif

.PHONY: help doctor tools k3s-image up up-lite up-full down nuke gitops check-time \
        gpu-cdi gpu-check cluster-info docs-export kubeconfig test test-alert-rules lint fmt clean \
        demo dashboards tunnel tunnel-status tunnel-down

# --- meta --------------------------------------------------------------------

help: ## Show this help
	@echo ""
	@echo -e "  $(G)Palisade$(R) - make targets"
	@echo ""
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| sort \
		| awk 'BEGIN {FS = ":.*?## "} {printf "  $(C)%-16s$(R) %s\n", $$1, $$2}'
	@echo ""
	@echo -e "  Cluster: $(Y)$(CLUSTER)$(R)   Profile targets: up-lite / up-full"
	@echo ""

doctor: ## Verify every required tool is installed and the GPU is reachable
	@bash scripts/doctor.sh

tools: ## Install the full toolchain (idempotent)
	@bash scripts/install-tools.sh

# --- cluster lifecycle -------------------------------------------------------

k3s-image: ## Build the custom k3s node image with the NVIDIA container runtime
	@bash scripts/build-k3s-image.sh

up: up-lite ## Alias for up-lite

up-lite: ## Create the cluster + GPU support (fits comfortably in 16GB)
	@PROFILE=lite bash scripts/cluster-up.sh

up-full: ## Identical to up-lite - M4's observability stack measured small enough to always run via gitops (ADR 0023)
	@PROFILE=full bash scripts/cluster-up.sh

check-time: ## Fail if a tracked file has a calendar date or schedule wording (project rule)
	@! git grep -n -I -E '\b20[0-9]{2}-[01][0-9]-[0-3][0-9]\b|\b(Day|Days|Week|Weeks) [0-9]|\b[0-9]+ (working )?(days|weeks)\b|\bCompleted on\b' \
	  -- ':!*.lock' ':!*.lock.hcl' ':!*.sigstore.json' ':!documentation/*.docx' ':!documentation/_build/verify_*.py' \
	  || { echo "time references found (see docs/CONVENTIONS.md: tracked by goal, not schedule)"; exit 1; }
	@echo "check-time: clean"

gitops: ## Bootstrap age key + Argo CD + Kyverno + root app, wait until all Synced (M3)
	@bash scripts/gitops-up.sh

down: ## Delete the cluster (images and volumes are kept)
	@bash scripts/cluster-down.sh

nuke: ## Delete the cluster AND its registry/volumes
	@bash scripts/cluster-down.sh --purge

kubeconfig: ## Point kubectl at this cluster
	@k3d kubeconfig merge $(CLUSTER) --kubeconfig-switch-context >/dev/null
	@echo "kubectl context is now $(CTX)"

cluster-info: ## Show nodes, GPU capacity and running pods
	@kubectl --context $(CTX) get nodes -o wide
	@echo ""
	@kubectl --context $(CTX) get nodes -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.status.allocatable.nvidia\.com/gpu}{"\n"}{end}' \
		| awk 'BEGIN{printf "%-24s %s\n","NODE","ALLOCATABLE GPUs"} {printf "%-24s %s\n", $$1, ($$2==""?"0":$$2)}'
	@echo ""
	@kubectl --context $(CTX) get pods -A

# --- demo (M5) ---------------------------------------------------------------

demo: ## End-to-end walkthrough against the live cluster (DEMO_CHAOS=0 skips the vLLM kill)
	@bash scripts/demo.sh

dashboards: ## Port-forward Grafana to http://localhost:3000 (Ctrl-C to stop)
	@echo "Grafana -> http://localhost:3000  (user admin; password is key GF_SECURITY_ADMIN_PASSWORD of Secret monitoring/grafana-admin, SOPS-encrypted in deploy/observability-secrets/)"
	@kubectl --context $(CTX) -n monitoring port-forward svc/grafana 3000:3000

tunnel: ## Put the gateway on a public Cloudflare Quick Tunnel URL - opt-in, demo tenant only (ADR 0026)
	@bash scripts/tunnel.sh up

tunnel-status: ## Is the public tunnel up, and does its URL answer
	@bash scripts/tunnel.sh status

tunnel-down: ## Stop the public tunnel
	@bash scripts/tunnel.sh down

# --- documentation -----------------------------------------------------------

docs-export: ## Copy the documents to the folder named by DOCS_EXPORT_DIR
	@bash scripts/export-docs.sh

# --- verification ------------------------------------------------------------

gpu-cdi: ## (Re)wire the GPU into the running cluster via CDI (WSL2)
	@bash scripts/setup-gpu-cdi.sh

gpu-check: ## Run a pod that must see the RTX 3050 (M0 acceptance test)
	@bash scripts/gpu-check.sh

cuda-check: ## Run a pod that must execute a real CUDA kernel (M1 acceptance test, part 1)
	@bash scripts/cuda-check.sh

vllm-up: ## Deploy vLLM serving Qwen3-0.6B in-cluster (M1 acceptance test, part 2)
	@bash scripts/vllm-up.sh

vllm-logs: ## Tail the in-cluster vLLM pod's logs
	@kubectl --context k3d-palisade logs -f -l app.kubernetes.io/name=vllm

vllm-down: ## Remove the in-cluster vLLM deployment (the HF cache PVC is kept)
	@kubectl --context k3d-palisade delete -f k8s/vllm.yaml --ignore-not-found

test: ## Run the unit test suite (no GPU needed - the gateway's tests mock the upstream)
	@cd services/gateway && \
	if [ ! -d .venv ]; then python3 -m venv .venv; fi && \
	.venv/bin/pip install -q --require-hashes -r requirements-dev.txt && \
	.venv/bin/python -m pytest -q

test-alert-rules: ## promtool test rules against the real alert rules - no cluster needed
	@bash tests/prometheus/extract_and_test.sh

lint: ## Lint everything that has a linter - exits non-zero on a finding, this is a gate
	@pre-commit run --all-files

fmt: ## Format code in place
	@pre-commit run --all-files --hook-stage manual || true

clean: ## Remove local build artefacts
	@find . -type d -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
	@find . -type d -name .pytest_cache -prune -exec rm -rf {} + 2>/dev/null || true
	@echo "cleaned"
