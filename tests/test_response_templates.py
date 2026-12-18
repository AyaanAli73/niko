"""Tests for TemplateRegistry validation, safe placeholders, reload rollback, & variation."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from jarvis_lite.responses.template_registry import (
    ResponseVariationSelector,
    TemplateRegistry,
    render_safe_template,
)


class TestResponseTemplates(unittest.TestCase):
    def test_safe_placeholder_blocks_attributes_and_preserves_inert_data(self) -> None:
        with self.assertRaises(ValueError):
            render_safe_template("Hello {user.__class__}", {"user": "x"})
        rendered = render_safe_template("Opened {application_name}", {"application_name": "{injected}"})
        self.assertEqual(rendered, "Opened {injected}")

    def test_bad_reload_preserves_prior_valid_templates(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td) / "responses"
            shutil.copytree(Path("config/responses"), tdir)
            reg = TemplateRegistry(templates_dir=tdir)
            count_before = len(reg.templates)
            self.assertGreater(count_before, 20)

            # Corrupt en.json with disallowed attribute placeholder & duplicate id
            (tdir / "en.json").write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "revision": "bad",
                        "locale": "en",
                        "templates": [
                            {
                                "template_id": "bad.1",
                                "response_kind": "ERROR",
                                "personality": "classic_jarvis",
                                "required_facts": [],
                                "variants": [{"display_template": "{a.__init__}", "speech_template": "ok"}],
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                reg.reload()
            # Prior valid templates remain intact!
            self.assertEqual(len(reg.templates), count_before)

    def test_bounded_variation_avoids_immediate_repetition(self) -> None:
        reg = TemplateRegistry(templates_dir=Path("config/responses"))
        from jarvis_lite.responses.models import ResponseKind

        tmpl = reg.select_template(
            response_kind=ResponseKind.ACKNOWLEDGEMENT,
            personality="classic_jarvis",
            locale="en",
            facts={},
        )
        sel = ResponseVariationSelector(history_limit=5, enabled=True)
        chosen = [sel.choose_variant(tmpl).display_template for _ in range(3)]
        self.assertEqual(len(set(chosen)), len(chosen))
