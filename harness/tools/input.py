from pynput.keyboard import Key, Controller

KEY_MAP = {
    "ctrl": Key.ctrl,
    "shift": Key.shift,
    "alt": Key.alt,
    "enter": Key.enter,
    "tab": Key.tab,
    "esc": Key.esc,
    "space": Key.space,
    "backspace": Key.backspace,
    "delete": Key.delete,
    "up": Key.up,
    "down": Key.down,
    "left": Key.left,
    "right": Key.right,
}


def register_input(reg):
    @reg.register(
        "type_text",
        "模拟键盘输入一段文字",
        {
            "type": "object",
            "properties": {"text": {"type": "string", "description": "要输入的文字"}},
            "required": ["text"],
        },
    )
    def type_text(text):
        Controller().type(text)
        return f"已输入文字：{text}"

    @reg.register(
        "keyboard_control",
        "模拟按下键盘按键或组合键，例如 'ctrl+s' 或 'enter'",
        {
            "type": "object",
            "properties": {"keys": {"type": "string", "description": "按键或组合键，如 'ctrl+s'"}},
            "required": ["keys"],
        },
    )
    def keyboard_control(keys):
        parts = [p.strip().lower() for p in keys.split("+") if p.strip()]
        if not parts:
            return "错误：未提供按键"

        controller = Controller()
        held = [KEY_MAP[p] for p in parts[:-1] if p in KEY_MAP]
        for key in held:
            controller.press(key)

        main = parts[-1]
        try:
            if main in KEY_MAP:
                controller.press(KEY_MAP[main])
                controller.release(KEY_MAP[main])
            else:
                controller.type(main)
        except Exception as e:
            return f"错误：无法处理按键'{main}' - {e}"
        finally:
            for key in reversed(held):
                controller.release(key)

        return f"已按下按键：{keys}"
