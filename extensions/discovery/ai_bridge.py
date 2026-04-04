"""Discovery AI bridge with strict JSON validation."""
from __future__ import annotations

from typing import Any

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

from extensions.discovery.prompts import build_discovery_ai_prompt
from extensions.discovery.types import DiscoveryAIEvidence, DiscoveryAIResult, DiscoveryItemDetail, DiscoverySearchItem, DiscoveryStage1Result


class DiscoveryAIBridge:
    def __init__(self, ai_client: Any = client, model_name: str | None = MODEL_NAME) -> None:
        self._client = ai_client
        self._model_name = model_name

    async def evaluate_item(
        self,
        *,
        search_item: DiscoverySearchItem,
        item_detail: DiscoveryItemDetail,
        stage1_result: DiscoveryStage1Result,
    ) -> DiscoveryAIResult:
        if self._client is None or not self._model_name:
            raise RuntimeError('Discovery AI client is not configured.')

        prompt = build_discovery_ai_prompt(
            search_item=search_item,
            item_detail=item_detail,
            stage1_result=stage1_result,
        )
        content = await self._request_json(prompt)
        payload = parse_ai_response_json(content)
        evidence_payload = payload.get('evidence')
        if not isinstance(evidence_payload, dict):
            raise ValueError('Discovery AI response missing evidence object.')
        payload['evidence'] = DiscoveryAIEvidence(**evidence_payload)
        return DiscoveryAIResult(**payload)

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
            except EmptyAIResponseError:
                continue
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
                if not changed:
                    raise
        raise RuntimeError('Discovery AI request failed after compatibility retries.')
