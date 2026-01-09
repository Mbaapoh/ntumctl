import copy
import logging
import re
import os
import subprocess
import sys
from pathlib import Path
from typing import Tuple, Optional
import hashlib

from jinja2 import Environment, StrictUndefined
from ruamel.yaml import YAML

# Configure YAML object
yaml = YAML()
yaml.default_flow_style = False
yaml.preserve_quotes = True
yaml.indent(mapping=2, sequence=4, offset=2)

class CommandExecutor:
    """Handles executing commands either locally or remotely via SSH."""
    def __init__(self):
        self.is_remote = os.getenv("SWARM_MANAGER") and os.getenv("SSH_IDENTITY_FILE")
        if self.is_remote:
            self.manager = os.getenv('SWARM_MANAGER')
            self.ssh_key = os.getenv('SSH_IDENTITY_FILE')
            self.ssh_prefix = ['ssh', '-i', self.ssh_key, '-o', 'StrictHostKeyChecking=no', f'root@{self.manager}']
            logging.info(f"Command Executor is in REMOTE mode, targeting {self.manager}")
        else:
            logging.info("Command Executor is in LOCAL mode.")

    def run(self, cmd: list, input_data: str = None) -> Tuple[bool, str, str]:
        """Runs a command, wrapping it in SSH if in remote mode."""
        full_cmd = cmd
        if self.is_remote and (cmd[0] == 'docker' or cmd[0] == 'infisical'):
            remote_cmd_str = ' '.join(f"'{arg}'" if ' ' in arg else arg for arg in cmd)
            full_cmd = self.ssh_prefix + [remote_cmd_str]
        
        try:
            result = subprocess.run(full_cmd, input=input_data, capture_output=True, text=True, check=False)
            if result.returncode != 0:
                if "no such" not in result.stderr.lower():
                    logging.error(f"Command failed: {' '.join(full_cmd)}\nStderr: {result.stderr.strip()}")
                return False, result.stdout.strip(), result.stderr.strip()
            return True, result.stdout.strip(), result.stderr.strip()
        except FileNotFoundError:
            logging.error(f"'{cmd[0]}' command not found on execution host."); sys.exit(1)

    def copy_file(self, source_path: Path, dest_path: str):
        if not self.is_remote: return
        logging.info(f"Copying file '{source_path}' to remote '{dest_path}'...")
        scp_cmd = ['scp', '-i', self.ssh_key, '-o', 'StrictHostKeyChecking=no', str(source_path), f"root@{self.manager}:{dest_path}"]
        result = subprocess.run(scp_cmd, check=False, capture_output=True, text=True)
        if result.returncode != 0:
            logging.error(f"SCP command failed: {result.stderr}"); raise RuntimeError("Failed to copy file.")

def load_yaml_file(filepath: Path) -> dict:
    if not filepath.exists(): return {}
    try: return yaml.load(filepath.read_text()) or {}
    except Exception as e: logging.error(f"Failed to load YAML file {filepath}: {e}"); raise

def render_template(content: str, context: dict) -> str:
    try: return Environment(undefined=StrictUndefined).from_string(content).render(context)
    except Exception as e: logging.error(f"Template rendering failed: {e}"); raise

def deep_merge(base: dict, override: dict) -> dict:
    """
    Recursively merge two dictionaries, correctly combining nested lists.
    """
    merged = base.copy()
    for key, val in override.items():
        if key in merged and isinstance(merged.get(key), dict) and isinstance(val, dict):
            merged[key] = deep_merge(merged[key], val)
        elif key in merged and isinstance(merged.get(key), list) and isinstance(val, list):
            # If both are lists, combine them, avoiding duplicates
            merged[key].extend(v for v in val if v not in merged[key])
        else:
            # Otherwise, the override value takes precedence
            merged[key] = val
    return merged

def resolve_config_file(name: str, definition: dict, default_dir: Path, overlays_dir: Path, env: str) -> Optional[Path]:
    """Resolves the absolute path to a config file based on its definition."""
    source_file_path_str = definition.get("file")
    if not source_file_path_str: return None
    
    source_path = Path(source_file_path_str)
    group_name = source_path.parts[0]
    
    overlay_config_file = overlays_dir / env / group_name / "config_data" / source_path.name
    default_config_file = default_dir / "config_data" / source_file_path_str
    
    if overlay_config_file.exists(): return overlay_config_file
    if default_config_file.exists(): return default_config_file
    return None

def calculate_hash(content: bytes) -> str:
    """Calculates a short SHA256 hash of the content."""
    return hashlib.sha256(content).hexdigest()[:12]