"""Conservative fallback for prefix-stripped speech after exact routing."""

import re
from difflib import SequenceMatcher
from heapq import nlargest
from operator import itemgetter

_SLOT = re.compile(r"\{([a-z_][a-z_0-9]*)\}")
_SCORE = itemgetter(0)


def _similarity(expected, spoken):
    if expected == spoken:
        return 1.0
    if max(len(expected), len(spoken)) > 64:
        return 0.0
    if re.findall(r"\d+", expected) != re.findall(r"\d+", spoken):
        return 0.0
    return SequenceMatcher(None, expected, spoken, autojunk=False).ratio()


def _align(parts, words, phrase, floor):
    # At each transcript boundary only the two best paths can affect the
    # result. Extending either path can only lower its weakest word score.
    paths = {0: [(1.0, {})]}
    for index, part in enumerate(parts):
        last = len(words) - (len(parts) - index - 1)
        following = {}
        if slot := _SLOT.fullmatch(part):
            # A slot consumes one or more words. Carry forward the best two
            # starts instead of trying every partition of a multi-slot name.
            starts = []
            for end in range(1, last + 1):
                for score, args in paths.get(end - 1, ()):
                    starts.append((score, args, words[end - 1].start()))
                if starts:
                    starts = nlargest(2, starts, key=_SCORE)
                    following[end] = [
                        (score, {**args, slot[1]: phrase[start : words[end - 1].end()]})
                        for score, args, start in starts
                    ]
        elif "{" in part or "}" in part:
            return ()  # Embedded placeholders are left to exact routing.
        else:
            for start, choices in paths.items():
                if start >= last:
                    continue
                similarity = _similarity(part, words[start][0].lower())
                if similarity >= floor and similarity > 0:
                    following[start + 1] = [
                        (min(score, similarity), args) for score, args in choices
                    ]
        if not following:
            return ()
        paths = following
    return paths.get(len(words), ())


def match_command(phrase, names, *, threshold=0.9, margin=0.05):
    """Return (original name, literal arguments) or None for an unclear match.

    Supply distinct eligible names, with each {parameter} a separate word.
    Score the weakest fixed word so longer commands cannot hide a mismatch.
    Competing bindings count even just below the acceptance threshold.
    """
    if not (0 < threshold <= 1 and 0 <= margin <= 1) or len(phrase) > 512:
        return None
    words = list(re.finditer(r"\S+", phrase))
    if not 1 <= len(words) <= 64:
        return None
    best = second = 0.0
    winner = None
    for name in names:
        if len(name) > 512:
            continue
        parts = name.lower().split()
        if len(parts) > len(words) or all(_SLOT.fullmatch(p) for p in parts):
            continue
        for score, args in _align(parts, words, phrase, threshold - margin):
            if score > best:
                second, best = best, score
                winner = name, args
            else:
                second = max(second, score)
    if best >= threshold and best > second and (not second or best - second >= margin):
        return winner
    return None
