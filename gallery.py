"""扫描 output 目录下所有已生成图片，汇总成一个 gallery.html 展示。

用法：
    python gallery.py          # 重新生成图库
    python gallery.py --open   # 生成后顺便在浏览器打开

generate_image.py / random_cosplay.py 保存图片后会自动调用 build_gallery()。
"""
import argparse
import hashlib
import html
import json
import os
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
OUTPUT_DIR = BASE / "output"
HISTORY = BASE / "cosplay_history.json"
PROMPTS = BASE / "prompt_index.json"
GALLERY = OUTPUT_DIR / "gallery.html"
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
KIND_ORDER = ("poster", "cosplay", "image")  # 内容相同时，保留前缀更靠前的那个


def load_history() -> dict:
    """文件名 -> 抽签记录（用于给图补说明）。"""
    if not HISTORY.exists():
        return {}
    try:
        records = json.loads(HISTORY.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}
    table = {}
    for record in records:
        file_name = record.get("file")
        if file_name:
            table[Path(file_name).name] = record
    return table


def load_prompts() -> dict:
    """文件名 -> {prompt, model, aspect, time}。"""
    if not PROMPTS.exists():
        return {}
    try:
        return json.loads(PROMPTS.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def record_prompt(file_path, prompt: str, model: str = "", aspect: str = "") -> None:
    """生图脚本保存图片后调用：把这张图用的提示词记进 prompt_index.json。"""
    table = load_prompts()
    table[Path(file_path).name] = {
        "prompt": prompt,
        "model": model,
        "aspect": aspect,
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    PROMPTS.write_text(json.dumps(table, ensure_ascii=False, indent=1), encoding="utf-8")


def _kind(name: str) -> str:
    stem = Path(name).stem.lower()
    for kind in KIND_ORDER:
        if stem.startswith(kind):
            return kind
    return "other"


def _rank(name: str) -> int:
    kind = _kind(name)
    return KIND_ORDER.index(kind) if kind in KIND_ORDER else len(KIND_ORDER)


def _human_size(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / 1024 / 1024:.1f} MB"
    return f"{size / 1024:.0f} KB"


def collect_images() -> list:
    """扫描 output/ 下所有图片，按内容哈希去重（poster 与 image 同图只留一张），按修改时间倒序。"""
    if not OUTPUT_DIR.is_dir():
        return []
    seen = {}
    for path in OUTPUT_DIR.iterdir():
        if not path.is_file() or path.suffix.lower() not in IMAGE_SUFFIXES:
            continue
        try:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            continue
        old = seen.get(digest)
        if old is None or _rank(path.name) < _rank(old.name):
            seen[digest] = path
    return sorted(seen.values(), key=lambda item: item.stat().st_mtime, reverse=True)


def _caption(path: Path, history: dict) -> tuple:
    record = history.get(path.name)
    if record:
        caption = (
            f"<b>{html.escape(record.get('char', '?'))}</b> · "
            f"{html.escape(record.get('scene', '?'))} · "
            f"{html.escape(record.get('event', '?'))}<br>"
            f"<span class='sub'>{html.escape(record.get('comp', '?'))} / "
            f"{html.escape(record.get('expr', '?'))}</span>"
        )
        return "COS 抓拍", caption
    kind = _kind(path.name)
    if kind == "poster":
        return "海报", (
            "<b>明制皇后海报</b><br>"
            f"<span class='sub'>参考图生图 · {html.escape(path.name)}</span>"
        )
    if kind == "cosplay":
        return "COS 抓拍", (
            f"<b>{html.escape(path.stem)}</b><br><span class='sub'>历史记录缺失</span>"
        )
    return "生成图", f"<b>{html.escape(path.stem)}</b><br><span class='sub'>{html.escape(path.name)}</span>"


def _prompt_block(path: Path, history: dict, prompts: dict) -> str:
    """每张图附一段可展开的提示词（来自 history 或 prompt_index）。"""
    record = history.get(path.name) or {}
    info = prompts.get(path.name) or {}
    text = record.get("prompt") or info.get("prompt") or ""
    if not text:
        return (
            "<details class='prompt'><summary>提示词</summary>"
            "<p class='none'>这张图生成时还没有记录提示词（旧图）。</p></details>"
        )
    tags = []
    if info.get("model"):
        tags.append(html.escape(info["model"]))
    if info.get("aspect"):
        tags.append(html.escape(info["aspect"]))
    if record.get("char"):
        tags.append("随机 COS 模板")
    tag_html = f"<span class='tag'>{' · '.join(tags)}</span>" if tags else ""
    return (
        "<details class='prompt'><summary>提示词" + tag_html + "</summary>"
        "<div class='prompt-body'>"
        "<button class='copy' type='button'>复制</button>"
        f"<pre>{html.escape(text)}</pre>"
        "</div></details>"
    )



STYLE = """
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;padding:0 24px 48px;background:#111;color:#e9e9e9;
font-family:system-ui,'Segoe UI','Microsoft YaHei',sans-serif}
header{position:sticky;top:0;z-index:9;padding:20px 0 14px;display:flex;align-items:baseline;
gap:14px;flex-wrap:wrap;background:linear-gradient(#111 74%,transparent)}
h1{margin:0;font-size:16px;letter-spacing:.12em;font-weight:600}
.count{font-size:12px;color:#777}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:20px;margin-top:6px}
figure{margin:0;position:relative}
.shot{display:block;overflow:hidden;border-radius:4px;background:#1b1b1b}
img{width:100%;display:block;transition:transform .35s ease,opacity .3s ease}
.shot:hover img{transform:scale(1.03);opacity:.88}
.badge{position:absolute;top:8px;left:8px;padding:2px 7px;border-radius:2px;
background:rgba(0,0,0,.6);font-size:10px;letter-spacing:.08em;color:#ffd9c9}
figcaption{margin-top:9px;font-size:12px;line-height:1.55;color:#bdbdbd}
b{color:#e0523f;font-weight:600}
.sub{color:#8a8a8a}
.meta{display:block;margin-top:5px;font-size:11px;color:#666;font-variant-numeric:tabular-nums}
footer{margin-top:36px;font-size:11px;color:#5c5c5c;line-height:1.8}
details.prompt{margin-top:8px;border-top:1px solid #202020;padding-top:7px}
details.prompt summary{cursor:pointer;font-size:11px;color:#7d7d7d;letter-spacing:.06em;list-style:none}
details.prompt summary::-webkit-details-marker{display:none}
details.prompt summary:hover{color:#bbb}
details.prompt summary::before{content:"+ ";color:#555}
details.prompt[open] summary::before{content:"- "}
.tag{margin-left:6px;color:#5f5f5f;font-size:10px}
.prompt-body{position:relative;margin-top:7px}
button.copy{position:absolute;top:6px;right:6px;padding:2px 8px;font-size:10px;color:#bbb;
background:#232323;border:1px solid #333;border-radius:2px;cursor:pointer}
button.copy:hover{color:#fff;border-color:#555}
pre{margin:0;padding:10px 62px 10px 10px;max-height:220px;overflow:auto;background:#181818;
border-radius:3px;font-size:11px;line-height:1.7;color:#9d9d9d;white-space:pre-wrap;
word-break:break-word;font-family:ui-monospace,'Cascadia Mono',Consolas,monospace}
p.none{margin:6px 0 0;font-size:11px;color:#666}
"""


SCRIPT = """
<script>
document.addEventListener('click', function (event) {
  var button = event.target.closest('button.copy');
  if (!button) return;
  var pre = button.parentElement.querySelector('pre');
  function fallback() {
    var range = document.createRange();
    range.selectNodeContents(pre);
    var selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    button.textContent = '已选中';
  }
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(pre.innerText).then(function () {
      button.textContent = '已复制';
      setTimeout(function () { button.textContent = '复制'; }, 1200);
    }, fallback);
  } else {
    fallback();
  }
});
</script>
"""


def build_gallery(auto_refresh: bool = False) -> Path:
    """读取 output/ 里所有图片（含之后新生成的），连同提示词写进 gallery.html。"""
    history = load_history()
    prompts = load_prompts()
    paths = collect_images()
    cards = []
    missing_prompt = 0
    for path in paths:
        badge, caption = _caption(path, history)
        prompt_html = _prompt_block(path, history, prompts)
        if "还没有记录提示词" in prompt_html:
            missing_prompt += 1
        stat = path.stat()
        stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(stat.st_mtime))
        name = html.escape(path.name)
        cards.append(
            "<figure>\n"
            f'  <a class="shot" href="{name}" target="_blank" rel="noopener">'
            f'<img src="{name}" alt="{html.escape(path.stem)}" loading="lazy"></a>\n'
            f'  <span class="badge">{badge}</span>\n'
            f"  <figcaption>{caption}\n"
            f'    <span class="meta">{_human_size(stat.st_size)} · {stamp}</span>\n'
            "  </figcaption>\n"
            f"  {prompt_html}\n"
            "</figure>"
        )
    updated = time.strftime("%Y-%m-%d %H:%M:%S")
    refresh = '<meta http-equiv="refresh" content="6">' if auto_refresh else ""
    live = "<span class='tag'>自动刷新中</span>" if auto_refresh else ""
    footer = (
        "本页由 gallery.py 扫描 output 目录自动生成，点开「提示词」即可查看每张图使用的原始提示词；"
        "内容重复的图片已按哈希去重，点击图片可查看原图。"
    )
    if missing_prompt:
        footer += f" 另有 {missing_prompt} 张旧图生成时未记录提示词。"
    document = (
        '<!DOCTYPE html>\n<html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        + refresh
        + "<title>生成图片汇总</title>\n<style>\n" + STYLE + "</style></head><body>\n"
        "<header><h1>生成图片汇总</h1>"
        f"<span class='count'>共 {len(cards)} 张 · 更新于 {updated}</span>{live}</header>\n"
        '<div class="grid">\n' + "\n".join(cards) + "\n</div>\n"
        f"<footer>{footer}</footer>\n"
        + SCRIPT
        + "</body></html>\n"
    )
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    GALLERY.write_text(document, encoding="utf-8")
    return GALLERY


def _snapshot() -> list:
    if not OUTPUT_DIR.is_dir():
        return []
    return sorted(
        (path.name, path.stat().st_mtime_ns, path.stat().st_size)
        for path in OUTPUT_DIR.iterdir()
        if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="把所有已生成图片（含提示词）汇总成一个 HTML")
    parser.add_argument("--open", action="store_true", help="生成后顺便打开图库")
    parser.add_argument(
        "--watch",
        action="store_true",
        help="常驻监控 output 目录，出现新图就重建，页面每 6 秒自动刷新（Ctrl+C 退出）",
    )
    args = parser.parse_args()
    if args.watch:
        target = build_gallery(auto_refresh=True)
        print(f"图库已生成：{target}（{len(collect_images())} 张），监控中…Ctrl+C 退出")
        if args.open:
            os.startfile(str(target))  # noqa: S606
        last = _snapshot()
        try:
            while True:
                time.sleep(5)
                current = _snapshot()
                if current != last:
                    last = current
                    build_gallery(auto_refresh=True)
                    print(f"检测到目录变化，已刷新：{len(current)} 张")
        except KeyboardInterrupt:
            print("已停止监控")
        return 0
    target = build_gallery()
    print(f"图库已生成：{target}（{len(collect_images())} 张）")
    if args.open:
        os.startfile(str(target))  # noqa: S606
    return 0



if __name__ == "__main__":
    raise SystemExit(main())

