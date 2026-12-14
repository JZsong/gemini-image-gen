"""角色官方服饰检索：角色池 → 本地缓存 → Gemini + Google 搜索 → 兜底。

生图模型本身没有联网能力，只靠名字很容易把原版服装画成路人便服。
这里先用 Gemini 文本模型 + `google_search` 工具检索该角色的官方默认服饰，
把结果压成一段紧凑的英文视觉描述，再交给任意生图模型（Gemini / OpenAI / 硅基流动 / 智谱）使用。

只依赖 Python 标准库，密钥复用 .env 里的 GEMINI_API_KEY。
"""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

from generate_image import BASE, load_env

CACHE_FILE = BASE / "character_cache.json"
SEARCH_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

# 支持 google_search 工具的文本模型，按顺序尝试；
# 想换模型可以在 .env 里加一行 GEMINI_SEARCH_MODEL=模型名（会排在第一位）。
SEARCH_MODELS = [
    "gemini-3.5-flash",
    "gemini-3-flash-preview",
    "gemini-3.1-flash-lite",
    "gemini-pro-latest",
]

# 结果来源标签（面板与 CLI 共用）
SOURCE_LABELS = {
    "pool": "角色池",
    "cache": "本地缓存",
    "web_search": "联网检索",
    "model_knowledge": "模型知识（本次未触发检索）",
    "fallback": "兜底描述",
    "manual": "手动填写",
    "plain": "未检索",
}

SEARCH_PROMPT = (
    "You are a costume reference researcher for a realistic cosplay photo shoot.\n"
    "Character to look up: {name}\n"
    "Search the web for this character's DEFAULT canonical outfit as officially designed in the original work "
    "(not fan art, not a collaboration or seasonal skin, unless the name itself specifies one variant).\n"
    "Answer with ONE dense English paragraph of at most 120 words. Describe only the visual design, in this order:\n"
    "1) English character name and original work;\n"
    "2) hair: colour, length, styling, hair ornaments, horns or animal ears;\n"
    "3) eye colour;\n"
    "4) outfit: garment types, exact cut and layering, neckline, sleeves, gloves, main and secondary colours "
    "with where each colour sits, patterns, embroidery and trim;\n"
    "5) lower body: skirt, trousers, tights or stockings;\n"
    "6) footwear;\n"
    "7) signature accessories, belt, jewellery, and any weapon or prop worn on the body.\n"
    "Hard rules: costume only — no plot, no personality, no gameplay role, no markdown, no bullet points, "
    "no numbering, no line breaks, no preamble such as 'Here is'. Start directly with the character name."
)

BAD_MARKERS = ("i could not", "i cannot", "i'm unable", "unable to find", "没有找到", "无法确定")


def api_key() -> str:
    env = {**load_env(), **os.environ}
    return (env.get("GEMINI_API_KEY") or "").strip()


def _search_models() -> list:
    preferred = ({**load_env(), **os.environ}.get("GEMINI_SEARCH_MODEL") or "").strip()
    models = [preferred] if preferred else []
    return models + [model for model in SEARCH_MODELS if model != preferred]


def _read_cache() -> dict:
    if not CACHE_FILE.exists():
        return {}
    try:
        data = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001  缓存损坏就当没有
        return {}
    return data if isinstance(data, dict) else {}


def _write_cache(cache: dict) -> None:
    try:
        CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass  # 写不进去也不影响出图


def _cache_key(name: str) -> str:
    return " ".join(name.strip().lower().split())


def _pool_match(name: str, pool: dict) -> str:
    """角色池命中：中文名、英文全名、英文名简写（描述里 " from " 之前的部分）都能匹配。"""
    key = _cache_key(name)
    if not key:
        return ""
    compact = key.replace(" ", "")
    for pool_name, desc in pool.items():
        candidates = {pool_name.strip().lower(), desc.split(" from ")[0].strip().lower()}
        for candidate in candidates:
            if not candidate:
                continue
            flat = candidate.replace(" ", "")
            if key == candidate or compact == flat:
                return desc
            if candidate.startswith(key + " "):
                return desc
            if len(compact) >= 5 and flat.startswith(compact):
                return desc
    return ""


def _post_json(url: str, body: dict, timeout: int):
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read()), ""
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")
        try:
            message = json.loads(detail)["error"]["message"]
        except Exception:  # noqa: BLE001
            message = detail
        return None, f"HTTP {error.code}: {str(message)[:200]}"
    except OSError as error:  # URLError、连接重置、读超时（TimeoutError）都算网络问题
        return None, f"网络错误：{error}"
    except ValueError:
        return None, "返回的不是 JSON"


def _answer_text(data: dict) -> str:
    """取候选结果里的正文，跳过 thought（思考）分段。"""
    pieces = []
    for candidate in data.get("candidates") or []:
        for part in (candidate.get("content") or {}).get("parts") or []:
            if part.get("thought"):
                continue
            text = part.get("text")
            if text:
                pieces.append(text)
    return " ".join(pieces).strip()


