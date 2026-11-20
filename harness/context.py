from datetime import datetime

class Session:
    def __init__(self, system_prompt):
        self.system_prompt = system_prompt
        self.messages = []

    def add_user(self, text):
        self.messages.append({"role": "user", "content": text})

    def add(self, msg):
        self.messages.append(msg)

    def _system_content(self):
        now = datetime.now().astimezone()
        week = "一二三四五六日"[now.weekday()]
        return (
            f"{self.system_prompt}\n\n"
            f"## 当前时间\n"
            f"{now:%Y-%m-%d %H:%M:%S} 星期{week}，时区 {now.tzname()}（UTC{now:%z}）。\n"
            f"回答涉及日期、时间、星期时以此为准，不要凭记忆猜测。"
        )

    def build(self, max_chars=24000):
        kept = []
        total = 0
        for msg in reversed(self.messages):
            content = msg.get("content") or ""
            if total + len(content) > max_chars:
                break
            total += len(content)
            kept.append(msg)
        return [{"role": "system", "content": self._system_content()}] + list(reversed(kept))
