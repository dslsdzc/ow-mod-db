"""关键路径端到端测试: 首页渲染 / 英文原名搜索 / 详情页导航 / SEO 标签 / SW 缓存与离线兜底。"""

import json
import re
from pathlib import Path
import pytest

DIST = Path(__file__).resolve().parents[1] / "dist"
ANDROID_MOBILE_UA = ("Mozilla/5.0 (Linux; Android 16; K) AppleWebKit/537.36 (KHTML, like Gecko) "
                     "Chrome/145.0.0.0 Mobile Safari/537.36")


def _mods():
    return json.loads((DIST / "data" / "mods.json").read_text(encoding="utf-8"))["mods"]


def _mod_with_translated_name():
    return next(m for m in _mods() if m.get("originalName") and m["originalName"] != m["name"])


def test_home_renders_featured(page, site_server):
    page.goto(site_server + "/index.html")
    page.wait_for_selector("#featured .mod-card")
    assert page.locator("#featured .mod-card").count() == 9  # 三栏 x 3


def test_search_matches_english_original_name(page, site_server):
    mod = _mod_with_translated_name()
    page.goto(site_server + "/mods.html")
    page.wait_for_selector(".mod-card")
    page.fill("#search", mod["originalName"])
    page.wait_for_timeout(500)  # 防抖 120ms + 渲染
    names = page.locator(".mod-card h3").all_text_contents()
    assert mod["name"] in names


def test_card_click_opens_static_detail_page(page, site_server):
    page.goto(site_server + "/mods.html")
    page.wait_for_selector(".mod-card")
    link = page.locator(".mod-card").first
    href = link.get_attribute("href") or ""
    assert href.startswith("mod/") and href.endswith(".html")  # 指向静态详情页
    link.click()
    page.wait_for_selector("#detail h1")
    assert "/mod/" in page.url and page.url.endswith(".html")
    assert "星际拓荒 MOD 数据库" in page.title()


def test_static_detail_page_seo_tags(page, site_server):
    page.goto(site_server + "/mod/xen.NewHorizons.html")
    canonical = page.locator('link[rel="canonical"]').get_attribute("href") or ""
    assert canonical.endswith("/mod/xen.NewHorizons.html")
    og_title = page.locator('meta[property="og:title"]').get_attribute("content") or ""
    assert "新地平线" in og_title
    og_image = page.locator('meta[property="og:image"]').get_attribute("content") or ""
    assert "/og/xen.NewHorizons." in og_image and og_image.endswith(".webp")  # 品牌分享卡片
    fname = og_image.rsplit("/", 1)[1]
    assert page.request.get(site_server + "/og/" + fname).ok                  # 卡片图在构建产物中
    page.wait_for_selector("#detail h1")
    assert page.locator("#share-btn").count() == 1  # 分享按钮渲染


def test_service_worker_registers_and_caches(page, site_server):
    page.goto(site_server + "/mods.html")
    page.wait_for_function("!!navigator.serviceWorker.controller", timeout=20000)
    buckets = page.evaluate("caches.keys()")
    assert any(b.startswith("ow-") for b in buckets)


def test_offline_fallback_after_visit(page, site_server):
    page.goto(site_server + "/mods.html")
    page.wait_for_function("!!navigator.serviceWorker.controller", timeout=20000)
    page.reload()                   # 第二次导航经过 SW, 写入页面缓存(首次导航发生在 SW 接管前)
    page.wait_for_selector(".mod-card")
    page.wait_for_timeout(500)      # 让页面资源写入缓存
    page.context.set_offline(True)
    try:
        page.goto(site_server + "/mods.html")
        page.wait_for_selector(".mod-card", timeout=10000)
    finally:
        page.context.set_offline(False)


def test_ja_mode_has_no_chinese_ui_leaks(page, site_server):
    """日语界面上不应残留未 i18n 的中文界面文案(运行时全面扫描)。"""
    page.context.add_init_script("localStorage.setItem('ui-lang','ja')")
    leaks = ["目前共有", "交流与反馈", "成为汉化贡献者", "返回列表", "源代码仓库", "一键安装",
             "下载 zip", "版本历史", "讨论区", "最新版本更新说明", "附属与变体",
             "没有匹配的 MOD", "页面不存在", "加载失败",
             "jams.title", "jams.works", "jams.placeholder", "manager.title"]
    for path in ("/index.html", "/mods.html", "/mod-manager.html", "/404.html",
                 "/jams.html", "/mod/xen.NewHorizons.html"):
        page.goto(site_server + path)
        page.wait_for_timeout(700)
        body = page.locator("body").inner_text()
        for w in leaks:
            assert w not in body, f"{path} 出现中文界面残留: {w}"


def test_detail_trend_falls_back_without_official_api(mocked_page, site_server):
    """官方统计 API 不可达时, 趋势区块优雅降级为提示+外链(不报错)。"""
    page = mocked_page
    page.route(re.compile(r"outerwildsmods\.com"), lambda route: route.abort())
    page.goto(site_server + "/mod/xen.NewHorizons.html")
    page.wait_for_selector("#detail h1")
    page.locator("#trend-section").scroll_into_view_if_needed()
    page.wait_for_timeout(1000)
    text = page.locator("#trend-chart").inner_text()
    assert "趋势" in text                                   # zh 降级文案
    assert page.locator("#trend-section a.link").count() == 1  # 官方站查看链接


def test_detail_trend_shows_no_data_state(mocked_page, site_server):
    """官方统计返回空数组(新 MOD)时显示"暂无趋势数据"而不是"无法获取"。"""
    page = mocked_page
    page.route(re.compile(r"outerwildsmods\.com"), lambda route: route.fulfill(
        status=200, content_type="application/json", body="[]"))
    page.goto(site_server + "/mod/Hamstry.TheLongerTheyLoad.html")
    page.wait_for_selector("#detail h1")
    page.locator("#trend-section").scroll_into_view_if_needed()
    page.wait_for_timeout(1000)
    text = page.locator("#trend-chart").inner_text()
    assert "暂无趋势数据" in text
    assert "无法获取" not in text


def test_detail_readme_toggle_between_translation_and_original(mocked_page, site_server):
    """README 译文/原文切换: 点"查看英文原文"后必须仍有"回到译文"按钮(防回归)。"""
    page = mocked_page
    page.route(re.compile(r"raw\.githubusercontent\.com"), lambda route: route.fulfill(
        status=200, content_type="text/plain", body="# Hello Original"))
    page.goto(site_server + "/mod/xen.NewHorizons.html")
    page.wait_for_selector("#detail h1")
    page.locator("#readme-section").scroll_into_view_if_needed()
    page.get_by_role("button", name=re.compile("查看英文原文")).wait_for(timeout=10000)   # 预翻译路径的按钮
    page.get_by_role("button", name=re.compile("查看英文原文")).click()
    page.wait_for_timeout(600)
    back = page.get_by_role("button", name=re.compile("回到中文译文"))
    assert back.is_visible()                       # bug 场景: 此按钮曾被销毁
    assert "Hello Original" in page.locator("#readme-content").inner_text()
    back.click()
    page.wait_for_timeout(300)
    assert "Hello Original" not in page.locator("#readme-content").inner_text()


