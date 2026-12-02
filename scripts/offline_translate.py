"""Translate short RSS titles locally with Argos models and CTranslate2.

Each title is one segment; no sentence-splitting models or remote APIs are used.
Model installation belongs to setup_translation.py, never to the fetch process.
"""
import importlib
import logging
import re

LOGGER = logging.getLogger(__name__)
ROUTES = {"en": (("en", "zh"),),
          "ja": (("ja", "en"), ("en", "zh")),
          "de": (("de", "en"), ("en", "zh"))}
MODEL_VERSIONS = {("en", "zh"): "1.9", ("ja", "en"): "1.1",
                  ("de", "en"): "1.3"}
_packages = None
_engines = {}
_unavailable = set()
_warned = set()


def _warn_once(key, message, error):
    if key not in _warned:
        _warned.add(key)
        LOGGER.warning("%s: %s; RSS collection continues", message, error)


def _engine(pair):
    global _packages
    if pair in _unavailable:
        return None
    if pair in _engines:
        return _engines[pair]
    try:
        if _packages is None:
            package = importlib.import_module("argostranslate.package")
            _packages = {(p.from_code, p.to_code): p
                         for p in package.get_installed_packages()
                         if (p.from_code, p.to_code) in MODEL_VERSIONS
                         and p.package_version == MODEL_VERSIONS[(p.from_code, p.to_code)]}
        pkg = _packages.get(pair)
        if pkg is None:
            raise RuntimeError("required model %s -> %s is not installed" % pair)
        ct2 = importlib.import_module("ctranslate2")
        translator = ct2.Translator(str(pkg.package_path / "model"), device="cpu",
                                    compute_type="int8", inter_threads=1, intra_threads=2)
        _engines[pair] = (pkg, translator)
        return _engines[pair]
    except Exception as exc:
        _unavailable.add(pair)
        _warn_once(pair, "Offline translation unavailable", exc)
        return None


def _translate_segment(text, pair):
    engine = _engine(pair)
    if engine is None:
        return None
    pkg, translator = engine
    tokens = pkg.tokenizer.encode(text)
    # Do not silently truncate unusually long input to the model's short context.
    if not tokens or len(tokens) > 200:
        return None
    prefix = getattr(pkg, "target_prefix", "")
    results = translator.translate_batch(
        [tokens], target_prefix=[[prefix]] if prefix else None,
        replace_unknowns=True, beam_size=4, num_hypotheses=1,
        length_penalty=0.2, max_input_length=0, max_decoding_length=256)
    if not results or not results[0].hypotheses:
        return None
    output = pkg.tokenizer.decode(results[0].hypotheses[0])
    if prefix and output.startswith(prefix):
        output = output[len(prefix):]
    return output.strip() or None


def translate_title(title, lang):
    """Return a Chinese title or None; failures never interrupt RSS collection.

    Supported source codes are en/ja/de. Call repeatedly in one process to reuse
    models. The caller owns the run deadline and persistent translation cache.
    """
    if not isinstance(title, str) or not title.strip() or lang not in ROUTES:
        return None
    text = re.sub(r"\s+", " ", title).strip()
    if len(text) > 500:
        return None
    try:
        for pair in ROUTES[lang]:
            text = _translate_segment(text, pair)
            if not text:
                return None
        # Do not label a copied source title as a Chinese translation.
        if text.casefold() == title.strip().casefold() or not re.search(r"[\u3400-\u9fff]", text):
            return None
        return text
    except Exception as exc:
        _warn_once((lang, type(exc).__name__), "Offline title translation failed", exc)
        return None
