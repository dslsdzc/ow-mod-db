"""OG 字体基础覆盖、自动补字及源字体缺字回退回归。"""

from scripts.build_og_font import OUT, brand_chars, collect_chars, missing_chars


def test_og_font_subset_exists():
    assert OUT.is_file(), "字体子集缺失: 运行 python scripts/build_og_font.py"


def test_og_font_covers_required_brand_text():
    # 模组标题是开放 Unicode 集合；不能因单张分享图缺字阻断数据库同步。
    assert not missing_chars(OUT, brand_chars())


def test_ensure_rebuilds_only_after_new_human_title_glyph(tmp_path, monkeypatch):
    import json
    import sys

    from fontTools import subset
    from fontTools.ttLib import TTFont
    from scripts import build_og_font as builder

    uid, character = "Fixture.Mod", "末"
    zh = tmp_path / "source" / "zh_cn"
    zh.mkdir(parents=True)
    (zh.parent / "official.json").write_text(
        json.dumps({"releases": [{"uniqueName": uid, "name": "Test", "author": "Test"}]}))
    (zh / "translations.json").write_text("{}")
    human = zh / "human_translations.json"
    human.write_text("{}")
    asset = tmp_path / "out.otf"
    monkeypatch.setattr(builder, "ROOT", tmp_path)
    monkeypatch.setattr(builder, "OUT", asset)
    with TTFont(OUT) as font:
        shrink = subset.Subsetter()
        shrink.populate(text="".join(sorted(collect_chars())))
        shrink.subset(font)
        font.save(asset)
    monkeypatch.setattr(sys, "argv", ["build_og_font.py", "--ensure", "--source", str(OUT)])
    old_mtime = asset.stat().st_mtime_ns
    builder.main()
    assert asset.stat().st_mtime_ns == old_mtime
    human.write_text(json.dumps({uid: {"name": character}}))
    assert missing_chars(asset, collect_chars()) == {character}
    builder.main()
    assert missing_chars(asset, collect_chars()) == set()
    updated = asset.read_bytes()
    mtime = asset.stat().st_mtime_ns
    builder.main()
    assert asset.read_bytes() == updated and asset.stat().st_mtime_ns == mtime

def test_unknown_source_glyph_does_not_fail_or_repeat_download(tmp_path, monkeypatch):
    import hashlib
    import io
    import sys
    from scripts import build_og_font as builder

    glyph = "🚀"
    asset = tmp_path / "out.otf"
    data = OUT.read_bytes()
    asset.write_bytes(data)
    assert missing_chars(asset, {glyph}) == {glyph}
    monkeypatch.setattr(builder, "OUT", asset)
    monkeypatch.setattr(builder, "CI_SHA256", hashlib.sha256(data).hexdigest())
    monkeypatch.setattr(builder, "collect_chars", lambda: brand_chars() | {glyph})
    monkeypatch.setattr(sys, "argv", ["build_og_font.py", "--ensure", "--download-source"])
    calls = []

    def fake_download(*args, **kwargs):
        calls.append(1)
        return io.BytesIO(data)

    monkeypatch.setattr(builder, "urlopen", fake_download)
    builder.main()
    assert builder.known_unsupported() == {glyph}
    assert asset.read_bytes() == data
    builder.main()
    assert calls == [1]


def test_download_failure_preserves_font_for_other_cards(tmp_path, monkeypatch):
    import sys
    from scripts import build_og_font as builder

    asset = tmp_path / "out.otf"
    data = OUT.read_bytes()
    asset.write_bytes(data)
    monkeypatch.setattr(builder, "OUT", asset)
    monkeypatch.setattr(builder, "collect_chars", lambda: brand_chars() | {"🚀"})
    monkeypatch.setattr(sys, "argv", ["build_og_font.py", "--ensure", "--download-source"])

    def fail(*args, **kwargs):
        raise OSError("fixture network failure")

    monkeypatch.setattr(builder, "urlopen", fail)
    builder.main()
    assert asset.read_bytes() == data
    assert not builder.unsupported_manifest().exists()
