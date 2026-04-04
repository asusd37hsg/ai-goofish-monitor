"""Discovery crawler and payload parsers."""
from __future__ import annotations

import json
import os
from typing import Any, AsyncIterator
from urllib.parse import urlsplit

from playwright.async_api import TimeoutError as PlaywrightTimeoutError, async_playwright

from src.config import DETAIL_API_URL_PATTERN, RUN_HEADLESS, STATE_FILE
from src.scraper import (
    _build_context_overrides,
    _build_extra_headers,
    _clean_kwargs,
    _default_context_options,
    _resolve_browser_channel,
    scrape_user_profile,
)
from src.services.goofish_runtime import (
    DiscoveryInvalidSearchPayloadError,
    DiscoveryLoginRequiredError,
    DiscoveryRiskControlError,
    GoofishWarmupOptions,
    SearchPayloadClassification,
    SearchResponseBundle,
    add_anti_detection_script,
    build_search_payload_diagnostics,
    classify_search_payload,
    ensure_search_page_safe,
    extract_search_rows_from_payload,
    is_login_url,
    warmup_and_open_search_page,
)
from src.services.search_pagination import advance_search_page, is_search_results_response
from src.utils import random_sleep, safe_get

from extensions.discovery.config import DiscoveryCrawlerSettings
from extensions.discovery.types import (
    DiscoveryCrawlerPort,
    DiscoveryItemDetail,
    DiscoverySearchItem,
    DiscoverySearchPage,
    DiscoverySellerItem,
    DiscoverySellerProfile,
)


DEFAULT_DISCOVERY_CRAWLER_SETTINGS = DiscoveryCrawlerSettings()


def _coerce_price(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value).replace('¥', '').replace(',', '').strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None



def _coerce_int(value: Any) -> int | None:
    if value in (None, '', 'NaN', '-'):
        return None
    try:
        return int(float(str(value)))
    except ValueError:
        return None



def _resolve_origin(snapshot_data: dict[str, Any]) -> str:
    page_url = str(snapshot_data.get('pageUrl') or snapshot_data.get('page', {}).get('pageUrl') or 'https://www.goofish.com/')
    parsed = urlsplit(page_url)
    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}"
    return 'https://www.goofish.com'


def _build_storage_state(snapshot_data: dict[str, Any]) -> dict[str, Any]:
    cookies = snapshot_data.get('cookies', [])
    storage = snapshot_data.get('storage') if isinstance(snapshot_data.get('storage'), dict) else {}
    origins: list[dict[str, Any]] = []
    if storage:
        origin_entry: dict[str, Any] = {'origin': _resolve_origin(snapshot_data)}
        local_values = storage.get('local') if isinstance(storage.get('local'), dict) else {}
        if local_values:
            origin_entry['localStorage'] = [
                {'name': str(key), 'value': str(value)} for key, value in local_values.items()
            ]
        if origin_entry.get('localStorage'):
            origins.append(origin_entry)
    storage_state: dict[str, Any] = {'cookies': cookies}
    if origins:
        storage_state['origins'] = origins
    return storage_state


def _build_session_storage_script(snapshot_data: dict[str, Any]) -> str | None:
    storage = snapshot_data.get('storage') if isinstance(snapshot_data.get('storage'), dict) else {}
    session_values = storage.get('session') if isinstance(storage.get('session'), dict) else {}
    if not session_values:
        return None
    payload = json.dumps({'origin': _resolve_origin(snapshot_data), 'values': session_values}, ensure_ascii=False)
    return f"""
    (() => {{
        const payload = {payload};
        if (window.location.origin !== payload.origin) {{
            return;
        }}
        for (const [key, value] of Object.entries(payload.values || {{}})) {{
            try {{
                window.sessionStorage.setItem(String(key), String(value));
            }} catch (error) {{
                console.warn('sessionStorage restore failed', error);
            }}
        }}
    }})();
    """



