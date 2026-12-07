import asyncio
import unittest
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import main
from audit.llm_factory import LLMFactory
from core.models import LLMConfig


class AuditLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_both_stages_share_client_and_event_loop_and_close_on_error(self):
        for fail in (False, True):
            with self.subTest(fail=fail), ExitStack() as stack:
                sdk = SimpleNamespace(close=AsyncMock())
                stack.enter_context(patch("audit.llm_factory.AsyncOpenAI", return_value=sdk))
                client = LLMFactory.create_client(config=LLMConfig(
                    provider="deepseek", api_key="test-key", model="test-model"))
                stack.enter_context(patch.object(main.LLMFactory, "create_client", return_value=client))
                args = SimpleNamespace(d="source", o="output", b=2)
                seen = []

                async def stage(*args, **kwargs):
                    sdk.close.assert_not_awaited()
                    seen.append((kwargs["client"], asyncio.get_running_loop()))
                    if fail and len(seen) == 2:
                        raise ValueError("模拟模型错误")

                for name, result in (("scan_project_struct", object()), ("print_source_dir", "tree"),
                                     ("get_all_source_files_bfs", [])):
                    stack.enter_context(patch.object(main, name, return_value=result))
                stack.enter_context(patch.object(main.os.path, "exists", return_value=False))
                stack.enter_context(patch.object(main.nx, "read_graphml", return_value=object()))
                stack.enter_context(patch.object(main, "async_run_agent_1", side_effect=stage))
                stack.enter_context(patch.object(main, "async_run_agent_2", side_effect=stage))
                if fail:
                    with self.assertRaisesRegex(ValueError, "模拟模型错误"):
                        await main.async_main(args)
                else:
                    await main.async_main(args)
                self.assertEqual(seen, [(client, asyncio.get_running_loop())] * 2)
                sdk.close.assert_awaited_once()

    async def test_batch_waits_for_other_requests_before_propagating_error(self):
        completed = []

        async def request(source, client):
            if source == "bad":
                raise ValueError("模拟请求失败")
            await asyncio.sleep(0)
            completed.append(source)
            return []

        with patch.object(main, "agent_1", side_effect=request):
            with self.assertRaisesRegex(ValueError, "模拟请求失败"):
                await main.async_run_agent_1(["bad", "good"], "unused", client=object())
        self.assertEqual(completed, ["good"])
