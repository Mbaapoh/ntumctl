# Default values for parameters if not set in the environment
DEPLOY_ENV ?= prod
DEPLOY_GROUP ?= all
SERVICES_FILTER ?=

# Define the Python executable from the virtual environment
VENV_DIR = .venv
PYTHON = $(VENV_DIR)/bin/python
VENV_ACTIVATE = . $(VENV_DIR)/bin/activate

# Phony targets don't represent files
.PHONY: all setup install-deps verify-env init-infisical validate-config prepare-deployment check-stacks deploy verify-status clean help

# Default target
all: help

# Setup the virtual environment and install dependencies
setup: $(VENV_DIR)/bin/activate
$(VENV_DIR)/bin/activate: pyproject.toml
	python3 -m venv $(VENV_DIR)
	$(PYTHON) -m pip install --upgrade pip
	$(PYTHON) -m pip install .
	touch $(VENV_DIR)/bin/activate

# Install Infisical CLI if not present (Ubuntu-compatible)
install-deps:
	@if ! command -v infisical >/dev/null 2>&1; then \
		sudo curl -1sLf 'https://artifacts-cli.infisical.com/setup.deb.sh' | sudo -E bash && sudo apt-get update -y && sudo apt-get install -y infisical; \
	fi
	@echo "[setup] infisical version: $$(infisical --version)"

# Verify environment setup
verify-env: setup
	$(VENV_ACTIVATE) && \
	$(PYTHON) --version && \
	infisical --version && \
	which $(PYTHON) && \
	$(PYTHON) -m pip --version

# Initialize Infisical authentication
init-infisical: setup
	@if [ -z "$$IF_CLIENT_ID" ] || [ -z "$$IF_CLIENT_SECRET" ]; then \
		echo "Error: IF_CLIENT_ID and IF_CLIENT_SECRET must be set"; exit 1; \
	fi
	$(VENV_ACTIVATE) && \
	INFISICAL_TOKEN=$$(infisical login --method=universal-auth --client-id="$$IF_CLIENT_ID" --client-secret="$$IF_CLIENT_SECRET" --plain --silent) && \
	echo "Infisical authentication initialized, token received: $${INFISICAL_TOKEN:0:10}..."

# Validate Swarm Deployer configuration
validate-config: setup install-deps
	$(VENV_ACTIVATE) && \
	$(PYTHON) -m ntumctl --help && \
	$(PYTHON) -m ntumctl resources --env $(DEPLOY_ENV) --secrets-provider infisical-cli

# Prepare deployment (compose stack file)
prepare-deployment: setup install-deps
	$(VENV_ACTIVATE) && \
	COMPOSE_CMD="$(PYTHON) -m ntumctl stack compose --env $(DEPLOY_ENV)"; \
	if [ "$(DEPLOY_GROUP)" != "all" ]; then COMPOSE_CMD="$$COMPOSE_CMD --group $(DEPLOY_GROUP)"; fi; \
	if [ -n "$(SERVICES_FILTER)" ]; then COMPOSE_CMD="$$COMPOSE_CMD --services $(SERVICES_FILTER)"; fi; \
	$$COMPOSE_CMD

# Check existing stacks on Swarm manager
check-stacks:
	ssh -i /var/lib/jenkins/.ssh/swarm_deploy_key -o StrictHostKeyChecking=no root@10.0.12.22 'docker stack ls' || true
	ssh -i /var/lib/jenkins/.ssh/swarm_deploy_key -o StrictHostKeyChecking=no root@10.0.12.22 'docker service ls' || true

# Execute deployment
deploy: setup install-deps init-infisical
	$(VENV_ACTIVATE) && \
	$(PYTHON) -m ntumctl resources --env $(DEPLOY_ENV) --secrets-provider infisical-cli && \
	DEPLOY_CMD="$(PYTHON) -m ntumctl stack deploy --env $(DEPLOY_ENV)"; \
	if [ "$(DEPLOY_GROUP)" != "all" ]; then DEPLOY_CMD="$$DEPLOY_CMD --group $(DEPLOY_GROUP)"; fi; \
	if [ -n "$(SERVICES_FILTER)" ]; then DEPLOY_CMD="$$DEPLOY_CMD --services $(SERVICES_FILTER)"; fi; \
	$$DEPLOY_CMD

# Verify deployment status
verify-status:
	sleep 30
	ssh -i /var/lib/jenkins/.ssh/swarm_deploy_key -o StrictHostKeyChecking=no root@10.0.12.22 'docker stack ls'
	ssh -i /var/lib/jenkins/.ssh/swarm_deploy_key -o StrictHostKeyChecking=no root@10.0.12.22 'docker service ls'

# Clean up the project
clean:
	rm -rf $(VENV_DIR)

# Help message
help:
	@echo "Usage: make [target]"
	@echo "Targets:"
	@echo "  setup            - Create virtualenv and install dependencies."
	@echo "  install-deps     - Install Infisical CLI if not present (Ubuntu)."
	@echo "  verify-env       - Verify the environment setup."
	@echo "  init-infisical   - Initialize Infisical authentication (requires IF_CLIENT_ID and IF_CLIENT_SECRET)."
	@echo "  validate-config  - Validate Swarm Deployer configuration."
	@echo "  prepare-deployment - Prepare deployment by composing the stack file."
	@echo "  check-stacks     - Check existing stacks on the Swarm manager."
	@echo "  deploy           - Execute the full deployment."
	@echo "  verify-status    - Verify deployment status."
	@echo "  clean            - Remove virtualenv and temporary files."