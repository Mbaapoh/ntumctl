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


# --- Test 2: Production Group Deployment with Infisical ---
echo "---
--- TEST 2: Deploying 'enkap' group to 'prod' with Infisical secrets...
---"
# Clean up previous prod deployments
.venv/bin/ntumctl deploy enkap --env prod && docker stack rm prod-enkap-stack || true

# Apply all resources for 'prod' using Infisical
.venv/bin/ntumctl apply resources --env prod
# Note: Infisical sync might fail locally if not configured, allowing to proceed
.venv/bin/ntumctl apply secrets --from infisical-cli --env prod || true

# Deploy only the 'enkap' group
.venv/bin/ntumctl deploy enkap --env prod

# Verify the result
echo "--- Verifying prod 'enkap' deployment... ---"
docker service ls | grep "prod-enkap-stack"
sleep 10


# --- Test 3: Specific Service Deployment ---
echo "---
--- TEST 3: Updating only 'redis' service in 'enkap' group...
---"
# Deploy just one service from the group
.venv/bin/ntumctl deploy enkap --env prod --services redis

# Verify the result
echo "--- Verifying service update... ---"
docker service ls | grep "prod-enkap-stack"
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