def _install_ms_mock(page, text="测试译文", counter=None):
    """拦截微软 Edge 翻译端点, 按请求条数回等长译文(离线确定性测试)。

    counter: 传入 list 时, 每次请求追加 URL(用于断言"不该发请求"的场景)。
    """
    import json as _json

    def handler(route):
        if counter is not None:
            counter.append(route.request.url)
        texts = _json.loads(route.request.post_data or "[]")
        body = _json.dumps([{"translations": [{"text": text}]} for _ in texts],
                           ensure_ascii=False)
        route.fulfill(status=200, content_type="application/json", body=body)

    page.route(re.compile(r"edge\.microsoft\.com"), handler)


def test_readme_ms_translate_button_toggles_between_translation_and_original(mocked_page, site_server):
    """README 翻译按钮: 翻译完成后应变为"查看英文原文", 再点切回原文(而非重复翻译)。"""
    page = mocked_page
    _install_ms_mock(page)
    page.route(re.compile(r"raw\.githubusercontent\.com"), lambda route: route.fulfill(
        status=200, content_type="text/plain", body="# Original README\n\nA sample paragraph."))
    page.goto(site_server + "/mod/Tlya.OnlyTH.html")
    page.wait_for_selector("#detail h1")
    page.locator("#readme-section").scroll_into_view_if_needed()
    ms_btn = page.locator("#readme-actions button", has_text="翻译")
    ms_btn.wait_for(timeout=10000)
    assert ms_btn.inner_text().strip() == "翻译"                 # 按钮文案仅"翻译"两字
    ms_btn.click()
    back = page.locator("#readme-actions button", has_text="查看英文原文")
    back.wait_for(timeout=15000)                                 # 翻译后按钮切换为"查看英文原文"
    back.click()
    page.locator("#readme-actions button", has_text="翻译").wait_for(timeout=5000)
    assert "测试译文" not in page.locator("#readme-content").inner_text()


def test_releases_translate_all_bulk_translates_and_hides(mocked_page, site_server):
    """版本历史"全部翻译": 一键翻译所有待翻版本, 完成后按钮隐藏、各版本可切回原文。"""
    page = mocked_page
    _install_ms_mock(page)
    page.goto(site_server + "/mod/Tlya.OnlyTH.html")
    page.wait_for_selector("#detail h1")
    page.locator("#releases-section").scroll_into_view_if_needed()
    all_btn = page.locator("#releases-translate-all")
    all_btn.wait_for(state="visible", timeout=10000)
    assert page.locator("#releases-section .rel-tr").first.inner_text().strip() == "翻译"
    all_btn.click()
    all_btn.wait_for(state="hidden", timeout=15000)              # 全部翻完 → 按钮隐藏
    assert "测试译文" in page.locator("#releases-section .rel-body").first.inner_text()
    for btn in page.locator("#releases-section .rel-tr").all():
        assert btn.inner_text().strip() == "原文"                # 各版本按钮切为"原文"


def test_seo_files_served(page, site_server):
    sitemap = page.request.get(site_server + "/sitemap.xml")
    assert sitemap.ok and "urlset" in sitemap.text()
    robots = page.request.get(site_server + "/robots.txt")
    assert robots.ok and "Sitemap:" in robots.text()


def test_list_search_filter_empty_and_clear(page, site_server):
    """列表页搜索闭环: 中文词过滤→无结果空状态→清空恢复全量。"""
    page.goto(site_server + "/mods.html")
    page.wait_for_selector(".mod-card")
    n0 = page.locator(".mod-card").count()
    assert n0 > 50
    page.fill("#search", "新视野")
    page.wait_for_timeout(700)
    n1 = page.locator(".mod-card").count()
    assert 0 < n1 < n0 and "新视野" in page.locator(".mod-card").first.inner_text()
    page.fill("#search", "zzzqqq不存在")
    page.wait_for_timeout(700)
    assert page.locator(".mod-card").count() == 0
    assert "没有匹配" in page.locator("main").inner_text()
    page.fill("#search", "")
    page.wait_for_timeout(700)
    assert page.locator(".mod-card").count() == n0


def test_list_sort_switches_reorder(page, site_server):
    """排序四选项逐一切换: 卡片数不变, 不同排序给出不同首卡(排序真实生效)。"""
    page.goto(site_server + "/mods.html")
    page.wait_for_selector(".mod-card")
    n0 = page.locator(".mod-card").count()
    firsts = set()
    for value in ("newest", "updated", "name", "installs"):
        page.select_option("#sort", value)
        page.wait_for_timeout(400)
        assert page.locator(".mod-card").count() == n0
        firsts.add(page.locator(".mod-card h3").first.inner_text())
    assert len(firsts) >= 3


def test_list_tag_chip_toggle(page, site_server):
    """标签筛选: 点击筛选→再点取消→计数恢复。"""
    page.goto(site_server + "/mods.html")
    page.wait_for_selector(".mod-card")
    n0 = page.locator(".mod-card").count()
    page.click("#tag-chips .chip[data-tag='gameplay']")
    page.wait_for_timeout(500)
    ng = page.locator(".mod-card").count()
    assert 0 < ng < n0
    assert page.locator("#tag-chips .chip.active").inner_text().strip() == "玩法"
    page.click("#tag-chips .chip[data-tag='gameplay']")
    page.wait_for_timeout(500)
    assert page.locator(".mod-card").count() == n0


def test_lang_switch_roundtrip(page, site_server):
    """界面语言切换 zh→ja→zh 往返(切换器 reload 后文案正确)。"""
    page.goto(site_server + "/mods.html")
    page.wait_for_selector(".mod-card")
    vals = page.locator(".lang-switch option").evaluate_all("o => o.map(x => x.value)")
    ja = [v for v in vals if v != "zh-CN"][0]
    page.select_option(".lang-switch", ja)
    page.wait_for_selector(".mod-card")
    page.wait_for_timeout(300)
    assert page.locator("main h1").inner_text() == "すべてのMOD"
    page.select_option(".lang-switch", "zh-CN")
    page.wait_for_selector(".mod-card")
    page.wait_for_timeout(300)
    assert page.locator("main h1").inner_text() == "全部 MOD"


