"""Merge official db + translations into per-language website data and database.json.

Output layout (multi-language):
- zh_cn: 根路径不变 — dist/database.json(OWMM URL)+ dist/data/…(中文)
- ja:    dist/data/ja/…(source/ja 翻译缓存;缺失时回退官方原文)
- en:    dist/data/en/…(官方原文,翻译恒为空)
site 静态资源只部署一次到 dist 根。
"""

import argparse
import json
import re
import shutil
from datetime import datetime, timezone
from html import escape as html_escape
from pathlib import Path
from urllib.parse import quote, urlsplit

from translation_store import (
    TRANSLATABLE_FIELDS,
    get_translation,
    lang_file,
    load_json,
    load_translations,
    save_json,
    site_data_dir,
)

SITE_SOURCE = Path("site")
DIST = Path("dist")
LANGS = ["zh_cn", "ja", "en"]  # en 为回退用的官方原文(翻译为空)
SITE_URL = "https://dslsdzc.github.io/ow-mod-db"
MOD_PAGE_DIR = "mod"
OG_DIR = "og"
_SAFE_FILENAME = re.compile(r'[/\\:*?"<>|\s]')  # 文件名不安全字符(含空白)
_CJK = re.compile(r"[一-鿿]")


def translate_mod(mod: dict, translations: dict) -> dict:
    out = dict(mod)
    unique_name = mod.get("uniqueName", "")
    for field in TRANSLATABLE_FIELDS:
        zh = get_translation(translations, unique_name, field)
        if zh:
            out[field] = zh
    return out


def verified_mod_facts(mod: dict, curated: dict) -> dict:
    facts = curated.get(mod.get("uniqueName"), {})
    version = str(mod.get("version") or "").removeprefix("v")
    return facts if version and facts.get("version") == version else {}


def https_url(value: str) -> str:
    try:
        parsed = urlsplit(value)
        return value if parsed.scheme == "https" and parsed.hostname else ""
    except ValueError:
        return ""


def build_all(official: dict, translations: dict, curated: dict | None = None) -> tuple[dict, list[dict]]:
    database_lang = dict(official)
    mods_data = []
    for group in ("releases", "alphaReleases"):
        out_group = []
        for mod in official.get(group, []):
            out_mod = translate_mod(mod, translations)
            out_group.append(out_mod)
            if group == "releases":
                mods_data.append({
                    "uniqueName": out_mod.get("uniqueName", ""),
                    "name": out_mod.get("name", ""),
                    "originalName": mod.get("name", ""),  # 官方英文原名(供搜索,不随译名变)
                    "description": out_mod.get("description", ""),
                    "authorDisplay": out_mod.get("authorDisplay") or out_mod.get("author", ""),
                    "downloadUrl": out_mod.get("downloadUrl", ""),
                    "repo": out_mod.get("repo", ""),
                    "tags": out_mod.get("tags", []),
                    "facts": verified_mod_facts(mod, curated or {}),
                    "slug": out_mod.get("slug", ""),
                    "thumbnail": out_mod.get("thumbnail", {}),
                    "downloadCount": out_mod.get("downloadCount", 0),
                    "installCount": out_mod.get("installCount", 0),
                    "weeklyInstallCount": out_mod.get("weeklyInstallCount", 0),
                    "version": str(out_mod.get("version") or "").removeprefix("v"),
                    "latestReleaseDate": out_mod.get("latestReleaseDate", ""),
                    "firstReleaseDate": out_mod.get("firstReleaseDate", ""),
                    "latestReleaseDescription": out_mod.get("latestReleaseDescription", ""),
                    "readmeDownloadUrl": (out_mod.get("readme") or {}).get("downloadUrl", ""),
                    "parent": out_mod.get("parent", ""),
                    "repoVariations": out_mod.get("repoVariations", []),
                })
        database_lang[group] = out_group
    return database_lang, mods_data


def meta_with_lang(lang: str, mods: list[dict], generated_at: str) -> dict:
    """单语言 mods.json 的 meta;zhDescriptions 统计该语言下含中文的简介数。"""
    return {
        "generatedAt": generated_at,
        "mods": len(mods),
        "zhDescriptions": sum(1 for m in mods if _CJK.search(m.get("description") or "")),
        "lang": lang,
    }


