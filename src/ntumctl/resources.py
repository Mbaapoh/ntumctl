import logging
import sys
import hashlib
import json
import os
from pathlib import Path
from typing import Dict, List, Set, Optional
from abc import ABC, abstractmethod
from .utils import deep_merge, load_yaml_file, CommandExecutor, resolve_config_file, calculate_hash

class DockerResourceManager:
    """Manages direct interactions with the Docker daemon."""
    def __init__(self, executor: CommandExecutor):
        self.executor = executor

    def get_existing_resources(self, resource_type: str) -> set:
        ok, stdout, _ = self.executor.run(["docker", resource_type, "ls", "--format", "{{.Name}}"])
        return set(stdout.splitlines()) if ok and stdout else set()

    def get_resource_hash(self, resource_type: str, name: str) -> Optional[str]:
        """Inspects a resource and returns the hash from its label."""
        ok, inspect_json, _ = self.executor.run(["docker", resource_type, "inspect", name])
        if not ok:
            return None
        try:
            data = json.loads(inspect_json)[0]
            return data.get("Spec", {}).get("Labels", {}).get("swarm_deployer.content.sha256")
        except (json.JSONDecodeError, IndexError):
            logging.warning(f"Could not parse inspect output for {resource_type} '{name}'.")
            return None

    def create_or_update_secret(self, name: str, value: str):
        """Creates or updates a secret idempotently using a content hash."""
        new_hash = hashlib.sha256(value.encode('utf-8')).hexdigest()
        
        # --- THIS IS THE FIX ---
        # First, get a clean list of existing secrets without causing an error.
        existing_secrets = self.get_existing_resources("secret")

        if name not in existing_secrets:
            # The secret does not exist, so create it.
            logging.info(f"Creating new secret '{name}'.")
            ok, _, stderr = self.executor.run(
                ["docker", "secret", "create", f"--label=swarm_deployer.content.sha256={new_hash}", name, "-"],
                input_data=value
            )
            if not ok:
                # Log a real error if the creation fails for a reason other than "already exists".
                logging.error(f"Failed to create secret '{name}': {stderr}")
        else:
            # The secret exists, so now we inspect it to see if it needs an update.
            existing_hash = self.get_resource_hash("secret", name)
            if new_hash != existing_hash:
                logging.info(f"Secret '{name}' has changed. Re-creating...")
                self.executor.run(["docker", "secret", "rm", name])
                self.executor.run(
                    ["docker", "secret", "create", f"--label=swarm_deployer.content.sha256={new_hash}", name, "-"],
                    input_data=value
                )
            else:
                logging.debug(f"Secret '{name}' is already up-to-date.")

    def sync_networks(self, net_defs: dict):
        if not net_defs.get("networks"): return
        existing = self.get_existing_resources("network")
        for name in net_defs["networks"]:
            if name not in existing:
                logging.info(f"Creating network: {name}")
                if not self.executor.run(["docker", "network", "create", "--driver", "overlay", name])[0]:
                    raise RuntimeError(f"Failed to create critical network '{name}'. Halting.")

    def sync_volumes(self, vol_defs: dict):
        if not vol_defs.get("volumes"): return
        existing = self.get_existing_resources("volume")
        for name in vol_defs["volumes"]:
            if name not in existing:
                logging.info(f"Creating volume: {name}")
                self.executor.run(["docker", "volume", "create", name])

    def sync_configs(self, cfg_defs: dict, default_dir: Path, overlays_dir: Path, env: str):
        if not cfg_defs.get("configs"): return
        
        for name, definition in cfg_defs["configs"].items():
            file_path = resolve_config_file(name, definition, default_dir, overlays_dir, env)
            if not file_path:
                logging.error(f"Source file for config '{name}' not found. Skipping.")
                continue

            content_hash = calculate_hash(file_path.read_bytes())
            rotated_name = f"{name}_{content_hash}"
            
            if rotated_name not in self.get_existing_resources("config"):
                logging.info(f"Creating new config '{rotated_name}' from {file_path}.")
                self.executor.run(["docker", "config", "create", f"--label=swarm_deployer.content.sha256={content_hash}", rotated_name, str(file_path)])
            else:
                logging.debug(f"Config '{rotated_name}' already exists.")

class BaseSecretProvider(ABC):
    def __init__(self, executor: CommandExecutor):
        self.docker_manager = DockerResourceManager(executor)
    @abstractmethod
    def sync(self, **kwargs): raise NotImplementedError

class InfisicalCliProvider(BaseSecretProvider):
    def sync(self, services: List[Dict[str, str]], env: str):
        cli_executor = CommandExecutor()
        project_id = os.getenv("INFISICAL_PROJECT_ID")
        token = os.getenv("INFISICAL_TOKEN")

        if not all([project_id, token]):
            logging.error("INFISICAL_PROJECT_ID and INFISICAL_TOKEN environment variables must be set.")
            return

        for service in services:
            path, secret_names = service.get('path'), service.get('secrets', [])
            logging.info(f"Processing secrets via CLI for path '{path}'...")
            for name in secret_names:
                # --- THIS IS THE CORRECTED COMMAND ---
                # Explicitly pass the token to the CLI command
                command = [
                    "infisical", "secrets", "get", name,
                    "--env", env,
                    "--path", path,
                    "--projectId", project_id,
                    "--token", token, # This is the fix
                    "--plain"
                ]
                ok, value, stderr = cli_executor.run(command)
                if not ok or "not found" in value.lower() or "not found" in stderr.lower():
                    logging.error(f"Could not retrieve secret '{name}' from path '{path}'.")
                    continue
                if value.strip():
                    self.docker_manager.create_or_update_secret(name, value.strip())

