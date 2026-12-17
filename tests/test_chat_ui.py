import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from contract_flow.api import create_app


class ChatUiTests(unittest.TestCase):
    def test_chat_route_serves_chat_container(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            app = create_app(Path(temp_dir) / "chat.sqlite", {"authorized"})
            with TestClient(app) as client:
                response = client.get("/chat")

            self.assertEqual(response.status_code, 200)
            self.assertIn('id="chatMessages"', response.text)
            self.assertIn("香港分判合約助手", response.text)
            self.assertEqual(response.text.count("async function init()"), 1)
            summary_builder = next(line for line in response.text.splitlines() if line.startswith("function makeCaseSummary()"))
            self.assertIn("candidate_id:item.candidate_id", summary_builder)
            self.assertIn("field_key:item.field_key", summary_builder)
            self.assertIn("value:item.value", summary_builder)
            self.assertIn("conflict:Boolean(item.conflict)", summary_builder)
            self.assertIn("oa_status:data.oa_status||null", summary_builder)
            self.assertIn("intent.params.candidate_ids", response.text)
            self.assertIn("function currentStep()", response.text)
            self.assertIn("if(busy||state.recoveredPending||state.pendingIntent)return", response.text)
            self.assertIn("$('chatSend').disabled=true", response.text)
            for connection in app.state.database_connections:
                connection.close()
