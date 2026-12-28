# -*- coding: utf-8 -*-
"""第 8.5 步 · `.env.example` 与代码/配置环境变量引用差集

扫描范围：
  - 05_代码/.env.example 的键
  - backend/src/main/resources/application.yml 中 ${VAR:default} 引用的环境变量
  - 05_代码/docker-compose.yml 中 ${VAR:-default} 引用
  - 05_代码/simulator/*.py、05_代码/backend/sql、08_测试/qa-automation 中 os.environ/os.getenv 引用
  - 05_代码/frontend/**/*.js 中 process.env.* 引用（构建/预览工具）
输出：缺漏（代码用但 .env.example 未声明）/ 多余（.env.example 声明但无人用）
"""
import re
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2]
CODE = ROOT / "05_代码"
env_file = CODE / ".env.example"

declared = set()
for line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
    s = line.strip()
    if s and not s.startswith("#") and "=" in s:
        declared.add(s.split("=", 1)[0].strip())

refs = {}


def add(name, where):
    refs.setdefault(name, set()).add(where)


# application.yml / 其他 yml
for yml in (CODE / "backend" / "src" / "main" / "resources").rglob("*.yml"):
    txt = yml.read_text(encoding="utf-8", errors="ignore")
    for m in re.finditer(r"\$\{([A-Z][A-Z0-9_]*)(?::[^}]*)?\}", txt):
        add(m.group(1), str(yml.relative_to(ROOT)))

# docker compose / templates
for yml in list(CODE.glob("*compose*.yml")) + list(ROOT.glob("*compose*.yml*")):
    if yml.suffix == ".template":
        continue  # 项目根 docker-compose.yml.template 是工作流模板（非本项目运行时配置），PROJECT_NAME 不属本项目环境变量
    txt = yml.read_text(encoding="utf-8", errors="ignore")
    for m in re.finditer(r"\$\{([A-Z][A-Z0-9_]*)(?:[:?\-][^}]*)?\}", txt):
        add(m.group(1), str(yml.relative_to(ROOT)))

# python / node
for base in (CODE / "simulator", ROOT / "08_测试" / "qa-automation"):
    for f in base.rglob("*.py"):
        txt = f.read_text(encoding="utf-8", errors="ignore")
        for m in re.finditer(r"(?:os\.environ(?:\.get)?\(?\s*['\"]|os\.getenv\(\s*['\"])([A-Z][A-Z0-9_]*)", txt):
            add(m.group(1), str(f.relative_to(ROOT)))

for f in (CODE / "frontend").rglob("*.js"):
    if "dist" in f.parts:
        continue
    txt = f.read_text(encoding="utf-8", errors="ignore")
    for m in re.finditer(r"process\.env\.([A-Z][A-Z0-9_]*)", txt):
        add(m.group(1), str(f.relative_to(ROOT)))

missing = sorted(set(refs) - declared)
extra = sorted(declared - set(refs))

print(f"declared={len(declared)} referenced={len(refs)}")
print("--- 代码/配置引用但 .env.example 未声明（漏）---")
if missing:
    for n in missing:
        print(f"  {n} <- {', '.join(sorted(refs[n]))}")
else:
    print("  (无)")
print("--- .env.example 声明但未发现引用（多）---")
if extra:
    for n in extra:
        print(f"  {n}")
else:
    print("  (无)")
print("--- 全部引用清单 ---")
for n in sorted(refs):
    print(f"  {n}: {', '.join(sorted(refs[n]))}")