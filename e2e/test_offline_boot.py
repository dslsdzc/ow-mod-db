"""Previously visited catalog must work without relying on the ordinary HTTP cache."""

from playwright.sync_api import expect


def test_cached_catalog_reloads_without_browser_http_cache(page, site_server):
    cdp = page.context.new_cdp_session(page)
    cdp.send("Network.enable")
    cdp.send("Network.setCacheDisabled", {"cacheDisabled": True})
    catalog = site_server + "/mods.html"
    page.goto(catalog)
    page.wait_for_function("!!navigator.serviceWorker.controller")
    page.reload()
    cards = page.locator(".mod-card")
    expect(cards.first).to_be_visible()
    count = cards.count()
    page.context.set_offline(True)
    try:
        page.reload()
        expect(cards).to_have_count(count)
        expect(page.locator("#search")).to_be_visible()
        page.locator("#search").fill("Alek.OWML")
        expect(cards).to_have_count(1)
        expect(cards.first).to_contain_text("OWML")
    finally:
        page.context.set_offline(False)
