"""Hardened Playwright Chromium HTML-to-PDF renderer with concurrency control, network isolation, and timeouts."""

import asyncio
import logging
import os
import weakref
from playwright.async_api import TimeoutError as PlaywrightTimeoutError, async_playwright

logger = logging.getLogger(__name__)

MAX_HTML_BYTES = int(os.environ.get("BILLCRAFT_MAX_PDF_HTML_BYTES", str(15 * 1024 * 1024)))
MAX_CONCURRENT_RENDERS = max(1, int(os.environ.get("BILLCRAFT_PDF_MAX_CONCURRENCY", "4")))
DEFAULT_RENDER_TIMEOUT_SECONDS = float(os.environ.get("BILLCRAFT_PDF_TIMEOUT_SECONDS", "35"))

_LOOP_SEMAPHORES: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore]" = weakref.WeakKeyDictionary()


class PDFRenderError(RuntimeError):
    """Raised when Chromium PDF rendering fails."""


class PDFRenderTimeoutError(PDFRenderError):
    """Raised when Chromium PDF rendering exceeds its allotted timeout."""


def _get_loop_semaphore() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    sem = _LOOP_SEMAPHORES.get(loop)
    if sem is None:
        sem = asyncio.Semaphore(MAX_CONCURRENT_RENDERS)
        _LOOP_SEMAPHORES[loop] = sem
    return sem


async def _abort_external_requests(route) -> None:
    url = (route.request.url or "").lower()
    if url.startswith(("about:", "data:", "blob:")):
        await route.continue_()
    else:
        await route.abort()


async def _render_once(
    html_content: str,
    width_mm: float,
    height_mm: float,
    timeout_seconds: float,
    header_template: str | None = None,
    footer_template: str | None = None,
) -> bytes:
    step_timeout_ms = max(2000, int(timeout_seconds * 1000))
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--disable-gpu",
                "--font-render-hinting=none",
            ],
        )
        context = None
        page = None
        try:
            context = await browser.new_context(
                java_script_enabled=False,
                bypass_csp=False,
            )
            page = await context.new_page()
            await page.route("**/*", _abort_external_requests)
            await page.set_content(html_content, wait_until="load", timeout=step_timeout_ms)
            try:
                await page.evaluate("() => document.fonts ? document.fonts.ready.then(() => true) : true")
            except Exception:
                pass
            pdf_bytes = await page.pdf(
                width=f"{width_mm}mm",
                height=f"{height_mm}mm",
                print_background=True,
                prefer_css_page_size=True,
                display_header_footer=bool(header_template or footer_template),
                header_template=header_template or "<span></span>",
                footer_template=footer_template or "<span></span>",
                margin=(
                    {"top": "14mm", "right": "12mm", "bottom": "14mm", "left": "12mm"}
                    if header_template or footer_template
                    else {"top": "0mm", "right": "0mm", "bottom": "0mm", "left": "0mm"}
                ),
            )
            if not pdf_bytes or not pdf_bytes.startswith(b"%PDF-"):
                raise PDFRenderError("Generated output failed PDF header validation")
            return pdf_bytes
        finally:
            if page is not None:
                try:
                    await page.close()
                except Exception:
                    pass
            if context is not None:
                try:
                    await context.close()
                except Exception:
                    pass
            try:
                await browser.close()
            except Exception:
                pass


async def render_html_to_pdf(
    html_content: str,
    width_mm: float = 210.0,
    height_mm: float = 297.0,
    timeout_seconds: float = DEFAULT_RENDER_TIMEOUT_SECONDS,
    header_template: str | None = None,
    footer_template: str | None = None,
) -> bytes:
    """
    Renders BillCraft HTML/CSS into a print-ready PDF using Playwright Chromium.
    Enforces payload bounds, bounded concurrency, external request blocking, and timeouts.
    """
    if not isinstance(html_content, str) or not html_content.strip():
        raise ValueError("HTML content must be a non-empty string.")
    if len(html_content.encode("utf-8")) > MAX_HTML_BYTES:
        raise ValueError("Rendered document HTML exceeds maximum permitted payload size.")
    if width_mm < 30.0 or width_mm > 1000.0 or height_mm < 30.0 or height_mm > 2000.0:
        raise ValueError("Paper dimensions out of supported range (width 30-1000mm, height 30-2000mm).")

    sem = _get_loop_semaphore()
    async with sem:
        try:
            return await asyncio.wait_for(
                _render_once(
                    html_content,
                    float(width_mm),
                    float(height_mm),
                    float(timeout_seconds),
                    header_template=header_template,
                    footer_template=footer_template,
                ),
                timeout=float(timeout_seconds),
            )
        except (asyncio.TimeoutError, PlaywrightTimeoutError) as exc:
            logger.warning("Playwright PDF rendering timed out after %ss", timeout_seconds)
            raise PDFRenderTimeoutError(f"PDF rendering timed out after {timeout_seconds}s") from exc
        except PDFRenderError:
            raise
        except Exception as exc:
            logger.exception("Playwright PDF rendering failed")
            raise PDFRenderError(f"PDF rendering failed: {exc}") from exc
