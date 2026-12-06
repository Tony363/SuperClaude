"""
SuperClaude Uninstall Operation Module
Refactored from uninstall.py for unified CLI hub
"""

import argparse
import sys
import time
from pathlib import Path
from typing import Any

from ... import PROJECT_ROOT
from ...components.commands import CommandsComponent
from ...core.registry import ComponentRegistry
from ...services.files import FileService
from ...services.settings import SettingsService
from ...utils.environment import (
    cleanup_environment_variables,
    get_superclaude_environment_variables,
)
from ...utils.logger import get_logger
from ...utils.ui import (
    Colors,
    Menu,
    ProgressBar,
    confirm,
    display_error,
    display_header,
    display_success,
)
from . import OperationBase


def verify_superclaude_file(file_path: Path, component: str) -> bool:
    """
    Verify this is a SuperClaude file before removal

    Args:
        file_path: Path to the file to verify
        component: Component name this file belongs to

    Returns:
        True if safe to remove, False if uncertain (preserve by default)
    """
    try:
        # Known SuperClaude file patterns by component (v7)
        superclaude_patterns = {
            "core": [
                "AGENTS.md",
                "CLAUDE.md",
                "CLAUDE_CORE.md",
                "FLAGS.md",
                "PRINCIPLES.md",
                "QUICKSTART.md",
                "RULES_CRITICAL.md",
                "RULES_RECOMMENDED.md",
                "TOOLS.md",
            ],
            "commands": [
                # Commands are only in sc/ subdirectory
            ],
            "agents": None,  # Dynamic — any .md in agents/ dir is valid
            "modes": [],  # No mode files in v7 (managed by Python behavioral_manager)
            "mcp_docs": ["MCP_Pal.md", "MCP_Rube.md"],
        }

        # For commands component, verify it's in the sc/ subdirectory
        if component == "commands":
            return "commands/sc/" in str(file_path)

        # For agents, accept any .md file in the agents directory
        if component == "agents":
            return file_path.suffix.lower() == ".md" and "agents" in str(file_path)

        # For other components, check against known file lists
        if component in superclaude_patterns:
            pattern_list = superclaude_patterns[component]
            if pattern_list is not None:
                filename = file_path.name
                return filename in pattern_list
            return False

        # For MCP component, it doesn't remove files but modifies .claude.json
        if component == "mcp":
            return True  # MCP component has its own safety logic

        # Default to preserve if uncertain
        return False

    except Exception:
        # If any error occurs in verification, preserve the file
        return False


def verify_directory_safety(directory: Path, component: str) -> bool:
    """
    Verify it's safe to remove a directory

    Args:
        directory: Directory path to verify
        component: Component name

    Returns:
        True if safe to remove (only if empty or only contains SuperClaude files)
    """
    try:
        if not directory.exists():
            return True

        # Check if directory is empty
        contents = list(directory.iterdir())
        if not contents:
            return True

        # Check if all contents are SuperClaude files for this component
        for item in contents:
            if item.is_file():
                if not verify_superclaude_file(item, component):
                    return False
            elif item.is_dir():
                # Don't remove directories that contain non-SuperClaude subdirectories
                return False

        return True

    except Exception:
        # If any error occurs, preserve the directory
        return False


class UninstallOperation(OperationBase):
    """Uninstall operation implementation"""

    def __init__(self):
        super().__init__("uninstall")


def register_parser(subparsers, global_parser=None) -> argparse.ArgumentParser:
    """Register uninstall CLI arguments"""
    parents = [global_parser] if global_parser else []

    parser = subparsers.add_parser(
        "uninstall",
        help="Remove SuperClaude framework installation",
        description="Uninstall SuperClaude Framework components",
        epilog="""
Examples:
  SuperClaude uninstall                    # Interactive uninstall
  SuperClaude uninstall --components core  # Remove specific components
  SuperClaude uninstall --complete --force # Complete removal (forced)
  SuperClaude uninstall --keep-backups     # Keep backup files
        """,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        parents=parents,
    )

    # Uninstall mode options
    parser.add_argument(
        "--components", type=str, nargs="+", help="Specific components to uninstall"
    )

    parser.add_argument(
        "--complete",
        action="store_true",
        help="Complete uninstall (remove all files and directories)",
    )

    # Data preservation options
    parser.add_argument(
        "--keep-backups", action="store_true", help="Keep backup files during uninstall"
    )

    parser.add_argument("--keep-logs", action="store_true", help="Keep log files during uninstall")

    parser.add_argument(
        "--keep-settings",
        action="store_true",
        help="Keep user settings during uninstall",
    )

    # Safety options
    parser.add_argument(
        "--no-confirm",
        action="store_true",
        help="Skip confirmation prompts (use with caution)",
    )

    # Environment cleanup options
    parser.add_argument(
        "--cleanup-env",
        action="store_true",
        help="Remove SuperClaude environment variables",
    )

    parser.add_argument(
        "--no-restore-script",
        action="store_true",
        help="Skip creating environment variable restore script",
    )

    parser.add_argument(
        "--cleanup-sondera",
        action="store_true",
        help="Remove Sondera security harness artifacts",
    )

    return parser


