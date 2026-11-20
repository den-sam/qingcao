import argparse
import json
import pathlib
import time

from config import LM_HOST, MODEL_NAME, API_KEY, MAX_STEPS, SYSTEM_PROMPT
from evals.runner import run_suite


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)

    eval_cmd = sub.add_parser("eval")
    eval_cmd.add_argument("--suite", default="evals/suites/smoke")
    eval_cmd.add_argument("--model", default=MODEL_NAME)
    eval_cmd.add_argument("--host", default=LM_HOST)
    eval_cmd.add_argument("--api-key", default=API_KEY)
    eval_cmd.add_argument("--temperature", type=float, default=0.0)

    args = parser.parse_args()

    if args.cmd == "eval":
        runs_dir = pathlib.Path("evals/runs") / time.strftime("%Y%m%d-%H%M%S")
        runs_dir.mkdir(parents=True, exist_ok=True)

        cfg = {
            "host": args.host,
            "model": args.model,
            "api_key": args.api_key,
            "system_prompt": SYSTEM_PROMPT,
            "max_steps": MAX_STEPS,
            "temperature": args.temperature,
            "runs_dir": str(runs_dir),
        }

        report = run_suite(args.suite, cfg)
        for result in report["results"]:
            status = "PASS" if result["passed"] else "FAIL"
            print(f"{status}  {result['id']}  {result['reason']}")

        print(
            f"\n{report['passed']}/{report['total']} = "
            f"{report['pass_rate']:.0%}  (traces: {runs_dir})"
        )
        with open(runs_dir / "summary.json", "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
