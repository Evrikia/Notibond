"""Run with a local server that has completed a live collection pass."""

import os
import shutil
import uuid

from playwright.sync_api import expect, sync_playwright

url = os.getenv("APP_URL", "http://127.0.0.1:3000")
with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=shutil.which("chromium"), args=["--no-sandbox"]
    )
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(e))
    page.on(
        "response",
        lambda r: (
            errors.append(f"{r.status} {r.url}")
            if "/api/" in r.url and r.status >= 400
            else None
        ),
    )
    page.set_default_timeout(6000)

    def click(s):
        page.locator(s).first.click()

    def text(s):
        page.get_by_text(s, exact=True).first.click()

    def button(s):
        page.get_by_role("button", name=s, exact=True).first.click()

    def close():
        page.keyboard.press("Escape")

    page.goto(url)
    expect(page.locator("article").first).to_be_visible()
    click(".numbers")
    page.get_by_placeholder("Find a country or publisher").fill("Armenia")
    page.locator(".directoryControls select").select_option("hy")
    expect(page.locator(".coverage button").first).to_be_visible()
    click(".coverage button")
    expect(page.locator("article .tag").first).to_have_text("Armenia")
    expect(page.locator("article .meta").first).to_contain_text("Armenian")
    text("Clear all")
    click("article .bookmark")
    text("Profile")
    expect(page.locator("article")).to_have_count(1)
    text("Discover")
    click(".selector")
    for code in ["Armenia", "Brazil", "Japan", "France"]:
        page.get_by_placeholder("Search countries").fill(code)
        click(".countryList button")
    text("Apply selection")
    expect(page.locator("article")).to_have_count(12)
    assert set(page.locator(".tag").all_text_contents()) == {
        "Armenia",
        "Brazil",
        "Japan",
        "France",
    }
    text("Clear all")
    button("Latest")
    button("list view")
    click("article h3 button")
    expect(page.get_by_text("Read original")).to_be_visible()
    close()
    button("Trending")
    click(".filter")
    click(".chips button")
    button("Apply filters")
    expect(page.locator("article").first).to_be_visible()
    text("Clear all")
    button("grid view")
    click(".signin")
    text("New to Notibond? Create an account")
    email = uuid.uuid4().hex + "@example.org"
    pw = uuid.uuid4().hex
    page.fill("[name=name]", "Local test")
    page.fill("[name=email]", email)
    page.fill("[name=password]", pw)
    button("Create account")
    expect(page.locator(".avatar")).to_be_visible()
    click("article .bookmark")
    expect(page.locator(".marked")).to_have_count(1)
    text("Profile")
    page.reload()
    expect(page.locator("article")).to_have_count(1)
    text("Preferences")
    text("Light")
    expect(page.locator("html")).to_have_attribute("data-theme", "light")
    text("Privacy & security")
    text("Delete account")
    page.fill("[name=password]", pw)
    button("Permanently delete")
    expect(page.locator(".signin")).to_be_visible()
    for w in [320, 390, 740, 950, 1366]:
        page.set_viewport_size(dict(width=w, height=860))
        expect(page.locator("article").first).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), w
    assert not errors, errors
    print("Desktop, mobile, live feeds, filters and account checks passed")
    browser.close()