def test_releases_zh_toggle_roundtrip(mocked_page, site_server):
    """版本历史按钮状态机闭环:
    有预翻译版本 原文↔译文 往返全程 0 次机翻请求;
    无预翻译版本 机翻 1 次后, 往返复用缓存不重复请求(回归: 曾误走机翻)。"""
    page = mocked_page
    import json as _json

    rels = {"releases": [
        {"tag": "1.0.0", "name": "1.0.0", "date": "2026-01-01",
         "body": "Fixed stuff", "bodyZh": "修复了东西"},
        {"tag": "0.9.0", "name": "0.9.0", "date": "2025-12-01",
         "body": "Initial release", "bodyZh": ""},
    ]}
    ms_calls = []
    page.route("**/releases/xen.NewHorizons.json*", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body=_json.dumps(rels, ensure_ascii=False)))
    _install_ms_mock(page, text="机翻结果", counter=ms_calls)
    page.goto(site_server + "/mod/xen.NewHorizons.html")
    page.wait_for_selector("#detail h1")
    page.locator("#releases-section").scroll_into_view_if_needed()
    page.locator("#releases-section .rel-tr").first.wait_for(timeout=10000)
    assert page.locator("#releases-translate-all").is_visible()   # 0.9.0 待翻

    # ---- 有预翻译版本: 双向往返, 不得触发机翻 ----
    first = page.locator("#releases-section .rel-item").first
    assert "修复了东西" in first.inner_text()
    assert first.locator(".rel-tr").inner_text().strip() == "原文"
    first.locator(".rel-tr").click()                               # → 原文
    assert "Fixed stuff" in first.inner_text()
    assert first.locator(".rel-tr").inner_text().strip() == "中文译文"
    first.locator(".rel-tr").click()                               # → 切回现成译文(同步)
    assert "修复了东西" in first.inner_text()
    assert first.locator(".rel-tr").inner_text().strip() == "原文"
    assert ms_calls == []                                          # 关键: 全程 0 次机翻

    # ---- 无预翻译版本: 机翻 1 次, 此后往返用缓存 ----
    second = page.locator("#releases-section .rel-item").nth(1)
    assert second.locator(".rel-tr").inner_text().strip() == "翻译"
    second.locator(".rel-tr").click()                              # → 机翻
    second.locator(".rel-tr", has_text="原文").wait_for(timeout=10000)
    assert "机翻结果" in second.inner_text()
    assert len(ms_calls) == 1
    second.locator(".rel-tr").click()                              # → 原文
    assert "Initial release" in second.inner_text()
    assert second.locator(".rel-tr").inner_text().strip() == "中文译文"
    second.locator(".rel-tr").click()                              # → 复用缓存切回
    assert "机翻结果" in second.inner_text()
    assert second.locator(".rel-tr").inner_text().strip() == "原文"
    assert len(ms_calls) == 1                                      # 仍只有首次请求
    assert page.locator("#releases-translate-all").is_hidden()     # 全部已翻 → 按钮隐藏


def test_detail_share_button_feedback(page, site_server):
    """分享按钮: 点击→"已复制链接"反馈→约 2 秒后自动恢复原文案。"""
    page.add_init_script(
        "Object.defineProperty(navigator, 'clipboard', "
        "{value: {writeText: () => Promise.resolve()}, configurable: true});"
        "Object.defineProperty(navigator, 'share', {value: undefined, configurable: true});")
    page.goto(site_server + "/mod/xen.NewHorizons.html")
    page.wait_for_selector("#share-btn")
    label0 = page.locator("#share-btn").inner_text()
    page.click("#share-btn")
    page.wait_for_timeout(400)
    assert "已复制" in page.locator("#share-btn").inner_text()
    page.wait_for_timeout(2300)
    assert page.locator("#share-btn").inner_text() == label0


def test_detail_mermaid_not_loaded_without_diagram(page, site_server):
    """无图表的详情页不得加载 mermaid(~3MB) —— 按需加载器不得误触发(回归: 曾全站静态加载, DCL 4.2s)。"""
    page.goto(site_server + "/mod/Tlya.OnlyTH.html")
    page.wait_for_selector("#detail h1")
    page.wait_for_timeout(2500)          # README 渲染流程完全结束
    assert page.evaluate("typeof window.mermaid") == "undefined"


def test_detail_mermaid_renders_when_needed(mocked_page, site_server):
    """更新说明含 ```mermaid 代码块时: 动态拉取并渲染为 SVG(按需路径闭环)。"""
    page = mocked_page
    import json as _json

    fake = ("window.mermaid = { initialize(){}, "
            "render: async () => ({svg: '<svg class=\"fake-mermaid\"></svg>'}) };")
    page.route(re.compile(r"cdn\.jsdelivr\.net.*mermaid"), lambda route: route.fulfill(
        status=200, content_type="application/javascript", body=fake))
    rels = {"releases": [{"tag": "1.0.0", "name": "1.0.0", "date": "2026-01-01",
                          "body": "```mermaid\ngraph TD; A-->B;\n```", "bodyZh": ""}]}
    page.route("**/releases/xen.NewHorizons.json*", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body=_json.dumps(rels, ensure_ascii=False)))
    page.goto(site_server + "/mod/xen.NewHorizons.html")
    page.wait_for_selector("#detail h1")
    page.locator("#releases-section").scroll_into_view_if_needed()
    page.locator("#releases-section .rel-body").first.wait_for(timeout=10000)
    page.locator("#releases-section svg.fake-mermaid").wait_for(state="attached", timeout=10000)


def test_home_cta_buttons_no_overlap_and_contained(page, site_server):
    """首页/管理器页 CTA 按钮: 换行时不得互相重叠, 且不得溢出所在区块(防行高塌陷回归)。"""
    for path, sec_id in (("/index.html", "community"), ("/index.html", "contribute"),
                         ("/mod-manager.html", None)):
        page.goto(site_server + path)
        page.wait_for_timeout(600)
        scope = f"#{sec_id} " if sec_id else ""
        rects = page.locator(f"{scope}.cta-row .cta").evaluate_all("""els => els.map(e => {
            const r = e.getBoundingClientRect();
            return [r.x, r.y, r.right, r.bottom];
        })""")
        assert len(rects) >= 2, f"{path}{scope} 按钮数异常"
        for i in range(len(rects)):
            for j in range(i + 1, len(rects)):
                a, b = rects[i], rects[j]
                assert not (a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]), \
                    f"{path} 按钮 {i} 与 {j} 重叠: {a} {b}"
        if sec_id:
            contained = page.evaluate(f"""() => {{
                const s = document.getElementById('{sec_id}');
                const sr = s.getBoundingClientRect();
                return [...s.querySelectorAll('.cta')].every(
                    e => e.getBoundingClientRect().bottom <= sr.bottom + 0.5);
            }}""")
            assert contained is True, f"#{sec_id} 按钮溢出区块边界"


def test_turbo_navigates_without_full_reload(page, site_server):
    """Turbo 无刷新导航: 列表↔详情切换不触发整页加载(导航条目始终为 1), 且零 JS 错误。"""
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)[:120]))
    NAV = "performance.getEntriesByType('navigation').length"
    page.goto(site_server + "/mods.html")
    page.wait_for_selector(".mod-card")
    assert page.evaluate(NAV) == 1
    page.locator(".mod-card").first.click()
    page.wait_for_selector("#detail h1")
    page.wait_for_timeout(1800)
    assert page.evaluate(NAV) == 1                     # 关键: 未发生真导航(否则 +1)
    assert page.locator("#detail h1").first.inner_text()
    page.click("nav a[href='mods.html']")
    page.wait_for_selector(".mod-card")
    page.wait_for_timeout(600)
    assert page.evaluate(NAV) == 1
    assert page.locator(".mod-card").count() > 50
    assert errors == []


def test_turbo_back_forward_restores_content(page, site_server):
    """Turbo 后退/前进: 内容正确恢复, 且全程不发生整页加载。"""
    NAV = "performance.getEntriesByType('navigation').length"
    page.goto(site_server + "/mods.html")
    page.wait_for_selector(".mod-card")
    page.locator(".mod-card").first.click()
    page.wait_for_selector("#detail h1")
    page.wait_for_timeout(1500)
    detail_url = page.url
    page.go_back()
    page.wait_for_selector(".mod-card")
    page.wait_for_timeout(800)
    assert "/mods.html" in page.url
    assert page.locator(".mod-card").count() > 50
    page.go_forward()
    page.wait_for_selector("#detail h1")
    page.wait_for_timeout(1500)
    assert page.url == detail_url
    assert page.evaluate(NAV) == 1


