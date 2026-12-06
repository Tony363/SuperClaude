"""
Commands component for SuperClaude slash command definitions
"""

from pathlib import Path
from typing import Any

from setup import __version__

from ..core.base import Component
from ..utils.security import SecurityValidator


class CommandsComponent(Component):
    """SuperClaude slash commands component"""

    def __init__(self, install_dir: Path | None = None):
        """Initialize commands component"""
        super().__init__(install_dir, Path("commands/sc"))

    def get_metadata(self) -> dict[str, str]:
        """Get component metadata"""
        return {
            "name": "commands",
            "version": __version__,
            "description": "The SuperClaude skills (sc-* commands, agent-*, ask), linked from this checkout",
            "category": "commands",
        }

    def get_metadata_modifications(self) -> dict[str, Any]:
        """Get metadata modifications for commands component"""
        return {
            "components": {
                "commands": {
                    "version": __version__,
                    "installed": True,
                    "files_count": len(self.component_files),
                }
            },
            "commands": {"enabled": True, "version": __version__, "auto_update": False},
        }

    def _install(self, config: dict[str, Any]) -> bool:
        """Install commands component.

        In v7, commands are skills: this links them into ~/.claude/skills/,
        migrates legacy commands and registers metadata.
        """
        self.logger.info("Installing SuperClaude command skills...")

        # First, so a skill name that is already taken stops the install before it changes anything
        self._link_skills()

        # Check for and migrate existing commands from old location
        self._migrate_existing_commands()

        return self._post_install()

    def _post_install(self) -> bool:
        # Update metadata
        try:
            metadata_mods = self.get_metadata_modifications()
            self.settings_manager.update_metadata(metadata_mods)
            self.logger.info("Updated metadata with commands configuration")

            # Add component registration to metadata
            self.settings_manager.add_component_registration(
                "commands",
                {
                    "version": __version__,
                    "category": "commands",
                    "files_count": len(self.component_files),
                },
            )
            self.logger.info("Updated metadata with commands component registration")
        except Exception as e:
            self.logger.error(f"Failed to update metadata: {e}")
            return False

        return True

    # SuperClaude skills: sc-*/agent-* directories plus these (learned/ holds user data, so it stays)
    KNOWN_SKILL_PREFIXES = ("sc-", "agent-")
    KNOWN_SKILL_DIRS = ("ask", "ask-multi")
    SKILLS_ROOT = (Path(__file__).parent.parent.parent / ".claude" / "skills").resolve()

    @classmethod
    def _is_skill_name(cls, name: str) -> bool:
        return name.startswith(cls.KNOWN_SKILL_PREFIXES) or name in cls.KNOWN_SKILL_DIRS

    @classmethod
    def source_skill_dirs(cls) -> list[Path]:
        """Skill directories this checkout ships in .claude/skills/."""
        return sorted(
            d
            for d in cls.SKILLS_ROOT.iterdir()
            if (d / "SKILL.md").is_file() and cls._is_skill_name(d.name)
        )

    @classmethod
    def skill_links(cls, skills_dir: Path) -> list[Path]:
        """The links install made in skills_dir, including ones to skills this checkout no longer has.

        Each resolves to the same-named skill folder in this checkout; a user's own links don't.
        """
        if not skills_dir.is_dir():
            return []
        return sorted(
            p
            for p in skills_dir.iterdir()
            if p.is_symlink()
            and cls._is_skill_name(p.name)
            and p.resolve() == cls.SKILLS_ROOT / p.name
        )

    def _link_skills(self) -> None:
        """Link each skill into <install_dir>/skills/ so Claude Code loads it in every project.

        Links, not copies: the skills' scripts find core/ and agents/ through this checkout.
        Checks every name before changing anything, and replaces only its own or broken links.
        """
        skills_dir = self.install_dir / "skills"
        sources = self.source_skill_dirs()
        ours = self.skill_links(skills_dir)
        # exists() is False for a broken link, such as one left from before the checkout moved
        taken = [t for t in (skills_dir / s.name for s in sources) if t.exists() and t not in ours]
        if taken:
            raise FileExistsError(
                "Not replacing what is not a link to this checkout's skills: "
                + ", ".join(f"{t} -> {t.readlink()}" if t.is_symlink() else str(t) for t in taken)
                + ". Move it, or uninstall from the checkout it links to, then re-run install"
            )
        shipped = {s.name for s in sources}
        for link in ours:  # links to skills this checkout no longer ships
            if link.name not in shipped:
                link.unlink()
        skills_dir.mkdir(parents=True, exist_ok=True)
        for source in sources:
            target = skills_dir / source.name
            if target in ours:  # already right; leave it
                continue
            if target.is_symlink():  # a broken link
                target.unlink()
            target.symlink_to(source, target_is_directory=True)
        self.logger.info(f"Linked {len(sources)} skills into {skills_dir}")

    def _uninstall_skills(self) -> int:
        """Remove the links install made; never touch any other skill.

        Returns:
            Number of skill links removed
        """
        skills_dir = self.install_dir / "skills"
        links = self.skill_links(skills_dir)
        for link in links:
            link.unlink()
            self.logger.debug(f"Removed skill link: {link.name}")

        # Remove skills/ dir itself if now empty
        try:
            if skills_dir.exists() and not any(skills_dir.iterdir()):
                skills_dir.rmdir()
                self.logger.debug("Removed empty skills directory")
        except Exception as e:
            self.logger.warning(f"Could not remove skills directory: {e}")

        return len(links)

    def uninstall(self) -> bool:
        """Uninstall commands component"""
        try:
            self.logger.info("Uninstalling SuperClaude commands component...")

            # Remove command files from sc subdirectory
            commands_dir = self.install_dir / "commands" / "sc"
            removed_count = 0

            for filename in self.component_files:
                file_path = commands_dir / filename
                if self.file_manager.remove_file(file_path):
                    removed_count += 1
                    self.logger.debug(f"Removed {filename}")
                else:
                    self.logger.warning(f"Could not remove {filename}")

            # Also check and remove any old commands in root commands directory
            old_commands_dir = self.install_dir / "commands"
            old_removed_count = 0

            for filename in self.component_files:
                old_file_path = old_commands_dir / filename
                if old_file_path.exists() and old_file_path.is_file():
                    if self.file_manager.remove_file(old_file_path):
                        old_removed_count += 1
                        self.logger.debug(f"Removed old {filename}")
                    else:
                        self.logger.warning(f"Could not remove old {filename}")

            if old_removed_count > 0:
                self.logger.info(f"Also removed {old_removed_count} commands from old location")

            removed_count += old_removed_count

            # Remove sc subdirectory if empty
            try:
                if commands_dir.exists():
                    remaining_files = list(commands_dir.iterdir())
                    if not remaining_files:
                        commands_dir.rmdir()
                        self.logger.debug("Removed empty sc commands directory")

                        # Also remove parent commands directory if empty
                        parent_commands_dir = self.install_dir / "commands"
                        if parent_commands_dir.exists():
                            remaining_files = list(parent_commands_dir.iterdir())
                            if not remaining_files:
                                parent_commands_dir.rmdir()
                                self.logger.debug("Removed empty parent commands directory")
            except Exception as e:
                self.logger.warning(f"Could not remove commands directory: {e}")

            # Remove the skill links
            skills_removed = self._uninstall_skills()
            if skills_removed:
                self.logger.info(f"Removed {skills_removed} skill links")

            # Update metadata to remove commands component
            try:
                if self.settings_manager.is_component_installed("commands"):
                    self.settings_manager.remove_component_registration("commands")
                    # Also remove commands configuration from metadata
                    metadata = self.settings_manager.load_metadata()
                    if "commands" in metadata:
                        del metadata["commands"]
                        self.settings_manager.save_metadata(metadata)
                    self.logger.info("Removed commands component from metadata")
            except Exception as e:
                self.logger.warning(f"Could not update metadata: {e}")

            self.logger.success(f"Commands component uninstalled ({removed_count} files removed)")
            return True

        except Exception as e:
            self.logger.exception(f"Unexpected error during commands uninstallation: {e}")
            return False

    def get_dependencies(self) -> list[str]:
        """Get dependencies"""
        return ["core"]

    def update(self, config: dict[str, Any]) -> bool:
        """Update commands component"""
        try:
            self.logger.info("Updating SuperClaude commands component...")

            # Check current version
            current_version = self.settings_manager.get_component_version("commands")
            target_version = self.get_metadata()["version"]

            if current_version == target_version:
                self.logger.info(f"Commands component already at version {target_version}")
                return True

            self.logger.info(
                f"Updating commands component from {current_version} to {target_version}"
            )

            # Create backup of existing command files
            commands_dir = self.install_dir / "commands" / "sc"
            backup_files = []

            if commands_dir.exists():
                for filename in self.component_files:
                    file_path = commands_dir / filename
                    if file_path.exists():
                        backup_path = self.file_manager.backup_file(file_path)
                        if backup_path:
                            backup_files.append(backup_path)
                            self.logger.debug(f"Backed up {filename}")

            # Perform installation (overwrites existing files)
            success = self.install(config)

            if success:
                # Remove backup files on successful update
                for backup_path in backup_files:
                    try:
                        backup_path.unlink()
                    except Exception:
                        pass  # Ignore cleanup errors

                self.logger.success(f"Commands component updated to version {target_version}")
            else:
                # Restore from backup on failure
                self.logger.warning("Update failed, restoring from backup...")
                for backup_path in backup_files:
                    try:
                        original_path = backup_path.with_suffix("")
                        backup_path.rename(original_path)
                        self.logger.debug(f"Restored {original_path.name}")
                    except Exception as e:
                        self.logger.error(f"Could not restore {backup_path}: {e}")

            return success

        except Exception as e:
            self.logger.exception(f"Unexpected error during commands update: {e}")
            return False

    def validate_installation(self) -> tuple[bool, list[str]]:
        """Validate commands component installation: its registration and the skill links."""
        errors = []

        # Check metadata registration
        if not self.settings_manager.is_component_installed("commands"):
            errors.append("Commands component not registered in metadata")
        else:
            installed_version = self.settings_manager.get_component_version("commands")
            expected_version = self.get_metadata()["version"]
            if installed_version != expected_version:
                errors.append(
                    f"Version mismatch: installed {installed_version}, expected {expected_version}"
                )

        skills_dir = self.install_dir / "skills"
        unlinked = [
            s.name for s in self.source_skill_dirs() if (skills_dir / s.name).resolve() != s
        ]
        if unlinked:
            errors.append(f"Skills not linked from this checkout: {unlinked}")

        return len(errors) == 0, errors

    def validate_prerequisites(self, installSubPath: Path | None = None) -> tuple[bool, list[str]]:
        """Check the folder the skill links go into, as other components check their targets."""
        return SecurityValidator.validate_installation_target(self.install_dir / "skills")

    def _get_source_dir(self) -> Path | None:
        """Get source directory for command files.

        In v7, /sc: commands are skills (.claude/skills/), which this component
        links rather than copies, so it has no source files to copy.
        """
        return None

    def get_size_estimate(self) -> int:
        """Get estimated installation size"""
        total_size = 0
        source_dir = self._get_source_dir()

        if source_dir:
            for filename in self.component_files:
                file_path = source_dir / filename
                if file_path.exists():
                    total_size += file_path.stat().st_size

        # Add overhead for directory and settings
        total_size += 5120  # ~5KB overhead

        return total_size

    def get_installation_summary(self) -> dict[str, Any]:
        """Get installation summary"""
        return {
            "component": self.get_metadata()["name"],
            "version": self.get_metadata()["version"],
            "files_installed": len(self.component_files),
            "command_files": self.component_files,
            "estimated_size": self.get_size_estimate(),
            "install_directory": str(self.install_dir / "commands" / "sc"),
            "dependencies": self.get_dependencies(),
        }

    def _migrate_existing_commands(self) -> None:
        """Migrate existing commands from old location to new sc subdirectory"""
        try:
            old_commands_dir = self.install_dir / "commands"
            new_commands_dir = self.install_dir / "commands" / "sc"

            # Check if old commands exist in root commands directory
            migrated_count = 0
            commands_to_migrate = []

            if old_commands_dir.exists():
                for filename in self.component_files:
                    old_file_path = old_commands_dir / filename
                    if old_file_path.exists() and old_file_path.is_file():
                        commands_to_migrate.append(filename)

            if commands_to_migrate:
                self.logger.info(
                    f"Found {len(commands_to_migrate)} existing commands to migrate to sc/ subdirectory"
                )

                # Ensure new directory exists
                if not self.file_manager.ensure_directory(new_commands_dir):
                    self.logger.error(f"Could not create sc commands directory: {new_commands_dir}")
                    return

                # Move files from old to new location
                for filename in commands_to_migrate:
                    old_file_path = old_commands_dir / filename
                    new_file_path = new_commands_dir / filename

                    try:
                        # Copy file to new location
                        if self.file_manager.copy_file(old_file_path, new_file_path):
                            # Remove old file
                            if self.file_manager.remove_file(old_file_path):
                                migrated_count += 1
                                self.logger.debug(f"Migrated {filename} to sc/ subdirectory")
                            else:
                                self.logger.warning(f"Could not remove old {filename}")
                        else:
                            self.logger.warning(f"Could not copy {filename} to sc/ subdirectory")
                    except Exception as e:
                        self.logger.warning(f"Error migrating {filename}: {e}")

                if migrated_count > 0:
                    self.logger.success(
                        f"Successfully migrated {migrated_count} commands to /sc: namespace"
                    )
                    self.logger.info("Commands are now available as /sc:analyze, /sc:build, etc.")

                    # Try to remove old commands directory if empty
                    try:
                        if old_commands_dir.exists():
                            remaining_files = [f for f in old_commands_dir.iterdir() if f.is_file()]
                            if not remaining_files:
                                # Only remove if no user files remain
                                old_commands_dir.rmdir()
                                self.logger.debug("Removed empty old commands directory")
                    except Exception as e:
                        self.logger.debug(f"Could not remove old commands directory: {e}")

        except Exception as e:
            self.logger.warning(f"Error during command migration: {e}")
