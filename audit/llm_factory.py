"""按接口协议适配 LLM；厂商名称仅用于选择默认配置。"""
import os
from typing import Dict, List, Optional

from openai import AsyncAzureOpenAI, AsyncOpenAI

from core.models import LLMConfig


class BaseLLMClient:
    def __init__(self, config: LLMConfig, provider: str):
        self.config = config
        self.provider = provider
        default_env = "AZURE_OPENAI_API_KEY" if provider == "azure" else f"{provider.upper()}_API_KEY"
        env_name = config.api_key_env or default_env
        # 显式指定环境变量时不回退到明文配置，避免使用错误的凭据。
        self.api_key = os.getenv(env_name) if config.api_key_env else (
            config.api_key or os.getenv(env_name)
        )
        if not self.api_key:
            raise ValueError(f"请配置 {env_name} 环境变量或 llm.api_key")
        self.client = self._create_client()

    def _client_options(self):
        return dict(api_key=self.api_key, timeout=self.config.timeout,
                    max_retries=self.config.max_retries)

    def _create_client(self):
        raise NotImplementedError

    async def chat_completion(self, messages: List[Dict[str, str]]) -> str:
        raise NotImplementedError

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_value, traceback):
        await self.client.close()


class OpenAIClient(BaseLLMClient):
    """OpenAI Chat Completions 及其兼容接口。"""
    DEFAULT_URLS = {
        "openai": "https://api.openai.com/v1",
        "qwen": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "glm": "https://open.bigmodel.cn/api/paas/v4",
        "deepseek": "https://api.deepseek.com",
    }

    def _create_client(self):
        base_url = self.config.base_url or self.DEFAULT_URLS.get(self.provider)
        if not base_url:
            raise ValueError("openai_compatible 需要设置 llm.base_url")
        return AsyncOpenAI(base_url=base_url, **self._client_options())

    async def chat_completion(self, messages: List[Dict[str, str]]) -> str:
        response = await self.client.chat.completions.create(
            model=self.config.model,
            messages=messages,
            **{self.config.token_parameter: self.config.max_tokens},
        )
        if not response.choices:
            raise ValueError(f"{self.provider} 返回了空 choices")
        choice = response.choices[0]
        if choice.finish_reason == "length":
            raise ValueError(f"{self.provider} 输出被截断，请增加 llm.max_tokens 或缩小输入")
        text = choice.message.content
        if not text or not text.strip():
            raise ValueError(f"{self.provider} 没有返回可用文本")
        return text


class AnthropicClient(BaseLLMClient):
    def _create_client(self):
        try:
            from anthropic import AsyncAnthropic
        except ImportError as exc:
            raise ImportError("使用 Claude 请安装 anthropic：pip install anthropic") from exc
        options = self._client_options()
        if self.config.base_url:
            options["base_url"] = self.config.base_url
        return AsyncAnthropic(**options)

    async def chat_completion(self, messages: List[Dict[str, str]]) -> str:
        system = []
        conversation = []
        for message in messages:
            if message["role"] == "system":
                system.append(message["content"])
            elif message["role"] in ("user", "assistant"):
                conversation.append(message)
            else:
                raise ValueError(f"文本审计暂不支持 Claude 消息角色：{message['role']}")
        options = dict(model=self.config.model, max_tokens=self.config.max_tokens,
                       messages=conversation)
        if system:
            options["system"] = "\n\n".join(system)
        response = await self.client.messages.create(**options)
        if response.stop_reason == "max_tokens":
            raise ValueError("Claude 输出被截断，请增加 llm.max_tokens 或缩小输入")
        text = "\n".join(block.text for block in response.content if block.type == "text")
        if not text.strip():
            raise ValueError("Claude 没有返回可用文本")
        return text


class AzureClient(OpenAIClient):
    """Azure 的带 api-version 的部署接口，model 填写部署名称。"""
    def _create_client(self):
        endpoint = self.config.endpoint or self.config.base_url or os.getenv("AZURE_OPENAI_ENDPOINT")
        api_version = self.config.api_version or os.getenv("OPENAI_API_VERSION")
        if not endpoint or not api_version:
            raise ValueError("Azure 需要配置 llm.endpoint 和 llm.api_version")
        return AsyncAzureOpenAI(azure_endpoint=endpoint, api_version=api_version,
                               **self._client_options())


class LLMFactory:
    _PROVIDERS = {
        "openai": OpenAIClient,
        "openai_compatible": OpenAIClient,
        "anthropic": AnthropicClient,
        "azure": AzureClient,
        "qwen": OpenAIClient,
        "glm": OpenAIClient,
        "deepseek": OpenAIClient,
    }

    @classmethod
    def create_client(cls, provider: Optional[str] = None,
                      config: Optional[LLMConfig] = None) -> BaseLLMClient:
        if config is None:
            from core import C
            config = C.llm
        provider = (provider if provider is not None else config.provider).strip().lower()
        if provider not in cls._PROVIDERS:
            raise ValueError(f"不支持的 LLM 提供商：{provider}；可选：{', '.join(cls._PROVIDERS)}")
        return cls._PROVIDERS[provider](config, provider)

    @classmethod
    def get_supported_providers(cls) -> List[str]:
        return list(cls._PROVIDERS)

    @classmethod
    def is_provider_supported(cls, provider: str) -> bool:
        return provider.strip().lower() in cls._PROVIDERS
