from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from src.utils import random_sleep

RISK_BAXIA_SELECTOR = "div.baxia-dialog-mask"
RISK_MIDDLEWARE_SELECTOR = "div.J_MIDDLEWARE_FRAME_WIDGET"
SEARCH_READY_SELECTOR = "text=新发布"
SEARCH_POPUP_CLOSE_SELECTOR = "div[class*='closeIconBg']"

ANTI_DETECTION_SCRIPT = """
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
Object.defineProperty(navigator, 'languages', {get: () => ['zh-CN', 'zh', 'en-US', 'en']});
window.chrome = {runtime: {}, loadTimes: function() {}, csi: function() {}};
Object.defineProperty(navigator, 'maxTouchPoints', {get: () => 5});
const originalQuery = window.navigator.permissions.query;
window.navigator.permissions.query = (parameters) => (
    parameters.name === 'notifications'
        ? Promise.resolve({state: Notification.permission})
        : originalQuery(parameters)
);
"""


class DiscoveryRiskControlError(RuntimeError):
    pass


class DiscoveryLoginRequiredError(RuntimeError):
    pass


class DiscoveryInvalidSearchPayloadError(RuntimeError):
    pass


@dataclass(frozen=True)
class SearchPayloadClassification:
    state: str
    items: list[dict[str, Any]]
    has_next_page: bool | None
    reason: str | None = None
    detail: str | None = None


@dataclass(frozen=True)
class SearchResponseBundle:
    response: Any
    payload: dict[str, Any]
    classification: SearchPayloadClassification


@dataclass(frozen=True)
class GoofishWarmupOptions:
    enabled: bool = True
    entry_delay_min: float = 1.0
    entry_delay_max: float = 2.0


def is_login_url(url: str) -> bool:
    lowered = str(url or '').lower()
    return 'passport.goofish.com' in lowered or 'mini_login' in lowered


def _payload_data(payload: dict[str, Any]) -> dict[str, Any]:
    data = payload.get('data')
    return data if isinstance(data, dict) else {}


def _payload_ret_text(payload: dict[str, Any]) -> str:
    ret = payload.get('ret')
    if isinstance(ret, list):
        return ' | '.join(str(part) for part in ret)
    return str(ret or '')


def _payload_redirect_url(payload: dict[str, Any]) -> str:
    data = _payload_data(payload)
    return str(data.get('url') or data.get('h5url') or '')


def _payload_result_info(payload: dict[str, Any]) -> dict[str, Any]:
    result_info = _payload_data(payload).get('resultInfo')
    return result_info if isinstance(result_info, dict) else {}


def _payload_next_page(payload: dict[str, Any]) -> Any:
    result_info = _payload_result_info(payload)
    next_page = result_info.get('nextPage')
    if next_page is not None:
        return next_page
    control_fields = result_info.get('searchResControlFields')
    if isinstance(control_fields, dict):
        return control_fields.get('nextPage')
    return None


def build_search_payload_diagnostics(*, response_url: str, payload: dict[str, Any], classification: SearchPayloadClassification, current_page_url: str = '') -> str:
    ret_text = _payload_ret_text(payload) or '-'
    redirect_url = _payload_redirect_url(payload) or '-'
    next_page = _payload_next_page(payload)
    has_next = classification.has_next_page if classification.has_next_page is not None else 'unknown'
    next_page_text = next_page if next_page is not None else 'unknown'
    return (
        f"state={classification.state}; response_url={response_url or '-'}; current_page_url={current_page_url or '-'}; ret={ret_text}; "
        f"redirect_url={redirect_url}; has_next_page={has_next}; next_page={next_page_text}"
    )


