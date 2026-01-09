# ntumctl

ntumctl is a powerful, Helm-inspired templating engine designed to simplify and automate Docker Swarm deployments. It enables you to manage complex multi-environment configurations using a clean "base + overlay" structure, ensuring your deployments are dry, reusable, and maintainable.

## 🚀 Key Features

*   **Multi-Environment Support**: Manage Dev, Staging, and Prod environments with ease using overlays.
*   **Zero-Overhead Deployment**: Automatically validates stack files and applies necessary resources (networks, configs, secrets) before deployment.
*   **Config & Secret Rotation**: Automatically detects changes in config/secret content, rotates them with unique hashes, and performs rolling updates without downtime.
*   **Infisical Integration**: Native support for fetching secrets from Infisical (CLI or API) to keep your secrets secure.
*   **Smart Pruning**: Generates stack files that only include the resources actually used by the deployed services.
*   **Validation**: Built-in validation ensures your generated stack files are syntactically correct before they reach the Swarm.

## 📦 Installation

1.  **Clone the repository:**
    ```bash
    git clone <repository-url>
    cd ntumctl
    ```

2.  **Set up the environment:**
    Use the provided Makefile to create a virtual environment and install dependencies.
    ```bash
    make setup
    ```

3.  **Verify installation:**
    ```bash
    .venv/bin/ntumctl --help
    ```

## 🛠️ Usage Guide

The tool is controlled via the `ntumctl` CLI.

### 1. Deploying Stacks
The `deploy` command is your main entry point. It handles validation, resource creation, and deployment in one go.

**Deploy everything to local:**
```bash
.venv/bin/ntumctl deploy all --env local
```

**Deploy a specific group to production:**
```bash
.venv/bin/ntumctl deploy wordpress --env prod
```

**Deploy with Infisical Secrets:**
```bash
.venv/bin/ntumctl deploy all --env prod --secrets-provider infisical-cli
```

**Options:**
*   `--env <env>`: Target environment (default: `local`).
*   `--services <list>`: Deploy only specific services (comma-separated).
*   `--secrets-provider`: Source for secrets (`file`, `infisical-cli`, `infisical-api`).
*   `--skip-resources`: Skip the automatic resource application step (use with caution).

### 2. Dry-Run (Simulate Deployment)
Generate the final stack file and validate it without making any changes to the Swarm. This is the recommended way to test your configuration.

```bash
.venv/bin/ntumctl deploy all --env prod --dry-run
```
The generated file will be saved to `final/prod-all-stack.yml` and validated against the Docker schema.

> **Note:** The legacy `compose` command is also available but `deploy --dry-run` is preferred.

### 3. Managing Resources
You can manage resources (networks, volumes, configs, secrets) independently if needed.

**Apply all infrastructure resources (networks, configs, volumes):**
```bash
.venv/bin/ntumctl apply resources --env local
```

**Sync only secrets from Infisical:**
```bash
.venv/bin/ntumctl apply secrets --from infisical-cli --env prod
```

## 📂 Directory Structure

```
ntumctl/
├── base/                   # Base service definitions (YAML)
│   ├── web/                # Service groups
│   └── wordpress/
├── overlays/               # Environment-specific overrides
│   ├── local/
│   │   ├── values.yml      # Variable values
│   │   ├── override.yml    # Service overrides
│   │   └── secrets/        # Local file-based secrets
│   └── prod/
├── default/                # Default configuration data
│   ├── config_data/        # Raw config files (e.g., traefik.toml)
│   └── configs.yml         # Config definitions
└── src/                    # Source code
```

## 🔐 Secret Management

### File-Based (Local/Dev)
Place secret files in `overlays/<env>/secrets/`. The filename becomes the secret name (e.g., `db_password.txt` -> `db_password`).

### Infisical (Prod)
1.  Define your secret mapping in `default/secrets/infisical.yml`.
2.  Set the required environment variables:
    *   `INFISICAL_TOKEN`
    *   `INFISICAL_PROJECT_ID`
    *   `INFISICAL_API_URL` (if using API provider)
3.  Run deploy with `--secrets-provider infisical-cli` or `infisical-api`.

## 🔄 Config Rotation
To update a config file (e.g., `traefik.toml`):
1.  Modify the file in `default/config_data/` or `overlays/<env>/config_data/`.
2.  Run `ntumctl deploy ...`.
3.  The tool calculates the new hash, creates a new config (e.g., `traefik_v1_a1b2c3`), and updates the service to use it. Swarm handles the rolling update.

## 🤝 Contributing
1.  Fork the repository.
2.  Create a feature branch.
3.  Submit a Pull Request.