def test_to_top_button(page, site_server):
    """滚动超过阈值后[回顶]出现, 点击回到顶部。"""
    page.goto(site_server + "/mod/xen.NewHorizons.html")
    page.wait_for_selector("#detail h1")
    assert page.locator(".to-top.show").count() == 0
    page.locator("#readme-section").scroll_into_view_if_needed()
    page.wait_for_timeout(600)
    assert page.locator(".to-top.show").count() == 1
    page.click(".to-top")
    page.wait_for_timeout(900)
    assert page.evaluate("window.scrollY") < 10


def test_detail_trend_chart_with_data_and_labels_inside(mocked_page, site_server):
    """趋势图有数据态: 折线渲染, 且所有文本标签几何上不越出画布(防裁剪回归)。"""
    page = mocked_page
    import json as _json
    import time as _time

    now = int(_time.time())
    rows = [{"DownloadCount": 50 * i * i, "UnixTimestamp": now - (60 - i) * 86400}
            for i in range(1, 61)]
    page.route(re.compile(r"outerwildsmods\.com"), lambda route: route.fulfill(
        status=200, content_type="application/json", body=_json.dumps(rows)))
    page.goto(site_server + "/mod/xen.NewHorizons.html")
    page.wait_for_selector("#detail h1")
    page.locator("#trend-section").scroll_into_view_if_needed()
    page.wait_for_timeout(1200)
    assert page.locator("#trend-section svg polyline").count() == 1
    inside = page.evaluate("""() => {
      const svg = document.querySelector('#trend-section svg');
      const vb = svg.viewBox.baseVal;
      return [...svg.querySelectorAll('text')].every(t => {
        const b = t.getBBox();
        return b.x >= 0 && b.y >= 0 && b.x + b.width <= vb.width && b.y + b.height <= vb.height;
      });
    }""")
    assert inside is True


def test_turbo_back_preserves_filters_and_rebinds_language(page, site_server):
    """从详情返回时保留筛选，且不会留下快照中的失效控件。"""
    from playwright.sync_api import expect

    page.goto(site_server + "/mods.html")
    cards = page.locator(".mod-card")
    expect(cards.first).to_be_visible()
    chips = page.locator("#tag-chips .chip")
    gameplay = page.locator('#tag-chips [data-tag="gameplay"]')
    full_count, chip_count = cards.count(), chips.count()
    gameplay.click()
    page.select_option("#sort", "newest")
    filtered_count = cards.count()
    assert 0 < filtered_count < full_count
    for _ in range(2):
        cards.first.click()
        expect(page.locator("#detail > .detail > h1")).to_be_visible()
        page.go_back()
        expect(gameplay).to_have_count(1)
        expect(chips).to_have_count(chip_count)
        expect(gameplay).to_have_attribute("aria-pressed", "true")
        expect(cards).to_have_count(filtered_count)
        expect(page.locator("#sort")).to_have_value("newest")

    gameplay.click()
    expect(cards).to_have_count(full_count)
    page.select_option("#lang-switch", "ja")
    expect(page.locator("html")).to_have_attribute("lang", "ja")
    expect(page.locator("main h1")).to_have_text("すべてのMOD")


def test_turbo_ignores_failure_from_previous_page(page, site_server):
    """上一页的数据请求迟到失败时，不应覆盖当前页面。"""
    from playwright.sync_api import expect

    page.add_init_script(r"""(() => {
        const realFetch = window.fetch;
        window.fetch = (url, ...opts) => {
            if (typeof url === "string" && /(^|\/)mods\.json(?:\?|$)/.test(url)
                && !window.rejectPreviousMods) {
                return new Promise((_, reject) => {
                    window.rejectPreviousMods = () => reject(new Error("late test failure"));
                });
            }
            return realFetch(url, ...opts);
        };
    })()""")
    page.goto(site_server + "/mods.html")
    page.wait_for_function("typeof window.rejectPreviousMods === 'function'", timeout=5000)
    page.locator(".site-header .brand").click()
    expect(page.locator("#featured .mod-card").first).to_be_visible()
    page.evaluate("""async () => {
        window.rejectPreviousMods();
        await new Promise(resolve => setTimeout(resolve, 0));
    }""")
    expect(page.locator("#featured .mod-card").first).to_be_visible(timeout=1000)


def test_markdown_stays_readable_while_turbo_loads_renderer(mocked_page, site_server):
    """截图回归：首次由列表进入配音模组，即使渲染器慢，正文也不会消失。"""
    from playwright.sync_api import expect

    page = mocked_page
    pending = []
    page.route(re.compile(r"/js/vendor/(marked|purify)\.min\.js(?:\?|$)"), lambda route: pending.append(route))
    page.goto(site_server + "/mods.html", wait_until="domcontentloaded")
    page.locator("#search").fill("Voice Acting Mod")
    page.locator('a.mod-card[href^="mod/Krevace.VoiceMod.html?catalog="]').click()
    desc = page.locator("#desc-md")
    release = page.locator("#release-md")
    expect(desc).to_contain_text("所有角色")
    expect(release).to_contain_text("预告片")
    expect(desc).to_have_class(re.compile(r"markdown-plain"))

    # Playwright 保留这两个响应，模拟加载顺序滞后，不依赖网络速度。
    assert len(pending) == 2
    for route in pending:
        route.continue_()
    expect(desc.locator("p")).to_contain_text("所有角色")
    expect(release.locator("p").last).to_contain_text("预告片")
    expect(desc).not_to_have_class(re.compile(r"markdown-plain"))


def test_markdown_renderer_unavailable_keeps_plain_text(mocked_page, site_server):
    """本地脚本完全加载失败时，原文字段仍可见，且任何标签按文字显示。"""
    from playwright.sync_api import expect

    page = mocked_page
    page.route(re.compile(r"/js/vendor/(marked|purify)\.min\.js(?:\?|$)"),
               lambda route: route.fulfill(status=503))
    page.goto(site_server + "/mod/Krevace.VoiceMod.html", wait_until="domcontentloaded")
    expect(page.locator("#desc-md")).to_contain_text("所有角色")
    expect(page.locator("#release-md")).to_contain_text("预告片")
    page.evaluate(r"""() => renderMarkdownInto(
        document.getElementById('desc-md'), '第一行\n<strong>第二行</strong>', '')""")
    desc = page.locator("#desc-md")
    expect(desc).to_have_text("第一行 <strong>第二行</strong>")
    expect(desc.locator("strong")).to_have_count(0)
    assert desc.evaluate("el => getComputedStyle(el).whiteSpace") == "pre-wrap"


