"""随机 COS 抓拍生成器：角色/场景/事件/构图/表情独立抽样，9:16 竖幅。"""
import argparse
import base64
import json
import random
import time

import character_search
from gallery import build_gallery, record_prompt
from generate_image import (
    BASE,
    OUTPUT_DIR,
    build_payloads,
    describe_failure,
    extract_images,
    load_env,
    post_generate,
)

HISTORY = BASE / "cosplay_history.json"

# 角色：名称 -> 英文造型描述（按官方默认常服校准：发型/发饰、服装剪裁与分层、
# 主副配色、纹样滚边、手套袜靴、标志性配饰都写进去，尽量减少生图模型的自由发挥）
CHARACTERS = {
    "不知火舞": (
        "Mai Shiranui from The King of Fighters: long glossy black hair in a high ponytail tied with a red "
        "ribbon, brown eyes, red sleeveless kunoichi top with a deep V neckline and white trim, matching red "
        "skirt panels over a white sash, red forearm guards, white tabi socks with red strappy sandals"
    ),
    "蒂法": (
        "Tifa Lockhart from Final Fantasy VII: long dark brown hair with a low ponytail and side-swept bangs, "
        "red-brown eyes, white sleeveless crop top with a scoop neckline, black pleated mini skirt held by "
        "suspenders, black fingerless gloves with metal buckles, a red ribbon armband on the left upper arm, "
        "brown mid-calf boots"
    ),
    "2B": (
        "2B from NieR:Automata: short silver-white bob with a black hairband, the black blindfold pushed up "
        "onto her forehead revealing pale eyes, black gothic dress with a white lace collar, white embroidery "
        "and a high thigh slit, black puff-shouldered sleeves with white cuffs, black gloves, black thigh-high "
        "stockings, long black boots"
    ),
    "艾达·王": (
        "Ada Wong from Resident Evil: sleek black shoulder-length bob with a side part, dark eyes, red "
        "qipao-style dress with gold frog buttons, a high side slit and gold embroidery, black fingerless "
        "gloves, a silver bracelet, black high heels"
    ),
    "春丽": (
        "Chun-Li from Street Fighter: dark brown hair in twin ox-horn buns wrapped with white ribbon covers, "
        "brown eyes, blue qipao dress with white trim, gold embroidery and puffed short sleeves, white sash, "
        "bare legs, white boots, spiked bracelets"
    ),
    "雷电将军": (
        "Raiden Shogun from Genshin Impact: long purple hair in a high ponytail bound with a purple and gold "
        "hair ornament, violet eyes with a beauty mark under the left eye, purple kimono-style outfit with a "
        "short pleated skirt, gold and white trim, a dark shoulder guard on the left arm, violet electro "
        "accents, purple-and-white thigh-high boots"
    ),
    "八重神子": (
        "Yae Miko from Genshin Impact: long sakura-pink hair with fox-ear-like tufts on top, purple eyes, "
        "purple and white shrine-maiden kimono with wide detached sleeves, gold ornaments, fox motifs and a "
        "long purple sash, white and purple footwear"
    ),
    "卡芙卡": (
        "Kafka from Honkai: Star Rail: long dark purple hair with layered bangs, violet eyes, black tailored "
        "long coat with a fur collar and purple lining worn over a black top, black shorts, black gloves, "
        "dark sunglasses pushed up on her head, purple accents, black boots"
    ),
    "约尔": (
        "Yor Forger from Spy x Family: long straight black hair, wine-red eyes, black fitted sleeveless dress "
        "with a side slit, a gold rose hair ornament, black gloves, black high heels"
    ),
    "娜美": (
        "Nami from One Piece: long wavy orange hair with side-swept bangs, brown eyes, orange-and-white "
        "horizontally striped short-sleeve top, blue denim jeans with a brown belt, a black tattoo on her left "
        "shoulder, a Log Pose strapped to her left wrist"
    ),
}


SCENES = {
    "深夜便利店": "inside a late-night convenience store, fluorescent white light, crowded shelves and drink fridges",
    "地铁车厢": "in a nearly empty subway train car at night, cold overhead lighting, reflective windows",
    "24小时洗衣房": "in a 24-hour laundromat, row of front-load washing machines humming, mixed neon and fluorescent light",
    "商场电梯": "inside a mall elevator, glossy metal walls, harsh ceiling downlights",
    "网吧包间": "in a cramped internet cafe private booth, RGB keyboard glow, snack wrappers on the desk",
    "自动贩卖机旁": "standing beside a glowing vending machine on a narrow street at night",
    "街头早餐摊": "at a street breakfast stall early in the morning, steam from the griddle, plastic stools",
    "写字楼走廊": "in a quiet office building corridor after hours, motion-sensor lights, glass partitions",
    "出租车后座": "on the back seat of a moving taxi at night, street lights sliding across the window",
    "城市天桥": "on a city pedestrian overpass above traffic, dusk light, wind",
    "地下停车场": "in a dim underground parking garage, concrete columns, sodium lamps",
}

