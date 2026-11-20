import pathlib
import subprocess
import sys


def grade(spec, workspace, final_text):
    kind = spec["type"]

    if kind == "file_contains":
        path = pathlib.Path(workspace) / spec["path"]
        if not path.exists():
            return False, "文件不存在"
        ok = spec["text"] in path.read_text(encoding="utf-8")
        return ok, "" if ok else "缺少期望内容"

    if kind == "command":
        cmd = spec["cmd"]
        if isinstance(cmd, str) and cmd.startswith("python "):
            cmd = f'"{sys.executable}" ' + cmd[len("python "):]
        result = subprocess.run(
            cmd,
            cwd=workspace,
            shell=isinstance(cmd, str),
            capture_output=True,
            text=True,
            timeout=spec.get("timeout", 60),
        )
        output = (result.stdout + result.stderr)[-500:]
        return result.returncode == spec.get("expect_exit", 0), output

    if kind == "contains":
        ok = spec["text"] in final_text
        return ok, "" if ok else "回答缺少期望内容"

    return False, f"未知 grader：{kind}"
