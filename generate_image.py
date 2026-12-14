"""使用 Gemini API 生成图片，仅依赖 Python 标准库。

用法：
    python generate_image.py "一只戴宇航头盔的橘猫，坐在月球上，写实风格"
    python generate_image.py --model gemini-3-pro-image --aspect 16:9 "赛博朋克城市夜景"
"""
import argparse
import base64
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent
OUTPUT_DIR = BASE / "output"

# 按优先级尝试的模型（--model 或 .env 里的 GEMINI_IMAGE_MODEL 可覆盖）
PREFERRED_MODELS = [
    "gemini-3.1-flash-image",
    "gemini-3-pro-image",
    "gemini-2.5-flash-image",
]

DEFAULT_PROMPT = "一只戴着宇航头盔的橘猫，坐在月球表面，远处是地球，写实摄影风格，柔和光线"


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


def post_generate(model: str, api_key: str, payload: dict, timeout: int = 180) -> dict:
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent?key={api_key}"
    )
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def build_payloads(prompt: str, aspect: str, image_part: dict = None) -> list:
    """按最可能成功的顺序构造多种请求体，逐个尝试。"""
    parts = []
    if image_part:
        parts.append(image_part)
    parts.append({"text": prompt})
    base = {"contents": [{"parts": parts}]}
    payloads = []

    if aspect:
        with_aspect = json.loads(json.dumps(base))
        with_aspect["generationConfig"] = {"imageConfig": {"aspectRatio": aspect}}
        payloads.append(with_aspect)

    payloads.append(base)

    with_modalities = json.loads(json.dumps(base))
    with_modalities["generationConfig"] = {"responseModalities": ["TEXT", "IMAGE"]}
    payloads.append(with_modalities)

    return payloads


def extract_images(response: dict) -> list:
    images = []
    for candidate in response.get("candidates", []):
        content = candidate.get("content") or {}
        for part in content.get("parts", []):
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                mime = inline.get("mimeType") or inline.get("mime_type") or "image/png"
                images.append((mime, inline["data"]))
    return images


def describe_failure(response: dict) -> str:
    pieces = []
    for candidate in response.get("candidates", []):
        reason = candidate.get("finishReason")
        if reason:
            pieces.append(f"finishReason={reason}")
        for part in (candidate.get("content") or {}).get("parts", []):
            text = part.get("text")
            if text:
                pieces.append(f"文本回复：{text[:200]}")
    if not pieces:
        pieces.append(json.dumps(response, ensure_ascii=False)[:500])
    return "；".join(pieces)


def main() -> int:
    parser = argparse.ArgumentParser(description="用 Gemini API 生成图片")
    parser.add_argument("prompt", nargs="*", help="图片描述（中文/英文均可）")
    parser.add_argument("--model", default="", help="指定模型，例如 gemini-3-pro-image")
    parser.add_argument("--aspect", default="", help="宽高比，例如 1:1 / 16:9 / 9:16 / 3:4")
    parser.add_argument("--out", default="", help="输出文件路径（默认 output/image-时间戳.png）")
    parser.add_argument("--image", default="", help="参考图路径（相对项目目录），用于保留人物五官")
    parser.add_argument("--prompt-file", default="", help="从文本文件读取提示词（适合长提示词）")
    args = parser.parse_args()

    env = {**load_env(), **os.environ}
    api_key = env.get("GEMINI_API_KEY", "")
    if not api_key:
        print("错误：未找到 GEMINI_API_KEY（请检查 .env）")
        return 1

    prompt = " ".join(args.prompt).strip() or DEFAULT_PROMPT

    if args.prompt_file:
        prompt_path = Path(args.prompt_file)
        if not prompt_path.is_absolute():
            prompt_path = BASE / prompt_path
        if prompt_path.exists():
            prompt = prompt_path.read_text(encoding="utf-8").strip() or prompt
        else:
            print(f"警告：提示词文件不存在，使用命令行提示词：{prompt_path}")

    image_part = None
    if args.image:
        image_path = Path(args.image)
        if not image_path.is_absolute():
            image_path = BASE / image_path
        if not image_path.exists():
            print(f"错误：参考图不存在：{image_path}")
            return 1
        mime_map = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
        mime = mime_map.get(image_path.suffix.lower(), "image/jpeg")
        image_part = {
            "inlineData": {
                "mimeType": mime,
                "data": base64.b64encode(image_path.read_bytes()).decode("ascii"),
            }
        }
        print(f"参考图：{image_path}")

    model_env = env.get("GEMINI_IMAGE_MODEL", "").strip()
    if args.model:
        candidates = [args.model]
    elif model_env:
        candidates = [model_env] + [m for m in PREFERRED_MODELS if m != model_env]
    else:
        candidates = list(PREFERRED_MODELS)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    preview = prompt if len(prompt) <= 60 else prompt[:60] + "…"
    print(f"提示词：{preview}")

    last_error = None
    for model in candidates:
        for index, payload in enumerate(build_payloads(prompt, args.aspect, image_part), start=1):
            print(f"尝试模型 {model}（请求方案 {index}）…")
            try:
                response = post_generate(model, api_key, payload)
            except urllib.error.HTTPError as error:
                body = error.read().decode("utf-8", "replace")
                last_error = f"HTTP {error.code}: {body[:400]}"
                print(f"  失败：{last_error}")
                if error.code in (400, 404):
                    continue
                if error.code == 429:
                    print("  触发限流（429），请稍后再试。")
                return 1
            except urllib.error.URLError as error:
                print(f"  网络错误：{error.reason}")
                return 1

            images = extract_images(response)
            if not images:
                print(f"  未返回图片：{describe_failure(response)}")
                continue

            for offset, (mime, encoded) in enumerate(images):
                try:
                    raw = base64.b64decode(encoded)
                except Exception as error:  # noqa: BLE001
                    print(f"  图片数据解码失败：{error}")
                    continue

                if args.out:
                    target = Path(args.out)
                    if not target.is_absolute():
                        target = BASE / target
                    if len(images) > 1:
                        target = target.with_name(f"{target.stem}-{offset + 1}{target.suffix}")
                else:
                    suffix = ".jpg" if "jpeg" in mime else ".png"
                    stamp = time.strftime("%Y%m%d-%H%M%S")
                    target = OUTPUT_DIR / f"image-{stamp}{suffix}"

                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(raw)
                (BASE / "last_output.txt").write_text(str(target), encoding="utf-8")
                try:
                    from gallery import build_gallery, record_prompt

                    record_prompt(target, prompt, model=model, aspect=args.aspect)
                    build_gallery()
                except Exception:  # noqa: BLE001  图库刷新失败不影响出图
                    pass
                print(f"✅ 已保存：{target}（{len(raw) / 1024:.1f} KB，{mime}）", flush=True)
            return 0

    print("所有尝试均失败。最后一次错误：")
    print(last_error or "未知错误")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