EVENTS = {
    "购买饮料": "pressing the button on a vending machine to buy a drink, can dropping into the slot",
    "赶末班地铁": "hurrying down a station platform to catch the last train, bag swinging",
    "等待电梯": "waiting for the elevator, weight on one leg, glancing at the floor indicator",
    "整理凌乱头发": "tying or smoothing messy hair with both hands, hair tie between the teeth",
    "手机突然响起": "phone suddenly buzzing, glancing down at the bright screen",
    "雨中寻找雨伞": "searching for an umbrella in a sudden rain, one hand over the head",
    "吃泡面": "eating instant noodles with chopsticks, steam rising",
    "取快递": "picking up a cardboard parcel from a locker or counter",
    "坐在台阶上休息": "sitting on concrete steps to rest, elbows on knees",
    "回头发现有人拍照": "turning back mid-step because someone is taking a photo",
}

COMPOSITIONS = {
    "28mm广角贴脸": "28mm ultra-wide lens held close to her face, mild distortion at the frame edges",
    "35mm半身抓拍": "35mm lens, half-body candid shot, shallow depth of field",
    "50mm环境肖像": "50mm lens environmental portrait, subject small against the location",
    "低机位仰拍": "low-angle shot from knee height looking up",
    "隔玻璃拍摄": "shot through a glass pane, faint reflections and smudges on the glass",
    "前景遮挡": "framed behind a foreground obstruction (shelf, pillar or railing) partially blocking the view",
    "动态回头": "mid-motion glance back over the shoulder, slight motion blur",
    "侧面纪实": "documentary side profile, subject unaware of the lens",
}

EXPRESSIONS = {
    "困倦": "sleepy, heavy eyelids, tiny yawn",
    "冷淡": "cold and detached, flat gaze",
    "惊讶": "caught off guard, eyes wide",
    "调皮": "playful, one eyebrow raised, crooked smile",
    "羞涩": "shy, eyes lowered, faint blush",
    "嫌弃": "mildly disgusted, nose wrinkled",
    "偷笑": "suppressed giggle, hand near the mouth",
    "漫不经心": "absent-minded, staring past the camera",
    "若有所思": "pensive, eyes drifting to one side",
}

# 面部前提：固定写进每张随机 COS 图的提示词（CLI 与面板共用 build_prompt）。
# 五官/妆容/皮肤按此描述；任何性化只停留在服装层面，与五官无关。
FACE_PREMISE = (
    "exceptionally beautiful, youthful 23-year-old looks, refined and well-proportioned facial "
    "features, tasteful natural makeup, smooth flawless skin with an even healthy complexion; "
    "the delicate features stay clear and photogenic even in candid mid-action expressions"
)

# 人物/身材前提：同样对每张图生效。所有曲线只通过服装呈现，始终保持着装、无露骨内容。
BODY_PREMISE = (
    "well-proportioned and realistic, a full bust with natural weight and softness "
    "(visually about an E cup), slim waist, smooth full hips and thighs, "
    "an overall soft natural hourglass silhouette"
)

# 负面提示词：Gemini 与 OpenAI 兼容协议都没有独立的 negative_prompt 参数，
# 所以统一以自然语言排除句拼在提示词末尾，默认对每张随机 COS 图生效。
NEGATIVE_PROMPT = (
    "text, typography, logos, watermarks, excessive HDR, CGI or 3D render look, "
    "illustration or anime style, plastic or waxy skin, heavy airbrushing or over-smoothing, "
    "unnatural oily shine, flat even specular reflections, artificial studio face lighting, "
    "over-sharpening, unnatural oversaturation, excessive lens flare, "
    "inaccurate human anatomy, unnatural or deformed fingers, distorted or warped clothing"
)

# 服饰偏差单列一段：原版服装被改色、少件、混搭或换成路人便服同样算失败。
COSTUME_NEGATIVE = (
    "generic or improvised costume, altered colour scheme, missing signature accessories, simplified or merged "
    "costume pieces, modern everyday clothes instead of the canonical outfit, fan-art redesign, "
    "wrong hair colour, wrong hairstyle"
)

