"""Discovery AI bridge with strict validation and retry controls."""
from __future__ import annotations

import asyncio
import json
from typing import Any

from pydantic import ValidationError

from extensions.discovery.ai_errors import (
    DiscoveryAIEmptyResponseError,
    DiscoveryAIJSONParseError,
    DiscoveryAIRequestError,
    DiscoveryAISchemaError,
)
from extensions.discovery.config import DiscoveryAISettings
from extensions.discovery.prompts import build_discovery_ai_prompt
from extensions.discovery.types import (
    DiscoveryAIEvidence,
    DiscoveryAIResult,
    DiscoveryItemDetail,
    DiscoverySearchItem,
    DiscoveryStage1Result,
)
from src.config import MODEL_NAME, client
from src.services.ai_request_compat import (
    CHAT_COMPLETIONS_API_MODE,
    RESPONSES_API_MODE,
    build_ai_request_params,
    create_ai_response_async,
    is_chat_completions_api_unsupported_error,
    is_json_output_unsupported_error,
    is_responses_api_unsupported_error,
    is_temperature_unsupported_error,
    remove_temperature_param,
)
from src.services.ai_response_parser import EmptyAIResponseError, extract_ai_response_content, parse_ai_response_json


class DiscoveryAIBridge:
    def __init__(
        self,
        ai_client: Any = client,
        model_name: str | None = MODEL_NAME,
        settings: DiscoveryAISettings | None = None,
    ) -> None:
        self._client = ai_client
        self._model_name = model_name
        self._settings = settings or DiscoveryAISettings()

    async def evaluate_item(
        self,
        *,
        search_item: DiscoverySearchItem,
        item_detail: DiscoveryItemDetail,
        stage1_result: DiscoveryStage1Result,
    ) -> DiscoveryAIResult:
        if self._client is None or not self._model_name:
            raise DiscoveryAIRequestError('Discovery AI client is not configured.')

        prompt = build_discovery_ai_prompt(
            search_item=search_item,
            item_detail=item_detail,
            stage1_result=stage1_result,
        )
        last_error: Exception | None = None
        max_retries = int(self._settings.max_retries)
        for attempt in range(max_retries):
            try:
                content = await self._request_json(prompt)
                return self._parse_result(content)
            except (DiscoveryAIRequestError, DiscoveryAIJSONParseError, DiscoveryAISchemaError) as exc:
                last_error = exc
                if attempt >= max_retries - 1:
                    raise
                backoff_ms = int(self._settings.retry_backoff_ms)
                if backoff_ms > 0:
                    await asyncio.sleep((backoff_ms / 1000.0) * (attempt + 1))
        if last_error is not None:
            raise last_error
        raise DiscoveryAIRequestError('Discovery AI request failed with unknown reason.')

    def _parse_result(self, content: str) -> DiscoveryAIResult:
        try:
            payload = parse_ai_response_json(content)
        except json.JSONDecodeError as exc:
            raise DiscoveryAIJSONParseError(f'Discovery AI response JSON parse failed: {exc}') from exc
        if not isinstance(payload, dict):
            raise DiscoveryAISchemaError('Discovery AI response root must be object.')

        repair_meta: dict[str, Any] | None = None
        if self._settings.allow_summary_repair and 'summary' not in payload:
            repair_meta = {'repaired': True, 'repair_fields': ['summary'], 'validation_error': 'missing summary'}
            payload['summary'] = self._build_summary(payload)

        evidence_payload = payload.get('evidence')
        if not isinstance(evidence_payload, dict):
            raise DiscoveryAISchemaError('Discovery AI response missing evidence object.')
        try:
            payload['evidence'] = DiscoveryAIEvidence(**evidence_payload)
            result = DiscoveryAIResult(**payload)
        except ValidationError as exc:
            raise DiscoveryAISchemaError(f'Discovery AI schema validation failed: {exc}') from exc
        if repair_meta is not None:
            result = result.model_copy(update={'meta': {**result.meta, **repair_meta}})
        return result

    @staticmethod
    def _build_summary(payload: dict[str, Any]) -> str:
        hard_filter_reason = str(payload.get('hard_filter_reason') or '').strip()
        if hard_filter_reason:
            return f'判定淘汰：{hard_filter_reason}'
        virtual_level = str(payload.get('virtual_level') or '').strip() or 'unknown'
        copyable_level = str(payload.get('copyable_level') or '').strip() or 'unknown'
        return f'判定结果：virtual={virtual_level}，copyable={copyable_level}'

    async def _request_json(self, prompt: str) -> str:
        api_mode = CHAT_COMPLETIONS_API_MODE
        use_json_output = True
        use_temperature = True
        for _ in range(4):
            request_params = build_ai_request_params(
                api_mode,
                model=self._model_name,
                messages=[{'role': 'user', 'content': prompt}],
                temperature=0.1,
                max_output_tokens=1200,
                enable_json_output=use_json_output,
            )
            if not use_temperature:
                request_params = remove_temperature_param(request_params)
            try:
                response = await create_ai_response_async(self._client, api_mode, request_params)
                return extract_ai_response_content(response)
            except EmptyAIResponseError as exc:
                raise DiscoveryAIEmptyResponseError(str(exc)) from exc
            except Exception as exc:
                changed = False
                if api_mode == CHAT_COMPLETIONS_API_MODE and is_chat_completions_api_unsupported_error(exc):
                    api_mode = RESPONSES_API_MODE
                    changed = True
                elif api_mode == RESPONSES_API_MODE and is_responses_api_unsupported_error(exc):
                    api_mode = CHAT_COMPLETIONS_API_MODE
                    changed = True
                if use_json_output and is_json_output_unsupported_error(exc):
                    use_json_output = False
                    changed = True
                if use_temperature and is_temperature_unsupported_error(exc):
                    use_temperature = False
                    changed = True
                if changed:
                    continue
                raise DiscoveryAIRequestError(str(exc)) from exc
        raise DiscoveryAIRequestError('Discovery AI request failed after compatibility retries.')

