import json
import os
import subprocess
import sys
from uuid import uuid4


def cli(*args, inputs=None):
    return subprocess.run([sys.executable, "-m", "life_os", "--json", *args], input=inputs,
                          text=True, encoding="utf-8", capture_output=True,
                          env={**os.environ, "PYTHONUTF8": "1"})


def test_local_setup_is_repeatable_and_does_not_replace_report(tmp_path):
    args = ("setup", "--data-dir", str(tmp_path))
    first = cli(*args)
    assert first.returncode == 0, first.stdout + first.stderr
    report = tmp_path / "dailytrack.html"
    contents = report.read_bytes()
    assert (tmp_path / "life-os.sqlite3").is_file()
    assert not (tmp_path / "notion.local.json").exists()
    assert cli(*args).returncode == 0
    assert report.read_bytes() == contents


def test_notion_setup_generates_disabled_config_and_four_prompts(tmp_path):
    ids = [str(uuid4()) for _ in range(3)]
    args = ("setup", "--data-dir", str(tmp_path), "--notion")
    result = cli(*args, inputs="\n".join([*ids, "Learning", "Learning", ""]))
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout)["result"]["live_enabled"] is False
    config = json.loads((tmp_path / "notion.local.json").read_text(encoding="utf-8"))
    assert config["live_enabled"] is False
    assert config["scope"]["summary_approved"] is False
    assert config["inbox"]["data_source_id"] == ids[0]
    assert set(p.name for p in (tmp_path / "prompts").glob("*.md")) == {
        "project.md", "morning.md", "evening.md", "friday.md",
    }
    assert "Learning" in (tmp_path / "prompts/project.md").read_text(encoding="utf-8")
    assert cli(*args).returncode != 0


def test_repeated_source_ids_are_rejected_before_initialization(tmp_path):
    value = str(uuid4())
    bad = cli("setup", "--data-dir", str(tmp_path), "--notion", inputs=(value+"\n")*3)
    assert bad.returncode != 0
    assert not (tmp_path / "life-os.sqlite3").exists()
