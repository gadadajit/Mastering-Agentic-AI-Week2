import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest


class ChatbotUITests(unittest.TestCase):
    def test_chat_page_renders_without_remote_calls(self):
        app = AppTest.from_file(str(Path(__file__).with_name("app.py"))).run()
        self.assertFalse(app.exception)
        self.assertEqual(app.title[0].value, "📊 Financial Report Assistant")
        self.assertEqual(len(app.chat_input), 1)
        self.assertEqual(app.selectbox[0].label, "Search mode")
        self.assertEqual(app.selectbox[0].value, "hybrid")
        self.assertTrue(
            any("Compare companies" in button.label for button in app.button)
        )

    def test_repeated_web_sources_render_across_messages(self):
        app = AppTest.from_file(str(Path(__file__).with_name("app.py"))).run()
        source = {
            "source": "Microsoft FY2025 Q4 Earnings Release",
            "source_url": "https://example.com/report",
            "page": 1,
            "chunk": 1,
            "score": 0.016,
        }
        app.session_state["messages"] = [
            {"role": "assistant", "content": "Answer one [1].", "sources": [source]},
            {"role": "assistant", "content": "Answer two [1].", "sources": [source]},
        ]
        app.run()
        self.assertFalse(app.exception)


if __name__ == "__main__":
    unittest.main()
