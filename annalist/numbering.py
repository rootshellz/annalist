import re
from bisect import bisect_left
from collections import Counter

from .names import name_key

ONES = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
VALUES = {**{w: n for n, w in enumerate(ONES, 1)}, **{w: 10 * n for n, w in enumerate(TENS, 2)}}
ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}
ONE_WORD = "(?:" + "|".join(sorted(VALUES, key=len, reverse=True)) + ")"
IN_WORDS = rf"(?:(?:one|a)\s+hundred(?:(?:\s+and)?[\s-]+{ONE_WORD}(?:[\s-]+{ONE_WORD})?)?|{ONE_WORD}(?:[\s-]+{ONE_WORD})?)"
IN_ROMAN = r"(?=[IVXLC])C{0,3}(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})"
TITLE = re.compile(rf"^\W*(?P<chapter>chapter|chap\b\.?|ch\b\.?)?[\s:#.]*(?:(?P<digits>\d{{1,3}})|(?P<roman>{IN_ROMAN})|(?P<words>{IN_WORDS}))"
                   r"(?P<gap>\s*$|\s*[:.,|)\]–—-]+\s*|\s+)(?P<rest>.*)$", re.I | re.S)
FEWEST = 3
IN_ORDER = 0.85
CONSECUTIVE = 0.6
LONGEST_NAME = 40
NAMED_PART = re.compile(r"^((?:prologue|prelude|interlude|intermission|epilogue|coda)(?:\s+[\w-]+)?)\s*[:.–—-]\s+(\S.*)$", re.I | re.S)
NO_NAME = {"unknown", "untitled"}


def from_roman(text):
    values = [ROMAN[c] for c in text]
    return sum(-a if a < b else a for a, b in zip(values, values[1:] + [0]))


def from_words(text):
    words = re.findall(r"[a-z]+", text.lower())
    hundred = "hundred" in words
    return 100 * hundred + sum(VALUES.get(w, 0) for w in words[words.index("hundred") + 1 if hundred else 0:])


def title_number(title):
    """The chapter number a title opens with and the words after it, or None: "4. The Weir", "IX", "Chapter Two: Rain"."""
    m = TITLE.match(title.strip())
    if not m or (m["roman"] and not m["roman"].isupper()):
        return None
    if m["gap"].strip():
        if not m["gap"][-1].isspace() and m["rest"][:1].isdigit():
            return None
    elif m["rest"] and not m["chapter"] and not m["digits"]:
        return None
    number = int(m["digits"]) if m["digits"] else from_roman(m["roman"]) if m["roman"] else from_words(m["words"])
    return number, m["rest"].strip()


def rising(numbers):
    """The positions of the longest run of rising numbers, skipping None. A number given twice in a row counts at its first place."""
    lowest, ends, before, previous = [], [], {}, None
    for i, n in enumerate(numbers):
        if n is None or n == previous:
            continue
        previous = n
        k = bisect_left(lowest, n)
        lowest[k:k + 1] = [n]
        ends[k:k + 1] = [i]
        before[i] = ends[k - 1] if k else None
    out, i = [], ends[-1] if ends else None
    while i is not None:
        out.append(i)
        i = before[i]
    return out[::-1]


def printed_numbers(titles):
    """The number each chapter has in the book, None for a chapter without one, or an empty dict when the book's own
    numbers cannot name its chapters: it has too few, or they start again in each part."""
    found = [title_number(t) for t in titles]
    numbers = [f and f[0] for f in found]
    numbered = sum(n is not None for n in numbers)
    run = rising(numbers)
    steps = [numbers[b] - numbers[a] for a, b in zip(run, run[1:])]
    if numbered < FEWEST or len(run) < IN_ORDER * numbered or 2 * len(run) < len(titles) or numbers[run[0]] > FEWEST \
            or sum(s == 1 for s in steps) < CONSECUTIVE * len(steps):
        return {}
    return {i: found[i] for i in run}


def spoken_name(title, book):
    """A chapter's title when it can stand for the chapter in a sentence: short, not a file's code, not the book's own title."""
    title = " ".join(title.split())
    own, whole = name_key(title), name_key(book)
    if not title or len(title) > LONGEST_NAME or re.search(r'[<>&"_]', title) or own in NO_NAME or title_number(title) \
            or re.fullmatch(r"(?=\S*\d)[^\W_]+", title) or (whole and whole in own):
        return ""
    return title


def chapter_labels(titles, book):
    """For each title, what the site calls the chapter: {"no", "title"} with the printed number and the title without it,
    or {"name"} for a chapter the book does not number, with "title" when the name is only the start of it. All are empty when the book's numbers are of no use."""
    numbers = printed_numbers(titles)
    if not numbers:
        return [{} for _ in titles]
    parts = [NAMED_PART.match(t.strip()) for t in titles]
    names = ["" if i in numbers else spoken_name(p[1] if p else t, book) for i, (t, p) in enumerate(zip(titles, parts))]
    uses, last, out = Counter(name_key(n) for n in names), None, []
    for i, name in enumerate(names):
        if i in numbers:
            last, rest = numbers[i]
            out.append({"no": last, "title": rest})
        elif not name or (uses[name_key(name)] > 1 and last is None):
            out.append({})
        else:
            out.append({"name": f"{name} after ch {last}" if uses[name_key(name)] > 1 else name, **({"title": parts[i][2]} if parts[i] else {})})
    return out
