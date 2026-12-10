"""Run the offline test suite (no Blender needed):  python tests/run_all.py"""
import os, subprocess, sys
here = os.path.dirname(os.path.abspath(__file__))
failed = 0
for name in ("strict_mock", "numeric_tests", "morph_test", "menu_test", "ui_test"):
    r = subprocess.run([sys.executable, os.path.join(here, name + ".py")], capture_output=True, text=True)
    tail = [l for l in (r.stdout + r.stderr).strip().splitlines() if l.strip()][-1:]
    status = "OK  " if r.returncode == 0 else "FAIL"
    failed += r.returncode != 0
    print(f"[{status}] {name:14s} {tail[0] if tail else ''}")
sys.exit(1 if failed else 0)
