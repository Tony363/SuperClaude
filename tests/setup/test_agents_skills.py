import argparse
from pathlib import Path

from setup.cli.commands.clean import CleanCommand
from setup.components.agents import AgentsComponent

REPO_SKILLS = (Path(__file__).resolve().parents[2] / ".claude" / "skills").resolve()


def _installed(tmp_path, monkeypatch) -> AgentsComponent:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr("setup.utils.logger._global_logger", None)
    component = AgentsComponent(install_dir=tmp_path / ".claude")
    assert component.install({})
    return component


def test_install_links_skills_from_checkout(tmp_path, monkeypatch):
    component = _installed(tmp_path, monkeypatch)
    links = sorted((tmp_path / ".claude" / "skills").iterdir())

    assert any(link.name.startswith("sc-") for link in links)
    for link in links:
        assert link.is_symlink() and link.resolve().parent == REPO_SKILLS
        assert (link / "SKILL.md").is_file()
    assert component.validate_installation() == (True, [])

    links[0].unlink()
    valid, errors = component.validate_installation()
    assert not valid and any("not linked" in e for e in errors)


def test_uninstall_keeps_other_skills(tmp_path, monkeypatch):
    component = _installed(tmp_path, monkeypatch)
    skills = tmp_path / ".claude" / "skills"
    for name in ("agent-mine", "learned", "my-skill"):
        (skills / name).mkdir()
        (skills / name / "SKILL.md").write_text("mine", encoding="utf-8")

    assert component.uninstall()

    assert sorted(p.name for p in skills.iterdir()) == ["agent-mine", "learned", "my-skill"]


def test_clean_removes_only_skill_links(tmp_path, monkeypatch):
    _installed(tmp_path, monkeypatch)
    skills = tmp_path / ".claude" / "skills"
    (skills / "agent-mine").mkdir()
    (skills / "README.md").write_text("mine", encoding="utf-8")
    args = argparse.Namespace(install_dir=tmp_path / ".claude", dry_run=False, force=False)

    CleanCommand(args).clean_superclaude()

    assert sorted(p.name for p in skills.iterdir()) == ["README.md", "agent-mine"]
