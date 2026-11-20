import os


class Sandbox:
    def __init__(self, root):
        self.root = os.path.realpath(root)
        os.makedirs(self.root, exist_ok=True)

    def resolve(self, filename):
        target = os.path.realpath(os.path.join(self.root, filename))
        try:
            inside = os.path.commonpath([target, self.root]) == self.root
        except ValueError:
            inside = False
        if not inside:
            raise PermissionError(f"越界访问：{filename}")
        return target
