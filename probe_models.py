"""探测 Gemini API Key 可用的生图模型。"""
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent


def load_env() -> dict:
    env = {}
    env_file = BASE / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            env[key.strip()] = value.strip()
    return env


def main() -> int:
    env = {**load_env(), **os.environ}
    api_key = env.get("GEMINI_API_KEY", "")
    if not api_key:
        print("错误：未找到 GEMINI_API_KEY（请检查 .env）")
        return 1

    url = "https://generativelanguage.googleapis.com/v1beta/models?key=" + api_key
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.load(response)
    except urllib.error.HTTPError as error:
        print(f"HTTP {error.code}")
        print(error.read().decode("utf-8", "replace"))
        return 1
    except urllib.error.URLError as error:
        print(f"网络错误：{error.reason}")
        return 1

    models = data.get("models", [])
    print(f"共 {len(models)} 个模型，其中生图相关模型：")
    found = False
    for model in models:
        name = model.get("name", "")
        methods = ",".join(model.get("supportedGenerationMethods", []))
        lower = name.lower()
        if "image" in lower or "imagen" in lower:
            found = True
            print(f"  {name}  [{methods}]")
    if not found:
        print("  （没有发现名称含 image/imagen 的模型）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
