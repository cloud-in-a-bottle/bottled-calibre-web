"""Exercise first-run user journeys through a real browser and router."""

import re

from playwright.sync_api import Page, expect

from openhost_test_harness import OpenhostStack


def test_owner_and_reader_first_run(stack: OpenhostStack, page: Page) -> None:
    page.set_viewport_size({"width": 390, "height": 844})
    stack.playwright_login(page)
    page.goto(stack.url)
    expect(page).to_have_url(re.compile(r"/$"))
    expect(page.locator("#top_user")).to_contain_text("admin")
    expect(page.locator("#form-upload")).to_be_attached()
    page.goto(f"{stack.url}/admin/view")
    expect(page).to_have_url(re.compile(r"/admin/view$"))

    reader = page.context.browser.new_context(viewport={"width": 1280, "height": 800})
    try:
        anonymous = reader.new_page()
        anonymous.goto(stack.url)
        expect(anonymous).to_have_url(re.compile(r"/login$"))
        expect(anonymous.locator('input[name="password"]')).to_be_visible()
        anonymous.goto(f"{stack.url}/admin/view")
        expect(anonymous).to_have_url(re.compile(r"/login(?:\?|$)"))
    finally:
        reader.close()