def build_search_items_from_parsed(*, keyword: str, page_index: int, parsed_items: list[dict[str, Any]]) -> list[DiscoverySearchItem]:
    items: list[DiscoverySearchItem] = []
    for row in parsed_items:
        items.append(
            DiscoverySearchItem(
                source_keyword=keyword,
                page_index=page_index,
                item_id=str(row.get('商品ID') or '') or None,
                title=str(row.get('商品标题') or ''),
                price=_coerce_price(row.get('当前售价')),
                price_text=str(row.get('当前售价') or '') or None,
                wants_count=_coerce_int(row.get('“想要”人数')),
                seller_nickname=str(row.get('卖家昵称') or '') or None,
                item_url=str(row.get('商品链接') or '') or None,
                image_url=str(row.get('商品主图链接') or row.get('商品主图') or '') or None,
                raw_payload=row,
            )
        )
    return items



def parse_detail_payload(detail_json: dict[str, Any], fallback_item: DiscoverySearchItem) -> DiscoveryItemDetail:
    item_do = detail_json.get('data', {}).get('itemDO', {}) or {}
    seller_do = detail_json.get('data', {}).get('sellerDO', {}) or {}
    image_infos = item_do.get('imageInfos') or []
    image_urls = [str(entry.get('url')) for entry in image_infos if isinstance(entry, dict) and entry.get('url')]
    description = item_do.get('desc') or item_do.get('description') or item_do.get('content')
    return DiscoveryItemDetail(
        item_id=str(item_do.get('itemId') or fallback_item.item_id or '') or None,
        title=str(item_do.get('title') or fallback_item.title),
        description=str(description) if description is not None else None,
        seller_id=str(seller_do.get('sellerId') or '') or None,
        seller_nickname=str(seller_do.get('nick') or seller_do.get('displayName') or fallback_item.seller_nickname or '') or None,
        wants_count=_coerce_int(item_do.get('wantCnt')),
        view_count=_coerce_int(item_do.get('browseCnt')),
        seller_feedback_count=(
            _coerce_int(seller_do.get('rateCnt'))
            if seller_do.get('rateCnt') not in (None, '', 'NaN', '-')
            else _coerce_int(seller_do.get('sellerRateCount'))
        ),
        image_url=(image_urls[0] if image_urls else fallback_item.image_url),
        image_urls=image_urls,
        item_url=fallback_item.item_url,
        raw_payload=detail_json,
    )