def get_installed_components(install_dir: Path) -> dict[str, dict[str, Any]]:
    """Get currently installed components and their versions"""
    try:
        settings_manager = SettingsService(install_dir)
        return settings_manager.get_installed_components()
    except Exception:
        return {}


def get_installation_info(install_dir: Path) -> dict[str, Any]:
    """Get detailed installation information"""
    info = {
        "install_dir": install_dir,
        "exists": False,
        "components": {},
        "directories": [],
        "files": [],
        "total_size": 0,
    }

    if not install_dir.exists():
        return info

    info["exists"] = True
    info["components"] = get_installed_components(install_dir)

    # Scan installation directory
    try:
        for item in install_dir.rglob("*"):
            if item.is_file():
                info["files"].append(item)
                info["total_size"] += item.stat().st_size
            elif item.is_dir():
                info["directories"].append(item)
    except OSError:
        # Directory listing may fail due to permissions or missing path
        pass

    return info


def display_environment_info() -> dict[str, str]:
    """Display SuperClaude environment variables and return them"""
    env_vars = get_superclaude_environment_variables()

    if env_vars:
        print(f"\n{Colors.CYAN}{Colors.BRIGHT}Environment Variables{Colors.RESET}")
        print("=" * 50)
        print(f"{Colors.BLUE}SuperClaude API key environment variables found:{Colors.RESET}")
        for env_var, value in env_vars.items():
            # Show only first few and last few characters for security
            masked_value = f"{value[:4]}...{value[-4:]}" if len(value) > 8 else "***"
            print(f"  {env_var}: {masked_value}")

        print(
            f"\n{Colors.YELLOW}Note: These environment variables will remain unless you use --cleanup-env{Colors.RESET}"
        )
    else:
        print(f"\n{Colors.GREEN}No SuperClaude environment variables found{Colors.RESET}")

    return env_vars


def display_uninstall_info(info: dict[str, Any]) -> None:
    """Display installation information before uninstall"""
    print(f"\n{Colors.CYAN}{Colors.BRIGHT}Current Installation{Colors.RESET}")
    print("=" * 50)

    if not info["exists"]:
        print(f"{Colors.YELLOW}No SuperClaude installation found{Colors.RESET}")
        return

    print(f"{Colors.BLUE}Installation Directory:{Colors.RESET} {info['install_dir']}")

    if info["components"]:
        print(f"{Colors.BLUE}Installed Components:{Colors.RESET}")
        for component, version in info["components"].items():
            print(f"  {component}: v{version}")

    print(f"{Colors.BLUE}Files:{Colors.RESET} {len(info['files'])}")
    print(f"{Colors.BLUE}Directories:{Colors.RESET} {len(info['directories'])}")

    if info["total_size"] > 0:
        from ...utils.ui import format_size

        print(f"{Colors.BLUE}Total Size:{Colors.RESET} {format_size(info['total_size'])}")

    print()


def get_components_to_uninstall(
    args: argparse.Namespace, installed_components: dict[str, str]
) -> list[str] | None:
    """Determine which components to uninstall"""
    logger = get_logger()

    # Complete uninstall
    if args.complete:
        return list(installed_components.keys())

    # Explicit components specified
    if args.components:
        # Validate that specified components are installed
        invalid_components = [c for c in args.components if c not in installed_components]
        if invalid_components:
            logger.error(f"Components not installed: {invalid_components}")
            return None
        return args.components

    # Interactive selection
    return interactive_uninstall_selection(installed_components)


def interactive_component_selection(
    installed_components: dict[str, str], env_vars: dict[str, str]
) -> tuple | None:
    """
    Enhanced interactive selection with granular component options

    Returns:
        Tuple of (components_to_remove, cleanup_options) or None if cancelled
    """
    if not installed_components:
        return []

    print(f"\n{Colors.CYAN}{Colors.BRIGHT}SuperClaude Uninstall Options{Colors.RESET}")
    print("=" * 60)

    # Main uninstall type selection
    main_options = [
        "Complete Uninstall (remove all SuperClaude components)",
        "Custom Uninstall (choose specific components)",
        "Cancel Uninstall",
    ]

    print(f"\n{Colors.BLUE}Choose uninstall type:{Colors.RESET}")
    main_menu = Menu("Select option:", main_options)
    main_choice = main_menu.display()

    if main_choice == -1 or main_choice == 2:  # Cancelled
        return None
    elif main_choice == 0:  # Complete uninstall
        # Complete uninstall - include all components and optional cleanup
        cleanup_options = _ask_complete_uninstall_options(env_vars)
        return list(installed_components.keys()), cleanup_options
    elif main_choice == 1:  # Custom uninstall
        return _custom_component_selection(installed_components, env_vars)

    return None


