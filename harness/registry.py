import json
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout


class Tool:
    def __init__(self, name, desc, params, func, timeout=30):
        self.name = name
        self.desc = desc
        self.params = params
        self.func = func
        self.timeout = timeout


class Registry:
    def __init__(self):
        self._tools = {}

    def register(self, name, desc, params, timeout=30):
        def deco(func):
            self._tools[name] = Tool(name, desc, params, func, timeout)
            return func

        return deco

    def schema(self):
        return [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.desc,
                    "parameters": tool.params,
                },
            }
            for tool in self._tools.values()
        ]

    def execute(self, name, arguments):
        tool = self._tools.get(name)
        if not tool:
            return f"错误：未知工具 {name}"
        try:
            params = json.loads(arguments) if arguments else {}
            if not isinstance(params, dict):
                raise ValueError("参数必须是 JSON 对象")
        except Exception as e:
            return f"错误：参数非法 {e}"

        executor = ThreadPoolExecutor(max_workers=1)
        try:
            future = executor.submit(tool.func, **params)
            return str(future.result(timeout=tool.timeout))
        except FutureTimeout:
            return f"错误：工具 {name} 超时"
        except TypeError as e:
            return f"错误：参数不匹配 {e}"
        except Exception as e:
            return f"错误：{type(e).__name__}: {e}"
        finally:
            executor.shutdown(wait=False)