def patches_payload(path: Path, official: dict) -> dict:
    """解析并校验汉化补丁注册表(target -> patch);失败只打印不阻塞,返回 {}。"""
    from patch_registry import patches_to_dict, validate_patches

    if not path.exists():
        return {}
    try:
        patches = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, json.JSONDecodeError) as e:
        print(f"  注册表解析失败(按空表处理): {e}")
        patches = []
    if not isinstance(patches, list):
        print(f"  注册表顶层不是数组(按空表处理): {type(patches).__name__}")
        patches = []
    ids = {m.get("uniqueName", "") for m in official.get("releases", [])}
    for e in validate_patches(patches, ids):
        print(f"  注册表校验: {e}")
    return patches_to_dict(patches)


ROOT = Path(__file__).resolve().parent.parent
OG_FONT = ROOT / "assets" / "NotoSansSC-og.otf"


# ---- 分享卡片图(OG image): 站点品牌视觉, 不含作者缩略图, 与站点同源部署 ----

def _text_units(text: str) -> list[str]:
    """断行单元: 连续 ASCII 视作一个整体词, 其余按字符。"""
    units, buf = [], ""
    for ch in text:
        if ch.isascii() and not ch.isspace():
            buf += ch
        else:
            if buf:
                units.append(buf)
                buf = ""
            units.append(ch)
    if buf:
        units.append(buf)
    return units


def _wrap_units(draw, units: list[str], font, max_width: int) -> list[str]:
    lines, line = [], ""
    for u in units:
        if not line or draw.textlength(line + u, font=font) <= max_width:
            line += u
        else:
            lines.append(line.rstrip())
            line = "" if u.isspace() else u
    if line.strip():
        lines.append(line.rstrip())
    return lines


def _fit_title(draw, text: str, max_width: int = 640, max_lines: int = 3,
               hi: int = 76, lo: int = 36):
    """在宽/行数约束内取最大字号; 超长截断并加省略号。"""
    from PIL import ImageFont
    for size in range(hi, lo - 1, -2):
        font = ImageFont.truetype(str(OG_FONT), size)
        lines = _wrap_units(draw, _text_units(text), font, max_width)
        if len(lines) <= max_lines:
            return font, lines
    font = ImageFont.truetype(str(OG_FONT), lo)
    lines = _wrap_units(draw, _text_units(text), font, max_width)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip() + "…"
    return font, lines


def render_og_card(name: str, author: str, version: str, dst: Path) -> None:
    """渲染 1200x630 分享卡片(深底/橙色星球/轨道, 复刻 favicon 视觉)。"""
    import math

    from PIL import Image, ImageDraw, ImageFont
    W, H = 1200, 630
    accent, inner = (255, 156, 134), (255, 200, 179)
    img = Image.new("RGB", (W, H), (11, 13, 16))
    d = ImageDraw.Draw(img)
    # 右侧星球与轨道
    cx, cy, r = 955, 320, 148
    rot = math.radians(-24)
    orbit = []
    for i in range(0, 361, 2):
        a = math.radians(i)
        ex, ey = 205 * math.cos(a), 76 * math.sin(a)
        orbit.append((ex * math.cos(rot) - ey * math.sin(rot) + cx,
                      ex * math.sin(rot) + ey * math.cos(rot) + cy))
    d.line(orbit + [orbit[0]], fill=accent, width=5, joint="curve")
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=accent)
    d.ellipse((cx - r * 0.62, cy - r * 0.62, cx + r * 0.62, cy + r * 0.62), fill=inner)
    d.ellipse((cx + 196, cy - 152, cx + 228, cy - 120), fill=(120, 170, 255))
    # 品牌行(小星球图标 + 站名)
    d.ellipse((90, 78, 118, 106), fill=accent)
    d.ellipse((94, 82, 114, 102), fill=inner)
    brand = ImageFont.truetype(str(OG_FONT), 32)
    d.text((134, 78), "星际拓荒 MOD 数据库", font=brand, fill=(158, 163, 170))
    # 标题
    font, lines = _fit_title(d, str(name or "").strip())
    y = 208
    for ln in lines:
        d.text((90, y), ln, font=font, fill=(245, 246, 248))
        y += int(font.size * 1.2)
    # 作者 · 版本
    meta = str(author or "").strip()[:46]
    if version:
        meta = (meta + " · v" + str(version)[:12]).lstrip(" ·")
    small = ImageFont.truetype(str(OG_FONT), 32)
    d.text((90, 520), meta, font=small, fill=(140, 146, 153))
    img.save(dst, "WEBP", quality=82, method=6)


