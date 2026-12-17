"""Exercise first-run user journeys through a real browser and router."""

import re
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from playwright.sync_api import Page, expect

from openhost_test_harness import OpenhostStack


def _sample_epub() -> bytes:
    """Create a tiny, self-contained ebook to test first-run uploads."""
    output = BytesIO()
    with ZipFile(output, "w") as epub:
        epub.writestr("mimetype", "application/epub+zip", compress_type=ZIP_STORED)
        epub.writestr(
            "META-INF/container.xml",
            '<?xml version="1.0"?><container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>',
            compress_type=ZIP_DEFLATED,
        )
        epub.writestr(
            "OEBPS/content.opf",
            '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="uid"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="uid">urn:uuid:99aabca8-7854-423e-979e-bbb548fba641</dc:identifier><dc:title>Browser Test Book</dc:title><dc:creator>CI Author</dc:creator><dc:language>en</dc:language></metadata><manifest><item id="chapter" href="chapter.xhtml" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="chapter"/></spine></package>',
            compress_type=ZIP_DEFLATED,
        )
        epub.writestr(
            "OEBPS/chapter.xhtml",
            '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Test</title></head><body><p>A first book.</p></body></html>',
            compress_type=ZIP_DEFLATED,
        )
    return output.getvalue()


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
        expect(anonymous).to_have_url(re.compile(r"/login(?:\?|$)"))
        expect(anonymous.locator('input[name="password"]')).to_be_visible()
        anonymous.goto(f"{stack.url}/admin/view")
        expect(anonymous).to_have_url(re.compile(r"/login(?:\?|$)"))
    finally:
        reader.close()


def test_upload_and_download_book(stack: OpenhostStack, page: Page) -> None:
    stack.playwright_login(page)
    page.goto(stack.url)
    page.locator("#btn-upload").set_input_files(
        {"name": "browser-test.epub", "mimeType": "application/epub+zip", "buffer": _sample_epub()}
    )
    expect(page).to_have_url(re.compile(r"/admin/book/\d+"), timeout=60000)
    book_id = re.search(r"/admin/book/(\d+)", page.url)
    assert book_id is not None
    with page.expect_download() as download:
        page.evaluate("url => { window.location.href = url; }", f"{stack.url}/download/{book_id.group(1)}/epub")
    saved = download.value
    assert saved.suggested_filename.endswith(".epub")
    with ZipFile(saved.path()) as epub:
        assert epub.testzip() is None
        assert epub.read("mimetype") == b"application/epub+zip"
