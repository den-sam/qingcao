import os


def register_fs(reg, box):
    @reg.register(
        "read_file",
        "读取工作区内的文本文件内容",
        {
            "type": "object",
            "properties": {"filename": {"type": "string", "description": "文件名（相对路径）"}},
            "required": ["filename"],
        },
    )
    def read_file(filename):
        try:
            with open(box.resolve(filename), "r", encoding="utf-8") as f:
                return f.read()
        except FileNotFoundError:
            return f"文件 {filename} 不存在"
        except Exception as e:
            return f"读取失败：{e}"

    @reg.register(
        "write_file",
        "创建或写入工作区内的文本文件内容",
        {
            "type": "object",
            "properties": {
                "filename": {"type": "string", "description": "文件名（相对路径）"},
                "content": {"type": "string", "description": "要写入文件的内容"},
            },
            "required": ["filename", "content"],
        },
    )
    def write_file(filename, content):
        try:
            path = box.resolve(filename)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
            return f"成功写入文件 {filename}"
        except Exception as e:
            return f"写入失败：{e}"
