import subprocess
import sys


def register_python(reg, box):
    @reg.register(
        "run_code",
        "在工作区里运行一个 Python 文件并返回输出",
        {
            "type": "object",
            "properties": {"filename": {"type": "string", "description": "要运行的 .py 文件名（相对路径）"}},
            "required": ["filename"],
        },
        timeout=90,
    )
    def run_code(filename):
        path = box.resolve(filename)
        out = subprocess.run(
            [sys.executable, path],
            capture_output=True,
            text=True,
            timeout=90,
            cwd=box.root,
        )
        return out.stdout + out.stderr
