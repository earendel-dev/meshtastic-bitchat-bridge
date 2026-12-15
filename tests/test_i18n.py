"""Regression checks for i18n."""
import string
import unittest
import i18n_ru
import i18n_zh
import i18n_fa


class TranslationTests(unittest.TestCase):
    def test_translation_catalogues_have_matching_keys_and_placeholders(self):
        """Regression coverage: translation catalogues have matching keys and placeholders."""
        tables = [i18n_ru.RU, i18n_zh.ZH, i18n_fa.FA]
        self.assertEqual(set(tables[0]), set(tables[1]))
        self.assertEqual(set(tables[0]), set(tables[2]))
        formatter = string.Formatter()
        def fields(text):
            """Return the current fields used by test translation catalogues have matching keys and placeholders."""
            return sorted(field for _, field, _, _ in formatter.parse(text) if field is not None)
        for table in tables:
            for key, value in table.items():
                with self.subTest(key=key):
                    self.assertEqual(fields(key), fields(value))

    def test_fresh_profile_defaults_to_english_and_keeps_an_explicit_saved_language(self):
        """Operating-system locale must not override the default or a saved user choice."""
        from unittest.mock import patch
        import bridge
        import i18n
        with patch.object(bridge, 'load_config', return_value={}):
            self.assertEqual(bridge.language_from_config('fixture'), 'en')
        with patch.object(bridge, 'load_config', return_value={'language': 'ru'}):
            self.assertEqual(bridge.language_from_config('fixture'), 'ru')
        self.assertEqual(i18n.normalize('unsupported'), 'en')
