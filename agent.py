"""兼容层：保留原有 agent_loop 接口，内部委托给 harness。"""
import logging

from config import LM_HOST, MODEL_NAME, MAX_STEPS, SYSTEM_PROMPT, WORKSPACE_DIR
from harness.context import Session
from harness.model_client import ModelClient
from harness.registry import Registry
from harness.runtime import run
from harness.sandbox import Sandbox
from harness.tools.fetch import register_fetch
from harness.tools.fs import register_fs
from harness.tools.input import register_input
from harness.tools.python_exec import register_python
from harness.tools.search import register_search

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def build_registry(workspace=WORKSPACE_DIR, with_input=True):
    box = Sandbox(workspace)
    reg = Registry()
    register_fs(reg, box)
    register_python(reg, box)
    register_search(reg)
    register_fetch(reg)
    if with_input:
        register_input(reg)
    return reg


def agent_loop(user_input: str):
    session = Session(SYSTEM_PROMPT)
    session.add_user(user_input)
    client = ModelClient(LM_HOST, MODEL_NAME, temperature=0.7)
    yield from run(session, client, build_registry(), MAX_STEPS)


if __name__ == "__main__":
    print("=" * 50)
    print("与 LM Studio 对话...")
    print("=" * 50)

    try:
        user_input = input("\n请输入您的消息：").strip()
        if not user_input:
            print("错误：不能输入空消息")
            raise SystemExit(1)

        result_parts = []
        for part in agent_loop(user_input):
            print(part, end="", flush=True)
            result_parts.append(part)

        result = "".join(result_parts)
        print(f"\n{'=' * 50}")
        if len(result) > 300:
            print(result[:300] + f"... [共{len(result)}字符]")
        else:
            print(result)
        print("=" * 50)

    except KeyboardInterrupt:
        print("\n\n用户中断程序")
    except Exception as e:
        import traceback

        print(f"\n未处理的错误：{type(e).__name__}: {e}")
        traceback.print_exc()
