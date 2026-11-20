import os
import logging

logger = logging.getLogger(__name__)

PROVIDER_PRESETS = [
    {
        "id": "openai",
        "name": "OpenAI",
        "host": "https://api.openai.com",
        "default_model": "gpt-4o-mini",
        "models": [
            "gpt-4o", "gpt-4o-mini", "gpt-4.1", "gpt-4.1-mini",
            "gpt-4.1-nano", "gpt-4-turbo", "gpt-4", "gpt-3.5-turbo",
        ],
        "note": "OpenAI 官方",
        "aliases": ["openai", "chatgpt", "gpt"],
    },
    {
        "id": "anthropic",
        "name": "Anthropic",
        "host": "https://api.anthropic.com",
        "default_model": "claude-sonnet-4-20250514",
        "models": [
            "claude-opus-4-20250514", "claude-sonnet-4-20250514",
            "claude-3-7-sonnet-20250219", "claude-3-5-haiku-20241022",
        ],
        "note": "Claude 原生为 /v1/messages，需兼容网关",
        "aliases": ["anthropic", "claude"],
    },
    {
        "id": "deepseek",
        "name": "DeepSeek",
        "host": "https://api.deepseek.com",
        "default_model": "deepseek-flash",
        "models": ["deepseek-flash", "deepseek-v4-pro", "deepseek-chat", "deepseek-reasoner"],
        "note": "深度求索",
        "aliases": ["deepseek", "深度求索"],
    },
    {
        "id": "kimi",
        "name": "Kimi",
        "host": "https://api.moonshot.cn",
        "default_model": "kimi-k3.1-pro",
        "models": ["kimi-k3.1-pro", "kimi-k3.1-pro-highspeed", "kimi-k3"],
        "note": "月之暗面 Moonshot",
        "aliases": ["kimi", "moonshot", "月之暗面"],
    },
    {
        "id": "grok",
        "name": "Grok",
        "host": "https://api.x.ai",
        "default_model": "grok-2-1212",
        "models": ["grok-2", "grok-2-1212", "grok-2-vision-1212", "grok-beta"],
        "note": "xAI",
        "aliases": ["grok", "xai"],
    },
    {
        "id": "longcat",
        "name": "Longcat",
        "host": "https://longcat.chat",
        "default_model": "LongCat-8B-128K-Chat",
        "models": [
            "LongCat-8B-128K-Chat", "LongCat-Lite-8K-Chat",
            "LongCat-Medium-32K-Chat", "LongCat-Flash-Chat",
        ],
        "note": "美团",
        "aliases": ["longcat", "美团"],
    },
]

PROVIDERS = [{
        "id": "lmstudio",
        "name": "LM Studio",
        "host": os.environ.get("LMSTUDIO_HOST", "http://localhost:1234"),
        "api_key": "",
        "default_model": os.environ.get("LMSTUDIO_MODEL") or None,    
    }
]

DEFAULT_PROVIDER = os.environ.get("DEFAULT_PROVIDER", "lmstudio")

_default = next((p for p in PROVIDERS if p["id"] == DEFAULT_PROVIDER), None)
if _default is None:
    logger.warning(
        "DEFAULT_PROVIDER=%r 不在 PROVIDERS 中（可选：%s），回退到 lmstudio",
        DEFAULT_PROVIDER,
        ", ".join(p["id"] for p in PROVIDERS),
    )
    _default = next(p for p in PROVIDERS if p["id"] == "lmstudio")

LM_HOST = _default["host"]
MODEL_NAME = _default["default_model"]
API_KEY = _default.get("api_key", "")

MAX_STEPS = 99

def read_prompt_file():
    try:
        prompt_path = os.path.join(os.path.dirname(__file__), "my_skills", "SKILL.md")
        with open(prompt_path, 'r', encoding='utf-8') as f:
            return f.read()
    except Exception as e:
        default_prompt = (
            "你是一个智能助手，可以使用以下工具帮助用户完成任务：\n"
            "- read_file：读取工作区内的文件\n"
            "- write_file：在工作区内创建或写入文件（写代码、写文档都用它）\n"
            "- run_code：在工作区内运行 Python 文件\n"
            "- type_text：模拟键盘输入文字\n"
            "- keyboard_control：模拟按下键盘按键\n"
            "当用户需要创建文件、写代码或写文档时，必须调用 write_file 工具，"
            "不要口头表示无法创建文件。请根据用户需求选择合适的工具，并在必要时多次调用。"
        )
        return default_prompt

WORKSPACE_DIR = "./agent_workspace"

SYSTEM_PROMPT = read_prompt_file()


__all__ = ["LM_HOST", "MODEL_NAME", "MAX_STEPS", "SYSTEM_PROMPT", "WORKSPACE_DIR", "API_KEY"]