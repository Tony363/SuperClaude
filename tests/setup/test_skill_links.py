import argparse
from pathlib import Path

from setup.cli.commands.clean import CleanCommand
from setup.components.agents import AgentsComponent
from setup.components.commands import CommandsComponent

SKILLS_ROOT = (Path(__file__).resolve().parents[2] / ".claude" / "skills").resolve()
SHIPPED = sorted(s.name for s in CommandsComponent.source_skill_dirs())
# What uninstall and clean must leave: the user's folders, a file, and their own `ask` link
USER_ENTRIES = ["README.md", "agent-mine", "ask", "learned", "my-skill"]


def _component(tmp_path, monkeypatch) -> CommandsComponent:
    monkeypatch.setenv("HOME", str(tmp_path))
    # A fresh logger, so its log file goes under this HOME
    monkeypatch.setattr("setup.utils.logger._global_logger", None)
    return CommandsComponent(install_dir=tmp_path / ".claude")


def _installed(tmp_path, monkeypatch) -> CommandsComponent:
    component = _component(tmp_path, monkeypatch)
    assert component.install({})
    return component


def _add_other_entries(skills: Path) -> None:
    """The user's own entries, plus a link to a skill this checkout no longer ships."""
    for name in ("agent-mine", "learned", "my-skill"):
        (skills / name).mkdir()
        (skills / name / "SKILL.md").write_text("mine", encoding="utf-8")
    (skills / "README.md").write_text("mine", encoding="utf-8")
    (skills / "ask").unlink()
    (skills / "ask").symlink_to(skills / "my-skill", target_is_directory=True)
    (skills / "sc-renamed").symlink_to(SKILLS_ROOT / "sc-renamed", target_is_directory=True)


def test_install_links_each_shipped_skill_to_the_checkout(tmp_path, monkeypatch):
    skills = tmp_path / ".claude" / "skills"
    skills.mkdir(parents=True)
    # A broken link from before the checkout moved, and a link to a skill it no longer ships
    (skills / "ask").symlink_to(tmp_path / "old-checkout" / "ask", target_is_directory=True)
    (skills / "sc-renamed").symlink_to(SKILLS_ROOT / "sc-renamed", target_is_directory=True)

    _installed(tmp_path, monkeypatch)

    assert "sc-implement" in SHIPPED
    assert sorted(p.name for p in skills.iterdir()) == SHIPPED
    for link in skills.iterdir():
        assert link.resolve() == SKILLS_ROOT / link.name
        assert (link / "SKILL.md").is_file()


def test_install_changes_nothing_when_a_skill_name_is_taken(tmp_path, monkeypatch):
    skills = tmp_path / ".claude" / "skills"
    (skills / SHIPPED[-1]).mkdir(parents=True)
    # The user's own link, or one into another checkout
    (skills / "ask").symlink_to(tmp_path, target_is_directory=True)
    component = _component(tmp_path, monkeypatch)

    assert component.install({}) is False

    assert sorted(p.name for p in skills.iterdir()) == ["ask", SHIPPED[-1]]
    assert (skills / "ask").resolve() == tmp_path.resolve()
    assert not component.settings_manager.is_component_installed("commands")


def test_validation_flags_a_missing_skill_link(tmp_path, monkeypatch):
    component = _installed(tmp_path, monkeypatch)
    assert component.validate_installation() == (True, [])

    next((tmp_path / ".claude" / "skills").iterdir()).unlink()

    valid, errors = component.validate_installation()
    assert not valid and "not linked" in errors[0]


def test_uninstall_removes_only_skill_links(tmp_path, monkeypatch):
    component = _installed(tmp_path, monkeypatch)
    skills = tmp_path / ".claude" / "skills"
    _add_other_entries(skills)

    assert component.uninstall()

    assert sorted(p.name for p in skills.iterdir()) == USER_ENTRIES
    assert not component.settings_manager.is_component_installed("commands")


def test_clean_removes_only_skill_links(tmp_path, monkeypatch):
    _installed(tmp_path, monkeypatch)
    skills = tmp_path / ".claude" / "skills"
    _add_other_entries(skills)
    args = argparse.Namespace(install_dir=tmp_path / ".claude", dry_run=False, force=False)

    CleanCommand(args).clean_superclaude()

    assert sorted(p.name for p in skills.iterdir()) == USER_ENTRIES


def test_agents_uninstall_leaves_the_skill_links(tmp_path, monkeypatch):
    _installed(tmp_path, monkeypatch)

    assert AgentsComponent(install_dir=tmp_path / ".claude").uninstall()

    assert sorted(p.name for p in (tmp_path / ".claude" / "skills").iterdir()) == SHIPPED