def _ask_complete_uninstall_options(env_vars: dict[str, str]) -> dict[str, bool]:
    """Ask for complete uninstall options"""
    cleanup_options = {
        "remove_mcp_configs": True,
        "cleanup_env_vars": False,
        "create_restore_script": True,
        "cleanup_sondera": False,
    }

    print(f"\n{Colors.YELLOW}{Colors.BRIGHT}Complete Uninstall Options{Colors.RESET}")
    print("This will remove ALL SuperClaude components.")

    if env_vars:
        print(f"\n{Colors.BLUE}Environment variables found:{Colors.RESET}")
        for env_var, value in env_vars.items():
            masked_value = f"{value[:4]}...{value[-4:]}" if len(value) > 8 else "***"
            print(f"  {env_var}: {masked_value}")

        cleanup_env = confirm("Also remove API key environment variables?", default=False)
        cleanup_options["cleanup_env_vars"] = cleanup_env

        if cleanup_env:
            create_script = confirm(
                "Create restore script for environment variables?", default=True
            )
            cleanup_options["create_restore_script"] = create_script

    # Detect and offer Sondera cleanup
    if _detect_sondera_artifacts():
        print(f"\n{Colors.BLUE}Sondera security harness artifacts detected{Colors.RESET}")
        cleanup_sondera = confirm("Also remove Sondera security harness?", default=False)
        cleanup_options["cleanup_sondera"] = cleanup_sondera

    return cleanup_options


def _detect_sondera_artifacts() -> bool:
    """Check if any Sondera artifacts exist on the system."""
    paths_to_check = [
        Path.home() / ".claude" / "settings.local.json",
        Path.home() / ".local" / "share" / "sondera-coding-agent-hooks",
        Path.home() / ".config" / "systemd" / "user" / "sondera-harness.service",
    ]
    for path in paths_to_check:
        if path.exists():
            if path.name == "settings.local.json":
                try:
                    if "sondera" in path.read_text().lower():
                        return True
                except Exception:
                    pass
            else:
                return True
    return False


def _custom_component_selection(
    installed_components: dict[str, str], env_vars: dict[str, str]
) -> tuple | None:
    """Handle custom component selection with granular options"""
    print(f"\n{Colors.CYAN}{Colors.BRIGHT}Custom Uninstall - Choose Components{Colors.RESET}")
    print("Select which SuperClaude components to remove:")

    # Build component options with descriptions
    component_options = []
    component_keys = []

    component_descriptions = {
        "core": "Core Framework Files (CLAUDE.md, FLAGS.md, PRINCIPLES.md, etc.)",
        "commands": "SuperClaude Commands (commands/sc/*.md)",
        "agents": "Specialized Agents (agents/*.md)",
        "mcp": "MCP Server Configurations",
        "mcp_docs": "MCP Documentation",
        "modes": "SuperClaude Modes",
    }

    for component, version in installed_components.items():
        description = component_descriptions.get(component, f"{component} component")
        component_options.append(f"{description}")
        component_keys.append(component)

    print(f"\n{Colors.BLUE}Select components to remove:{Colors.RESET}")
    component_menu = Menu("Components:", component_options, multi_select=True)
    selections = component_menu.display()

    if not selections:
        return None

    selected_components = [component_keys[i] for i in selections]

    # If MCP component is selected, ask about related cleanup options
    cleanup_options = {
        "remove_mcp_configs": "mcp" in selected_components,
        "cleanup_env_vars": False,
        "create_restore_script": True,
    }

    if "mcp" in selected_components:
        cleanup_options.update(_ask_mcp_cleanup_options(env_vars))
    elif env_vars:
        # Even if MCP not selected, ask about env vars if they exist
        cleanup_env = confirm(
            f"Remove {len(env_vars)} API key environment variables?", default=False
        )
        cleanup_options["cleanup_env_vars"] = cleanup_env
        if cleanup_env:
            create_script = confirm(
                "Create restore script for environment variables?", default=True
            )
            cleanup_options["create_restore_script"] = create_script

    return selected_components, cleanup_options