def classify_search_payload(payload: dict[str, Any]) -> SearchPayloadClassification:
    ret_text = _payload_ret_text(payload)
    data = _payload_data(payload)
    target_url = _payload_redirect_url(payload)
    result_info = _payload_result_info(payload)
    result_list = data.get('resultList')

    if 'RGV587_ERROR::SM' in ret_text:
        detail = f"ret={ret_text}; redirect_url={target_url or '-'}"
        return SearchPayloadClassification(
            state='risk_control',
            items=[],
            has_next_page=None,
            reason='search_risk_block',
            detail=detail,
        )
    if is_login_url(target_url):
        detail = f"redirect_url={target_url}; ret={ret_text or '-'}"
        return SearchPayloadClassification(
            state='login_redirect',
            items=[],
            has_next_page=None,
            reason='search_login_redirect',
            detail=detail,
        )

    has_next_page = result_info.get('hasNextPage')
    next_page = _payload_next_page(payload)
    if has_next_page is None and next_page is not None:
        has_next_page = bool(next_page)

    if isinstance(result_list, list):
        if has_next_page is None and result_list == []:
            has_next_page = False
        return SearchPayloadClassification(
            state='ok',
            items=result_list,
            has_next_page=bool(has_next_page) if has_next_page is not None else None,
        )

    detail = (
        f"ret={ret_text or '-'}; redirect_url={target_url or '-'}; "
        f"has_next_page={has_next_page if has_next_page is not None else 'unknown'}; "
        f"next_page={next_page if next_page is not None else 'unknown'}; missing resultList"
    )
    return SearchPayloadClassification(
        state='invalid_payload',
        items=[],
        has_next_page=bool(has_next_page) if has_next_page is not None else None,
        reason='search_invalid_payload',
        detail=detail,
    )


