from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import offline_translate as translation


class TranslationTests(unittest.TestCase):
    def setUp(self):
        translation._packages = None
        translation._engines.clear()
        translation._unavailable.clear()
        translation._warned.clear()

    def test_dependency_failure_does_not_abort_fetch_or_repeat_imports(self):
        with patch.object(translation.importlib, "import_module", side_effect=ImportError("not installed")) as load:
            self.assertIsNone(translation.translate_title("New planet found", "en"))
            self.assertIsNone(translation.translate_title("Another planet found", "en"))
            self.assertEqual(load.call_count, 1)

    def test_german_and_japanese_pivot_through_english(self):
        for lang in ("de", "ja"):
            with patch.object(translation, "_translate_segment", side_effect=["New planet found", "发现新行星"]) as infer:
                self.assertEqual(translation.translate_title("source headline", lang), "发现新行星")
                self.assertEqual(infer.call_args_list[0].args[1], (lang, "en"))
                self.assertEqual(infer.call_args_list[1].args, ("New planet found", ("en", "zh")))

    def test_failed_pivot_does_not_emit_intermediate_english(self):
        with patch.object(translation, "_translate_segment", side_effect=["New planet found", None]):
            self.assertIsNone(translation.translate_title("Neuer Planet entdeckt", "de"))

    def test_does_not_claim_unchanged_or_non_chinese_output_is_translated(self):
        for output in ("New planet found", "A new planet was found"):
            with patch.object(translation, "_translate_segment", return_value=output):
                self.assertIsNone(translation.translate_title("New planet found", "en"))

    def test_chinese_and_unsupported_languages_are_not_sent_to_engine(self):
        with patch.object(translation, "_engine") as engine:
            self.assertIsNone(translation.translate_title("发现新行星", "zh"))
            self.assertIsNone(translation.translate_title("headline", "xx"))
            self.assertIsNone(translation.translate_title("", "en"))
            engine.assert_not_called()

    def test_one_segment_no_splitter_and_no_silent_input_truncation(self):
        pkg, engine = Mock(), Mock()
        pkg.target_prefix = ""
        pkg.tokenizer.encode.return_value = ["headline", "tokens"]
        pkg.tokenizer.decode.return_value = "发现新行星"
        engine.translate_batch.return_value = [Mock(hypotheses=[["translated", "tokens"]])]
        with patch.object(translation, "_engine", return_value=(pkg, engine)):
            self.assertEqual(translation.translate_title("A headline. More news", "en"), "发现新行星")
        self.assertEqual(engine.translate_batch.call_args.args[0], [["headline", "tokens"]])
        self.assertEqual(engine.translate_batch.call_args.kwargs["max_input_length"], 0)
        pkg.tokenizer.encode.return_value = ["token"] * 201
        engine.reset_mock()
        with patch.object(translation, "_engine", return_value=(pkg, engine)):
            self.assertIsNone(translation.translate_title("long title", "en"))
        engine.translate_batch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
