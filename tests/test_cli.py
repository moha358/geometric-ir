import json
import subprocess
import sys

from conftest import EXAMPLE


def run(*args):
    return subprocess.run([sys.executable, "-m", "geometric_ir", *map(str, args)], capture_output=True, text=True)


def test_validate_valid_file():
    r = run("validate", EXAMPLE)
    assert r.returncode == 0
    assert r.stdout == f"{EXAMPLE}: valid\n"


def test_validate_reports_issues_and_fails(tmp_path, example):
    example["observed"]["root"]["children"][1]["definition_id"] = "def_9"
    bad = tmp_path / "bad.ir.json"
    bad.write_text(json.dumps(example))
    broken = tmp_path / "broken.ir.json"
    broken.write_text("{")
    r = run("validate", EXAMPLE, bad, broken)
    assert r.returncode == 1
    assert f"{EXAMPLE}: valid" in r.stdout
    assert f"{bad}: 1 issue(s)\n  /observed/root/children/1/definition_id: unknown definition 'def_9'" in r.stdout
    assert f"{broken}: error: invalid JSON" in r.stdout


def test_usage_error():
    assert run().returncode == 2
