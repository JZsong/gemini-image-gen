"""本地生图控制台：切换供应商/模型、填写提示词出图、随机 COS 抓拍。

用法：
    python panel.py              # 启动并自动打开 http://127.0.0.1:8765
    python panel.py --no-open    # 只启动服务
    python panel.py --port 9000  # 指定起始端口（被占用时自动顺延）

只监听 127.0.0.1，密钥只存在本机 .env，绝不会发给浏览器。
"""
import argparse
import json
import mimetypes
import random
import sys
import threading
import time
import traceback
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import character_search
import gallery as gal
import providers
import random_cosplay as rc

BASE = Path(__file__).resolve().parent
OUTPUT_DIR = BASE / "output"
PANEL_HTML = BASE / "panel.html"
HOST = "127.0.0.1"
DEFAULT_PORT = 8765
SUFFIX_BY_MIME = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}


def _count(value, limit: int = 4) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = 1
    return max(1, min(limit, number))


def compose_prompt(prompt: str, negative: str = "") -> str:
    """把负面词拼成自然语言排除句：Gemini / OpenAI 兼容接口都没有 negative_prompt 参数。"""
    prompt = (prompt or "").strip()
    negative = (negative or "").strip().rstrip("。.;；,，")
    if not negative:
        return prompt
    return prompt + "\nAvoid / strictly exclude: " + negative + "."


def _file_payload(path: Path) -> dict:
    try:
        size = path.stat().st_size
    except OSError:
        size = 0
    return {
        "name": path.name,
        "url": "/out/" + urllib.parse.quote(path.name),
        "size": gal._human_size(size),
    }


def save_image(raw: bytes, mime: str, prefix: str = "image") -> Path:
    suffix = SUFFIX_BY_MIME.get(mime, ".png")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    target = OUTPUT_DIR / f"{prefix}-{stamp}{suffix}"
    index = 2
    while target.exists():
        target = OUTPUT_DIR / f"{prefix}-{stamp}-{index}{suffix}"
        index += 1
    target.write_bytes(raw)
    return target


def build_state() -> dict:
    config = providers.load_config()
    panel_providers = []
    for provider in providers.load_providers():
        info = providers.describe(provider)
        models = info["models"]
        if models and config.get("provider") == info["id"]:
            known = {model.get("id") for model in models}
            if config.get("model") not in known:
                info = dict(info)
                info["fallback_model"] = models[0].get("id", "")
        panel_providers.append(info)

    images = gal.collect_images()
    recent = []
    for path in images[:12]:
        try:
            stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(path.stat().st_mtime))
        except OSError:
            stamp = ""
        item = _file_payload(path)
        item["time"] = stamp
        item["kind"] = gal._kind(path.name)
        recent.append(item)
    return {
        "providers": panel_providers,
        "active": config,
        "recent": recent,
        "image_count": len(images),
        "gallery_url": "/out/gallery.html",
        "negative_default": rc.NEGATIVE_PROMPT,
    }


def handle_select(payload: dict) -> dict:
    provider = providers.get_provider(payload.get("provider") or "")
    models = provider.get("models") or []
    model_id = payload.get("model") or (models[0].get("id") if models else "")
    if models and model_id not in {model.get("id") for model in models}:
        model_id = models[0].get("id", "")
    changes = {"provider": provider.get("id", ""), "model": model_id}
    if payload.get("aspect"):
        changes["aspect"] = payload["aspect"]
    if payload.get("count") is not None:
        changes["count"] = _count(payload.get("count"))
    config = providers.save_config(**changes)
    return {"ok": True, "active": config}


def handle_key(payload: dict) -> dict:
    name = (payload.get("env") or "").strip()
    allowed = {p.get("key_env") for p in providers.load_providers() if p.get("key_env")}
    if name not in allowed:
        raise ValueError(f"不允许写入的变量名：{name}")
    value = (payload.get("value") or "").strip()
    providers.write_env_var(name, value)
    return {"ok": True, "env": name, "has_key": bool(value), "key_hint": providers.mask_key(value)}


def handle_test(payload: dict) -> dict:
    provider = providers.get_provider(payload.get("provider") or "")
    result = providers.test_connection(provider)
    result["provider"] = provider.get("id", "")
    return result


