import logging
import re
from functools import lru_cache

from django.conf import settings

logger = logging.getLogger(__name__)


@lru_cache(maxsize=2)
def load_model(pair):
    import ctranslate2
    import sentencepiece

    folder = settings.BASE_DIR / "translation_models" / f"translate-{pair}-1_5"
    tokenizer = sentencepiece.SentencePieceProcessor(model_file=str(folder / "sentencepiece.model"))
    translator = ctranslate2.Translator(str(folder / "model"), device="cpu", intra_threads=2)
    return tokenizer, translator


def translate_line(text, target):
    # Infer the script from the saved text, independently of the language used at entry.
    persian = len(re.findall(r"[\u0621-\u063a\u0641-\u064a\u067e\u0686\u0698\u06a9\u06af\u06cc]", text))
    latin = len(re.findall("[a-zA-Z]", text))
    if not (persian or latin) or target not in ("en", "fa"):
        return text
    source = "fa" if persian >= latin else "en"
    if source == target or re.search(r"https?://|\S+@\S+", text):
        return text

    # Keep numbered lessons in order, even when the model would spell out the number.
    number = re.search(r"\s+\d+$", text)
    suffix = number.group() if number else ""
    try:
        translated = translate_phrase(text.removesuffix(suffix), f"{source}_{target}")
    except (ImportError, OSError, RuntimeError, ValueError):
        logger.warning("Local translation unavailable for %s to %s", source, target)
        return text
    return translated + suffix if translated else text


@lru_cache(maxsize=2048)
def translate_phrase(phrase, pair):
    tokenizer, translator = load_model(pair)
    add_period = phrase[-1].isalpha()
    tokens = tokenizer.encode(phrase + ("." if add_period else ""), out_type=str)
    result = translator.translate_batch(
        [tokens], beam_size=4, repetition_penalty=1.25, max_decoding_length=256,
    )[0]
    translated = tokenizer.decode(result.hypotheses[0]).strip()
    return translated.removesuffix(".") if add_period else translated
