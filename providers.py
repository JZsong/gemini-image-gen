"""多供应商生图适配层：读取 providers.json / config.json，统一调用不同厂商。

支持三种协议：
    gemini   Google Generative Language API（原生，宽高比走 imageConfig）
    images   OpenAI 兼容的 /images/generations（OpenAI、硅基流动、智谱等）
    ark      火山引擎方舟 /images/generations（豆包 Seedream：默认关水印、b64_json）

只依赖 Python 标准库。
"""
import base64
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent
OUTPUT_DIR = BASE / "output"
PROVIDERS_FILE = BASE / "providers.json"
CONFIG_FILE = BASE / "config.json"
ENV_FILE = BASE / ".env"

DEFAULT_CONFIG = {
    "provider": "gemini",
    "model": "gemini-3.1-flash-image",
    "aspect": "9:16",
    "count": 1,
}

DEFAULT_ASPECT_SIZES = {
    "1:1": "1024x1024",
    "9:16": "1024x1536",
    "16:9": "1536x1024",
    "3:4": "1024x1536",
    "4:3": "1536x1024",
}

# ---------- 火山引擎方舟（Ark）图片生成 ----------
ARK_DEFAULT_BASE = "https://ark.cn-beijing.volces.com/api/v3"
# 方舟默认会在右下角打「AI 生成」水印，这里默认关掉；
# 返回格式用 b64_json，免去图片 URL 24 小时过期后再下载的问题。
ARK_BODY_DEFAULTS = {"watermark": False, "response_format": "b64_json"}
# 常见错误码 → 中文排错提示（按小写子串匹配）
ARK_ERROR_HINTS = (
    ("modelnotopen", "模型还没开通：去方舟控制台「开通管理」开通该模型后再试"),
    ("invalidendpointormodel", "模型 ID 不存在或已下线：核对 providers.json 里的模型 ID"),
    ("authenticationerror", "ARK_API_KEY 无效或已被停用：去方舟控制台 API Key 管理重新生成"),
    ("accountoverdue", "火山账号欠费或余额不足"),
    ("ratelimitexceeded", "触发方舟限流（IPM/RPM），稍后再试"),
    ("quotaexceeded", "额度不足或触发限额"),
    ("sensitivecontent", "提示词或生成结果触发了方舟内容安全审核，换个描述再试"),
)


def _ark_hint(text: str) -> str:
    lowered = text.lower()
    for keyword, hint in ARK_ERROR_HINTS:
        if keyword in lowered and hint not in text:
            return f"{text}（{hint}）"
    return text


class ProviderError(RuntimeError):
    """调用供应商失败（密钥缺失、接口报错、无图等）。"""


def _read_json(path: Path, fallback):
    if not path.exists():
        return fallback
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return fallback


def load_providers() -> list:
    data = _read_json(PROVIDERS_FILE, {})
    providers = data.get("providers") if isinstance(data, dict) else data
    return providers or []


def save_providers(providers: list) -> None:
    payload = {
        "note": "供应商与模型清单，可自行增删。protocol=gemini（Google 原生）、images（OpenAI 兼容 /images/generations）或 ark（火山引擎方舟 /images/generations）。",
        "providers": providers,
    }
    PROVIDERS_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")


def get_provider(provider_id: str) -> dict:
    for provider in load_providers():
        if provider.get("id") == provider_id:
            return provider
    raise ProviderError(f"未知供应商：{provider_id}")


def load_config() -> dict:
    config = dict(DEFAULT_CONFIG)
    stored = _read_json(CONFIG_FILE, {})
    if isinstance(stored, dict):
        config.update({k: v for k, v in stored.items() if v not in (None, "")})
    return config


def save_config(**changes) -> dict:
    config = load_config()
    config.update({k: v for k, v in changes.items() if k in DEFAULT_CONFIG})
    CONFIG_FILE.write_text(json.dumps(config, ensure_ascii=False, indent=1), encoding="utf-8")
    return config


def read_env_file() -> dict:
    env = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            env[key.strip()] = value.strip()
    return env


def write_env_var(name: str, value: str) -> None:
    """更新 .env 里的单个变量（保留其他行与注释），并立即写入当前进程环境。"""
    lines = []
    found = False
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            key = stripped.split("=", 1)[0].strip() if "=" in stripped and not stripped.startswith("#") else None
            if key == name:
                lines.append(f"{name}={value}")
                found = True
            else:
                lines.append(line)
    if not found:
        lines.append(f"{name}={value}")
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if value:
        os.environ[name] = value
    else:
        os.environ.pop(name, None)


def get_key(provider: dict) -> str:
    name = (provider.get("key_env") or "").strip()
    if not name:
        return (provider.get("api_key") or "").strip()
    if os.environ.get(name, "").strip():
        return os.environ[name].strip()
    return read_env_file().get(name, "").strip()