class DiscoveryCrawler(DiscoveryCrawlerPort):
    def __init__(
        self,
        state_file: str = STATE_FILE,
        settings: DiscoveryCrawlerSettings | None = None,
        *,
        proxy_server: str | None = None,
        account_state_dir: str | None = None,
    ) -> None:
        self._state_file = state_file
        self._settings = settings or DiscoveryCrawlerSettings()
        self._proxy_server = proxy_server
        self._account_state_dir = account_state_dir
        self._playwright = None
        self._browser = None
        self._context = None
        self._last_search_stop_reason: str | None = None

    def startup_precheck(self) -> None:
        from src.services.login_state_resolver import resolve_login_state_file

        if self._state_file and os.path.exists(self._state_file):
            return
        resolved = resolve_login_state_file(state_dir=self._account_state_dir)
        self._state_file = resolved.path

    async def open(self) -> None:
        self.startup_precheck()
        with open(self._state_file, 'r', encoding='utf-8') as handle:
            snapshot_data = json.load(handle)
        self._playwright = await async_playwright().start()
        launch_kwargs: dict[str, Any] = {
            'headless': RUN_HEADLESS,
            'args': [
                '--disable-blink-features=AutomationControlled',
                '--disable-dev-shm-usage',
                '--no-sandbox',
                '--disable-setuid-sandbox',
                '--disable-web-security',
                '--disable-features=IsolateOrigins,site-per-process',
            ],
            'channel': _resolve_browser_channel(),
        }
        if self._proxy_server:
            launch_kwargs['proxy'] = {'server': self._proxy_server}
        self._browser = await self._playwright.chromium.launch(**launch_kwargs)
        context_kwargs = _default_context_options()
        storage_state_arg: Any = self._state_file
        session_storage_script = None
        if isinstance(snapshot_data, dict):
            if any(key in snapshot_data for key in ('env', 'headers', 'page', 'storage')):
                storage_state_arg = _build_storage_state(snapshot_data)
                context_kwargs.update(_build_context_overrides(snapshot_data))
                extra_headers = _build_extra_headers(snapshot_data.get('headers'))
                if extra_headers:
                    context_kwargs['extra_http_headers'] = extra_headers
                session_storage_script = _build_session_storage_script(snapshot_data)
            else:
                storage_state_arg = snapshot_data
        self._context = await self._browser.new_context(storage_state=storage_state_arg, **_clean_kwargs(context_kwargs))
        await add_anti_detection_script(self._context, enabled=self._settings.anti_detection_enabled)
        if session_storage_script:
            await self._context.add_init_script(session_storage_script)

    def take_last_search_stop_reason(self) -> str | None:
        reason = self._last_search_stop_reason
        self._last_search_stop_reason = None
        return reason

    async def close(self) -> None:
        if self._context is not None:
            await self._context.close()
            self._context = None
        if self._browser is not None:
            await self._browser.close()
            self._browser = None
        if self._playwright is not None:
            await self._playwright.stop()
            self._playwright = None

    @staticmethod
    def _log_search_diagnostics(*, keyword: str, page_index: int, bundle: SearchResponseBundle) -> None:
        diagnostics = build_search_payload_diagnostics(
            response_url=str(getattr(bundle.response, 'url', '') or ''),
            payload=bundle.payload,
            classification=bundle.classification,
            current_page_url=str(getattr(bundle.response, 'frame', None).url if getattr(bundle.response, 'frame', None) else ''),
        )
        print(f"LOG: (discovery:{keyword}:{page_index}) 搜索响应诊断: {diagnostics}")

    async def _parse_search_bundle(
        self,
        *,
        keyword: str,
        page_index: int,
        bundle: SearchResponseBundle,
    ) -> tuple[SearchPayloadClassification, list[dict[str, Any]]]:
        classification = bundle.classification
        self._log_search_diagnostics(keyword=keyword, page_index=page_index, bundle=bundle)
        if classification.state == 'risk_control':
            raise DiscoveryRiskControlError(classification.detail or classification.reason or 'search_risk_block')
        if classification.state == 'login_redirect':
            raise DiscoveryLoginRequiredError(classification.detail or classification.reason or 'search_login_redirect')
        if classification.state != 'ok':
            raise DiscoveryInvalidSearchPayloadError(classification.detail or classification.reason or 'search_invalid_payload')
        parsed_rows = extract_search_rows_from_payload(bundle.payload)
        print(f"LOG: (discovery:{keyword}:{page_index}) 成功解析到 {len(parsed_rows)} 条商品基础信息。")
        return classification, parsed_rows

    async def iter_search_pages(self, *, keyword: str, max_pages: int) -> AsyncIterator[DiscoverySearchPage]:
        if self._context is None:
            raise RuntimeError('Crawler is not opened.')
        page = await self._context.new_page()
        self._last_search_stop_reason = None
        try:
            bundle = await warmup_and_open_search_page(
                page=page,
                keyword=keyword,
                expect_response=is_search_results_response,
                warmup=GoofishWarmupOptions(
                    enabled=self._settings.warmup_homepage,
                    entry_delay_min=self._settings.search_entry_delay_min,
                    entry_delay_max=self._settings.search_entry_delay_max,
                ),
            )
            if self._settings.risk_guard_enabled:
                await ensure_search_page_safe(page)
            for page_index in range(1, max_pages + 1):
                classification, parsed_rows = await self._parse_search_bundle(
                    keyword=keyword,
                    page_index=page_index,
                    bundle=bundle,
                )
                yield DiscoverySearchPage(
                    source_keyword=keyword,
                    page_index=page_index,
                    items=build_search_items_from_parsed(keyword=keyword, page_index=page_index, parsed_items=parsed_rows),
                    raw_payload=bundle.payload,
                )
                if page_index >= max_pages:
                    break
                result = await advance_search_page(
                    page=page,
                    page_num=page_index + 1,
                    page_has_next_by_payload=classification.has_next_page if self._settings.use_payload_has_next_page else None,
                    current_page_had_items=bool(parsed_rows),
                    current_page_valid_payload=classification.state == 'ok',
                    current_page_risk_blocked=classification.state == 'risk_control',
                    current_page_login_redirected=classification.state == 'login_redirect',
                )
                if not result.advanced or result.response is None:
                    self._last_search_stop_reason = result.stop_reason
                    break
                payload = await result.response.json()
                if not isinstance(payload, dict):
                    payload = {'ret': [f'RESPONSE_JSON_TYPE::{type(payload).__name__}'], 'data': {}}
                bundle = SearchResponseBundle(
                    response=result.response,
                    payload=payload,
                    classification=classify_search_payload(payload),
                )
                if self._settings.risk_guard_enabled:
                    await ensure_search_page_safe(page)
        finally:
            await page.close()

    async def fetch_item_detail(self, item: DiscoverySearchItem) -> DiscoveryItemDetail:
        if self._context is None:
            raise RuntimeError('Crawler is not opened.')
        if not item.item_url:
            raise ValueError('item_url is required for detail fetching')
        page = await self._context.new_page()
        try:
            await random_sleep(self._settings.detail_entry_delay_min, self._settings.detail_entry_delay_max)
            async with page.expect_response(lambda r: DETAIL_API_URL_PATTERN in r.url, timeout=25000) as detail_info:
                await page.goto(item.item_url, wait_until='domcontentloaded', timeout=25000)
            if is_login_url(page.url):
                raise DiscoveryLoginRequiredError(f'Login required: redirected to {page.url}')
            detail_response = await detail_info.value
            if not detail_response.ok:
                raise RuntimeError(f'Detail response failed: {detail_response.status}')
            detail_json = await detail_response.json()
            ret_string = str(await safe_get(detail_json, 'ret', default=[]))
            if 'FAIL_SYS_USER_VALIDATE' in ret_string:
                raise DiscoveryRiskControlError('FAIL_SYS_USER_VALIDATE')
            redirect_url = str((detail_json.get('data') or {}).get('url') or (detail_json.get('data') or {}).get('h5url') or '')
            if is_login_url(redirect_url):
                raise DiscoveryLoginRequiredError(f'Login required: redirected to {redirect_url}')
            return parse_detail_payload(detail_json, item)
        except PlaywrightTimeoutError as exc:
            raise RuntimeError('detail page timeout') from exc
        finally:
            await page.close()

    async def fetch_seller_profile(self, *, seller_id: str) -> DiscoverySellerProfile:
        if self._context is None:
            raise RuntimeError('Crawler is not opened.')
        raw_profile = await scrape_user_profile(self._context, seller_id)
        items = [
            self._build_seller_item(item)
            for item in (raw_profile.get('卖家发布的商品列表') or [])
            if isinstance(item, dict)
        ]
        seller_url = f'https://www.goofish.com/personal?userId={seller_id}'
        return DiscoverySellerProfile(
            seller_id=seller_id,
            seller_nickname=str(raw_profile.get('卖家昵称') or '') or None,
            seller_url=seller_url,
            feedback_count=_coerce_int(raw_profile.get('卖家收到的评价总数')) or 0,
            introduction=str(raw_profile.get('卖家个性签名') or '') or None,
            items=items,
            ratings=list(raw_profile.get('卖家收到的评价列表') or []),
            raw_payload=raw_profile,
        )

    @staticmethod
    def _build_seller_item(raw_item: dict[str, Any]) -> DiscoverySellerItem:
        item_id = str(raw_item.get('商品ID') or '') or None
        item_url = f'https://www.goofish.com/item?id={item_id}' if item_id else None
        price = _coerce_price(raw_item.get('商品价格'))
        return DiscoverySellerItem(
            item_id=item_id,
            title=str(raw_item.get('商品标题') or ''),
            price=price,
            price_text=str(raw_item.get('商品价格') or '') or None,
            status=str(raw_item.get('商品状态') or '') or None,
            image_url=str(raw_item.get('商品主图') or '') or None,
            item_url=item_url,
            raw_payload=raw_item,
        )