def test_jam_archive_mobile_results_and_rules(mocked_page, site_server):
    """作品和评选先于规则；手机端目录及卡片不横向溢出。"""
    from playwright.sync_api import expect

    page = mocked_page
    page.route("**/thumbnails/**", lambda route: route.fulfill(status=404))
    page.set_viewport_size({"width": 390, "height": 820})
    page.goto(site_server + "/jams.html", wait_until="domcontentloaded")
    event = page.locator("#jam-event-jam6")
    cards = event.locator(".jam-work")
    expect(cards).to_have_count(7)
    assert cards.first.locator(".mod-card").get_attribute("href") == "mod/Hawkbar.GhostInTheMachine.html"
    expect(cards.first.locator(".jam-rank")).to_have_text("第 1 名")
    cover = cards.first.locator(".mod-cover.thumb-unavailable")
    expect(cover).to_be_visible()
    expect(cover).to_have_css("aspect-ratio", "3 / 1")
    assert page.locator(".jam-directory a").count() >= 7
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    assert page.locator("#lang-switch").evaluate("(node) => node.getBoundingClientRect().right <= innerWidth")
    rules = event.locator("details")
    assert not rules.evaluate("el => el.open")
    assert rules.locator(".readme").first.inner_text() == ""
    rules.locator("summary").click()
    expect(rules.locator(".readme").first).to_contain_text("第六届")


def test_jam_links_are_shareable_and_archive_not_duplicated(page, site_server):
    from playwright.sync_api import expect

    page.goto(site_server + "/jams.html#jam-event-jam5", wait_until="domcontentloaded")
    section = page.locator("#jam-event-jam5")
    expect(section).to_be_visible()
    page.wait_for_function(
        "() => Math.abs(document.querySelector('#jam-event-jam5').getBoundingClientRect().top) < 40")
    expect(page.locator("#jam-event-jam1")).to_have_count(1)
    expect(page.locator("#jam-event-jan-2023")).to_have_count(0)
    page.locator('.jam-directory a[href$="#jam-event-jam4"]').click()
    expect(page).to_have_url(re.compile(r"#jam-event-jam4$"))
    page.go_back()
    expect(page).to_have_url(re.compile(r"#jam-event-jam5$"))
    page.select_option("#lang-switch", "ja")
    expect(page.locator("html")).to_have_attribute("lang", "ja")
    expect(page.locator(".jam-directory h2")).to_have_text("開催回一覧")
    expect(page.locator('.jam-directory a[href$="#jam-event-game-jam-2026"]')).to_have_count(1)


def test_jam_official_archives_keep_ties_and_english_fallback(mocked_page, site_server):
    from playwright.sync_api import expect

    page = mocked_page
    page.route("**/data/jam_content.json?*", lambda route: route.fulfill(status=503))
    page.goto(site_server + "/jams.html#jam-event-jam4", wait_until="domcontentloaded")

    latest = page.locator("#jam-event-jam6")
    expect(latest.locator("h2")).to_have_text("Time Loop Mod Jam")
    expect(latest.locator(".jam-work")).to_have_count(7)
    expect(latest.locator(".jam-rank")).to_have_count(4)
    first = page.locator("#jam-event-jam1")
    expect(first.locator(".jam-work")).to_have_count(14)
    expect(first.locator(".jam-rank")).to_have_text(["第 1 名", "第 1 名", "第 2 名", "第 2 名"])
    fourth = page.locator("#jam-event-jam4")
    expect(fourth.locator(".jam-rank")).to_have_text(["第 1 名", "第 2 名", "第 3 名", "第 3 名"])


def test_february_game_jam_shows_linked_winners_before_collapsed_rules(page, site_server):
    from playwright.sync_api import expect

    page.set_viewport_size({"width": 390, "height": 820})
    page.goto(site_server + "/jams.html#jam-event-game-jam-2026", wait_until="domcontentloaded")
    event = page.locator("#jam-event-game-jam-2026")
    results = event.locator(".jam-game-results")
    winners = ["ChronoGreaser", "glongoboy", "THRUSTSPARK SCANCAM-22"]
    expect(results.locator("ol a")).to_have_text(winners)
    expect(results.locator(".jam-game-place")).to_have_text(["第 1 名", "第 2 名", "第 3 名"])
    expect(results.locator("ol a").first).to_have_attribute("href", "https://owjam.raicuparta.com/jams/180442969587843074")
    rules = event.locator("details")
    assert not rules.evaluate("(el) => el.open")
    assert results.bounding_box()["y"] < rules.bounding_box()["y"]
    page.select_option("#lang-switch", "ja")
    expect(results.locator("h3")).to_have_text("受賞作品")
    expect(results.locator("ol a")).to_have_text(winners)


@pytest.mark.parametrize("width", [320, 390, 1280])
def test_jam_header_matches_mod_list(page, site_server, width):
    from playwright.sync_api import expect

    page.set_viewport_size({"width": width, "height": 820})
    bounds = []
    for path in ("/mods.html", "/jams.html"):
        page.goto(site_server + path, wait_until="domcontentloaded")
        switcher = page.locator("#lang-switch")
        expect(switcher).to_be_visible()
        box = switcher.bounding_box()
        assert 0 <= box["x"] and box["x"] + box["width"] <= width
        bounds.append(box)
    assert bounds[0] == bounds[1]


def test_offline_uncached_navigation_shows_retry_then_recovers(page, site_server):
    from playwright.sync_api import expect

    page.goto(site_server + "/index.html", wait_until="domcontentloaded")
    page.wait_for_function("() => !!navigator.serviceWorker.controller")
    retry_url = site_server + "/index.html?offline-test=uncached"

    page.context.set_offline(True)
    response = page.goto(retry_url, wait_until="domcontentloaded")
    assert response.status == 503
    expect(page.get_by_role("heading", name="暂时无法连接站点")).to_be_visible()

    page.context.set_offline(False)
    page.get_by_role("link", name="重新加载").click()
    expect(page.locator("#featured .mod-card").first).to_be_visible()
    expect(page).to_have_url(retry_url)


def test_catalog_path_from_home_to_verified_install_and_back(page, site_server):
    from playwright.sync_api import expect

    page.set_viewport_size({"width": 390, "height": 820})
    page.goto(site_server + "/index.html")
    page.get_by_role("link", name="中文剧情模组").click()
    expect(page).to_have_url(re.compile(r"mods\.html\?type=story&lang=zh"))
    expect(page.locator("#game-language")).to_have_value("zh")
    page.select_option("#dlc-filter", "required")
    page.fill("#search", "EyeWitness")
    card = page.locator(".mod-card")
    expect(card).to_have_count(1)
    expect(card).to_contain_text("已确认支持中文")
    expect(card).to_contain_text("需要 DLC")
    catalog_url = page.url
    card.click()
    summary = page.locator(".install-summary")
    expect(summary.get_by_role("heading", name="安装前确认")).to_be_visible()
    expect(summary).to_contain_text("OWML 版本要求：2.15.1")
    expect(summary.get_by_role("link", name="一键安装")).to_have_attribute("href", "owmods://install-mod/orclecle.EyeWitness")
    expect(summary.get_by_role("link", name="作者语言说明")).to_have_attribute("href", "https://outerwildsmods.com/mods/eyewitness/")
    expect(summary.get_by_role("link", name="获取 Mod Manager")).to_have_attribute("href", "mod-manager.html")
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    page.locator(".catalog-back").click()
    expect(page).to_have_url(catalog_url)
    expect(card).to_have_count(1)
    page.locator("#reset-filters").click()
    expect(page).to_have_url(site_server + "/mods.html")
    expect(card.first).to_be_visible()


def test_home_search_submits_to_a_shareable_url(page, site_server):
    from playwright.sync_api import expect

    page.goto(site_server + "/index.html")
    page.locator("#home-search").fill("EyeWitness")
    page.get_by_role("button", name="搜索模组").click()
    expect(page).to_have_url(site_server + "/mods.html?q=EyeWitness")
    expect(page.locator("#search")).to_have_value("EyeWitness")
    expect(page.locator(".mod-card").first).to_contain_text("EyeWitness", ignore_case=True)