def extract_search_rows_from_payload(payload: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    result_list = _payload_data(payload).get('resultList') or []
    for item in result_list:
        main_data = item.get('data', {}).get('item', {}).get('main', {}).get('exContent', {}) or {}
        click_params = item.get('data', {}).get('item', {}).get('main', {}).get('clickParam', {}).get('args', {}) or {}
        title = str(main_data.get('title') or '未知标题')
        price_parts = main_data.get('price') or []
        if isinstance(price_parts, list):
            price = ''.join(str(part.get('text', '')) for part in price_parts if isinstance(part, dict)).replace('当前价', '').strip()
        else:
            price = '价格异常'
        if '万' in price:
            price = f"¥{float(price.replace('¥', '').replace('万', '')) * 10000:.0f}"
        area = str(main_data.get('area') or '地区未知')
        seller = str(main_data.get('userNickName') or '匿名卖家')
        raw_link = str(item.get('data', {}).get('item', {}).get('main', {}).get('targetUrl') or '')
        image_url = str(main_data.get('picUrl') or '')
        publish_time = str(click_params.get('publishTime') or '')
        item_id = str(main_data.get('itemId') or '未知ID')
        original_price = main_data.get('oriPrice') or '暂无'
        wants_count = click_params.get('wantNum', 'NaN')
        tags: list[str] = []
        if click_params.get('tag') == 'freeship':
            tags.append('包邮')
        for tag_item in (((main_data.get('fishTags') or {}).get('r1') or {}).get('tagList') or []):
            content = ((tag_item.get('data') or {}).get('content') or '') if isinstance(tag_item, dict) else ''
            if '验货宝' in str(content):
                tags.append('验货宝')
        rows.append({
            '商品标题': title,
            '当前售价': price,
            '商品原价': original_price,
            '“想要”人数': wants_count,
            '商品标签': tags,
            '发货地区': area,
            '卖家昵称': seller,
            '商品链接': raw_link.replace('fleamarket://', 'https://www.goofish.com/'),
            '发布时间': publish_time,
            '商品ID': item_id,
            '商品主图链接': image_url,
        })
    return rows


async def add_anti_detection_script(context: Any, *, enabled: bool) -> None:
    if enabled:
        await context.add_init_script(ANTI_DETECTION_SCRIPT)


def attach_response_collector(page: Any, predicate: Any) -> tuple[list[Any], Any]:
    responses: list[Any] = []

    def handle_response(response: Any) -> None:
        try:
            if predicate(response):
                responses.append(response)
        except Exception:
            return

    page.on('response', handle_response)

    def cleanup() -> None:
        remover = getattr(page, 'remove_listener', None) or getattr(page, 'off', None)
        if callable(remover):
            try:
                remover('response', handle_response)
            except Exception:
                pass

    return responses, cleanup


async def _load_response_payload(response: Any) -> dict[str, Any]:
    try:
        payload = await response.json()
    except Exception as exc:
        payload = {
            'ret': [f'RESPONSE_JSON_ERROR::{exc}'],
            'data': {},
        }
    return payload if isinstance(payload, dict) else {'ret': [f'RESPONSE_JSON_TYPE::{type(payload).__name__}'], 'data': {}}


async def select_preferred_search_response(responses: list[Any]) -> SearchResponseBundle:
    unique_responses: list[Any] = []
    seen_markers: set[int] = set()
    for response in responses:
        marker = id(response)
        if marker in seen_markers:
            continue
        seen_markers.add(marker)
        unique_responses.append(response)

    if not unique_responses:
        raise DiscoveryInvalidSearchPayloadError('search_response_missing')

    bundles: list[SearchResponseBundle] = []
    for response in unique_responses:
        payload = await _load_response_payload(response)
        classification = classify_search_payload(payload)
        bundles.append(SearchResponseBundle(response=response, payload=payload, classification=classification))

    state_rank = {
        'invalid_payload': 0,
        'risk_control': 1,
        'login_redirect': 2,
        'ok': 3,
    }
    selected = bundles[0]
    selected_score = (state_rank.get(selected.classification.state, -1), 0)
    for index, bundle in enumerate(bundles[1:], start=1):
        score = (state_rank.get(bundle.classification.state, -1), index)
        if score >= selected_score:
            selected = bundle
            selected_score = score
    return selected


async def dismiss_search_page_popups(page: Any) -> bool:
    close_icon = page.locator(SEARCH_POPUP_CLOSE_SELECTOR).first
    try:
        if not await close_icon.count():
            return False
        await close_icon.click(timeout=3000)
        return True
    except PlaywrightTimeoutError:
        return False
    except Exception:
        return False


async def stabilize_search_results_page(page: Any, *, delay_min: float, delay_max: float) -> None:
    await random_sleep(delay_min, delay_max)
    await page.evaluate("window.scrollBy(0, Math.random() * 400 + 150)")
    await random_sleep(delay_min, delay_max)


async def warmup_and_open_search_page(
    *,
    page: Any,
    keyword: str,
    expect_response: Any,
    warmup: GoofishWarmupOptions,
) -> SearchResponseBundle:
    if warmup.enabled:
        await page.goto('https://www.goofish.com/', wait_until='domcontentloaded', timeout=30000)
        await random_sleep(warmup.entry_delay_min, warmup.entry_delay_max)
        await page.evaluate("window.scrollBy(0, Math.random() * 500 + 200)")
        await random_sleep(warmup.entry_delay_min, warmup.entry_delay_max)

    search_url = f"https://www.goofish.com/search?{urlencode({'q': keyword})}"
    responses, cleanup = attach_response_collector(page, expect_response)
    try:
        async with page.expect_response(expect_response, timeout=30000) as response_info:
            await page.goto(search_url, wait_until='domcontentloaded', timeout=60000)
        first_response = await response_info.value
        responses.append(first_response)
        if is_login_url(page.url):
            raise DiscoveryLoginRequiredError(f'Login required: redirected to {page.url}')
        try:
            await page.wait_for_selector(SEARCH_READY_SELECTOR, timeout=15000)
        except PlaywrightTimeoutError as exc:
            if is_login_url(page.url):
                raise DiscoveryLoginRequiredError(f'Login required: redirected to {page.url}') from exc
            raise
        await stabilize_search_results_page(page, delay_min=1.0, delay_max=3.0)
        popup_closed = await dismiss_search_page_popups(page)
        if popup_closed:
            await stabilize_search_results_page(
                page,
                delay_min=warmup.entry_delay_min,
                delay_max=warmup.entry_delay_max,
            )
        else:
            await random_sleep(warmup.entry_delay_min, warmup.entry_delay_max)
        if is_login_url(page.url):
            raise DiscoveryLoginRequiredError(f'Login required: redirected to {page.url}')
        return await select_preferred_search_response(responses)
    finally:
        cleanup()


async def detect_search_page_risk(page: Any) -> str | None:
    baxia_dialog = page.locator(RISK_BAXIA_SELECTOR)
    middleware_widget = page.locator(RISK_MIDDLEWARE_SELECTOR)
    try:
        await baxia_dialog.wait_for(state='visible', timeout=2000)
        return 'baxia-dialog'
    except PlaywrightTimeoutError:
        pass
    try:
        await middleware_widget.wait_for(state='visible', timeout=2000)
        return 'J_MIDDLEWARE_FRAME_WIDGET'
    except PlaywrightTimeoutError:
        pass
    return None


async def ensure_search_page_safe(page: Any) -> None:
    risk_reason = await detect_search_page_risk(page)
    if risk_reason:
        raise DiscoveryRiskControlError(risk_reason)


async def wait_backoff(seconds: float) -> None:
    await asyncio.sleep(seconds)