def mask_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 12:
        return "已保存"
    return f"{key[:6]}…{key[-4:]}"


def _model_cfg(provider: dict, model_id: str) -> dict:
    models = provider.get("models") or []
    for model in models:
        if model.get("id") == model_id:
            return model
    if models:
        return models[0]
    return {"id": model_id}


def active_model(provider: dict, model_id: str = "") -> dict:
    """返回该供应商下可用的模型配置；model_id 不存在时回落到第一个。"""
    cfg = _model_cfg(provider, model_id or "")
    default = cfg.get("id", "")
    if model_id and cfg.get("id") != model_id:
        default = cfg.get("id", model_id)
    return {"id": default, "label": cfg.get("label") or default, "cfg": cfg}


def aspect_size(provider: dict, model_cfg: dict, aspect: str) -> str:
    sizes = {}
    sizes.update(provider.get("aspect_sizes") or DEFAULT_ASPECT_SIZES)
    sizes.update(model_cfg.get("sizes") or {})
    if not aspect:
        return sizes.get("1:1", "")
    return sizes.get(aspect, "")


def describe(provider: dict) -> dict:
    """给前端用的供应商摘要（不含明文密钥）。"""
    key = get_key(provider)
    return {
        "id": provider.get("id", ""),
        "name": provider.get("name") or provider.get("id", ""),
        "protocol": provider.get("protocol", ""),
        "base_url": provider.get("base_url", ""),
        "key_env": provider.get("key_env", ""),
        "docs": provider.get("docs", ""),
        "note": provider.get("note", ""),
        "has_key": bool(key),
        "key_hint": mask_key(key),
        "models": provider.get("models") or [],
    }


def _post_json(url: str, body: dict, headers: dict, timeout: int = 240):
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")
        return None, f"HTTP {error.code}: {detail[:300]}", error.code
    except urllib.error.URLError as error:
        return None, f"网络错误：{error.reason}", 0
    try:
        return json.loads(raw), "", 200
    except ValueError:
        return None, f"返回的不是 JSON：{raw[:200]!r}", 200


def _get_json(url: str, headers: dict, timeout: int = 30):
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read()), ""
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")
        return None, f"HTTP {error.code}: {detail[:200]}"
    except urllib.error.URLError as error:
        return None, f"网络错误：{error.reason}"
    except ValueError:
        return None, "返回的不是 JSON"


def _sniff_mime(raw: bytes, fallback: str = "image/png") -> str:
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return fallback