@pytest.mark.parametrize("width, lang, button_text", [
    (320, "zh-CN", "搜索模组"),
    (360, "zh-CN", "搜索模组"),
    (390, "ja", "MODを検索"),
    (1280, "zh-CN", "搜索模组"),
])
def test_home_search_input_and_button_share_one_row(page, site_server, width, lang, button_text):
    from playwright.sync_api import expect

    page.set_viewport_size({"width": width, "height": 820})
    page.add_init_script(f"localStorage.setItem('ui-lang', '{lang}')")
    page.goto(site_server + "/index.html")
    form = page.locator(".catalog-search")
    field = form.locator("#home-search")
    button = form.get_by_role("button", name=button_text)
    expect(button).to_be_visible()
    field_box, button_box, form_box = field.bounding_box(), button.bounding_box(), form.bounding_box()
    assert abs(field_box["y"] - button_box["y"]) <= 1
    assert field_box["x"] + field_box["width"] <= button_box["x"]
    assert button_box["x"] + button_box["width"] <= form_box["x"] + form_box["width"] + 1
    assert field_box["width"] >= 120
    assert min(field_box["height"], button_box["height"]) >= 44
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")


def test_catalog_and_install_links_survive_without_js(browser, site_server):
    from playwright.sync_api import expect

    with browser.new_context(java_script_enabled=False) as context:
        page = context.new_page()
        page.goto(site_server + "/mods.html")
        expect(page.locator(".catalog-fallback a").first).to_be_visible()
        page.goto(site_server + "/mod/orclecle.EyeWitness.html")
        expect(page.locator("a[href='owmods://install-mod/orclecle.EyeWitness']")).to_be_visible()
        expect(page.locator("a[href='mod-manager.html']").last).to_be_visible()


def test_catalog_detail_keeps_static_install_when_data_fails(mocked_page, site_server):
    from playwright.sync_api import expect

    page = mocked_page
    page.route("**/mods.json?*", lambda route: route.fulfill(status=503))
    page.goto(site_server + "/mod/orclecle.EyeWitness.html")
    expect(page.locator(".catalog-error")).to_contain_text("模组数据暂时无法加载")
    expect(page.locator("a[href='owmods://install-mod/orclecle.EyeWitness']")).to_be_visible()


@pytest.mark.parametrize("width", [390, 1280])
def test_detail_cover_is_not_backed_by_a_placeholder_when_loaded(mocked_page, site_server, width):
    from playwright.sync_api import expect

    page = mocked_page
    page.set_viewport_size({"width": width, "height": 820})
    svg = '<svg xmlns="http://www.w3.org/2000/svg" width="450" height="150"><rect width="100%" height="100%" fill="teal"/></svg>'
    page.route("**/thumbnails/owml.webp", lambda route: route.fulfill(content_type="image/svg+xml", body=svg))
    page.goto(site_server + "/mod/Alek.OWML.html")
    cover = page.locator("#hero-thumb")
    expect(cover).to_have_css("aspect-ratio", "450 / 150")
    expect(cover).to_have_css("background-image", "none")
    expect(cover.locator("img")).to_have_css("object-fit", "contain")
    image = cover.locator("img").bounding_box()
    assert image["width"] / image["height"] == pytest.approx(3, rel=.01)
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")


def test_catalog_unavailable_thumbnails_use_fallback(mocked_page, site_server):
    from playwright.sync_api import expect

    page = mocked_page
    page.route("**/thumbnails/**", lambda route: route.fulfill(status=503))
    page.goto(site_server + "/mods.html?q=EyeWitness")
    expect(page.locator(".mod-card .thumb-unavailable")).to_be_visible()
    page.locator(".mod-card").click()
    fallback = page.locator("#hero-thumb.thumb-unavailable")
    expect(fallback).to_be_visible()
    bounds = fallback.bounding_box()
    assert bounds["width"] / bounds["height"] == pytest.approx(3, rel=.01)
    expect(page.locator("#hero-thumb img")).to_be_hidden()
    expect(page.locator(".install-summary")).to_be_visible()


def test_home_mod_covers_keep_intrinsic_ratio_and_only_use_backdrop_when_missing(mocked_page, site_server):
    from playwright.sync_api import expect

    page = mocked_page
    page.set_viewport_size({"width": 390, "height": 820})
    mods = [
        {
            "uniqueName": f"Test.{name}", "name": name, "authorDisplay": "Author",
            "description": "Example", "version": "1.0", "downloadCount": index,
            "thumbnail": {"main": image} if image else {},
        }
        for index, (name, image) in enumerate([
            ("No cover", None), ("Failed cover", "failed.png"), ("Square cover", "square.svg"),
        ], 1)
    ]
    page.route("**/data/mods.json?*", lambda route: route.fulfill(json={"mods": mods}))
    page.route("**/thumbnails/failed.png", lambda route: route.fulfill(status=404))
    svg = '<svg xmlns="http://www.w3.org/2000/svg" width="144" height="144"><rect width="100%" height="100%" fill="teal"/></svg>'
    page.route("**/thumbnails/square.svg", lambda route: route.fulfill(content_type="image/svg+xml", body=svg))
    page.goto(site_server + "/index.html")

    main_section = page.locator("#featured section").first
    for name, state in (("Square cover", "loaded"), ("No cover", "missing"), ("Failed cover", "failed")):
        card = main_section.locator(".mod-card").filter(has=page.get_by_role("heading", name=name, exact=True))
        cover = card.locator(".mod-cover")
        expect(cover).to_be_visible()
        geom = card.evaluate("""card => {
            const box = card.querySelector('.mod-cover');
            const c = card.getBoundingClientRect();
            const b = box.getBoundingClientRect();
            return {align: Math.abs(b.left - c.left) + Math.abs(b.right - c.right), ratio: b.width / b.height};
        }""")
        assert geom["align"] <= 1
        if state == "loaded":
            expect(cover.locator("img")).to_have_js_property("naturalWidth", 144)
            expect(cover).to_have_css("aspect-ratio", "144 / 144")
            expect(cover.locator("img")).to_have_css("object-fit", "contain")
            image = cover.locator("img").bounding_box()
            assert image["width"] / image["height"] == pytest.approx(1, rel=.01)
            expect(cover).to_have_css("background-image", "none")
            expect(cover.locator(".ph-text")).to_be_hidden()
        else:
            assert geom["ratio"] == pytest.approx(3, rel=.01)
            expect(cover.locator(".ph-text")).to_have_text(name)
            expect(cover.locator(".ph-text")).to_be_visible()
            assert "/png/16to9.webp" in cover.evaluate("box => getComputedStyle(box).backgroundImage")
            expect(cover.locator("img")).to_be_hidden()


@pytest.mark.parametrize("fault", ["network", "json", "shape"])
def test_catalog_uses_english_when_local_payload_cannot_be_used(mocked_page, site_server, fault):
    from playwright.sync_api import expect

    page = mocked_page

    def fail_local(route):
        if fault == "network":
            route.abort("failed")
        else:
            route.fulfill(status=200, content_type="application/json",
                          body="not json" if fault == "json" else "{}")

    page.route("**/data/mods.json?*", fail_local)
    page.goto(site_server + "/mods.html?q=EyeWitness")
    expect(page.locator(".mod-card h3")).to_have_text(["EyeWitness"])
    expect(page.locator(".catalog-error")).to_have_count(0)


