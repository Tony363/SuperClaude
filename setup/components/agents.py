"""
Agents component for SuperClaude specialized AI agents installation
"""

from pathlib import Path
from typing import Any

from setup import __version__

from ..core.base import Component


class AgentsComponent(Component):
    """SuperClaude specialized AI agents component"""

    def __init__(self, install_dir: Path | None = None):
        """Initialize agents component"""
        super().__init__(install_dir, Path("agents"))

    def get_metadata(self) -> dict[str, str]:
        """Get component metadata"""
        return {
            "name": "agents",
            "version": __version__,
            "description": "Core agent personas, plus links to the SuperClaude skills (sc-* commands)",
            "category": "agents",
        }

    def get_metadata_modifications(self) -> dict[str, Any]:
        """Get metadata modifications for agents"""
        return {
            "components": {
                "agents": {
                    "version": __version__,
                    "installed": True,
                    "agents_count": len(self.component_files),
                    "install_directory": str(self.install_component_subdir),
                }
            }
        }

    def _install(self, config: dict[str, Any]) -> bool:
        """Install agents component"""
        self.logger.info("Installing SuperClaude specialized agents...")

        # Call parent install method
        success = super()._install(config)

        if success:
            self._link_skills()
            # Run post-install setup
            success = self._post_install()

        if success:
            self.logger.success(
                f"Successfully installed {len(self.component_files)} specialized agents"
            )

        return success

    def _post_install(self) -> bool:
        """Post-install setup for agents"""
        try:
            # Update metadata with agents registration
            metadata_mods = self.get_metadata_modifications()
            self.settings_manager.update_metadata(metadata_mods)
            self.logger.info("Updated metadata with agents configuration")

            # Add component registration
            self.settings_manager.add_component_registration(
                "agents",
                {
                    "version": __version__,
                    "category": "agents",
                    "agents_count": len(self.component_files),
                    "agents_list": self.component_files,
                },
            )

            self.logger.info("Registered agents component in metadata")
            return True

        except Exception as e:
            self.logger.error(f"Failed to complete agents post-install: {e}")
            return False

    # SuperClaude skills: sc-*/agent-* directories plus these (learned/ holds user data, so it stays)
    KNOWN_SKILL_PREFIXES = ("sc-", "agent-")
    KNOWN_SKILL_DIRS = ("ask", "ask-multi")

    @classmethod
    def source_skill_dirs(cls) -> list[Path]:
        """Skill directories this checkout ships in .claude/skills/."""
        skills_root = (Path(__file__).parent.parent.parent / ".claude" / "skills").resolve()
        return sorted(
            d
            for d in skills_root.iterdir()
            if (d / "SKILL.md").is_file()
            and (d.name.startswith(cls.KNOWN_SKILL_PREFIXES) or d.name in cls.KNOWN_SKILL_DIRS)
        )

    def _link_skills(self) -> None:
        """Link each skill into <install_dir>/skills/ so Claude Code loads it in every project.

        Links, not copies: the skills' scripts find core/ and agents/ through this checkout.
        """
        skills_dir = self.install_dir / "skills"
        skills_dir.mkdir(parents=True, exist_ok=True)
        for source in self.source_skill_dirs():
            target = skills_dir / source.name
            if target.is_symlink():
                target.unlink()
            elif target.exists():
                raise FileExistsError(
                    f"{target} exists and is not a SuperClaude skill link; move it and re-run install"
                )
            target.symlink_to(source, target_is_directory=True)

    def _uninstall_skills(self) -> int:
        """Remove the skill links _link_skills created; never touch any other skill.

        Returns:
            Number of skill links removed
        """
        skills_dir = self.install_dir / "skills"
        removed = 0
        for source in self.source_skill_dirs():
            target = skills_dir / source.name
            if target.is_symlink():
                target.unlink()
                removed += 1
                self.logger.debug(f"Removed skill link: {source.name}")

        # Remove skills/ dir itself if now empty
        try:
            if skills_dir.exists() and not any(skills_dir.iterdir()):
                skills_dir.rmdir()
                self.logger.debug("Removed empty skills directory")
        except Exception as e:
            self.logger.warning(f"Could not remove skills directory: {e}")

        return removed

    # Known SuperClaude agent subdirectories
    KNOWN_AGENT_SUBDIRS = ("core", "traits", "extensions", "DEPRECATED")

    def _uninstall_agent_subdirs(self) -> int:
        """Remove known agent subdirectories (core/, traits/, extensions/, DEPRECATED/).

        Removes .md files from each known subdirectory and then removes the
        subdirectory if empty. Preserves user-created subdirectories.

        Returns:
            Number of files removed
        """
        removed = 0
        agents_dir = self.install_component_subdir

        if not agents_dir.exists():
            return 0

        for subdir_name in self.KNOWN_AGENT_SUBDIRS:
            subdir = agents_dir / subdir_name
            if not subdir.exists() or not subdir.is_dir():
                continue

            try:
                # Remove all .md files recursively in this subdirectory
                for md_file in subdir.rglob("*.md"):
                    if md_file.is_file():
                        md_file.unlink()
                        removed += 1
                        self.logger.debug(f"Removed agent file: {md_file.relative_to(agents_dir)}")

                # Remove empty subdirectories bottom-up
                for dirpath in sorted(subdir.rglob("*"), reverse=True):
                    if dirpath.is_dir() and not any(dirpath.iterdir()):
                        dirpath.rmdir()

                # Remove the subdirectory itself if empty
                if subdir.exists() and not any(subdir.iterdir()):
                    subdir.rmdir()
                    self.logger.debug(f"Removed empty agent subdirectory: {subdir_name}")
            except Exception as e:
                self.logger.warning(f"Could not fully clean agent subdirectory {subdir_name}: {e}")

        return removed

    def _uninstall_superclaude_dir(self) -> bool:
        """Remove the ~/.claude/superclaude/ runtime directory.

        Returns:
            True if removed or didn't exist, False on error
        """
        import shutil

        sc_dir = self.install_dir / "superclaude"
        if not sc_dir.exists():
            return True

        try:
            shutil.rmtree(sc_dir)
            self.logger.debug("Removed superclaude/ directory")
            return True
        except Exception as e:
            self.logger.warning(f"Could not remove superclaude/ directory: {e}")
            return False

    def uninstall(self) -> bool:
        """Uninstall agents component"""
        try:
            self.logger.info("Uninstalling SuperClaude agents component...")

            # Remove agent files
            removed_count = 0
            for filename in self.component_files:
                file_path = self.install_component_subdir / filename
                if self.file_manager.remove_file(file_path):
                    removed_count += 1
                    self.logger.debug(f"Removed agent: {filename}")
                else:
                    self.logger.warning(f"Could not remove agent: {filename}")

            # Remove known agent subdirectories (core/, traits/, extensions/, DEPRECATED/)
            self._uninstall_agent_subdirs()

            # Remove agents directory if empty
            try:
                if self.install_component_subdir.exists() and not any(
                    self.install_component_subdir.iterdir()
                ):
                    self.install_component_subdir.rmdir()
                    self.logger.debug("Removed empty agents directory")
            except Exception as e:
                self.logger.warning(f"Could not remove agents directory: {e}")

            # Remove SuperClaude skill directories
            skills_removed = self._uninstall_skills()
            if skills_removed:
                self.logger.info(f"Removed {skills_removed} skill directories")

            # Remove superclaude/ runtime directory
            self._uninstall_superclaude_dir()

            # Update metadata to remove agents component
            try:
                if self.settings_manager.is_component_installed("agents"):
                    self.settings_manager.remove_component_registration("agents")
                    self.logger.info("Removed agents component from metadata")
            except Exception as e:
                self.logger.warning(f"Could not update metadata: {e}")

            self.logger.success(f"Agents component uninstalled ({removed_count} agents removed)")
            return True

        except Exception as e:
            self.logger.exception(f"Unexpected error during agents uninstallation: {e}")
            return False

    def get_dependencies(self) -> list[str]:
        """Get component dependencies"""
        return ["core"]

    def update(self, config: dict[str, Any]) -> bool:
        """Update agents component"""
        try:
            self.logger.info("Updating SuperClaude agents component...")

            # Check current version
            current_version = self.settings_manager.get_component_version("agents")
            target_version = self.get_metadata()["version"]

            if current_version == target_version:
                self.logger.info(f"Agents component already at version {target_version}")
                return True

            self.logger.info(
                f"Updating agents component from {current_version} to {target_version}"
            )

            # Create backup of existing agents
            backup_files = []
            for filename in self.component_files:
                file_path = self.install_component_subdir / filename
                if file_path.exists():
                    backup_path = self.file_manager.backup_file(file_path)
                    if backup_path:
                        backup_files.append(backup_path)
                        self.logger.debug(f"Backed up agent: {filename}")

            # Perform installation (will overwrite existing files)
            if self._install(config):
                self.logger.success(f"Agents component updated to version {target_version}")
                return True
            else:
                # Restore backups on failure
                self.logger.error("Agents update failed, restoring backups...")
                for backup_path in backup_files:
                    try:
                        original_path = self.install_component_subdir / backup_path.name.replace(
                            ".backup", ""
                        )
                        self.file_manager.copy_file(backup_path, original_path)
                        self.logger.debug(f"Restored {original_path.name}")
                    except Exception as e:
                        self.logger.warning(f"Could not restore {backup_path}: {e}")
                return False

        except Exception as e:
            self.logger.exception(f"Unexpected error during agents update: {e}")
            return False

    def _get_source_dir(self) -> Path:
        """Get source directory for agent files"""
        # Agent markdown files live in the top-level agents/core/ directory
        project_root = Path(__file__).parent.parent.parent
        return project_root / "agents" / "core"

    def get_size_estimate(self) -> int:
        """Get estimated installation size"""
        total_size = 0
        source_dir = self._get_source_dir()

        for filename in self.component_files:
            file_path = source_dir / filename
            if file_path.exists():
                total_size += file_path.stat().st_size

        # Add overhead for directories and metadata
        total_size += 5120  # ~5KB overhead

        return total_size

    def get_installation_summary(self) -> dict[str, Any]:
        """Get installation summary"""
        return {
            "component": self.get_metadata()["name"],
            "version": self.get_metadata()["version"],
            "agents_installed": len(self.component_files),
            "agent_files": self.component_files,
            "estimated_size": self.get_size_estimate(),
            "install_directory": str(self.install_component_subdir),
            "dependencies": self.get_dependencies(),
        }

    def validate_installation(self) -> tuple[bool, list[str]]:
        """Validate that agents component is correctly installed"""
        errors = []

        # Check if agents directory exists
        if not self.install_component_subdir.exists():
            errors.append(f"Agents directory not found: {self.install_component_subdir}")
            return False, errors

        # Check if all agent files exist
        missing_agents = []
        for filename in self.component_files:
            agent_path = self.install_component_subdir / filename
            if not agent_path.exists():
                missing_agents.append(filename)

        if missing_agents:
            errors.append(f"Missing agent files: {missing_agents}")

        # Check version in metadata
        if not self.get_installed_version():
            errors.append("Agents component not registered in metadata")

        if not self.component_files:
            errors.append(f"No agent files found in {self._get_source_dir()}")

        skills_dir = self.install_dir / "skills"
        unlinked = [
            s.name for s in self.source_skill_dirs() if (skills_dir / s.name).resolve() != s
        ]
        if unlinked:
            errors.append(f"Skills not linked from this checkout: {unlinked}")

        return len(errors) == 0, errors
