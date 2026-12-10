from playwright.sync_api import expect

ANDROID_UA = ("Mozilla/5.0 (Linux; Android 16; Redmi) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/145.0.0.0 Mobile Safari/537.36")


def test_desktop_layout_can_be_selected_without_a_desktop_identity(browser, site_server):
    with browser.new_context(viewport={"width": 390, "height": 820},
                             screen={"width": 390, "height": 820}, is_mobile=True,
                             has_touch=True, user_agent=ANDROID_UA) as context:
        page = context.new_page()
        viewport = page.locator('meta[name="viewport"]')
        url = site_server + "/mod/Alek.OWML.html"
        page.goto(url)
        page.wait_for_function("!!navigator.serviceWorker.controller")
        page.reload()
        sidebar = page.locator(".detail-sidebar")
        expect(sidebar).to_be_visible()
        page.wait_for_function(
            "async () => (await (await caches.open('ow-pages-v2')).match(location.href)) !== undefined"
        )
        button = page.locator("#layout-preference button")
        cover = page.locator(".detail-cover-slot")
        assert page.evaluate("innerWidth") == 390
        assert sidebar.bounding_box()["y"] >= cover.bounding_box()["y"] + cover.bounding_box()["height"]

        context.set_offline(True)
        button.click()
        expect(viewport).to_have_attribute("content", "width=980")
        page.wait_for_function("innerWidth >= 900")
        assert sidebar.bounding_box()["x"] > cover.bounding_box()["x"] + cover.bounding_box()["width"]

        page.reload()
        expect(sidebar).to_be_visible()
        expect(button).to_have_text("布局跟随浏览器")
        assert page.evaluate("innerWidth") >= 900

        button.click()
        expect(button).to_have_text("使用电脑布局")
        page.wait_for_function("innerWidth === 390")
        assert sidebar.bounding_box()["y"] >= cover.bounding_box()["y"] + cover.bounding_box()["height"]
        page.reload()
        expect(button).to_have_text("使用电脑布局")
        assert page.evaluate("innerWidth") == 390


def test_android_client_hint_can_report_desktop_without_changing_legacy_ua(browser, site_server):
    with browser.new_context(viewport={"width": 390, "height": 820},
                             screen={"width": 390, "height": 820}, is_mobile=True,
                             has_touch=True, user_agent=ANDROID_UA) as context:
        page = context.new_page()
        page.add_init_script("""Object.defineProperty(navigator, "userAgentData", {
            value: {platform: "Android", mobile: false}
        })""")
        page.goto(site_server + "/mod/Alek.OWML.html")
        page.wait_for_function("innerWidth >= 900")
        expect(page.locator(".detail-sidebar")).to_be_visible()