NEGATIVE_LINE = (
    "Avoid / strictly exclude: " + NEGATIVE_PROMPT + "; costume drift is just as unacceptable: "
    + COSTUME_NEGATIVE + "."
)

# 服饰前提：排在 Character 行之后、Face/Figure 之前，让“还原原作服装”优先级高于姿势与场景。
COSTUME_PREMISE = (
    "recreate this character's canonical official outfit exactly as designed in the original work - the same "
    "garment types, the same cut, layering and neckline, the same main and secondary colour placement, the "
    "same patterns, embroidery and trim, the same hair ornaments, gloves, stockings and shoes, and every "
    "signature accessory named above. Render the stylized design as real wearable fabric, stitching, metal "
    "hardware and a properly styled wig, but never recolour it, simplify it, merge pieces, drop parts or "
    "swap in ordinary city clothes; every named element must stay clearly visible and recognizable in the photo"
)

TEMPLATE = (
    "Vertical 9:16 candid smartphone photograph, iPhone snapshot, realistic cosplay photography "
    "of a stunning 23-year-old East Asian woman.\n"
    "Character: {char}.\n"
    "Costume (outranks styling and pose): " + COSTUME_PREMISE + ".\n"
    "Face (applies to every image): " + FACE_PREMISE + "; the face stays elegant, natural and "
    "non-sexualized, any sexualization is limited to the character's clothing and never involves "
    "her facial features.\n"
    "Figure (applies to every image): " + BODY_PREMISE + "; her figure is conveyed through the "
    "costume, fully clothed, no nudity, no see-through fabric, no explicit content.\n"
    "Location: {scene}, ordinary modern urban life, nobody posing for a photoshoot.\n"
    "Action: {event}.\n"
    "Camera: {comp}. Handheld, imperfect framing, slightly crooked horizon.\n"
    "Expression: {expr}.\n"
    "Look: realistic skin with a smooth flawless finish, natural mixed city light "
    "(fluorescent, neon, street lamp, screen glow), gentle motion blur, subtle sensor noise and film grain, "
    "dense believable background detail, objects near the frame edges slightly out of focus.\n"
    "The absurd yet believable contrast between a famous fictional character wearing her exact canonical "
    "costume and plain everyday city life is the whole point; fully clothed and tasteful.\n"
    "No studio lighting, no fashion pose, no other person staring into the lens.\n"
    + NEGATIVE_LINE
)


def load_history() -> list:
    if HISTORY.exists():
        try:
            return json.loads(HISTORY.read_text(encoding="utf-8"))
        except Exception:
            return []
    return []


def save_history(records: list) -> None:
    HISTORY.write_text(json.dumps(records, ensure_ascii=False, indent=1), encoding="utf-8")


def pick(history: list, rng) -> dict:
    """抽一组组合：不与历史重复，且尽量避开上一张的角色/场景。"""
    used = {(h["char"], h["scene"], h["event"], h["comp"], h["expr"]) for h in history}
    last = history[-1] if history else {}
    for _ in range(500):
        combo = {
            "char": rng.choice(list(CHARACTERS)),
            "scene": rng.choice(list(SCENES)),
            "event": rng.choice(list(EVENTS)),
            "comp": rng.choice(list(COMPOSITIONS)),
            "expr": rng.choice(list(EXPRESSIONS)),
        }
        key = (combo["char"], combo["scene"], combo["event"], combo["comp"], combo["expr"])
        if key in used:
            continue
        if last and (combo["char"] == last.get("char") or combo["scene"] == last.get("scene")):
            continue
        return combo
    raise RuntimeError("组合池已耗尽，请清理 cosplay_history.json")


def character_desc(combo: dict, character: str = "", char_desc: str = "") -> str:
    """角色行：优先用传入的服饰描述（联网检索 / 手动填写），其次角色池，最后退回通用句。"""
    desc = (char_desc or "").strip().rstrip(" .")
    if desc:
        return desc
    custom = (character or "").strip()
    if custom:
        return f"{custom} (the exact character from their original work)"
    return CHARACTERS[combo["char"]].rstrip(" .")