def handle_generate(payload: dict) -> dict:
    provider = providers.get_provider(payload.get("provider") or "")
    model_id = payload.get("model") or providers.active_model(provider)["id"]
    raw_prompt = (payload.get("prompt") or "").strip()
    if not raw_prompt:
        raise ValueError("提示词不能为空")
    prompt = compose_prompt(raw_prompt, payload.get("negative") or "")
    aspect = (payload.get("aspect") or "").strip()
    count = _count(payload.get("count"))
    started = time.time()
    files, errors = [], []
    for _ in range(count):
        try:
            raw, mime = providers.generate(provider, model_id, prompt, aspect)
            target = save_image(raw, mime, "image")
            gal.record_prompt(target, prompt, model=model_id, aspect=aspect)
            files.append(_file_payload(target))
        except Exception as error:  # noqa: BLE001  一张失败不影响下一张
            errors.append(str(error))
    if files:
        gal.build_gallery()
    providers.save_config(provider=provider.get("id", ""), model=model_id, aspect=aspect, count=count)
    return {
        "ok": bool(files),
        "files": files,
        "errors": errors,
        "elapsed": round(time.time() - started, 1),
        "model": model_id,
    }


def handle_cosplay(payload: dict) -> dict:
    provider = providers.get_provider(payload.get("provider") or "")
    model_id = payload.get("model") or providers.active_model(provider)["id"]
    aspect = (payload.get("aspect") or "9:16").strip() or "9:16"
    count = _count(payload.get("count"))
    dry_run = bool(payload.get("dry_run"))
    extra = (payload.get("extra") or "").strip()
    character = (payload.get("character") or "").strip()
    outfit = (payload.get("outfit") or "").strip()
    web_search = payload.get("web_search")
    web_search = True if web_search is None else bool(web_search)
    refresh_search = bool(payload.get("refresh_search"))

    # 角色服饰：手动填的优先；其次按开关联网检索（角色池内的角色直接命中池内描述）；
    # 整批图只查一次，失败也不阻塞出图（desc 为空时 build_prompt 退回通用句）。
    char_info = {
        "name": character, "desc": outfit, "source": "manual", "label": character_search.SOURCE_LABELS["manual"],
        "model": "", "queries": [], "links": [], "warning": "", "cached": False,
    }
    if not character and not outfit:
        char_info["source"] = "pool"
        char_info["label"] = character_search.SOURCE_LABELS["pool"]
    char_desc = outfit
    if character and not outfit:
        if web_search:
            char_info = character_search.lookup_character(character, refresh=refresh_search)
        else:
            char_info = {
                "name": character, "desc": "", "source": "plain",
                "label": character_search.SOURCE_LABELS["plain"], "model": "", "queries": [],
                "links": [], "warning": "已关闭联网检索，使用通用服饰句", "cached": False,
            }
        char_desc = char_info.get("desc") or ""

    rng = random.SystemRandom()
    history = rc.load_history()
    simulate = list(history)
    picks = []
    for _ in range(count):
        combo = rc.pick(simulate, rng)
        simulate.append(combo)
        picks.append(combo)
    items = []
    for combo in picks:
        items.append({
            "char": character or combo["char"],
            "char_desc": rc.character_desc(combo, character, char_desc),
            "scene": combo["scene"],
            "event": combo["event"],
            "comp": combo["comp"],
            "expr": combo["expr"],
            "prompt": rc.build_prompt(combo, extra, character, char_desc),
        })

    if dry_run:
        return {
            "ok": True, "dry_run": True, "items": items, "files": [], "errors": [],
            "character_info": char_info,
        }

    files, errors = [], []
    for combo, item in zip(picks, items):
        try:
            raw, mime = providers.generate(provider, model_id, item["prompt"], aspect)
            target = save_image(raw, mime, "cosplay")
            record = {
                **combo,
                "char": item["char"],
                "char_source": char_info.get("source", ""),
                "char_desc": item["char_desc"],
                "prompt": item["prompt"],
                "file": str(target),
                "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                "provider": provider.get("id", ""),
                "model": model_id,
            }
            history.append(record)
            rc.save_history(history)
            gal.record_prompt(target, item["prompt"], model=model_id, aspect=aspect)
            item["file"] = target.name
            item["url"] = "/out/" + urllib.parse.quote(target.name)
            files.append(_file_payload(target))
        except Exception as error:  # noqa: BLE001  一张失败不影响下一张
            errors.append(f"{item['char']} / {combo['scene']}：{error}")
    if files:
        gal.build_gallery()
    providers.save_config(provider=provider.get("id", ""), model=model_id, aspect=aspect, count=count)
    return {
        "ok": bool(files), "dry_run": False, "items": items, "files": files, "errors": errors,
        "character_info": char_info,
    }


def handle_lookup(payload: dict) -> dict:
    """只查角色官方服饰，不出图：面板的「查询服饰」按钮用它填预览框。"""
    character = (payload.get("character") or "").strip()
    if not character:
        raise ValueError("先在「指定角色」里填角色名，再查询服饰")
    info = character_search.lookup_character(character, refresh=bool(payload.get("refresh")))
    return {"ok": True, "character_info": info}


