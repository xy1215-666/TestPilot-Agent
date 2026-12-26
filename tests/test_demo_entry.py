import os
from pathlib import Path
import subprocess
import sys


def test_run_demo_as_pycharm_script():
    script = Path(__file__).resolve().parents[1] / "src/testpilot/agent_demo.py"
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    env.pop("PYTHONPATH", None)
    result = subprocess.run([sys.executable, str(script)], cwd=script.parent, env=env,
                            capture_output=True, encoding="utf-8", timeout=60)
    assert result.returncode == 0, result.stderr
    assert "正式分配数 0" in result.stdout