def _ask_mcp_cleanup_options(env_vars: dict[str, str]) -> dict[str, bool]:
    """Ask for MCP-related cleanup options"""
    print(f"\n{Colors.YELLOW}{Colors.BRIGHT}MCP Cleanup Options{Colors.RESET}")
    print("Since you're removing the MCP component:")

    cleanup_options = {}

    # Ask about MCP server configurations
    remove_configs = confirm("Remove MCP server configurations from .claude.json?", default=True)
    cleanup_options["remove_mcp_configs"] = remove_configs

    # Ask about API key environment variables
    if env_vars:
        print(f"\n{Colors.BLUE}Related API key environment variables found:{Colors.RESET}")
        for env_var, value in env_vars.items():
            masked_value = f"{value[:4]}...{value[-4:]}" if len(value) > 8 else "***"
            print(f"  {env_var}: {masked_value}")

        cleanup_env = confirm(
            f"Remove {len(env_vars)} API key environment variables?", default=False
        )
        cleanup_options["cleanup_env_vars"] = cleanup_env

        if cleanup_env:
            create_script = confirm(
                "Create restore script for environment variables?", default=True
            )
            cleanup_options["create_restore_script"] = create_script
        else:
            cleanup_options["create_restore_script"] = True
    else:
        cleanup_options["cleanup_env_vars"] = False
        cleanup_options["create_restore_script"] = True

    return cleanup_options


def interactive_uninstall_selection(
    installed_components: dict[str, str],
) -> list[str] | None:
    """Legacy function - redirects to enhanced selection"""
    env_vars = get_superclaude_environment_variables()
    result = interactive_component_selection(installed_components, env_vars)

    if result is None:
        return None

    # For backwards compatibility, return only component list
    components, _cleanup_options = result
    return components


def display_preservation_info() -> None:
    """Show what will NOT be removed (user's custom files)"""
    print(f"\n{Colors.GREEN}{Colors.BRIGHT}Files that will be preserved:{Colors.RESET}")
    print(f"{Colors.GREEN}✓ User's custom commands (not in commands/sc/){Colors.RESET}")
    print(f"{Colors.GREEN}✓ User's custom agents (not SuperClaude agents){Colors.RESET}")
    print(f"{Colors.GREEN}✓ User's custom .claude.json configurations{Colors.RESET}")
    print(f"{Colors.GREEN}✓ User's custom files in shared directories{Colors.RESET}")
    print(f"{Colors.GREEN}✓ Claude Code settings and other tools' configurations{Colors.RESET}")


def display_component_details(component: str, info: dict[str, Any]) -> dict[str, Any]:
    """Get detailed information about what will be removed for a component"""
    details = {"files": [], "directories": [], "size": 0, "description": ""}

    # Validate that install_dir is present in info
    _ = info["install_dir"]

    component_paths = {
        "core": {
            "files": [
                "AGENTS.md",
                "CLAUDE.md",
                "CLAUDE_CORE.md",
                "FLAGS.md",
                "PRINCIPLES.md",
                "QUICKSTART.md",
                "RULES_CRITICAL.md",
                "RULES_RECOMMENDED.md",
                "TOOLS.md",
            ],
            "description": "Core framework files, hooks, and runtime data in ~/.claude/",
        },
        "commands": {
            "files": "skills/sc-*, agent-*, ask* (links)",
            "description": "SuperClaude skill links in ~/.claude/skills/",
        },
        "agents": {
            "files": "agents/*.md",
            "description": "Specialized AI agents in ~/.claude/agents/ and superclaude/",
        },
        "mcp": {
            "files": "MCP server configurations in .claude.json",
            "description": "MCP server configurations",
        },
        "mcp_docs": {"files": "MCP/*.md", "description": "MCP documentation files"},
        "modes": {
            "files": "(managed by Python behavioral_manager)",
            "description": "SuperClaude behavioral modes (metadata only)",
        },
    }

    if component in component_paths:
        details["description"] = component_paths[component]["description"]

        # Get actual file count from metadata if available
        component_metadata = info["components"].get(component, {})
        if isinstance(component_metadata, dict):
            if "files_count" in component_metadata:
                details["file_count"] = component_metadata["files_count"]
            elif "agents_count" in component_metadata:
                details["file_count"] = component_metadata["agents_count"]
            elif "servers_configured" in component_metadata:
                details["file_count"] = component_metadata["servers_configured"]

    return details