class PanelHandler(BaseHTTPRequestHandler):
    server_version = "cosplay-panel/1.0"

    def log_message(self, fmt, *args):  # noqa: A003
        try:
            sys.stdout.write("[panel] " + (fmt % args) + "\n")
        except Exception:  # noqa: BLE001  控制台被关掉也不影响请求
            pass

    # ---------- 响应工具 ----------
    def _send_bytes(self, body: bytes, content_type: str, status: int = 200, cache: bool = False):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if not cache:
            self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _send_json(self, data: dict, status: int = 200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._send_bytes(body, "application/json; charset=utf-8", status)

    def _send_file(self, path: Path, content_type: str, cache: bool = False):
        try:
            body = path.read_bytes()
        except OSError:
            self._send_json({"ok": False, "error": "文件不可读"}, status=404)
            return
        self._send_bytes(body, content_type, cache=cache)

    # ---------- GET ----------
    def do_GET(self):  # noqa: N802
        path = urllib.parse.unquote(urllib.parse.urlparse(self.path).path)
        if path in ("/", "/index.html"):
            self._send_file(PANEL_HTML, "text/html; charset=utf-8")
            return
        if path == "/favicon.ico":
            self._send_bytes(b"", "image/x-icon", status=204)
            return
        if path == "/api/state":
            self._send_json(build_state())
            return
        if path.startswith("/out/"):
            self._serve_output(path[len("/out/"):])
            return
        self._send_json({"ok": False, "error": "not found"}, status=404)

    def _serve_output(self, name: str):
        if not name or "/" in name or "\\" in name or name.startswith("."):
            self._send_json({"ok": False, "error": "非法文件名"}, status=400)
            return
        target = (OUTPUT_DIR / name).resolve()
        if target.parent != OUTPUT_DIR.resolve() or not target.is_file():
            self._send_json({"ok": False, "error": "not found"}, status=404)
            return
        content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        self._send_file(target, content_type, cache=not target.name.endswith(".html"))

    # ---------- POST ----------
    def _origin_ok(self) -> bool:
        origin = self.headers.get("Origin")
        if not origin:
            return True
        host = self.headers.get("Host", "")
        return origin in (f"http://{host}", f"https://{host}")

    def _read_payload(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length > 4_000_000:
            self._send_json({"ok": False, "error": "请求体过大"}, status=413)
            return None
        raw = self.rfile.read(length) if length else b""
        try:
            return json.loads(raw or b"{}")
        except ValueError:
            self._send_json({"ok": False, "error": "请求体不是合法 JSON"}, status=400)
            return None

    def do_POST(self):  # noqa: N802
        if not self._origin_ok():
            self._send_json({"ok": False, "error": "跨站请求被拒绝"}, status=403)
            return
        payload = self._read_payload()
        if payload is None:
            return
        path = urllib.parse.urlparse(self.path).path
        try:
            if path == "/api/select":
                result = handle_select(payload)
            elif path == "/api/key":
                result = handle_key(payload)
            elif path == "/api/test":
                result = handle_test(payload)
            elif path == "/api/generate":
                result = handle_generate(payload)
            elif path == "/api/cosplay":
                result = handle_cosplay(payload)
            elif path == "/api/lookup":
                result = handle_lookup(payload)
            elif path == "/api/refresh":
                result = {"ok": True, "count": len(gal.collect_images()), "gallery": gal.build_gallery()}
            else:
                self._send_json({"ok": False, "error": "not found"}, status=404)
                return
        except (providers.ProviderError, ValueError, KeyError, RuntimeError) as error:
            self._send_json({"ok": False, "error": str(error)}, status=400)
            return
        except Exception as error:  # noqa: BLE001
            traceback.print_exc()
            self._send_json({"ok": False, "error": f"{type(error).__name__}: {error}"}, status=500)
            return
        self._send_json(result)


def main() -> int:
    parser = argparse.ArgumentParser(description="本地生图控制台（多供应商切换）")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="起始端口，被占用时自动顺延")
    parser.add_argument("--no-open", action="store_true", help="不自动打开浏览器")
    args = parser.parse_args()

    httpd = None
    port = args.port
    for port in range(args.port, args.port + 20):
        try:
            httpd = ThreadingHTTPServer((HOST, port), PanelHandler)
            break
        except OSError:
            continue
    if httpd is None:
        print(f"错误：端口 {args.port}-{args.port + 19} 都被占用", flush=True)
        return 1

    url = f"http://{HOST}:{port}/"
    print(f"控制台已启动：{url}（Ctrl+C 退出）", flush=True)
    print("请用这个地址访问；直接双击 panel.html 打不到接口，页面会一直显示「加载中」。", flush=True)
    if not args.no_open:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已退出", flush=True)
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
