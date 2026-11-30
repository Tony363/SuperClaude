import argparse
from pathlib import Path

from setup.cli.commands.clean import CleanCommand
from setup.components.agents import AgentsComponent

REPO_SKILLS = (Path(__file__).resolve().parents[2] / ".claude" / "skills").resolve()


def _linked(tmp_path, monkeypatch) -> AgentsComponent:
    # Unit-level: install() refuses /tmp targets, which is where CI keeps tmp_path.
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr("setup.utils.logger._global_logger", None)
    component = AgentsComponent(install_dir=tmp_path / ".claude")
    component._link_skills()
    return component


def _add_user_skills(skills: Path) -> None:
    for name in ("agent-mine", "learned", "my-skill"):
        (skills / name).mkdir()
        (skills / name / "SKILL.md").write_text("mine", encoding="utf-8")
    (skills / "README.md").write_text("mine", encoding="utf-8")


def test_link_skills_links_each_shipped_skill_to_the_checkout(tmp_path, monkeypatch):
    _linked(tmp_path, monkeypatch)
    links = sorted((tmp_path / ".claude" / "skills").iterdir())

    assert any(link.name.startswith("sc-") for link in links)
    for link in links:
        assert link.is_symlink() and link.resolve().parent == REPO_SKILLS
        assert (link / "SKILL.md").is_file()


def test_validation_flags_a_missing_skill_link(tmp_path, monkeypatch):
    component = _linked(tmp_path, monkeypatch)
    component.install_component_subdir.mkdir(parents=True)

    def skill_errors():
        return [e for e in component.validate_installation()[1] if "not linked" in e]

    assert skill_errors() == []
    next((tmp_path / ".claude" / "skills").iterdir()).unlink()
    assert len(skill_errors()) == 1


def test_uninstall_removes_only_skill_links(tmp_path, monkeypatch):
    component = _linked(tmp_path, monkeypatch)
    skills = tmp_path / ".claude" / "skills"
    _add_user_skills(skills)

    component._uninstall_skills()

    assert sorted(p.name for p in skills.iterdir()) == [
        "README.md",
        "agent-mine",
        "learned",
        "my-skill",
    ]


def test_clean_removes_only_skill_links(tmp_path, monkeypatch):
    _linked(tmp_path, monkeypatch)
    skills = tmp_path / ".claude" / "skills"
    _add_user_skills(skills)
    args = argparse.Namespace(install_dir=tmp_path / ".claude", dry_run=False, force=False)

    CleanCommand(args).clean_superclaude()

    assert sorted(p.name for p in skills.iterdir()) == [
        "README.md",
        "agent-mine",
        "learned",
        "my-skill",
    ]
