import unittest
from unittest.mock import patch

from app.modules.ai import client as ai_client


class FakeMessage:
    def __init__(self, content: str):
        self.content = content


class FakeChoice:
    def __init__(self, content: str):
        self.message = FakeMessage(content)


class FakeResponse:
    def __init__(self, content: str):
        self.choices = [FakeChoice(content)]


class FakeCompletions:
    def __init__(self):
        self.models: list[str] = []

    def create(self, *, model: str, **_kwargs):
        self.models.append(model)
        if model == "broken-model":
            raise RuntimeError("model has no quota")
        return FakeResponse(f"{model}: ok")


class FakeChat:
    def __init__(self):
        self.completions = FakeCompletions()


class FakeClient:
    def __init__(self):
        self.chat = FakeChat()


class AiClientTest(unittest.TestCase):
    def test_chat_text_tries_fallback_models_when_primary_model_fails(self):
        fake_client = FakeClient()

        with (
            patch.object(ai_client, "get_ai_client", return_value=fake_client),
            patch.object(ai_client.settings, "dashscope_model", "broken-model"),
            patch.object(ai_client.settings, "dashscope_fallback_models", "qwen3.7-plus,deepseek-v4-flash", create=True),
        ):
            with self.assertLogs("app.modules.ai.client", level="ERROR") as logs:
                answer = ai_client.chat_text("system", "user")

        self.assertEqual(answer, "qwen3.7-plus: ok")
        self.assertEqual(fake_client.chat.completions.models, ["broken-model", "qwen3.7-plus"])
        self.assertIn("AI chat completion failed for model broken-model", "\n".join(logs.output))


if __name__ == "__main__":
    unittest.main()