def _download_image(url: str, timeout: int = 150):
    request = urllib.request.Request(url, headers={"User-Agent": "cosplay-panel/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as error:
        raise ProviderError(f"下载图片失败：HTTP {error.code}") from error
    except urllib.error.URLError as error:
        raise ProviderError(f"下载图片失败：{error.reason}") from error
    if not raw:
        raise ProviderError("下载图片失败：内容为空")
    return raw, _sniff_mime(raw)


def _extract_images_payload(data, timeout: int = 150):
    if isinstance(data, dict):
        error = data.get("error")
        if error:
            text = error if isinstance(error, str) else json.dumps(error, ensure_ascii=False)
            raise ProviderError(f"接口返回错误：{text[:300]}")
        items = data.get("data") or data.get("images") or data.get("output") or []
    else:
        items = data or []
    if isinstance(items, dict):
        items = [items]
    for item in items:
        if isinstance(item, str):
            if item.startswith("http"):
                return _download_image(item, timeout)
            raise ProviderError(f"无法识别的图片字段：{item[:120]}")
        if not isinstance(item, dict):
            continue
        encoded = item.get("b64_json") or item.get("b64") or item.get("base64")
        if encoded:
            raw = base64.b64decode(encoded)
            return raw, _sniff_mime(raw)
        candidate = item.get("url") or item.get("image_url") or item.get("imageUrl")
        if isinstance(candidate, dict):
            candidate = candidate.get("url")
        if candidate:
            return _download_image(candidate, timeout)
    raise ProviderError("响应里没有图片：" + json.dumps(data, ensure_ascii=False)[:300])


def _gemini_generate(provider: dict, model_cfg: dict, prompt: str, aspect: str, key: str, timeout: int = 240):
    import generate_image as gi

    base = (provider.get("base_url") or "https://generativelanguage.googleapis.com").rstrip("/")
    model_id = model_cfg.get("id") or ""
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    errors = []
    for payload in gi.build_payloads(prompt, aspect):
        url = f"{base}/v1beta/models/{model_id}:generateContent?key={urllib.parse.quote(key)}"
        data, error, code = _post_json(url, payload, headers, timeout)
        if data is None:
            errors.append(error)
            if code in (400, 404):
                continue
            raise ProviderError(error)
        images = gi.extract_images(data)
        if images:
            mime, encoded = images[0]
            raw = base64.b64decode(encoded)
            return raw, mime or _sniff_mime(raw)
        errors.append(gi.describe_failure(data))
    raise ProviderError("；".join(errors[-2:]) if errors else "未返回图片")


def _images_generate(provider: dict, model_cfg: dict, prompt: str, aspect: str, key: str, timeout: int = 300):
    base = (provider.get("base_url") or "").rstrip("/")
    if not base:
        raise ProviderError("供应商缺少 base_url")
    url = f"{base}/images/generations"
    body = {"model": model_cfg.get("id") or "", "prompt": prompt}
    size = aspect_size(provider, model_cfg, aspect)
    if size:
        body["size"] = size
    for extra in (provider.get("body_extra") or {}, model_cfg.get("body_extra") or {}):
        body.update(extra)
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"

    data, error, code = _post_json(url, body, headers, timeout)
    if data is None and code in (400, 404, 422):
        trimmed = {k: v for k, v in body.items() if k not in ("response_format", "size", "quality", "style")}
        if trimmed != body:
            data, error, code = _post_json(url, trimmed, headers, timeout)
    if data is None:
        raise ProviderError(error)
    return _extract_images_payload(data, timeout)


def _ark_generate(provider: dict, model_cfg: dict, prompt: str, aspect: str, key: str, timeout: int = 300):
    """火山引擎方舟图片生成：复用 images 协议，注入方舟默认字段（关水印 + b64_json）。"""
    merged = dict(provider)
    if not (merged.get("base_url") or "").strip():
        merged["base_url"] = ARK_DEFAULT_BASE
    extras = dict(ARK_BODY_DEFAULTS)
    extras.update(provider.get("body_extra") or {})
    merged["body_extra"] = extras
    try:
        return _images_generate(merged, model_cfg, prompt, aspect, key, timeout)
    except ProviderError as error:
        raise ProviderError(_ark_hint(str(error))) from error


def generate(provider: dict, model_id: str, prompt: str, aspect: str = "", timeout: int = 300):
    """调用指定供应商出图，返回 (raw_bytes, mime)；失败抛 ProviderError。"""
    protocol = provider.get("protocol")
    key = get_key(provider)
    if not key:
        raise ProviderError(f"还没配置密钥 {provider.get('key_env', '')}，先在面板里保存密钥")
    model = active_model(provider, model_id)
    if protocol == "gemini":
        return _gemini_generate(provider, model["cfg"], prompt, aspect, key, timeout)
    if protocol == "images":
        return _images_generate(provider, model["cfg"], prompt, aspect, key, timeout)
    if protocol == "ark":
        return _ark_generate(provider, model["cfg"], prompt, aspect, key, timeout)
    raise ProviderError(f"不支持的协议：{protocol}")


def list_models(provider: dict) -> dict:
    """远程列出供应商可用模型（需要密钥），也用作“测试连接”。"""
    key = get_key(provider)
    if not key:
        return {"ok": False, "detail": f"未配置密钥 {provider.get('key_env', '')}", "models": []}
    protocol = provider.get("protocol")
    base = (provider.get("base_url") or "").rstrip("/")
    if protocol == "gemini":
        data, error = _get_json(
            f"{base}/v1beta/models?key={urllib.parse.quote(key)}",
            {"Accept": "application/json"},
        )
        if data is None:
            return {"ok": False, "detail": error, "models": []}
        names = [str(m.get("name", "")).split("/")[-1] for m in data.get("models", [])]
        keyword = (provider.get("model_filter") or "image").lower()
        filtered = [name for name in names if keyword in name.lower()]
        return {
            "ok": True,
            "detail": f"密钥可用：共 {len(names)} 个模型，其中 {len(filtered)} 个生图模型",
            "models": filtered[:40],
        }
    if protocol in ("images", "ark"):
        if protocol == "ark" and not base:
            base = ARK_DEFAULT_BASE
        data, error = _get_json(
            f"{base}/models",
            {"Authorization": f"Bearer {key}", "Accept": "application/json"},
        )
        if data is None:
            detail = _ark_hint(error) if protocol == "ark" else f"{error}（该供应商可能不支持列出模型，可先直接生成试试）"
            return {"ok": False, "detail": detail, "models": []}
        items = data.get("data") or data.get("models") or []
        ids = [str(m.get("id", "")) for m in items if isinstance(m, dict) and m.get("id")]
        return {"ok": True, "detail": f"密钥可用：共 {len(ids)} 个模型", "models": ids[:40]}
    return {"ok": False, "detail": f"不支持的协议：{protocol}", "models": []}


def test_connection(provider: dict) -> dict:
    return list_models(provider)
