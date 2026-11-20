import json
import pathlib
import tempfile

from harness import runtime
from harness.context import Session
from harness.model_client import ModelClient
from harness.registry import Registry
from harness.sandbox import Sandbox
from harness.tools.fs import register_fs
from harness.tools.python_exec import register_python
from harness.trace import Trace
from evals.graders import grade


def run_task(task, cfg):
    try:
        with tempfile.TemporaryDirectory() as tmp:
            for name, content in task.get("setup", {}).items():
                path = pathlib.Path(tmp) / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")

            box = Sandbox(tmp)
            reg = Registry()
            register_fs(reg, box)
            register_python(reg, box)

            session = Session(cfg["system_prompt"])
            session.add_user(task["prompt"])

            trace = Trace()
            client = ModelClient(
                cfg["host"], cfg["model"], temperature=cfg.get("temperature", 0.0),
                api_key=cfg.get("api_key"),
            )
            for _ in runtime.run(
                session,
                client,
                reg,
                task.get("max_steps", cfg["max_steps"]),
                trace,
            ):
                pass

            passed, reason = grade(task["grader"], tmp, trace.final)
            trace.save(pathlib.Path(cfg["runs_dir"]) / f"{task['id']}.jsonl")
            return {
                "id": task["id"],
                "passed": passed,
                "reason": reason,
                "steps": trace.steps,
            }
    except Exception as e:
        return {
            "id": task.get("id", "unknown"),
            "passed": False,
            "reason": f"运行异常：{type(e).__name__}: {e}",
            "steps": 0,
        }


def run_suite(suite_dir, cfg):
    tasks = json.loads(
        (pathlib.Path(suite_dir) / "tasks.json").read_text(encoding="utf-8")
    )
    results = [run_task(task, cfg) for task in tasks]
    total = len(results)
    passed = sum(1 for r in results if r["passed"])
    return {
        "total": total,
        "passed": passed,
        "pass_rate": passed / total if total else 0,
        "results": results,
    }