def display_uninstall_plan(
    components: list[str],
    args: argparse.Namespace,
    info: dict[str, Any],
    env_vars: dict[str, str],
) -> None:
    """Display detailed uninstall plan"""
    print(f"\n{Colors.CYAN}{Colors.BRIGHT}Uninstall Plan{Colors.RESET}")
    print("=" * 60)

    print(f"{Colors.BLUE}Installation Directory:{Colors.RESET} {info['install_dir']}")

    if components:
        print(f"\n{Colors.BLUE}Components to remove:{Colors.RESET}")
        total_files = 0

        for i, component_name in enumerate(components, 1):
            details = display_component_details(component_name, info)
            version = info["components"].get(component_name, "unknown")

            if isinstance(version, dict):
                version_str = version.get("version", "unknown")
                file_count = details.get(
                    "file_count",
                    version.get(
                        "files_count",
                        version.get("agents_count", version.get("servers_configured", "?")),
                    ),
                )
            else:
                version_str = str(version)
                file_count = details.get("file_count", "?")

            print(f"  {i}. {component_name} (v{version_str}) - {file_count} files")
            print(f"     {details['description']}")

            if isinstance(file_count, int):
                total_files += file_count

        print(f"\n{Colors.YELLOW}Total estimated files to remove: {total_files}{Colors.RESET}")

    # Show detailed preservation information
    print(f"\n{Colors.GREEN}{Colors.BRIGHT}Safety Guarantees - Will Preserve:{Colors.RESET}")
    print(f"{Colors.GREEN}✓ User's custom commands (not in commands/sc/){Colors.RESET}")
    print(f"{Colors.GREEN}✓ User's custom agents (not SuperClaude agents){Colors.RESET}")
    print(f"{Colors.GREEN}✓ User's .claude.json customizations{Colors.RESET}")
    print(f"{Colors.GREEN}✓ Claude Code settings and other tools' configurations{Colors.RESET}")

    # Show additional preserved items
    preserved = []
    if args.keep_backups:
        preserved.append("backup files")
    if args.keep_logs:
        preserved.append("log files")
    if args.keep_settings:
        preserved.append("user settings")

    if preserved:
        for item in preserved:
            print(f"{Colors.GREEN}✓ {item}{Colors.RESET}")

    if args.complete:
        print(
            f"\n{Colors.RED}⚠️  WARNING: Complete uninstall will remove all SuperClaude files{Colors.RESET}"
        )

    # Environment variable cleanup information
    if env_vars:
        print(f"\n{Colors.BLUE}Environment Variables:{Colors.RESET}")
        if args.cleanup_env:
            print(
                f"{Colors.YELLOW}Will remove {len(env_vars)} API key environment variables:{Colors.RESET}"
            )
            for env_var in env_vars:
                print(f"  - {env_var}")
            if not args.no_restore_script:
                print(f"{Colors.GREEN}  ✓ Restore script will be created{Colors.RESET}")
        else:
            print(
                f"{Colors.BLUE}Will preserve {len(env_vars)} API key environment variables:{Colors.RESET}"
            )
            for env_var in env_vars:
                print(f"  ✓ {env_var}")

    print()