def _grounding(data: dict) -> dict:
    meta = {}
    for candidate in data.get("candidates") or []:
        meta = candidate.get("groundingMetadata") or {}
        if meta:
            break
    queries = [q for q in (meta.get("webSearchQueries") or []) if isinstance(q, str)]
    links = []
    for chunk in meta.get("groundingChunks") or []:
        web = chunk.get("web") or {}
        uri = (web.get("uri") or "").strip()
        title = (web.get("title") or "").strip()
        if uri or title:
            links.append({"title": title or uri, "uri": uri})
    return {"queries": queries[:5], "links": links[:5]}


def _clean_desc(text: str) -> str:
    text = " ".join(text.split())
    for prefix in ("Here is ", "Here's ", "Sure, "):
        if text.startswith(prefix):
            text = text[len(prefix):]
    text = text.strip(" \"'`*")
    if len(text) > 1000:
        clipped = text[:1000]
        cut = clipped.rfind(". ")
        if cut > 300:
            text = clipped[: cut + 1]
        else:
            space = clipped.rfind(" ")
            text = clipped[:space] if space > 0 else clipped
    return text.rstrip(" .")


def _usable(text: str) -> bool:
    if len(text) < 40:
        return False
    lowered = text.lower()
    return not any(marker in lowered for marker in BAD_MARKERS)


def _web_lookup(name: str, timeout: int):
    key = api_key()
    if not key:
        return None, "未配置 GEMINI_API_KEY，跳过联网检索"
    errors = []
    for model in _search_models():
        body = {
            "contents": [{"parts": [{"text": SEARCH_PROMPT.format(name=name)}]}],
            "tools": [{"google_search": {}}],
            "generationConfig": {"temperature": 0.2},
        }
        url = SEARCH_URL.format(model=model) + "?key=" + urllib.parse.quote(key)
        data, error = _post_json(url, body, timeout)
        if data is None:
            errors.append(f"{model}: {error}")
            continue
        desc = _clean_desc(_answer_text(data))
        if not _usable(desc):
            errors.append(f"{model}: 没有返回可用的服饰描述")
            continue
        grounding = _grounding(data)
        grounded = bool(grounding["queries"] or grounding["links"])
        return {"desc": desc, "model": model, "grounded": grounded, **grounding}, ""
    return None, "；".join(errors[-2:]) if errors else "联网检索失败"


def lookup_character(name: str, refresh: bool = False, timeout: int = 60, pool: dict = None) -> dict:
    """查角色官方服饰。

    返回 {name, desc, source, label, model, queries, links, warning, cached}：
    - 角色池命中直接返回池内校准好的描述（不联网）；
    - 否则读 character_cache.json；
    - 再否则调用 Gemini + google_search 联网检索并写缓存；
    - 失败时 desc 为空、warning 说明原因，调用方退回通用服饰句。
    """
    name = (name or "").strip()
    if not name:
        return {
            "name": "", "desc": "", "source": "fallback", "label": SOURCE_LABELS["fallback"],
            "model": "", "queries": [], "links": [], "warning": "角色名为空", "cached": False,
        }

    if pool is None:
        from random_cosplay import CHARACTERS as pool  # 延迟导入，避免循环依赖

    builtin = _pool_match(name, pool)
    if builtin:
        return {
            "name": name, "desc": builtin.rstrip(" ."), "source": "pool",
            "label": SOURCE_LABELS["pool"], "model": "", "queries": [], "links": [],
            "warning": "角色池已内置该角色的官方服饰，联网检索已跳过" if refresh else "",
            "cached": False,
        }

    key = _cache_key(name)
    cache = _read_cache()
    hit = cache.get(key)
    if isinstance(hit, dict) and hit.get("desc") and not refresh:
        grounded = bool(hit.get("queries") or hit.get("links"))
        return {
            "name": hit.get("name") or name, "desc": hit["desc"], "source": "cache",
            "label": SOURCE_LABELS["cache"], "model": hit.get("model", ""),
            "grounded": grounded,
            "queries": hit.get("queries") or [], "links": hit.get("links") or [],
            "warning": "", "cached": True,
        }

    found, error = _web_lookup(name, timeout)
    if found:
        cache[key] = {**found, "name": name, "time": time.strftime("%Y-%m-%d %H:%M:%S")}
        _write_cache(cache)
        return {
            "name": name, "desc": found["desc"], "source": "web_search",
            "label": SOURCE_LABELS["web_search"] if found.get("grounded") else SOURCE_LABELS["model_knowledge"],
            "model": found.get("model", ""), "grounded": bool(found.get("grounded")),
            "queries": found.get("queries") or [], "links": found.get("links") or [],
            "warning": "", "cached": False,
        }

    warning = "联网检索失败，已退回通用服饰句"
    if error:
        warning += f"（{error}）"
    return {
        "name": name, "desc": "", "source": "fallback", "label": SOURCE_LABELS["fallback"],
        "model": "", "queries": [], "links": [], "warning": warning, "cached": False,
    }