def build_og_cards(mods: list[dict], translations: dict, dist: Path,
                   site_url: str = SITE_URL) -> dict[str, str]:
    """生成分享卡片图 dist/og/<uid>.<hash>.webp, 返回 {uniqueName: 绝对URL}。

    文件名带名称/作者/版本/字体哈希；已存在的文件跳过渲染。
    字体缺字时跳过对应卡片，由详情页使用官方缩略图或站点默认图。
    """
    if not OG_FONT.exists():
        print("  分享卡片: 字体子集缺失(assets/NotoSansSC-og.otf),跳过")
        return {}
    import hashlib
    from fontTools.ttLib import TTFont
    font_sig = hashlib.sha256(OG_FONT.read_bytes()).hexdigest()
    with TTFont(OG_FONT, lazy=True) as font:
        cmap = font.getBestCmap() or {}
    out_dir = dist / OG_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    mapping: dict[str, str] = {}
    keep: set[str] = set()
    for mod in mods:
        uid = mod.get("uniqueName") or ""
        if not uid or _SAFE_FILENAME.search(uid):
            continue
        out = translate_mod(mod, translations)
        name = str(out.get("name") or uid)
        author = str(out.get("authorDisplay") or out.get("author") or "")
        version = str(out.get("version") or "").removeprefix("v")
        text = name.strip() + author.strip()[:46] + version[:12]
        missing = {ord(ch) for ch in text if ch not in "\n\r\t" and ord(ch) not in cmap}
        if missing:
            print(f"  分享卡片回退({uid}): " + " ".join(f"U+{cp:04X}" for cp in sorted(missing)))
            continue
        sig = hashlib.sha1(f"{name}|{author}|{version}|{font_sig}".encode("utf-8")).hexdigest()[:8]
        filename = f"{uid}.{sig}.webp"
        keep.add(filename)
        dst = out_dir / filename
        if not dst.exists():
            try:
                render_og_card(name, author, version, dst)
            except Exception as e:  # 单张失败不阻塞构建
                print(f"  分享卡片渲染失败({uid}): {e}")
                continue
        mapping[uid] = f"{site_url}/{OG_DIR}/{quote(uid)}.{sig}.webp"
    for stale in out_dir.glob("*.webp"):  # 清理旧版本卡片
        if stale.name not in keep:
            stale.unlink()
    return mapping


def deploy_site(site_dir: Path, dist_dir: Path) -> None:
    dist_dir.mkdir(parents=True, exist_ok=True)
    for item in site_dir.iterdir():
        target = dist_dir / item.name
        if item.is_dir():
            shutil.copytree(item, target, dirs_exist_ok=True)
        else:
            shutil.copy2(item, target)


# ---- 静态详情页与 SEO 文件(爬虫/社交抓取友好; 页面 JS 加载后接管渲染) ----

_MOD_PAGE_MARKERS = (
    '<meta name="viewport" content="width=device-width, initial-scale=1">',
    "<title>MOD 详情 — 星际拓荒 MOD 数据库</title>",
    "<!-- OG:START -->",
    "<!-- OG:END -->",
    '<main id="detail"></main>',
)


def meta_block(*, title: str, description: str, url: str, image: str, image_alt: str,
               image_size: tuple[int, int] | None = None) -> str:
    """OG/Twitter 卡片与 canonical 的完整元数据块。

    依据 2026 各平台现状: og:* 为主, 显式 twitter:title/description/image(X 的 og 回退不稳);
    image_size 仅在尺寸确知(站点自有的 1200x630 og.png)时声明, 避免错误标注作者缩略图。
    """
    lines = [
        "<!-- OG:START -->",
        '<meta property="og:site_name" content="星际拓荒 MOD 数据库">',
        '<meta property="og:locale" content="zh_CN">',
        f'<meta property="og:title" content="{html_escape(title)}">',
        f'<meta property="og:description" content="{html_escape(description)}">',
        '<meta property="og:type" content="website">',
        f'<meta property="og:url" content="{html_escape(url)}">',
        f'<meta property="og:image" content="{html_escape(image)}">',
    ]
    if image_size:
        lines += [f'<meta property="og:image:width" content="{image_size[0]}">',
                  f'<meta property="og:image:height" content="{image_size[1]}">']
    lines += [
        f'<meta property="og:image:alt" content="{html_escape(image_alt)}">',
        '<meta name="twitter:card" content="summary_large_image">',
        f'<meta name="twitter:title" content="{html_escape(title)}">',
        f'<meta name="twitter:description" content="{html_escape(description)}">',
        f'<meta name="twitter:image" content="{html_escape(image)}">',
        f'<link rel="canonical" href="{html_escape(url)}">',
        "<!-- OG:END -->",
    ]
    return "\n".join(lines)


