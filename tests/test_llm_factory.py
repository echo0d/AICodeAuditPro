"""使用本地 HTTP mock 验证适配协议，不发送真实 API 请求。"""
import json
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from openai import AsyncAzureOpenAI, AsyncOpenAI
from pydantic import ValidationError

from audit.llm_factory import LLMFactory
from core.models import LLMConfig


class LLMTests(unittest.IsolatedAsyncioTestCase):
    def config(self, **overrides):
        values = dict(provider="deepseek", api_key="test-key", model="test-model")
        values.update(overrides)
        return LLMConfig(**values)

    def response(self, content="结果", finish_reason="stop"):
        return dict(id="test", object="chat.completion", created=0, model="test-model",
                    choices=[dict(index=0, finish_reason=finish_reason,
                                  message=dict(role="assistant", content=content))])

    async def request(self, config, response=None):
        seen = []

        def handler(request):
            seen.append(request)
            return httpx.Response(200, json=response if response is not None else self.response())

        def constructor(**kwargs):
            cls = AsyncAzureOpenAI if config.provider == "azure" else AsyncOpenAI
            return cls(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)), **kwargs)

        target = "AsyncAzureOpenAI" if config.provider == "azure" else "AsyncOpenAI"
        with patch(f"audit.llm_factory.{target}", side_effect=constructor):
            async with LLMFactory.create_client(config=config) as client:
                result = await client.chat_completion([dict(role="user", content="代码")])
            self.assertTrue(client.client.is_closed())
        return result, seen[0]

    async def test_compatible_vendors_share_adapter_and_keep_model(self):
        for provider in ("openai", "qwen", "glm", "deepseek", "openai_compatible"):
            with self.subTest(provider=provider):
                result, request = await self.request(self.config(
                    provider=provider, base_url="https://example.invalid/v1"))
                self.assertEqual(result, "结果")
                self.assertEqual(str(request.url), "https://example.invalid/v1/chat/completions")
                payload = json.loads(request.content)
                self.assertEqual(payload["model"], "test-model")
                self.assertEqual(payload["max_tokens"], 4000)

    async def test_alternative_output_limit_parameter(self):
        _, request = await self.request(self.config(token_parameter="max_completion_tokens"))
        payload = json.loads(request.content)
        self.assertEqual(payload["max_completion_tokens"], 4000)
        self.assertNotIn("max_tokens", payload)

    async def test_azure_uses_deployment_path_and_api_version(self):
        _, request = await self.request(self.config(
            provider="azure", endpoint="https://example.invalid", api_version="2024-02-01"))
        self.assertEqual(request.url.path, "/openai/deployments/test-model/chat/completions")
        self.assertEqual(request.url.params["api-version"], "2024-02-01")

    async def test_empty_and_truncated_output_is_rejected(self):
        cases = [self.response(content=None), self.response(content=" "),
                 self.response(finish_reason="length"), dict(choices=[])]
        for response in cases:
            with self.subTest(response=response), self.assertRaises(ValueError):
                await self.request(self.config(), response)

    async def test_missing_azure_settings_fail_before_request(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaisesRegex(ValueError, "endpoint"):
            LLMFactory.create_client(config=self.config(provider="azure"))

    async def test_custom_provider_requires_url(self):
        with self.assertRaisesRegex(ValueError, "base_url"):
            LLMFactory.create_client(config=self.config(provider="openai_compatible"))

    async def test_explicit_environment_variable_takes_precedence(self):
        config = self.config(api_key_env="AUDIT_TEST_KEY")
        with patch.dict(os.environ, {"AUDIT_TEST_KEY": "environment-key"}):
            async with LLMFactory.create_client(config=config) as client:
                self.assertEqual(client.client.api_key, "environment-key")
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            LLMFactory.create_client(config=config)

    async def test_provider_normalization_and_unknown_provider(self):
        async with LLMFactory.create_client(config=self.config(provider=" DeepSeek ")) as client:
            self.assertEqual(client.provider, "deepseek")
        with self.assertRaisesRegex(ValueError, "不支持"):
            LLMFactory.create_client(config=self.config(provider="unknown"))

    async def test_claude_system_and_multiple_text_blocks(self):
        sdk = SimpleNamespace(messages=SimpleNamespace(create=AsyncMock(return_value=SimpleNamespace(
            stop_reason="end_turn", content=[SimpleNamespace(type="thinking"),
                SimpleNamespace(type="text", text="第一段"), SimpleNamespace(type="text", text="第二段")]))),
            close=AsyncMock())
        with patch("anthropic.AsyncAnthropic", return_value=sdk):
            async with LLMFactory.create_client(config=self.config(provider="anthropic")) as client:
                result = await client.chat_completion([
                    dict(role="system", content="规则一"), dict(role="system", content="规则二"),
                    dict(role="user", content="代码")])
                self.assertEqual(result, "第一段\n第二段")
                kwargs = sdk.messages.create.call_args.kwargs
                self.assertEqual(kwargs["system"], "规则一\n\n规则二")
                self.assertEqual(len(kwargs["messages"]), 1)
                await client.chat_completion([dict(role="user", content="代码")])
                self.assertNotIn("system", sdk.messages.create.call_args.kwargs)
        sdk.close.assert_awaited_once()

    async def test_claude_empty_or_truncated_response_is_rejected(self):
        for reason, content in (("end_turn", []), ("max_tokens", [SimpleNamespace(type="text", text="部分")])):
            sdk = SimpleNamespace(messages=SimpleNamespace(create=AsyncMock(
                return_value=SimpleNamespace(stop_reason=reason, content=content))), close=AsyncMock())
            with patch("anthropic.AsyncAnthropic", return_value=sdk):
                async with LLMFactory.create_client(config=self.config(provider="anthropic")) as client:
                    with self.assertRaises(ValueError):
                        await client.chat_completion([dict(role="user", content="代码")])

    async def test_missing_optional_claude_dependency(self):
        with patch.dict(sys.modules, {"anthropic": None}), self.assertRaisesRegex(ImportError, "pip install anthropic"):
            LLMFactory.create_client(config=self.config(provider="anthropic"))

    async def test_invalid_numeric_config_is_rejected(self):
        for field in ("timeout", "max_tokens", "input_chunk_chars"):
            with self.subTest(field=field), self.assertRaises(ValidationError):
                self.config(**{field: 0})


if __name__ == "__main__":
    unittest.main()
