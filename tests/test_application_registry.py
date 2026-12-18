"""Unit tests for ApplicationRegistry and ApplicationResolver."""

from __future__ import annotations

import unittest

from jarvis_lite.tools.application_registry.errors import (
    AmbiguousApplicationAliasError,
    DuplicateApplicationError,
)
from jarvis_lite.tools.application_registry.models import (
    ApplicationCategory,
    ApplicationDefinition,
)
from jarvis_lite.tools.application_registry.registry import ApplicationRegistry
from jarvis_lite.tools.application_registry.resolver import ApplicationResolver


class TestApplicationRegistry(unittest.TestCase):
    def test_builtin_catalog_lookup_and_categories(self) -> None:
        reg = ApplicationRegistry()
        self.assertGreaterEqual(len(reg.list_applications()), 6)
        self.assertEqual(reg.resolve_alias("क्रोम").app_id, "google_chrome")
        self.assertEqual(reg.resolve_alias("नोटपैड").app_id, "notepad")
        browsers = reg.list_by_category(ApplicationCategory.BROWSER)
        self.assertTrue(any(b.app_id == "google_chrome" for b in browsers))

    def test_duplicate_id_and_ambiguous_alias_rejected(self) -> None:
        reg = ApplicationRegistry(load_builtin=False)
        d1 = ApplicationDefinition(
            app_id="app_one",
            display_name="App One",
            category=ApplicationCategory.PRODUCTIVITY,
            aliases=("one",),
            expected_executable_names=("one.exe",),
            expected_process_names=("one.exe",),
        )
        reg.register(d1)
        with self.assertRaises(DuplicateApplicationError):
            reg.register(d1)
        with self.assertRaises(AmbiguousApplicationAliasError):
            reg.register(
                ApplicationDefinition(
                    app_id="app_two",
                    display_name="App Two",
                    category=ApplicationCategory.PRODUCTIVITY,
                    aliases=("one",),
                    expected_executable_names=("two.exe",),
                    expected_process_names=("two.exe",),
                )
            )

    def test_generic_browser_and_fuzzy_suggestions_without_auto_exec(self) -> None:
        reg = ApplicationRegistry()
        resolver = ApplicationResolver(reg, preferred_browser="microsoft_edge")
        res = resolver.resolve("browser")
        self.assertTrue(res.found)
        self.assertEqual(res.definition.app_id, "microsoft_edge")

        miss = resolver.resolve("chrom")
        self.assertFalse(miss.found)
        self.assertTrue(len(miss.suggestions) >= 1)


if __name__ == "__main__":
    unittest.main()
