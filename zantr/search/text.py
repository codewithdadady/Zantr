"""Term weighting shared by semantic search and rule matching. Local, deterministic, no model download."""

from __future__ import annotations

import re
from collections import Counter

import numpy as np
from scipy import sparse

from ..util import normalise

STOP = set("a an and are as at be been but by for from had has have he her his i if in into is it its me my of on or our she so than that the their them then there these they this to was we were what when which who will with you your just very can could would should do does did not no".split())
NEGATIONS = {"not", "no", "never", "don't", "dont", "avoid", "without", "nothing", "stop", "can't", "won't", "isn't"}


# Words that belong to the asking and not to the subject: "what does he look for before entering a breakout" is about entering and
# breakouts. Trades and stocks are in here too, because the whole archive is about them.
ASKING = set("""about after again ago all also always and any anything around asked before being best better between describe different during each else ever every everything example examples explain
feel feels find first follow from general generally get gets give gives go goes good great handle handles happen happened happens hear here important including instead just keep keeps kind know last
let like list look looked looking looks lot made make makes many may mean means mention mentioned mentions might more most much must need never now often once one ones only original other over part
passage passages people please point prefer prefers really right said same say saying says see seem set several show shows since some something start started starts still such take taken talk talks
tell tells think thinks thought through time times together told too two type typical typically under until up use used uses using usual usually various versus view views want wants way ways well went trade traded trader traders trades trading stock stocks recommend recommends recommended repeatedly repeated identify identifies where
whether while whole whom whose why within without words work works worst would write writes writing wrong wrote year years yet""".split())


def subject_words(question: str) -> list[str]:
    """The words of a question that say what it is about, once each and in order."""
    return list(dict.fromkeys(w for w in re.findall(r"[a-z][a-z'&-]+|\d+(?:\.\d+)?%?", normalise(question)) if w not in STOP and w not in ASKING))


def stem(word: str) -> str:
    """Light suffix stripping: breakouts, breaking -> breakout, break."""
    for suffix, keep in (("ies", 3), ("ing", 4), ("edly", 4), ("ed", 4), ("es", 4), ("ly", 5), ("s", 3)):
        if word.endswith(suffix) and len(word) - len(suffix) >= keep - 1 and not word.endswith("ss"):
            base = word[: -len(suffix)] + ("y" if suffix == "ies" else "")
            return base[:-1] if len(base) > 3 and base[-1] == base[-2] and base[-1] not in "lsz" else base
    return word


def tokens(text: str) -> list[str]:
    return [stem(w) for w in re.findall(r"[a-z][a-z'&-]+|\d+(?:\.\d+)?%?", normalise(text)) if w not in STOP]


class Vocabulary:
    """Sublinear TF-IDF over word and word-pair features."""

    def __init__(self, texts: list[list[str]], *, pairs: bool = True, min_docs: int = 1) -> None:
        self.pairs = pairs
        docs = Counter(f for t in texts for f in set(self._features(t)))
        kept = sorted(f for f, n in docs.items() if n >= min_docs)
        self.index = {f: i for i, f in enumerate(kept)}
        total = max(1, len(texts))
        self.idf = np.array([np.log((1 + total) / (1 + docs[f])) + 1 for f in kept]) if kept else np.zeros(0)

    def _features(self, t: list[str]) -> list[str]:
        return t + [f"{a} {b}" for a, b in zip(t, t[1:], strict=False)] if self.pairs else t

    def matrix(self, texts: list[list[str]]) -> sparse.csr_matrix:
        rows, cols, data = [], [], []
        for r, t in enumerate(texts):
            for f, n in Counter(self._features(t)).items():
                if (c := self.index.get(f)) is not None:
                    rows.append(r)
                    cols.append(c)
                    data.append((1 + np.log(n)) * self.idf[c])
        m = sparse.csr_matrix((data, (rows, cols)), shape=(len(texts), len(self.index)))
        norms = np.sqrt(m.multiply(m).sum(axis=1)).A1 if hasattr(m.multiply(m).sum(axis=1), "A1") else np.sqrt(np.asarray(m.multiply(m).sum(axis=1)).ravel())
        norms[norms == 0] = 1
        return sparse.diags(1 / norms) @ m