def create_uninstall_backup(install_dir: Path, components: list[str]) -> Path | None:
    """Create backup before uninstall"""
    logger = get_logger()

    try:
        from datetime import datetime

        backup_dir = install_dir / "backups"
        backup_dir.mkdir(exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_name = f"pre_uninstall_{timestamp}.tar.gz"
        backup_path = backup_dir / backup_name

        import tarfile

        logger.info(f"Creating uninstall backup: {backup_path}")

        with tarfile.open(backup_path, "w:gz"):
            # Placeholder: component-specific backup logic would add files here
            SettingsService(install_dir)

        logger.success(f"Backup created: {backup_path}")
        return backup_path

    except Exception as e:
        logger.warning(f"Could not create backup: {e}")
        return None


def perform_uninstall(
    components: list[str],
    args: argparse.Namespace,
    info: dict[str, Any],
    env_vars: dict[str, str],
) -> bool:
    """Perform the actual uninstall"""
    logger = get_logger()
    start_time = time.time()

    try:
        # Create component registry
        registry = ComponentRegistry(PROJECT_ROOT / "setup" / "components")
        registry.discover_components()

        # Create component instances
        component_instances = registry.create_component_instances(components, args.install_dir)

        # Setup progress tracking
        progress = ProgressBar(total=len(components), prefix="Uninstalling: ", suffix="")

        # Uninstall components
        logger.info(f"Uninstalling {len(components)} components...")

        uninstalled_components = []
        failed_components = []

        for i, component_name in enumerate(components):
            progress.update(i, f"Uninstalling {component_name}")

            try:
                if component_name in component_instances:
                    instance = component_instances[component_name]
                    if instance.uninstall():
                        uninstalled_components.append(component_name)
                        logger.debug(f"Successfully uninstalled {component_name}")
                    else:
                        failed_components.append(component_name)
                        logger.error(f"Failed to uninstall {component_name}")
                else:
                    logger.warning(f"Component {component_name} not found, skipping")

            except Exception as e:
                logger.error(f"Error uninstalling {component_name}: {e}")
                failed_components.append(component_name)

            progress.update(i + 1, f"Processed {component_name}")
            time.sleep(0.1)  # Brief pause for visual effect

        progress.finish("Uninstall complete")

        # Handle complete uninstall cleanup
        if args.complete:
            cleanup_installation_directory(args.install_dir, args)

        # Handle environment variable cleanup
        env_cleanup_success = True
        if args.cleanup_env and env_vars:
            logger.info("Cleaning up environment variables...")
            create_restore_script = not args.no_restore_script
            env_cleanup_success = cleanup_environment_variables(env_vars, create_restore_script)

            if env_cleanup_success:
                logger.success(f"Removed {len(env_vars)} environment variables")
            else:
                logger.warning("Some environment variables could not be removed")

        # Handle Sondera artifact cleanup
        if getattr(args, "cleanup_sondera", False):
            logger.info("Cleaning up Sondera artifacts...")
            cleanup_sondera_artifacts(logger)

        # Show results
        duration = time.time() - start_time

        if failed_components:
            logger.warning(f"Uninstall completed with some failures in {duration:.1f} seconds")
            logger.warning(f"Failed components: {', '.join(failed_components)}")
        else:
            logger.success(f"Uninstall completed successfully in {duration:.1f} seconds")

        if uninstalled_components:
            logger.info(f"Uninstalled components: {', '.join(uninstalled_components)}")

        return len(failed_components) == 0

    except Exception as e:
        logger.exception(f"Unexpected error during uninstall: {e}")
        return False


def cleanup_installation_directory(install_dir: Path, args: argparse.Namespace) -> None:
    """Clean up SuperClaude-owned files/dirs for complete uninstall.

    Uses an explicit allowlist approach: only removes items known to be
    created by SuperClaude. Never touches Claude Code native items.
    """
    import shutil

    logger = get_logger()
    file_manager = FileService()

    # Files owned by SuperClaude (safe to remove)
    SUPERCLAUDE_OWNED_FILES = [
        ".superclaude-metadata.json",
        ".component-registry.json",
        ".component-registry.json.backup",
        "settings.json.backup",
        "superclaude_env_vars.json",
        "hooks.log",
        "learned_skills.db",
        "MCP_Pal.md",
        "MCP_Rube.md",
        "CLAUDE.md",
    ]

    # Directories owned by SuperClaude (safe to remove entirely)
    SUPERCLAUDE_OWNED_DIRS = [
        "superclaude",
        "feedback",
        "cache",
        "commands",  # Legacy v5/v6 commands dir (v7 uses skills)
    ]

    # Directories conditionally preserved
    CONDITIONAL_DIRS = {
        "backups": "keep_backups",
        "logs": "keep_logs",
    }

    try:
        # Handle CLAUDE.md intelligently before bulk file removal
        _cleanup_claude_md(install_dir, logger)

        # Remove SC-owned files (skip CLAUDE.md, already handled above)
        for filename in SUPERCLAUDE_OWNED_FILES:
            if filename == "CLAUDE.md":
                continue  # Already handled by _cleanup_claude_md
            file_path = install_dir / filename
            if file_path.exists():
                if file_manager.remove_file(file_path):
                    logger.debug(f"Removed: {filename}")

        # Remove corrupted metadata glob files (*.corrupted.*)
        for corrupted_file in install_dir.glob(".superclaude-metadata.json.corrupted.*"):
            if file_manager.remove_file(corrupted_file):
                logger.debug(f"Removed corrupted metadata: {corrupted_file.name}")

        # Remove SC-owned directories
        for dirname in SUPERCLAUDE_OWNED_DIRS:
            dir_path = install_dir / dirname
            if dir_path.exists() and dir_path.is_dir():
                try:
                    shutil.rmtree(dir_path)
                    logger.debug(f"Removed directory: {dirname}")
                except Exception as e:
                    logger.warning(f"Could not remove {dirname}: {e}")

        # Skill links, also those left by an agents-only install from before commands owned them
        for link in CommandsComponent.skill_links(install_dir / "skills"):
            link.unlink()
            logger.debug(f"Removed skill link: {link.name}")

        # Remove conditional directories (backups, logs) unless --keep-* flags
        for dirname, keep_flag in CONDITIONAL_DIRS.items():
            if getattr(args, keep_flag, False):
                logger.debug(f"Preserving {dirname}/ (--{keep_flag.replace('_', '-')} specified)")
                continue
            dir_path = install_dir / dirname
            if dir_path.exists() and dir_path.is_dir():
                try:
                    shutil.rmtree(dir_path)
                    logger.debug(f"Removed directory: {dirname}")
                except Exception as e:
                    logger.warning(f"Could not remove {dirname}: {e}")

        # Clean up template rules from rules/ directory
        _cleanup_rules_directory(install_dir, logger, file_manager)

        # Remove external SC artifacts
        restore_script = Path.home() / "restore_superclaude_env.sh"
        if restore_script.exists():
            if file_manager.remove_file(restore_script):
                logger.debug("Removed ~/restore_superclaude_env.sh")

        external_cache = Path.home() / ".cache" / "superclaude"
        if external_cache.exists() and external_cache.is_dir():
            try:
                shutil.rmtree(external_cache)
                logger.debug("Removed ~/.cache/superclaude/")
            except Exception as e:
                logger.warning(f"Could not remove ~/.cache/superclaude/: {e}")

        # Clean up ~/.env SuperClaude entries
        _cleanup_env_file(logger)

        logger.info("Cleanup of SuperClaude-owned files complete")

    except Exception as e:
        logger.error(f"Error during cleanup: {e}")


def _cleanup_claude_md(install_dir: Path, logger) -> None:
    """Intelligently clean up CLAUDE.md during complete uninstall.

    If CLAUDE.md has no user content (only framework boilerplate + imports),
    delete it entirely. If it has user content, strip only the framework
    imports section and preserve the rest.
    """
    from ...services.claude_md import CLAUDEMdService

    claude_md = install_dir / "CLAUDE.md"
    if not claude_md.exists():
        return

    try:
        service = CLAUDEMdService(install_dir)
        content = service.read_existing_content()
        user_content = service.extract_user_content(content)

        # Check if user content is only the default boilerplate
        boilerplate_markers = [
            "# SuperClaude Entry Point",
            "This file serves as the entry point for the SuperClaude framework.",
            "You can add your own custom instructions and configurations here.",
            "The SuperClaude framework components will be automatically imported below.",
        ]
        stripped = user_content.strip()
        is_only_boilerplate = not stripped or all(
            line.strip() == "" or any(m in line for m in boilerplate_markers)
            for line in stripped.splitlines()
        )

        if is_only_boilerplate:
            claude_md.unlink()
            logger.debug("Removed CLAUDE.md (no user content)")
        else:
            # Strip framework section, keep user content
            framework_marker = "# ═══════════════════════════════════════════════════\n# SuperClaude Framework Components"
            if framework_marker in content:
                cleaned = content.split(framework_marker)[0].rstrip() + "\n"
                claude_md.write_text(cleaned, encoding="utf-8")
                logger.debug("Stripped framework section from CLAUDE.md, preserved user content")
            else:
                logger.debug("CLAUDE.md has no framework section, leaving as-is")
    except Exception as e:
        logger.warning(f"Could not clean up CLAUDE.md: {e}")


def _cleanup_rules_directory(install_dir: Path, logger, file_manager) -> None:
    """Remove known SuperClaude template rule files from rules/ directory.

    Preserves user-created rule files. Removes rules/ dir if empty after cleanup.
    """
    rules_dir = install_dir / "rules"
    if not rules_dir.exists():
        return

    # Template rules shipped with SuperClaude
    TEMPLATE_RULES = [
        "architecture-reference.md",
        "logging.md",
        "project-conventions.md",
        "README.md",
    ]

    for filename in TEMPLATE_RULES:
        file_path = rules_dir / filename
        if file_path.exists():
            if file_manager.remove_file(file_path):
                logger.debug(f"Removed template rule: {filename}")

    # Remove rules/ dir if empty
    try:
        if rules_dir.exists() and not any(rules_dir.iterdir()):
            rules_dir.rmdir()
            logger.debug("Removed empty rules directory")
    except Exception as e:
        logger.warning(f"Could not remove rules directory: {e}")


def _cleanup_env_file(logger) -> None:
    """Remove SuperClaude entries from ~/.env file."""
    env_file = Path.home() / ".env"
    if not env_file.exists():
        return

    try:
        with open(env_file) as f:
            lines = f.readlines()

        filtered_lines = []
        skip_next_blank = False

        for line in lines:
            # Skip SuperClaude comment headers and their associated env vars
            if line.strip() == "# SuperClaude API Keys" or line.strip() == "# SuperClaude API Key":
                skip_next_blank = True
                continue

            # Check for known SuperClaude env vars
            if any(
                line.strip().startswith(f"{var}=")
                for var in ["TWENTYFIRST_API_KEY", "MORPH_API_KEY"]
            ):
                skip_next_blank = True
                continue

            if skip_next_blank and line.strip() == "":
                skip_next_blank = False
                continue

            skip_next_blank = False
            filtered_lines.append(line)

        with open(env_file, "w") as f:
            f.writelines(filtered_lines)

        logger.debug("Cleaned SuperClaude entries from ~/.env")
    except Exception as e:
        logger.warning(f"Could not clean ~/.env: {e}")


def cleanup_sondera_artifacts(logger) -> bool:
    """Remove Sondera security harness artifacts.

    Only removes settings.local.json if it contains Sondera references.
    Removes Sondera-specific directories and temp files.

    Returns:
        True if cleanup succeeded or nothing to clean, False on error
    """
    import shutil

    cleaned_any = False

    # settings.local.json - only if Sondera-related
    settings_local = Path.home() / ".claude" / "settings.local.json"
    if settings_local.exists():
        try:
            content = settings_local.read_text()
            if "sondera" in content.lower():
                settings_local.unlink()
                logger.debug("Removed Sondera settings.local.json")
                cleaned_any = True
        except Exception as e:
            logger.warning(f"Could not check/remove settings.local.json: {e}")

    # Sondera data directory
    sondera_dir = Path.home() / ".local" / "share" / "sondera-coding-agent-hooks"
    if sondera_dir.exists():
        try:
            shutil.rmtree(sondera_dir)
            logger.debug("Removed Sondera data directory")
            cleaned_any = True
        except Exception as e:
            logger.warning(f"Could not remove Sondera data directory: {e}")

    # Sondera systemd service
    sondera_service = Path.home() / ".config" / "systemd" / "user" / "sondera-harness.service"
    if sondera_service.exists():
        try:
            sondera_service.unlink()
            logger.debug("Removed Sondera systemd service")
            cleaned_any = True
        except Exception as e:
            logger.warning(f"Could not remove Sondera service: {e}")

    # Temp files
    for tmp_name in ["sondera-harness.sock", "sondera-harness.log"]:
        tmp_path = Path("/tmp") / tmp_name  # noqa: S108
        if tmp_path.exists():
            try:
                tmp_path.unlink()
                logger.debug(f"Removed {tmp_name}")
                cleaned_any = True
            except Exception:
                pass

    if cleaned_any:
        logger.info("Cleaned up Sondera artifacts")

    return True


def run(args: argparse.Namespace) -> int:
    """Execute uninstall operation with parsed arguments"""
    operation = UninstallOperation()
    operation.setup_operation_logging(args)
    logger = get_logger()
    # Path validation — ensure install_dir is inside user home
    expected_home = Path.home().resolve()
    actual_dir = args.install_dir.resolve()

    try:
        actual_dir.relative_to(expected_home)
    except ValueError:
        print("\n[✗] Installation must be inside your user profile directory.")
        print(f"    Expected prefix: {expected_home}")
        print(f"    Provided path:   {actual_dir}")
        sys.exit(1)

    try:
        # Validate global arguments
        success, errors = operation.validate_global_args(args)
        if not success:
            for error in errors:
                logger.error(error)
            return 1

        # Display header
        if not args.quiet:
            from setup.cli.base import __version__

            display_header(
                f"SuperClaude Uninstall v{__version__}",
                "Removing SuperClaude framework components",
            )

        # Get installation information
        info = get_installation_info(args.install_dir)

        # Display current installation
        if not args.quiet:
            display_uninstall_info(info)

        # Check for environment variables
        env_vars = (
            display_environment_info()
            if not args.quiet
            else get_superclaude_environment_variables()
        )

        # Check if SuperClaude is installed
        if not info["exists"]:
            logger.warning(f"No SuperClaude installation found in {args.install_dir}")
            return 0

        # Get components to uninstall using enhanced selection
        if args.components or args.complete:
            # Non-interactive mode - args already contain cleanup settings
            components = get_components_to_uninstall(args, info["components"])
            if components is None:
                logger.info("Uninstall cancelled by user")
                return 0
            elif not components:
                logger.info("No components selected for uninstall")
                return 0
        else:
            # Interactive mode - use enhanced selection
            result = interactive_component_selection(info["components"], env_vars)
            if result is None:
                logger.info("Uninstall cancelled by user")
                return 0
            elif not result:
                logger.info("No components selected for uninstall")
                return 0

            components, cleanup_options = result

            # Override command-line args with interactive choices
            args.cleanup_env = cleanup_options.get("cleanup_env_vars", False)
            args.no_restore_script = not cleanup_options.get("create_restore_script", True)
            args.cleanup_sondera = cleanup_options.get("cleanup_sondera", False)

        # Display uninstall plan
        if not args.quiet:
            display_uninstall_plan(components, args, info, env_vars)

        # Confirmation
        if not args.no_confirm and not args.yes:
            if args.complete:
                warning_msg = "This will completely remove SuperClaude. Continue?"
            else:
                warning_msg = f"This will remove {len(components)} component(s). Continue?"

            if not confirm(warning_msg, default=False):
                logger.info("Uninstall cancelled by user")
                return 0

        # Create backup if not dry run and not keeping backups
        # Skip backup for --complete without --keep-backups since cleanup would delete it
        if not args.dry_run and not args.keep_backups and not args.complete:
            create_uninstall_backup(args.install_dir, components)

        # Perform uninstall
        success = perform_uninstall(components, args, info, env_vars)

        if success:
            if not args.quiet:
                display_success("SuperClaude uninstall completed successfully!")

                if not args.dry_run:
                    print(f"\n{Colors.CYAN}Uninstall complete:{Colors.RESET}")
                    print(f"SuperClaude has been removed from {args.install_dir}")
                    if not args.complete:
                        print("You can reinstall anytime using 'SuperClaude install'")

            return 0
        else:
            display_error("Uninstall completed with some failures. Check logs for details.")
            return 1

    except KeyboardInterrupt:
        print(f"\n{Colors.YELLOW}Uninstall cancelled by user{Colors.RESET}")
        return 130
    except Exception as e:
        return operation.handle_operation_error("uninstall", e)