def build_prompt(combo: dict, extra: str = "", character: str = "", char_desc: str = "") -> str:
    prompt = TEMPLATE.format(
        char=character_desc(combo, character, char_desc),
        scene=SCENES[combo["scene"]],
        event=EVENTS[combo["event"]],
        comp=COMPOSITIONS[combo["comp"]],
        expr=EXPRESSIONS[combo["expr"]],
    )
    if extra:
        prompt += "\n" + extra.strip()
    return prompt


def generate(prompt: str, api_key: str, model: str, aspect: str):
    last_error = None
    for index, payload in enumerate(build_payloads(prompt, aspect), start=1):
        try:
            response = post_generate(model, api_key, payload)
        except Exception as error:  # noqa: BLE001
            last_error = str(error)[:300]
            print(f"  请求方案 {index} 失败：{last_error}")
            continue
        images = extract_images(response)
        if not images:
            last_error = describe_failure(response)
            print(f"  请求方案 {index} 无图：{last_error}")
            continue
        mime, encoded = images[0]
        raw = base64.b64decode(encoded)
        suffix = ".jpg" if "jpeg" in mime else ".png"
        stamp = time.strftime("%Y%m%d-%H%M%S")
        target = OUTPUT_DIR / f"cosplay-{stamp}{suffix}"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        (BASE / "last_output.txt").write_text(str(target), encoding="utf-8")
        try:
            print(f"✅ 已保存：{target}（{len(raw) / 1024:.1f} KB）", flush=True)
        except Exception:  # noqa: BLE001  控制台被关掉也不影响后续记录
            pass
        return target
    print(f"全部失败：{last_error}")
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="随机 COS 抓拍生成器")
    parser.add_argument("--count", type=int, default=1, help="连续生成张数（每张独立随机）")
    parser.add_argument("--model", default="gemini-3.1-flash-image", help="模型名")
    parser.add_argument("--aspect", default="9:16", help="宽高比")
    parser.add_argument("--seed", type=int, default=0, help="固定随机种子（可复现）")
    parser.add_argument("--dry-run", action="store_true", help="只打印抽签结果，不调用 API")
    parser.add_argument("--gallery-only", action="store_true", help="只刷新 HTML 图库，不生成图片")
    parser.add_argument("--extra", default="", help="附加提示词")
    parser.add_argument("--character", default="", help="指定 COS 角色，不受角色池限制（如：甘雨）")
    parser.add_argument("--no-search", action="store_true", help="指定角色时不联网检索官方服饰，直接用通用描述")
    parser.add_argument(
        "--refresh-character",
        action="store_true",
        help="忽略 character_cache.json，重新联网检索该角色的官方服饰",
    )
    args = parser.parse_args()

    if args.gallery_only:
        print(f"图库已刷新：{build_gallery()}")
        return 0

    env = load_env()
    api_key = env.get("GEMINI_API_KEY", "")
    if not api_key and not args.dry_run:
        print("错误：.env 中缺少 GEMINI_API_KEY")
        return 1

    rng = random.Random(args.seed) if args.seed else random.SystemRandom()
    history = load_history()

    custom = (args.character or "").strip()
    char_info = {"desc": "", "source": "plain", "label": character_search.SOURCE_LABELS["plain"],
                 "model": "", "queries": [], "links": [], "warning": ""}
    if custom and not args.no_search:
        char_info = character_search.lookup_character(custom, refresh=args.refresh_character)
        print(f"服饰来源：{char_info.get('label') or char_info.get('source')}")
        if char_info.get("warning"):
            print(f"  提示：{char_info['warning']}")
        if char_info.get("desc"):
            print(f"  服饰描述：{char_info['desc']}")
        for link in (char_info.get("links") or [])[:3]:
            if link.get("uri"):
                print(f"  参考：{link.get('title') or ''} {link['uri']}")
    char_desc = char_info.get("desc") or ""

    for i in range(args.count):
        combo = pick(history, rng)
        label = custom or combo["char"]
        print(
            f"[{i + 1}/{args.count}] 角色={label} 场景={combo['scene']} "
            f"事件={combo['event']} 构图={combo['comp']} 表情={combo['expr']}"
        )
        prompt = build_prompt(combo, args.extra, custom, char_desc)
        if args.dry_run:
            continue
        target = generate(prompt, api_key, args.model, args.aspect)
        history.append(
            {
                **combo,
                "char": label,
                "char_source": char_info.get("source", ""),
                "char_desc": char_desc,
                "prompt": prompt,
                "file": str(target) if target else "",
                "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            }
        )
        save_history(history)
        if target:
            record_prompt(target, prompt, model=args.model, aspect=args.aspect)
        build_gallery()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

