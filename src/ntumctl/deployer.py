import logging
import sys
import time
from pathlib import Path
from .utils import yaml, CommandExecutor
from .builder import compose_stack
from .resources import apply_all_resources

def save_stack(stack: dict, final_dir: Path, stack_name: str) -> Path:
    final_dir.mkdir(parents=True, exist_ok=True)
    final_file = final_dir / f"{stack_name}.yml"
    logging.info(f"Saving final stack to: {final_file}")
    with open(final_file, 'w') as f: yaml.dump(stack, f)
    return final_file

def deploy_stack(stack_file: Path, stack_name: str, executor: CommandExecutor) -> bool:
    """Deploys a stack and then lists its services."""
    logging.info(f"Deploying stack '{stack_name}' from file {stack_file}...")
    deploy_file_path = str(stack_file)
    if executor.is_remote:
        remote_path = f"/tmp/{stack_file.name}"
        executor.copy_file(stack_file, remote_path)
        deploy_file_path = remote_path
    
    command = [
        "docker", "stack", "deploy",
        "--compose-file", deploy_file_path,
        "--with-registry-auth",
        "--detach=true",
        stack_name
    ]
    ok, _, stderr = executor.run(command)
    
    if not ok:
        logging.error(f"Deployment failed for stack '{stack_name}'! Reason: {stderr}")
        return False
    
    logging.info("Docker stack deploy command executed successfully.")
    
    # --- NEW VERIFICATION LOGIC ---
    logging.info("Waiting a moment before verifying services...")
    time.sleep(5) # Give the swarm a moment to start processing
    
    logging.info(f"--- Current status for stack '{stack_name}' ---")
    verify_command = ["docker", "service", "ls", "--filter", f"label=com.docker.stack.namespace={stack_name}"]
    _, stdout, _ = executor.run(verify_command)
    print(stdout) # Print directly to console for clean output
    # --- END VERIFICATION LOGIC ---
    
    return True

def validate_stack(stack_file: Path, executor: CommandExecutor) -> bool:
    """Validates the generated stack file using docker stack config."""
    logging.info(f"Validating stack file: {stack_file}")
    command = ["docker", "stack", "config", "--compose-file", str(stack_file)]
    ok, stdout, stderr = executor.run(command)
    
    if not ok:
        logging.error(f"Validation failed for {stack_file}:\n{stderr}")
        return False
    
    logging.info("Stack file validation successful (syntax check).")
    return True

def main(args):
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
    try:
        executor = CommandExecutor()
        services_filter = [s.strip() for s in args.services.split(',')] if args.services else None
        
        final_stack = compose_stack(
            base_dir=Path(args.base), 
            default_dir=Path(args.default), 
            overlays_dir=Path(args.overlays),
            env=args.env, 
            group=args.group, 
            services_filter=services_filter
        )

        if args.stack_name: stack_name = args.stack_name
        elif args.group: stack_name = f"{args.env}-{args.group}-stack"
        else: stack_name = f"{args.env}-stack"

        stack_file = save_stack(final_stack, Path("final"), stack_name)

        if args.action == "deploy":
            if not validate_stack(stack_file, executor):
                logging.error("Stack validation failed. Aborting deployment.")
                sys.exit(1)
            
            if args.dry_run:
                logging.info("Dry run enabled. Skipping resource application and deployment.")
                logging.info(f"Stack file generated and validated successfully at: {stack_file}")
                return

            # --- AUTO-APPLY RESOURCES ---
            if not args.skip_resources:
                logging.info("Automatically applying infrastructure resources...")
                apply_all_resources(
                    env=args.env,
                    default_dir=Path(args.default),
                    overlays_dir=Path(args.overlays),
                    resource_type='all',
                    secrets_provider=args.secrets_provider,
                    service_filter=None # We apply all resources for the env to be safe
                )
            # ----------------------------

            if not deploy_stack(stack_file, stack_name, executor):
                sys.exit(1)
        elif args.action == "compose":
            if not validate_stack(stack_file, executor):
                sys.exit(1)
                
    except Exception as e:
        logging.error(f"An unhandled error occurred: {e}", exc_info=args.debug)
        sys.exit(1)