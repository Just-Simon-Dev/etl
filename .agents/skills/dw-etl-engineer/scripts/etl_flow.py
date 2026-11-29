#!/usr/bin/env python3
"""Helper CLI for the 6-phase dw-etl-engineer skill (stdlib only). Run with `uv run`."""
import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
REF = SKILL / "references"
STATE = Path(".etl_flow_state.json")
LIMIT = 5
GATES = (1, 2, 3, 6)
NEXT_PHASE = {1: 2, 2: 3, 3: 4, 6: 7}


def load():
    if not STATE.exists():
        sys.exit("No state file; run `init` first.")
    return json.loads(STATE.read_text(encoding="utf-8"))


def save(s):
    STATE.write_text(json.dumps(s, indent=2), encoding="utf-8")


def done(args, data, msg):
    Path(args.output).write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"Success! {msg} Data written to: {args.output}")


def cmd_init(a):
    Path("etl").mkdir(exist_ok=True)
    Path("tests/unit").mkdir(parents=True, exist_ok=True)
    Path("tests/e2e").mkdir(parents=True, exist_ok=True)
    for src, dst in [("plan_template.md", "etl/PLAN.md"), ("lessons_template.md", "lessons.md")]:
        if not Path(dst).exists():
            shutil.copy(REF / src, dst)
    s = {"phase": 1, "iteration": 0, "approvals": {}, "created": datetime.now().isoformat()}
    if not STATE.exists():
        save(s)
    done(a, load(), "Scaffolded.")


def cmd_state(a):
    done(a, load(), "State read.")


def cmd_approve(a):
    s = load()
    if a.phase not in GATES:
        sys.exit(f"Phase {a.phase} is not a human gate (gates: {GATES}).")
    if a.phase != s["phase"]:
        sys.exit(f"Current phase is {s['phase']}, cannot approve {a.phase}.")
    s["approvals"][str(a.phase)] = datetime.now().isoformat()
    s["phase"] = NEXT_PHASE[a.phase]
    save(s)
    done(a, s, f"Phase {a.phase} approved (advanced to phase {s['phase']}).")


def compose(*args):
    return subprocess.run(["docker", "compose", "-f", "docker-compose.test.yml", *args])


def cmd_test_up(a):
    s = load()
    if s["phase"] < 3:
        sys.exit("Phase 2 (Test Plan) must be approved before starting the test stack in Phase 3+.")
    r = compose("up", "-d", "--build", "--wait")
    done(a, {"returncode": r.returncode}, "Stack up.")
    sys.exit(r.returncode)


def cmd_test_down(a):
    r = compose("down", "-v")
    done(a, {"returncode": r.returncode}, "Stack down.")
    sys.exit(r.returncode)


def cmd_test_run(a):
    s = load()
    if s["phase"] < 3:
        sys.exit("Phase 2 (Test Plan) must be approved before implementing and running tests in Phase 3+.")
    xml = str(Path(a.output).with_suffix(".junit.xml"))
    if os.environ.get("ETL_TEST_IN_CONTAINER") == "1":
        r = compose("exec", "-T", "etl", "pytest", "tests", f"--junitxml={xml}", "-q")
    else:
        r = subprocess.run([sys.executable, "-m", "pytest", "tests", f"--junitxml={xml}", "-q"])
    done(a, {"returncode": r.returncode, "junit": xml, "green": r.returncode == 0}, "Tests finished.")
    sys.exit(0 if r.returncode == 0 else 1)


def cmd_iterate(a):
    s = load()
    if s["phase"] < 4:
        sys.exit("Phases 1 (ETL Plan), 2 (Test Plan), and 3 (Test Implementation) must be approved first.")
    s["phase"] = 4
    s["iteration"] += 1
    save(s)
    done(a, s, f"Iteration {s['iteration']}/{LIMIT}.")
    if s["iteration"] > LIMIT:
        sys.exit(f"Iteration limit ({LIMIT}) exceeded: stop and ask the human for guidance.")


def cmd_ready_for_human(a):
    s = load()
    if s["phase"] not in (4, 5):
        sys.exit(f"Can only transition to Phase 6 from Phase 4/5 (current: {s['phase']}).")
    s["phase"] = 6
    save(s)
    done(a, s, "Advanced to Phase 6 (Human Review).")


def cmd_lesson(a):
    with open("lessons.md", "a", encoding="utf-8") as f:
        f.write(f"- [{datetime.now():%Y-%m-%d %H:%M}] {a.text}\n")
    done(a, {"lesson": a.text}, "Lesson recorded.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sp = p.add_subparsers(dest="cmd", required=True)
    for name, fn in [
        ("init", cmd_init),
        ("state", cmd_state),
        ("approve", cmd_approve),
        ("test-up", cmd_test_up),
        ("test-down", cmd_test_down),
        ("test-run", cmd_test_run),
        ("iterate", cmd_iterate),
        ("ready-for-human", cmd_ready_for_human),
        ("lesson", cmd_lesson),
    ]:
        c = sp.add_parser(name)
        c.add_argument("--output", required=True, help="file for the JSON result")
        if name == "approve":
            c.add_argument("--phase", type=int, required=True)
        if name == "lesson":
            c.add_argument("--text", required=True)
        c.set_defaults(fn=fn)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
