import argparse
import sys
from .deployer import main as deployer_main
from .resources import main as resources_main

def main():
    parser = argparse.ArgumentParser(
        prog="ntumctl",
        description="A powerful, Helm-inspired templating engine for Docker Swarm.",
        formatter_class=argparse.RawTextHelpFormatter
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # --- Base parser for arguments common to all commands ---
    base_parser = argparse.ArgumentParser(add_help=False)
    base_parser.add_argument("--env", default="local", help="Target environment.")
    base_parser.add_argument("--base", default="base", help=argparse.SUPPRESS)
    base_parser.add_argument("--default", default="default", help=argparse.SUPPRESS)
    base_parser.add_argument("--overlays", default="overlays", help=argparse.SUPPRESS)
    base_parser.add_argument("--debug", action="store_true", help=argparse.SUPPRESS)

    # --- Deploy & Compose Commands ---
    deploy_parser = subparsers.add_parser("deploy", help="Deploy a stack to an environment.", parents=[base_parser])
    deploy_parser.add_argument("group", help='The service group to deploy (e.g., wordpress, or "all").')
    deploy_parser.add_argument("--services", help="Optional: Comma-separated list of specific services.")
    deploy_parser.add_argument("--secrets-provider", choices=['file', 'infisical-cli', 'infisical-api'], default='file', help="Source for secrets (default: file).")
    deploy_parser.add_argument("--skip-resources", action="store_true", help="Skip automatic resource application.")
    deploy_parser.add_argument("--dry-run", action="store_true", help="Perform a dry run (generate and validate stack, but do not deploy).")
    deploy_parser.set_defaults(func=deployer_main, action="deploy")

    compose_parser = subparsers.add_parser("compose", help="Generate a stack file without deploying (dry-run).", parents=[base_parser])
    compose_parser.add_argument("group", help='The service group to compose (e.g., wordpress, or "all").')
    compose_parser.add_argument("--services", help="Optional: A comma-separated list of specific services.")
    compose_parser.set_defaults(func=deployer_main, action="compose")
    
    # --- 'apply' Command Group ---
    apply_parser = subparsers.add_parser("apply", help="Apply resource configurations.")
    apply_subparsers = apply_parser.add_subparsers(dest="resource_type", required=True, help="The type of resource to apply.")

    # ntumctl apply resources
    apply_subparsers.add_parser('resources', help='Apply infrastructure resources (networks, configs, volumes).', parents=[base_parser]).set_defaults(func=resources_main)

    # ntumctl apply secrets
    apply_secrets_parser = apply_subparsers.add_parser('secrets', help='Apply only secrets.', parents=[base_parser])
    # UPDATED: Added 'infisical-api' as a choice
    apply_secrets_parser.add_argument("--from", choices=['file', 'infisical-cli', 'infisical-api'], required=True, dest='secrets_provider', help="Specify the source for secrets.")
    apply_secrets_parser.add_argument("--service", help="Optional: For Infisical, target a single service group to sync.")
    apply_secrets_parser.set_defaults(func=resources_main)
    
    
    args = parser.parse_args()
    if hasattr(args, 'func'):
        # Map arguments to what the functions expect
        if hasattr(args, 'secrets_provider'):
            args.secrets_provider = 'infisical-cli' if args.secrets_provider == 'infisical' else 'file'
        if 'action' not in args: args.action = None
        args.stack_name = None
        args.final = "final"
        args.func(args)
    else:
        parser.print_help()

if __name__ == "__main__":
    main()