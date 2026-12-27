"""Small retrieval step (RAG) over the business glossary in data/glossary.json."""

from __future__ import annotations

import json
import math
import re
from functools import lru_cache

from config.settings import PROJECT_ROOT

GLOSSARY_FILE = PROJECT_ROOT / "data" / "glossary.json"
STOP_WORDS = set("a an the is are was of for to in on and or what does do how mean means meaning define "
                 "definition explain calculated calculate it this that we you i me our tell about".split())


def _words(text: str) -> set[str]:
    return {word for word in re.findall(r"[a-z]+", text.lower()) if word not in STOP_WORDS}


@lru_cache(maxsize=1)
def load_glossary() -> tuple[dict, ...]:
    """Read the glossary once."""
    return tuple(json.loads(GLOSSARY_FILE.read_text(encoding="utf-8")))


def search_glossary(question: str, limit: int = 2) -> list[dict[str, str]]:
    """Return the entries that best match the question. Rare shared words count more."""
    entries = load_glossary()
    names = [_words(" ".join([entry["term"], *entry["aliases"]])) for entry in entries]
    asked = _words(question)
    weights = {word: math.log(1 + len(entries) / sum(word in name for name in names))
               for word in asked if any(word in name for name in names)}
    lowered = question.lower()
    scored = []
    for entry, name in zip(entries, names):
        score = sum(weights[word] for word in asked & name)
        if any(re.search(rf"\b{re.escape(phrase.lower())}\b", lowered)
               for phrase in [entry["term"], *entry["aliases"]]):
            score += 2 + len(entry["term"].split()) * 0.1
        if score > 0:
            scored.append((score, entry))
    scored.sort(key=lambda pair: -pair[0])
    return [{"term": entry["term"], "definition": entry["definition"]} for _, entry in scored[:limit]]
