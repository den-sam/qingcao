# 代码风格指南

## 1. 代码风格
- 遵循 PEP8 (Python) 标准
- 函数名使用 snake_case（如 `calculate_total`）
- 类名使用 PascalCase（如 `DataProcessor`）
- 常量使用大写 + 下划线（如 `MAX_LIMIT = 100`）

## 2. 命名规范
- 避免单字母变量（循环索引 i, j 除外）
- 函数/方法名见名知意，描述行为而非数据结构
- 文件名简洁，避免使用中文或特殊字符

## 3. 注释要求
- 函数需包含 docstring：功能说明、参数、返回值
- 复杂逻辑需要行内注释解释"为什么"而非"做什么"
- 算法复杂度在 docstring 中标注（如 O(n)）

## 4. 文件组织
- 每个 `.py` 文件不超过 200 行
- 大模块拆分为子包（如 `utils/data_utils.py`, `utils/io_utils.py`）
- 测试文件和源文件同目录（如 `factorial_test.py`）

## 5. 错误处理
- 对可能失败的 I/O 操作添加 try-except
- 捕获具体异常类型而非 bare except
- 记录日志而非使用 print（可在 config 中切换）

## 6. 安全考虑
- 不在代码中硬编码密码/密钥
- 文件路径访问需验证工作区范围
- 用户输入需过滤和验证（防止注入攻击）