def mod_jsonld(*, name: str, author: str, version: str, download_url: str,
               page_url: str, image: str) -> str:
    """静态详情页的结构化数据(schema.org SoftwareApplication)。"""
    data: dict = {
        "@context": "https://schema.org",
        "@type": "SoftwareApplication",
        "name": name,
        "applicationCategory": "GameApplication",
        "operatingSystem": "Windows, macOS, Linux",
        "url": page_url,
    }
    if author:
        data["author"] = {"@type": "Organization", "name": author}
    if version:
        data["softwareVersion"] = version
    if download_url:
        data["downloadUrl"] = download_url
    if image:
        data["image"] = image
    text = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return f'<script type="application/ld+json">{text}</script>'


def mod_page_filename(unique_name: str) -> str:
    """uniqueName -> 静态页文件名; 含不安全字符时返回空串(跳过静态页,老式链接仍可用)。"""
    return "" if not unique_name or _SAFE_FILENAME.search(unique_name) else unique_name + ".html"


def add_catalog_fallback(dist: Path, mods: list[dict]) -> None:
    path = dist / "mods.html"
    if not path.exists():
        return
    popular = sorted(mods, key=lambda m: m["installCount"] or m["downloadCount"], reverse=True)
    links = "".join(
        f'<li><a href="mod/{quote(m["uniqueName"], safe="")}.html">{html_escape(m["name"])}</a></li>'
        for m in popular[:12] if mod_page_filename(m["uniqueName"])
    )
    path.write_text(path.read_text(encoding="utf-8").replace(
        "<!-- CATALOG_FALLBACK -->", f'<div class="catalog-fallback"><p data-i18n="mods.staticList">热门模组</p><ul>{links}</ul></div>'),
        encoding="utf-8")



