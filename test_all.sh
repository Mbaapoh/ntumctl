#!/bin/bash
# A script to test all features of the swarmctl deployer.
# Fails immediately if any command fails.
set -euxo pipefail

# --- Test 1: Full Local Deployment with File-based Secrets ---
echo "---
--- TEST 1: Deploying 'local' environment with file-based secrets...
---"
# Clean up previous local deployments
.venv/bin/ntumctl deploy all --env local && docker stack rm local-stack || true
docker secret rm test_api_key || true
docker network rm test_net || true

# Apply all resources for the 'local' environment
.venv/bin/ntumctl apply resources --env local
.venv/bin/ntumctl apply secrets --from file --env local

# Deploy the full stack for 'local'
.venv/bin/ntumctl deploy all --env local

# Verify the result
echo "--- Verifying local deployment... ---"
docker service ls | grep "local-stack"
sleep 10





# --- Test 4: Compose command (Dry-Run) ---
echo "---
--- TEST 4: Performing a dry-run for the 'wordpress' group...
---"
# Generate the stack file without deploying
.venv/bin/ntumctl compose wordpress --env prod

# Show the content of the generated file
echo "--- Generated file: final/prod-wordpress-stack.yml ---"
cat final/prod-wordpress-stack.yml

echo "---
--- ALL TESTS COMPLETED SUCCESSFULLY ---
---"
