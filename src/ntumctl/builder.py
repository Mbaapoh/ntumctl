import logging
from pathlib import Path
from typing import List, Dict, Set
from ruamel.yaml.comments import CommentedMap
from .utils import yaml, load_yaml_file, render_template, deep_merge, resolve_config_file, calculate_hash

def _get_used_resources(services: dict) -> Dict[str, Set[str]]:
    """Analyzes services to find all unique resources they use."""
    used = {'networks': set(), 'volumes': set(), 'configs': set(), 'secrets': set()}
    if not services: return used
    for service_def in services.values():
        for net in service_def.get('networks', []): used['networks'].add(net)
        for vol in service_def.get('volumes', []):
            if ':' in vol and not vol.startswith(('.', '/')): used['volumes'].add(vol.split(':')[0])
        for res_type in ['configs', 'secrets']:
            for item in service_def.get(res_type, []):
                used[res_type].add(item if isinstance(item, str) else item.get('source'))
    return used

def load_values_hierarchy(default_dir: Path, overlays_dir: Path, env: str, group: str = None) -> dict:
    """Loads values with correct precedence: default -> env -> group."""
    env_dir = overlays_dir / env
    values = load_yaml_file(default_dir / "values.yml")
    values = deep_merge(values, load_yaml_file(env_dir / "values.yml"))
    if group and group != "all":
        for values_file in sorted((env_dir / group).glob("**/values.yml")):
            values = deep_merge(values, load_yaml_file(values_file))
    return values

def compose_stack(base_dir: Path, default_dir: Path, overlays_dir: Path, env: str, group: str = None, services_filter: List[str] = None) -> dict:
    """Composes a stack and prunes unused resources."""
    values = load_values_hierarchy(default_dir, overlays_dir, env, group)
    full_stack = CommentedMap()
    env_dir = overlays_dir / env
    
    # Correctly handle 'all' group by default
    path_to_scan = base_dir
    if group and group != "all":
        path_to_scan = base_dir / group
        if not path_to_scan.is_dir(): raise FileNotFoundError(f"Group dir not found: {path_to_scan}")
        logging.info(f"Targeting service group: {group}")
    else:
        logging.info("Targeting all service groups.")

    for base_file in sorted(path_to_scan.rglob("*.yml")):
        try:
            rendered_content = render_template(base_file.read_text(), values)
            service_data = yaml.load(rendered_content) or {}
            full_stack = deep_merge(full_stack, service_data)
        except Exception as e:
            logging.error(f"Failed to process {base_file}: {e}")
            raise

    # Apply overrides
    global_override_path = env_dir / "override.yml"
    if global_override_path.exists():
        logging.info(f"Applying global override from {global_override_path}")
        override_data = load_yaml_file(global_override_path)
        if "services" in override_data:
            full_stack["services"] = deep_merge(full_stack.get("services", {}), override_data["services"])
        # Merge other top-level keys (networks, volumes, etc.)
        for key in override_data:
            if key != "services":
                full_stack[key] = deep_merge(full_stack.get(key, {}), override_data[key])
    if group and group != "all":
        group_override_dir = env_dir / group
        if group_override_dir.is_dir():
            for override_file in sorted(group_override_dir.glob("**/override.yml")):
                logging.info(f"Applying group-specific override from {override_file}")
                override_data = load_yaml_file(override_file)
                if "services" in override_data:
                    full_stack["services"] = deep_merge(full_stack.get("services", {}), override_data["services"])
                # Merge other top-level keys
                for key in override_data:
                    if key != "services":
                        full_stack[key] = deep_merge(full_stack.get(key, {}), override_data[key])

    # --- Config Rotation Logic ---
    # Load config definitions to resolve paths
    config_defs = deep_merge(load_yaml_file(default_dir / "configs.yml"), load_yaml_file(overlays_dir / env / "configs.yml"))
    
    # Map original names to rotated names
    rotated_names = {}
    
    if "configs" in full_stack and "configs" in config_defs:
        for name, config_entry in list(full_stack["configs"].items()):
            # Only rotate external configs that we manage
            if config_entry.get("external") is True:
                definition = config_defs["configs"].get(name)
                if definition:
                    file_path = resolve_config_file(name, definition, default_dir, overlays_dir, env)
                    if file_path:
                        content_hash = calculate_hash(file_path.read_bytes())
                        new_name = f"{name}_{content_hash}"
                        rotated_names[name] = new_name
                        
                        # Update the top-level config key
                        full_stack["configs"][new_name] = full_stack["configs"].pop(name)
                        full_stack["configs"][new_name]["name"] = new_name # Explicitly set the name property for Swarm
                        logging.debug(f"Rotated config '{name}' to '{new_name}'")

    # Update references in services
    if rotated_names and "services" in full_stack:
        for svc_name, svc_def in full_stack["services"].items():
            if "configs" in svc_def:
                new_configs = []
                for cfg in svc_def["configs"]:
                    if isinstance(cfg, str):
                        new_configs.append(rotated_names.get(cfg, cfg))
                    elif isinstance(cfg, dict):
                        src = cfg.get("source")
                        if src in rotated_names:
                            cfg["source"] = rotated_names[src]
                        new_configs.append(cfg)
                svc_def["configs"] = new_configs

    # Filter and prune
    # Filter and prune
    final_services = full_stack.get("services", {})
    if services_filter:
        final_services = {name: svc for name, svc in final_services.items() if name in services_filter}
    
    pruned_stack = CommentedMap({'services': final_services})
    used_resources = _get_used_resources(final_services)
    for res_type in ['networks', 'volumes', 'configs', 'secrets']:
        if res_type in full_stack and used_resources.get(res_type):
            pruned_stack[res_type] = {name: full_stack[res_type][name] for name in used_resources[res_type] if name in full_stack.get(res_type, {})}
    
    return pruned_stack