# --- NEW: Infisical API Provider ---
class InfisicalApiProvider(BaseSecretProvider):
    """Fetches secrets directly from the Infisical API."""
    def sync(self, services: List[Dict[str, str]], env: str):
        api_url = os.getenv("INFISICAL_API_URL")
        project_id = os.getenv("INFISICAL_PROJECT_ID")
        token = os.getenv("INFISICAL_TOKEN")

        if not all([api_url, project_id, token]):
            logging.error("INFISICAL_API_URL, INFISICAL_PROJECT_ID, and INFISICAL_TOKEN env vars must be set for the API provider.")
            sys.exit(1)

        headers = {"Authorization": f"Bearer {token}"}

        for service in services:
            path, secret_names = service.get('path'), service.get('secrets', [])
            logging.info(f"Processing secrets via API for path '{path}'...")
            for name in secret_names:
                params = {
                    "environment": env,
                    "workspaceId": project_id,
                    "secretPath": path
                }
                endpoint = f"{api_url}/api/v3/secrets/{name}"
                try:
                    response = requests.get(endpoint, headers=headers, params=params, timeout=10)
                    response.raise_for_status()
                    
                    secret_data = response.json().get('secret', {})
                    secret_value = secret_data.get('value')

                    if secret_value:
                        self.docker_manager.create_or_update_secret(name, secret_value)
                    else:
                        logging.warning(f"Secret '{name}' from path '{path}' has an empty value.")

                except requests.exceptions.HTTPError as e:
                    logging.error(f"API Error: Could not retrieve secret '{name}'. Status: {e.response.status_code}, Response: {e.response.text}")
                except Exception as e:
                    logging.error(f"An unexpected error occurred while fetching secret '{name}': {e}")

class FileSecretProvider(BaseSecretProvider):
    def sync(self, secrets_dir: Path):
        if not secrets_dir.is_dir(): return
        for secret_file in secrets_dir.iterdir():
            if secret_file.is_file() and secret_file.stat().st_size > 0:
                name = secret_file.stem
                self.docker_manager.create_or_update_secret(name, secret_file.read_text())

def apply_all_resources(
    env: str, 
    default_dir: Path, 
    overlays_dir: Path, 
    resource_type: str = 'all', 
    secrets_provider: str = 'file',
    service_filter: str = None
):
    """
    Applies Docker resources (networks, volumes, configs, secrets) to the Swarm.
    Can be called programmatically or via CLI.
    """
    executor = CommandExecutor()
    
    # 1. Handle Secrets
    if resource_type in ['all', 'secrets']:
        if secrets_provider == 'file':
            FileSecretProvider(executor).sync(secrets_dir=(overlays_dir / env / "secrets"))
        elif secrets_provider == 'infisical-cli':
            infisical_cfg_path = default_dir / "secrets" / "infisical.yml"
            if not infisical_cfg_path.exists(): raise FileNotFoundError("infisical.yml not found.")
            
            all_svcs = load_yaml_file(infisical_cfg_path).get("services", [])
            svcs_to_sync = all_svcs
            if service_filter:
                specific = next((s for s in all_svcs if s['name'] == service_filter), None)
                if not specific: 
                    logging.error(f"Service '{service_filter}' not found in infisical.yml.")
                    # Don't exit here if called programmatically, just log error? 
                    # Or raise exception. Raising exception is safer for deployment.
                    raise ValueError(f"Service '{service_filter}' not found.")
                common = [s for s in all_svcs if s.get('common')]
                svcs_to_sync = [specific] + common
            
            InfisicalCliProvider(executor).sync(services=svcs_to_sync, env=env)

    # 2. Handle Docker Resources (Networks, Volumes, Configs)
    manager = DockerResourceManager(executor)
    
    if resource_type in ['all', 'resources', 'networks']:
        net_defs = deep_merge(load_yaml_file(default_dir / "common" / "networks.yml"), load_yaml_file(overlays_dir / env / "networks.yml"))
        manager.sync_networks(net_defs)
    
    if resource_type in ['all', 'resources', 'volumes']:
        vol_defs = deep_merge(load_yaml_file(default_dir / "common" / "volumes.yml"), load_yaml_file(overlays_dir / env / "volumes.yml"))
        manager.sync_volumes(vol_defs)
    
    if resource_type in ['all', 'resources', 'configs']:
        cfg_defs = deep_merge(load_yaml_file(default_dir / "configs.yml"), load_yaml_file(overlays_dir / env / "configs.yml"))
        manager.sync_configs(cfg_defs, default_dir, overlays_dir, env)
    
    logging.info(f"Resource application ({resource_type}) completed successfully.")

def main(args):
    """Main function for managing Docker resources based on subcommands."""
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
    
    try:
        resource_type = getattr(args, 'resource_type', 'all')
        secrets_provider = getattr(args, 'secrets_provider', 'file')
        service_filter = getattr(args, 'service', None)
        
        apply_all_resources(
            env=args.env,
            default_dir=Path(args.default),
            overlays_dir=Path(args.overlays),
            resource_type=resource_type,
            secrets_provider=secrets_provider,
            service_filter=service_filter
        )

    except Exception as e:
        logging.error(f"An unhandled error occurred: {e}", exc_info=args.debug)
        sys.exit(1)
