import asyncio
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Optional

from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from src.utils import log_time, random_sleep

NEXT_PAGE_SELECTOR = (
    "button[class*='search-pagination-arrow-container']"
    ":has([class*='search-pagination-arrow-right'])"
    ":not([disabled])"
)
SEARCH_RESULTS_API_FRAGMENT = "/h5/mtop.taobao.idlemtopsearch.pc.search/1.0/"
PAGE_REQUEST_TIMEOUT_MS = 20_000
PAGE_CLICK_TIMEOUT_MS = 10_000
PAGE_RETRY_DELAY_SECONDS = 5
PAGE_RETRY_COUNT = 2
PAGE_CLICK_SLEEP_MIN_SECONDS = 2
PAGE_CLICK_SLEEP_MAX_SECONDS = 5


@dataclass(frozen=True)
class PageAdvanceResult:
    advanced: bool
    response: Optional[Any] = None
    stop_reason: Optional[str] = None



def is_search_results_response(
    response: Any,
    api_url_fragment: str = SEARCH_RESULTS_API_FRAGMENT,
) -> bool:
    request = getattr(response, "request", None)
    request_method = getattr(request, "method", None)
    response_url = getattr(response, "url", "")
    return api_url_fragment in response_url and request_method == "POST"


async def advance_search_page(
    *,
    page: Any,
    page_num: int,
    logger: Callable[[str], None] = log_time,
    wait_after_click: Callable[[float, float], Awaitable[None]] = random_sleep,
    retry_sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    max_retries: int = PAGE_RETRY_COUNT,
    page_has_next_by_payload: bool | None = None,
    require_dom_next_button: bool = True,
    current_page_had_items: bool = True,
    current_page_valid_payload: bool = True,
    current_page_risk_blocked: bool = False,
    current_page_login_redirected: bool = False,
) -> PageAdvanceResult:
    if current_page_risk_blocked:
        logger("当前页已识别为风控拦截，停止翻页。")
        return PageAdvanceResult(advanced=False, stop_reason="risk_control")
    if current_page_login_redirected:
        logger("当前页已识别为登录/验证跳转，停止翻页。")
        return PageAdvanceResult(advanced=False, stop_reason="login_redirect")
    if page_has_next_by_payload is False:
        logger("已到达最后一页，响应已明确标记无下一页，停止翻页。")
        return PageAdvanceResult(advanced=False, stop_reason="no_next_page_in_payload")

    next_button = page.locator(NEXT_PAGE_SELECTOR).first
    if require_dom_next_button and not await next_button.count():
        if not current_page_valid_payload:
            logger("当前页搜索响应结构异常，且未找到可用的'下一页'按钮，停止翻页。")
            return PageAdvanceResult(advanced=False, stop_reason="search_invalid_payload")
        if not current_page_had_items:
            logger("当前页没有解析出商品，且未找到可用的'下一页'按钮，停止翻页。")
            return PageAdvanceResult(advanced=False, stop_reason="page_empty_no_next_button")
        logger("已到达最后一页，未找到可用的'下一页'按钮，停止翻页。")
        return PageAdvanceResult(advanced=False, stop_reason="no_next_button")

    for retry_index in range(max_retries):
        try:
            if require_dom_next_button:
                await next_button.scroll_into_view_if_needed()
            async with page.expect_response(
                is_search_results_response,
                timeout=PAGE_REQUEST_TIMEOUT_MS,
            ) as response_info:
                try:
                    if require_dom_next_button:
                        await next_button.click(timeout=PAGE_CLICK_TIMEOUT_MS)
                    else:
                        raise PlaywrightTimeoutError("dom next button required to advance page")
                except PlaywrightTimeoutError:
                    logger(f"第 {page_num} 页下一页按钮点击超时，停止翻页。")
                    return PageAdvanceResult(
                        advanced=False,
                        stop_reason="click_timeout",
                    )
            await wait_after_click(
                PAGE_CLICK_SLEEP_MIN_SECONDS,
                PAGE_CLICK_SLEEP_MAX_SECONDS,
            )
            return PageAdvanceResult(
                advanced=True,
                response=await response_info.value,
            )
        except PlaywrightTimeoutError:
            if retry_index < max_retries - 1:
                logger(
                    f"等待第 {page_num} 页搜索响应超时，"
                    f"{PAGE_RETRY_DELAY_SECONDS}秒后重试..."
                )
                await retry_sleep(PAGE_RETRY_DELAY_SECONDS)
                continue

            logger(f"等待第 {page_num} 页搜索响应超时 {max_retries} 次，停止翻页。")
            return PageAdvanceResult(advanced=False, stop_reason="response_timeout")

    return PageAdvanceResult(advanced=False, stop_reason="unknown")
