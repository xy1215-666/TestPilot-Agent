"""Optional local CPU summary. Run only when the mentor requests it."""

from pathlib import Path
import json
import shutil
import subprocess
from threading import Lock

ROOT = Path(__file__).resolve().parents[2]
LOCK = Lock()


def available():
    return bool(
        shutil.which("node")
        and (ROOT / ".local-model/qwen.gguf").is_file()
        and (ROOT / ".local-model/node_modules/node-llama-cpp/dist/index.js").is_file()
    )


def explain(prompt):
    if not available() or not LOCK.acquire(blocking=False):
        raise ValueError("本地模型未安装或正在使用中")
    try:
        output = subprocess.run(
            [shutil.which("node"), "scripts/explain.mjs"],
            input=prompt,
            cwd=ROOT,
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=120,
            check=True,
        )
        return json.loads(output.stdout.splitlines()[-1])["reply"]
    finally:
        LOCK.release()