def test_catalog_keeps_search_typed_before_catalog_data_arrives(mocked_page, site_server):
    from playwright.sync_api import expect

    page = mocked_page
    waiting = []
    page.route("**/data/mods.json?*", lambda route: waiting.append(route))
    with page.expect_request("**/data/mods.json?*"):
        page.goto(site_server + "/mods.html?q=EyeWitness", wait_until="domcontentloaded")
    expect(page.locator('meta[name="turbo-cache-control"]')).to_have_attribute("content", "no-preview")
    page.locator("#search").fill("Heliostudy")
    assert waiting
    waiting[0].fulfill(json={"mods": _mods()})
    expect(page.locator("#search")).to_have_value("Heliostudy")
    expect(page.locator('.mod-card[href^="mod/2walker2.OWJam5ModProject.html?"]')).to_be_visible()
    expect(page).to_have_url(site_server + "/mods.html?q=Heliostudy")


def test_catalog_back_retains_each_detail_entry_across_history(page, site_server):
    from playwright.sync_api import expect

    first = "mod/orclecle.EyeWitness.html"
    second = "mod/2walker2.OWJam5ModProject.html"
    page.goto(site_server + "/mods.html?q=EyeWitness")
    page.locator(f".mod-card[href^='{first}?']").click()
    expect(page).to_have_url(re.compile(first + r"\?"))
    page.locator(".catalog-back").click()
    expect(page.locator("#search")).to_have_value("EyeWitness")
    page.locator("#search").fill("Heliostudy")
    page.locator(f".mod-card[href^='{second}?']").click()
    expect(page).to_have_url(re.compile(second + r"\?"))
    expect(page.locator(".catalog-back")).to_have_attribute("href", "mods.html?q=Heliostudy")
    page.go_back()
    expect(page.locator("#search")).to_have_value("Heliostudy")
    page.go_back()
    expect(page).to_have_url(re.compile(first + r"\?"))
    expect(page.locator(".catalog-back")).to_have_attribute("href", "mods.html?q=EyeWitness")
    page.reload()
    expect(page.locator(".catalog-back")).to_have_attribute("href", "mods.html?q=EyeWitness")


def test_catalog_releases_detached_thumbnail_observations(mocked_page, site_server):
    from playwright.sync_api import expect

    page = mocked_page
    page.add_init_script("""
        window.thumbnailObservers = [];
        const NativeObserver = window.IntersectionObserver;
        window.IntersectionObserver = class extends NativeObserver {
          constructor(fn, opts) {
            super(fn, opts);
            this.targets = new Set();
            if (opts?.rootMargin === "1200px 0px") thumbnailObservers.push(this);
          }
          observe(e) { this.targets.add(e); super.observe(e); }
          unobserve(e) { this.targets.delete(e); super.unobserve(e); }
          disconnect() { this.targets.clear(); super.disconnect(); }
        };
    """)
    page.set_viewport_size({"width":390,"height":820})
    page.goto(site_server + "/mods.html")
    expect(page.locator(".mod-card").first).to_be_visible()
    page.wait_for_function("thumbnailObservers.some(observer => observer.targets.size > 0)")
    gameplay = page.locator("#tag-chips [data-tag='gameplay']")
    for _ in range(6):
        gameplay.click()
    assert page.evaluate(
        "thumbnailObservers.every(observer => [...observer.targets].every(node => node.isConnected))"
    )


def test_catalog_name_order_follows_japanese_locale(page, site_server):
    from playwright.sync_api import expect

    page.add_init_script("localStorage.setItem('ui-lang', 'ja')")
    page.goto(site_server + "/mods.html?sort=name")
    expect(page.locator(".mod-card").first).to_be_visible()
    names = page.locator(".mod-card h3").all_text_contents()
    assert names == page.evaluate("(names) => [...names].sort(new Intl.Collator('ja').compare)", names)


@pytest.mark.parametrize("width, lang", [(320, "zh-CN"), (390, "ja")])
def test_mobile_navigation_fits_one_row_with_44px_targets(page, site_server, width, lang):
    from playwright.sync_api import expect

    page.set_viewport_size({"width":width,"height":820})
    page.add_init_script(f"localStorage.setItem('ui-lang', '{lang}')")
    for path in ("/index.html", "/mods.html", "/jams.html", "/mod-manager.html", "/mod/orclecle.EyeWitness.html", "/404.html"):
        page.goto(site_server + path, wait_until="domcontentloaded")
        bar = page.locator(".site-header nav")
        expect(bar.locator("#lang-switch")).to_be_visible()
        expect(bar.locator("a")).to_have_count(4)
        boxes = bar.locator("a, #lang-switch").evaluate_all("""els => els.map(el => {
          const {top, bottom, left, right, width, height} = el.getBoundingClientRect();
          return {center:(top+bottom)/2,left,right,width,height};
        })""")
        assert max(b["center"] for b in boxes) - min(b["center"] for b in boxes) <= 1, (path,boxes)
        assert all(b["width"] >= 44 and b["height"] >= 44 and b["left"] >= 0 and b["right"] <= width for b in boxes), (path,boxes)
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth"), path



@pytest.mark.parametrize("width, lang, heading", [
    (320, "zh-CN", "历届 Game Jam"),
    (1280, "ja", "歴代 Game Jam"),
])
def test_jam_hero_matches_home_and_leads_to_the_archive(page, site_server, width, lang, heading):
    from playwright.sync_api import expect

    page.set_viewport_size({"width": width, "height": 820})
    page.add_init_script(f"localStorage.setItem('ui-lang', '{lang}')")
    page.goto(site_server + "/index.html")
    read_style = """box => {
        const style = getComputedStyle(box);
        return [box.getBoundingClientRect().left, style.padding, style.borderRadius,
          style.backgroundImage, getComputedStyle(box.querySelector('h1')).fontSize];
    }"""
    home_style = page.locator(".page-hero").evaluate(read_style)
    page.goto(site_server + "/jams.html")
    jam = page.locator(".page-hero")
    expect(jam.get_by_role("heading", level=1)).to_have_text(heading)
    expect(jam.locator(":scope > .intro")).to_be_visible()
    assert jam.evaluate(read_style) == home_style
    expect(page.locator('.jam-directory a[href$="#jam-event-game-jam-2026"]')).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")