def build_mod_pages(template: str, mods: list[dict], translations: dict, dist: Path,
                    site_url: str = SITE_URL, og_map: dict[str, str] | None = None) -> int:
    """按 mod.html 模板为每个 mod 生成 dist/mod/<uniqueName>.html。

    静态页带定制 title/og/canonical 与一段无 JS 可见的正文; 以 <base href="../">
    让 css/js/data 相对路径继续相对站点根解析。og_map 提供分享卡片图 URL。返回生成页数。
    """
    missing = [m for m in _MOD_PAGE_MARKERS if m not in template]
    if missing:
        raise ValueError(f"mod.html 模板缺少预期标记({len(missing)} 处),静态页生成中止")
    out_dir = dist / MOD_PAGE_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    for stale in out_dir.glob("*.html"):
        stale.unlink()  # 清理已不复存在的 mod 的旧页面(本地增量构建场景)
    count = 0
    for mod in mods:
        filename = mod_page_filename(mod.get("uniqueName") or "")
        if not filename:
            continue
        out = translate_mod(mod, translations)
        name = str(out.get("name") or out.get("uniqueName") or "")
        desc = str(out.get("description") or "").strip()
        author = str(out.get("authorDisplay") or out.get("author") or "")
        version = str(out.get("version") or "").removeprefix("v")
        thumb = (mod.get("thumbnail") or {}).get("main") or ""
        card_url = (og_map or {}).get(mod.get("uniqueName") or "")
        if card_url:
            og_image, image_size, image_alt = card_url, (1200, 630), f"{name} — 星际拓荒 MOD 数据库"
        elif thumb:
            og_image = f"https://ow-mods.github.io/ow-mod-db/thumbnails/{thumb}"
            image_size, image_alt = None, f"{name} 的缩略图"
        else:
            og_image, image_size, image_alt = f"{site_url}/og.png", (1200, 630), "星际拓荒 MOD 数据库"
        page_url = f"{site_url}/{MOD_PAGE_DIR}/{quote(mod.get('uniqueName') or '')}.html"
        title = f"{name} — 星际拓荒 MOD 数据库"
        lead = (desc[:140] + ("…" if len(desc) > 140 else "")) if desc else f"星际拓荒 MOD:{name}"
        meta_line = f"{author} · v{version}" if version else author

        html = template
        html = html.replace(
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n<base href="../">', 1)
        html = html.replace("<title>MOD 详情 — 星际拓荒 MOD 数据库</title>",
                            f"<title>{html_escape(title)}</title>", 1)
        block = meta_block(
            title=title, description=lead, url=page_url, image=og_image,
            image_alt=image_alt, image_size=image_size)
        block += "\n" + mod_jsonld(
            name=name, author=author, version=version,
            download_url=str(out.get("downloadUrl") or ""), page_url=page_url, image=og_image)
        html = re.sub(r"<!-- OG:START -->.*?<!-- OG:END -->",
                      lambda _m, b=block: b, html, count=1, flags=re.S)
        # 静态页之间不预渲染; 预渲染规则由根页面覆盖"列表 -> 详情"主路径
        html = re.sub(r'<script type="speculationrules">.*?</script>\n', "", html, count=1, flags=re.S)
        uid = quote(str(mod.get("uniqueName") or ""), safe="")
        zip_url = https_url(str(out.get("downloadUrl") or ""))
        download = (f'<a class="secondary" href="{html_escape(zip_url)}" data-i18n="detail.downloadZip">下载 ZIP</a>'
                    if zip_url else "")
        dlc_note = ('<p data-i18n="catalog.dlcRequired">需要《眼之回响》DLC</p>'
                    if "requires-dlc" in (mod.get("tags") or []) else "")
        static_body = (
            '<div class="detail">'
            f"<h1>{html_escape(name)}</h1>"
            f'<div class="meta">{html_escape(meta_line)}</div>'
            f"<p>{html_escape(desc)}</p>"
            f'{dlc_note}<div class="buttons"><a href="owmods://install-mod/{uid}" data-i18n="detail.install">一键安装</a>{download}</div>'
            '<a class="link" href="mod-manager.html" data-i18n="catalog.getManager">获取 Mod Manager</a>' 
            '<p><a class="link" href="mods.html">← 返回全部 MOD</a></p>'
            "</div>")
        html = html.replace('<main id="detail"></main>',
                            f'<main id="detail">{static_body}</main>', 1)
        (out_dir / filename).write_text(html, encoding="utf-8")
        count += 1
    return count


def build_seo_files(dist: Path, mods: list[dict], generated_at: str,
                    site_url: str = SITE_URL) -> None:
    """生成 sitemap.xml(主页/列表/活动页 + 全部静态详情页)与 robots.txt。"""
    lastmod = generated_at[:10]
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for rel in ("", "mods.html", "jams.html", "mod-manager.html"):
        loc = f"{site_url}/{rel}" if rel else site_url + "/"
        lines.append(f"  <url><loc>{loc}</loc><lastmod>{lastmod}</lastmod></url>")
    for mod in mods:
        filename = mod_page_filename(mod.get("uniqueName") or "")
        if not filename:
            continue
        uid = quote(mod.get("uniqueName") or "")
        lines.append(f"  <url><loc>{site_url}/{MOD_PAGE_DIR}/{uid}.html</loc>"
                     f"<lastmod>{lastmod}</lastmod></url>")
    lines.append("</urlset>")
    (dist / "sitemap.xml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (dist / "robots.txt").write_text(
        "User-agent: *\nAllow: /\n\nSitemap: " + site_url + "/sitemap.xml\n", encoding="utf-8")


def build_jam_content(lang: str) -> dict:
    """Localize descriptions without duplicating official entries or placements."""
    archive = load_json(lang_file("jam_content", "en"))
    if lang == "en":
        return archive
    localized = load_json(lang_file("jam_content", lang))
    if not archive:
        return localized
    content = {**archive, **localized}
    for key, event in archive.items():
        if not re.fullmatch(r"jam\d+", key):
            continue
        local_event = localized.get(key, {})
        # Early editions keep their localized introductions in the pages section.
        # Do not add English summaries above localized archive text.
        copy = {**event, **local_event} if not localized else {
            "officialUrl": event["officialUrl"], **local_event,
        }
        content[key] = {**copy, "members": event["members"], "results": event["results"]}
    pages = content.get("pages", {})
    for key, event in archive.get("pages", {}).items():
        if "gameResults" in event:
            pages[key] = {**pages.get(key, event), "gameResults": event["gameResults"]}
    content["pages"] = pages
    return content


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate per-language site data and zh database.json")
    parser.add_argument("--lang", default="zh_cn",
                        help="语言目录代码(兼容保留;构建固定输出 zh_cn/ja/en 全部语言目录)")
    parser.add_argument("--official", default="source/official.json")
    parser.add_argument("--licenses", default="source/license_cache.json")
    parser.add_argument("--patches", default="source/translation_patches.json",
                        help="中文汉化补丁注册表(语言无关,各语言目录均写入)")
    parser.add_argument("--site", default=str(SITE_SOURCE))
    parser.add_argument("--dist", default=str(DIST))
    args = parser.parse_args()

    official = load_json(Path(args.official))
    dist = Path(args.dist)
    generated_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    zh_mod_count = 0
    curated = load_json(Path("source/mod_facts.json"))
    zh_catalog = []

    for lang in LANGS:
        translations = {}
        if lang != "en":
            translations = load_translations(lang_file("translations", lang)) \
                if lang_file("translations", lang).exists() else {}
        database_lang, mods_lang = build_all(official, translations, curated)
        if lang == "zh_cn":
            zh_mod_count = len(mods_lang)
            zh_catalog = mods_lang
        data_dir = dist / site_data_dir(lang)
        (data_dir / "releases").mkdir(parents=True, exist_ok=True)
        save_json(data_dir / "mods.json", {"mods": mods_lang, "meta": meta_with_lang(lang, mods_lang, generated_at)})
        if lang == "zh_cn":
            save_json(dist / "database.json", database_lang)  # 保持 OWMM URL(中文版,根路径不变)
        else:
            save_json(data_dir / "database.json", database_lang)  # 各语言自带 OWMM 数据库文件
        # 版本历史: 每 mod 独立小文件,详情页按需加载(各语言缓存各自成目录)
        releases = load_json(lang_file("releases_cache", lang))
        rel_dir = data_dir / "releases"
        for unique_name, entry in releases.items():
            if isinstance(entry, dict) and entry.get("releases"):
                save_json(rel_dir / f"{unique_name}.json", entry)
        # 汉化补丁注册表(target -> patch);校验只打印,不阻塞构建
        save_json(data_dir / "patches.json", patches_payload(Path(args.patches), official))
        # README 缓存与许可信息、Jam 数据(详情页/活动页用;无对应语言文件则为空表)
        readmes = load_json(lang_file("readmes", lang))
        save_json(data_dir / "readmes.json", readmes)
        save_json(data_dir / "licenses.json", load_json(Path(args.licenses)))
        save_json(data_dir / "jams.json", load_json(lang_file("jams", lang)))
        save_json(data_dir / "jam_content.json", build_jam_content(lang))

    deploy_site(Path(args.site), dist)
    add_catalog_fallback(dist, zh_catalog)
    # 静态详情页(SEO/社交抓取; 所有界面语言共享同一页面, JS 按所选语言取数渲染)
    template = (Path(args.site) / "mod.html").read_text(encoding="utf-8")
    zh_path = lang_file("translations", "zh_cn")
    zh_translations = load_translations(zh_path) if zh_path.exists() else {}
    og_map = build_og_cards(official.get("releases", []), zh_translations, dist)
    page_count = build_mod_pages(template, official.get("releases", []), zh_translations, dist,
                                 og_map=og_map)
    build_seo_files(dist, official.get("releases", []), generated_at)
    # 静态资源与数据接口加版本号: 界面不缓存,图片(不在此列)可缓存; 含静态详情页
    stamp = generated_at.replace(":", "").replace("-", "").replace(".", "Z")[:17]
    for html in list(dist.glob("*.html")) + list((dist / "mod").glob("*.html")):
        text = html.read_text(encoding="utf-8")
        # Keep the offline page's full boot sequence in the versioned asset cache.
        for script in ("js/vendor/turbo.es2017-umd.js", "js/i18n.js", "js/app.js"):
            text = text.replace(f'src="{script}"', f'src="{script}?v={stamp}"')
        text = text.replace('href="css/style.css"', f'href="css/style.css?v={stamp}"')
        if 'window.DATA_V' not in text:
            text = text.replace("<head>", f'<head>\n<script>window.DATA_V = "{stamp}";</script>', 1)
        html.write_text(text, encoding="utf-8")
    print(f"已生成 {dist/'database.json'}(zh_cn)与站点数据 {', '.join(site_data_dir(l) for l in LANGS)},"
          f"MOD 数: {zh_mod_count},静态详情页: {page_count},分享卡片: {len(og_map)}")


if __name__ == "__main__":
    main()
