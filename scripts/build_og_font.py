"""生成 OG 分享卡片所需的字体子集(输出到 assets/,提交进仓库,构建零系统依赖)。

字符集 = 全部 mod 标题/作者名 + 品牌与标签文案 + 全 ASCII。
同步任务自动补充源字体支持的字符；源字体无法覆盖的名称由分享图回退处理。
"""

import argparse
import hashlib
import io
import json
from urllib.request import urlopen
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent
SRC = "/usr/share/fonts/noto-cjk/NotoSansCJK-Medium.ttc"
SRC_INDEX = 2  # Noto Sans CJK SC Medium
OUT = ROOT / "assets" / "NotoSansSC-og.otf"

CI_SRC = "https://raw.githubusercontent.com/notofonts/noto-cjk/Sans2.004/Sans/OTF/SimplifiedChinese/NotoSansCJKsc-Medium.otf"
CI_SHA256 = "ca094f6b0001fb048ca39ddd797a0cdb0179e1e55c6561e111c49c3e6a61d7b7"

BRAND_TEXT = ("星际拓荒MOD数据库中文汉化简介一键安装作者版本"
              "·—…,。!?！？()（）：;；/+-")


def brand_chars() -> set[str]:
    return set(BRAND_TEXT) | {chr(i) for i in range(32, 127)}


def collect_chars() -> set[str]:
    chars = brand_chars()
    official = json.loads((ROOT / "source" / "official.json").read_text(encoding="utf-8"))
    zh = json.loads((ROOT / "source" / "zh_cn" / "translations.json").read_text(encoding="utf-8"))
    human = json.loads((ROOT / "source" / "zh_cn" / "human_translations.json").read_text(encoding="utf-8"))
    for mod in official["releases"] + official.get("alphaReleases", []):
        uid = mod.get("uniqueName", "")
        chars |= set(str(mod.get("name") or ""))
        chars |= set(str(mod.get("authorDisplay") or mod.get("author") or ""))
        chars |= set(str((zh.get(uid) or {}).get("name", {}).get("zh") or ""))
        chars |= set(str((human.get(uid) or {}).get("name") or ""))
        chars |= set(str(mod.get("version") or "").removeprefix("v")[:12])
    return chars - set("\n\r\t")


def missing_chars(path: Path, chars: set[str]) -> set[str]:
    if not path.is_file():
        return chars
    with TTFont(path, lazy=True) as font:
        cmap = font.getBestCmap() or {}
        return {ch for ch in chars if ord(ch) not in cmap}


def unsupported_manifest() -> Path:
    return OUT.with_suffix(".unsupported.json")


def known_unsupported() -> set[str]:
    try:
        data = json.loads(unsupported_manifest().read_text(encoding="utf-8"))
        if data.get("source_sha256") == CI_SHA256:
            return {chr(value) for value in data["codepoints"]}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return set()


def save_unsupported(chars: set[str]) -> None:
    path = unsupported_manifest()
    data = json.dumps({"source_sha256": CI_SHA256,
                       "codepoints": sorted(map(ord, chars))}, indent=2) + "\n"
    if not path.exists() or path.read_text(encoding="utf-8") != data:
        tmp = path.with_suffix(".tmp")
        try:
            tmp.write_text(data, encoding="utf-8")
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


def report_missing(label: str, chars: set[str]) -> None:
    if chars:
        print(f"{label}: " + " ".join(f"U+{ord(ch):04X}" for ch in sorted(chars)))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=SRC)
    parser.add_argument("--face-index", type=int, default=None)
    parser.add_argument("--ensure", action="store_true",
                        help="只补缺字；源字体或下载不可用时保留现有字体并回退分享图")
    parser.add_argument("--download-source", action="store_true",
                        help="从固定版本下载并校验 CI 字体，仅在需要生成时使用")
    args = parser.parse_args()
    chars = collect_chars()
    previous_missing = missing_chars(OUT, chars)
    known = known_unsupported() if args.download_source else set()
    if args.ensure and not (previous_missing - known):
        report_missing("源字体不支持，相关卡片将回退", previous_missing)
        print("现有 OG 字体已覆盖全部可用字符")
        return

    try:
        if args.download_source:
            with urlopen(CI_SRC, timeout=45) as response:
                data = response.read(32 * 1024 * 1024 + 1)
            if hashlib.sha256(data).hexdigest() != CI_SHA256:
                raise ValueError("CI 字体 SHA-256 不符")
            font = TTFont(io.BytesIO(data))
        else:
            index = args.face_index
            if index is None:
                index = SRC_INDEX if args.source == SRC else -1
            font = TTFont(args.source, fontNumber=index)

        with font:
            cmap = font.getBestCmap() or {}
            unsupported = {ch for ch in chars if ord(ch) not in cmap}
            report_missing("源字体不支持，相关卡片将回退", unsupported)
            if unsupported & brand_chars():
                raise ValueError("源字体缺少品牌必需字符")
            supported = chars - unsupported
            if not args.ensure or missing_chars(OUT, supported):
                opts = subset.Options()
                subsetter = subset.Subsetter(options=opts)
                subsetter.populate(text="".join(sorted(supported)))
                subsetter.subset(font)
                OUT.parent.mkdir(parents=True, exist_ok=True)
                tmp = OUT.with_suffix(".tmp")
                try:
                    subset.save_font(font, str(tmp), opts)
                    missing = missing_chars(tmp, supported)
                    if missing:
                        raise ValueError("生成的字体未覆盖可用字符")
                    tmp.replace(OUT)
                finally:
                    tmp.unlink(missing_ok=True)
            if args.download_source:
                save_unsupported(unsupported)
    except Exception as error:
        if not args.ensure:
            raise
        # 下载失败或字体无法生成时，保留已校验的旧字体；卡片层决定回退。
        if missing_chars(OUT, brand_chars()):
            raise
        print(f"OG 字体暂未更新: {error}")
        report_missing("暂缺字符，相关卡片将回退", missing_chars(OUT, chars))
        return
    print(f"OG 字体: {OUT.stat().st_size // 1024}KB, {len(supported)} 个可用字符")


if __name__ == "__main__":
    main()