@pytest.mark.parametrize("width, lang, title, settings, db_path", [
    (320, "zh-CN", "模组管理器与 OWML", "通用设置 → 数据库网址", "/database.json"),
    (390, "ja", "MODマネージャーと OWML", "全般的な設定 → データベースURL", "/data/ja/database.json"),
])
def test_manager_guide_uses_current_download_and_localized_catalog_settings(page, site_server,
                                                                           width, lang, title, settings, db_path):
    from playwright.sync_api import expect

    page.set_viewport_size({"width": width, "height": 820})
    page.add_init_script(f"localStorage.setItem('ui-lang', '{lang}')")
    page.goto(site_server + "/mod-manager.html")
    expect(page.get_by_role("heading", level=1)).to_have_text(title)
    expect(page.locator('[data-i18n="manager.dlLink"]')).to_have_attribute(
        "href", "https://outerwildsmods.com/mod-manager/"
    )
    assert page.locator("a[href*='ow-mod-manager/releases']").count() == 0
    expect(page.locator('a[href="#owml-guide"]')).to_be_visible()
    guide = page.locator('section[aria-labelledby="owml-guide"]')
    expect(guide).to_be_visible()
    expect(guide.locator("a").first).to_have_attribute("href", "https://owml.outerwildsmods.com/start-here/")
    expect(guide.locator('a[href$="/LICENSE"]')).to_be_visible()
    expect(page.locator('[data-i18n="manager.useStep1"]')).to_contain_text(settings)
    expect(page.locator(".manager-db-url")).to_have_text("https://dslsdzc.github.io/ow-mod-db" + db_path)
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")


@pytest.mark.parametrize("width, mobile, cover_ok", [
    (320, True, True), (390, True, True), (980, False, True), (1280, False, True), (390, True, False),
])
def test_owml_detail_uses_responsive_version_sidebar_and_groups_readme_badges(browser, site_server, width, mobile, cover_ok):
    from playwright.sync_api import expect

    svg = '<svg xmlns="http://www.w3.org/2000/svg" width="450" height="150"><rect width="100%" height="100%" fill="teal"/></svg>'
    badge = '<svg xmlns="http://www.w3.org/2000/svg" width="85" height="20"><rect width="100%" height="100%" fill="teal"/></svg>'
    with browser.new_context(viewport={"width": width, "height": 820}, is_mobile=mobile,
                             has_touch=mobile, service_workers="block",
                             user_agent=ANDROID_MOBILE_UA if mobile else None) as context:
        page = context.new_page()
        page.route("**/thumbnails/owml.webp", lambda route:
                   route.fulfill(content_type="image/svg+xml", body=svg) if cover_ok else route.abort())
        page.route("**/owmllogo.png", lambda route: route.fulfill(content_type="image/svg+xml", body=svg))
        page.route("https://img.shields.io/**", lambda route: route.fulfill(content_type="image/svg+xml", body=badge))
        page.goto(site_server + "/mod/Alek.OWML.html")
        cover = page.locator("#hero-thumb")
        expect(cover).to_have_class(re.compile("thumb-unavailable") if not cover_ok
                                    else re.compile("detail-thumb"))
        panel = page.get_by_role("region", name="README")
        expect(panel.get_by_role("heading", name="README", exact=True)).to_be_visible()
        expect(panel.locator(".readme-toolbar")).to_have_css("border-bottom-width", "1px")
        expect(panel.get_by_role("button", name="查看英文原文")).to_be_visible()
        intro = page.locator("#readme-content .readme-intro-badges")
        expect(intro.locator("img")).to_have_count(5)
        dupe = page.locator('#readme-content img[src$="/owmllogo.png"]')
        if cover_ok:
            expect(cover).to_have_css("aspect-ratio", "450 / 150")
            expect(dupe).to_be_hidden()
        else:
            expect(dupe).to_be_visible()
        intro.scroll_into_view_if_needed()
        badges = intro.locator("img")
        for item in badges.all():
            expect(item).to_have_js_property("naturalWidth", 85)
        assert badges.nth(0).bounding_box()["y"] == pytest.approx(badges.nth(1).bounding_box()["y"], abs=1)
        install = page.locator(".install-summary").bounding_box()
        art = cover.bounding_box()
        sidebar = page.get_by_role("complementary", name="模组版本与安装")
        expect(sidebar.locator(".detail-current-release")).to_contain_text("v2.16.3")
        history = sidebar.locator("#releases-section")
        expect(history.locator("summary")).to_be_visible()
        expect(history).to_have_js_property("open", True)
        expect(history.locator(".rel-item").first).to_be_visible()
        if width > 760:
            side = sidebar.bounding_box()
            assert side["x"] >= art["x"] + art["width"]
            assert side["y"] == pytest.approx(art["y"], abs=1)
            assert panel.bounding_box()["x"] == pytest.approx(art["x"], abs=1)
        else:
            assert art["y"] + art["height"] <= sidebar.bounding_box()["y"]
            assert art["width"] == pytest.approx(install["width"], abs=1)
        history.locator("summary").click()
        expect(history.locator(".rel-item").first).to_be_hidden()
        history.locator("summary").click()
        expect(history.locator(".rel-item").first).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth")



@pytest.mark.parametrize("desktop_platform", ["X11; Linux x86_64", "Windows NT 10.0; Win64; x64"])
def test_cached_android_detail_follows_desktop_mode_and_back(browser, site_server, desktop_platform):
    from playwright.sync_api import expect

    url = site_server + "/mod/Alek.OWML.html"
    mobile = ANDROID_MOBILE_UA
    desktop = (f"Mozilla/5.0 ({desktop_platform}) AppleWebKit/537.36 (KHTML, like Gecko) "
               "Chrome/145.0.0.0 Safari/537.36")
    with browser.new_context(viewport={"width": 390, "height": 820}, screen={"width": 390, "height": 820},
                             is_mobile=True, has_touch=True, user_agent=mobile) as context:
        page = context.new_page()
        page.goto(url)
        expect(page.locator(".detail-sidebar")).to_be_visible()
        page.wait_for_function("!!navigator.serviceWorker.controller", timeout=20000)
        page.reload()
        expect(page.locator(".detail-sidebar")).to_be_visible()
        page.wait_for_function(
            """async () => {
                const cache = await caches.open('ow-pages-v2');
                return Boolean(await cache.match(location.href));
            }""")
        assert page.evaluate("innerWidth") == 390

        context.set_offline(True)
        session = context.new_cdp_session(page)
        session.send("Network.setUserAgentOverride", {"userAgent": desktop})
        page.reload()
        expect(page.locator(".detail-sidebar")).to_be_visible()
        assert page.evaluate("innerWidth") >= 900
        art = page.locator(".detail-cover-slot").bounding_box()
        assert page.locator(".detail-sidebar").bounding_box()["x"] > art["x"] + art["width"]
        session.send("Network.setUserAgentOverride", {"userAgent": mobile})
        page.reload()
        expect(page.locator(".detail-sidebar")).to_be_visible()
        assert page.evaluate("innerWidth") == 390


def test_detail_fits_narrow_viewport_with_larger_text(page, site_server):
    from playwright.sync_api import expect

    page.set_viewport_size({"width": 320, "height": 820})
    page.add_init_script("localStorage.setItem('ui-lang', 'zh-CN')")
    page.goto(site_server + "/mod/orclecle.EyeWitness.html")
    expect(page.locator("#releases-section")).to_have_js_property("open", True)
    page.add_style_tag(content="html { font-size: 26px; }")
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    sidebar = page.locator(".detail-sidebar").bounding_box()
    for card in page.locator(".detail-sidebar > :visible").all():
        box = card.bounding_box()
        assert box["x"] + box["width"] <= sidebar["x"] + sidebar["width"] + 1
    language = page.locator("#lang-switch")
    language.scroll_into_view_if_needed()
    nav = page.locator(".site-header nav").bounding_box()
    bounds = language.bounding_box()
    assert bounds["x"] + bounds["width"] <= nav["x"] + nav["width"] + 1
