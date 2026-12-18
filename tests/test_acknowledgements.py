"""Tests ensuring acknowledgements never claim completion before execution evidence."""

from __future__ import annotations

import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.responses import ResponseContext, ResponseKind, ResponseService


class TestAcknowledgements(unittest.TestCase):
    def test_acknowledgements_across_locales_never_imply_completion(self) -> None:
        app = JarvisApplication(project_root=Path("."))
        snap = app.initialize()
        try:
            svc = ResponseService(config=snap.config, project_root=Path("."))
            for loc in ("en", "hi", "hinglish"):
                for pers in ("classic_jarvis", "friendly", "professional", "minimal"):
                    msg = svc.render_acknowledgement(
                        context=ResponseContext(preferred_language=loc, personality_id=pers),
                        deterministic_variant=0,
                    )
                    self.assertEqual(msg.response_kind, ResponseKind.ACKNOWLEDGEMENT)
                    low = msg.speech_text.lower()
                    self.assertNotIn("done", low)
                    self.assertNotIn("completed", low)
                    self.assertNotIn("khul gaya", low)
        finally:
            app.shutdown()
