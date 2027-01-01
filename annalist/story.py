import re
from dataclasses import dataclass

from .boundaries import number


PUBLISHER = re.compile(
    r"^\W*(?:continued,?\s+)?(?:"
    r"copyright(?: page| notice| information)?|uncopyright|colophon|imprint|page list|permissions|(?:photo )?credits|advertisement|newsletter|dedication|acknowledge?ments?"
    r"|(?:more |advance |further |critical )*(?:praise|acclaim)(?: (?:for|from)\b.*)?"
    r"|(?:also|other|more|further)\b.{0,30}\b(?:by|in the|available|from)\b.*|by the same author|(?:[\w’'.&-]+ ){0,3}(?:books|novels|titles|works|thrillers)(?: \w+)? by\b.*"
    r"|about the (?:authors?|contributors?|publishers?|translators?|editors?|illustrators?|book|type|e-?book)\b.*|(?:a )?note (?:about|on) the (?:type|authors?|translators?)"
    r"|(?:an? |the )?(?:\w+ )?(?:reading group|reader[’']?s?[’']?|book club|discussion|reading) (?:guide|questions|kit|group)\b.*|(?:questions|topics)(?: and topics)? for (?:discussion|your)\b.*"
    r"|(?:select(?:ed)? |annotated )?bibliography|index|references|further reading|searchable terms|thank you for\b.*|ask your bookseller\b.*|.*awards and recognition"
    r"|(?:author|writer|publisher|translator|editor)[’']?s?[’']? (?:note|postscript|afterword)|(?:a )?note from the (?:author|publisher)"
    r")\W*$", re.I)


SAMPLE = re.compile(
    r"^\W*(?:an? |the |special |exclusive |exciting |bonus )*(?:excerpts?|sneak (?:peek|preview)|preview|teaser|sample(?: chapters?)?|bonus (?:chapter|material|excerpt))(?: (?:of|from)\b.*|\W.*|)$"
    r"|^\W*(?:read on|keep reading|continue reading|turn the page|if you enjoyed|don[’']t miss|coming soon|look for)\b.*", re.I)


REFERENCE = re.compile(r"^\W*(?:(?:short |brief )?glossary|append(?:ix|ices)|dramatis personae|(?:cast|list) of|(?:major |minor )?characters|locations|chronology|time ?line|notes?\b|endnotes|footnotes|maps?\b)", re.I)


CLOSING = re.compile(r"^\W*(?:epilogue|postlude|coda|finale|the end)\b", re.I)


OPENING = re.compile(r"^\W*(?:prologue|prelude)\b", re.I)


NUMBERED = re.compile(r"^\W*(chapter|ch\.?)?\s*(\w+(?:-\w+)?)\b", re.I)


LONGEST_PUBLISHER_PAGE = 1500
TAIL_STARTS = 0.8
LONGEST_TAIL = 12


@dataclass(frozen=True)
class Page:
    titles: tuple
    heading: str
    words: int
    chapter: bool

    def named(self, pattern):
        return any(pattern.match(t) for t in (*self.titles, self.heading) if t)

    @property
    def publisher(self):
        return bool(PUBLISHER.match(self.heading)) or (self.words < LONGEST_PUBLISHER_PAGE and any(PUBLISHER.match(t) for t in self.titles if t))

    @property
    def sample(self):
        return self.named(SAMPLE)

    @property
    def first(self):
        """Whether the page opens a book: a prologue, or a chapter numbered 1."""
        return self.named(OPENING) or any(
            number(m[2]) == 1 for t in (*self.titles, self.heading)
            if (m := NUMBERED.match(t)) and (m[1] or len(t.split()) == 1 or m[2].isdigit()))


def tail(pages, story):
    """Where the pages after the story start: at a publisher page or a sample near the end that no epilogue follows, or None.
    A book with several such pages before that is a collection, whose last book they may open."""
    total, before, run = sum(pages[k].words for k in story), {}, 0
    for k, page in enumerate(pages):
        before[k] = run
        run += page.words if k in story else 0
    marks = [k for k in range(min(story) + 1, len(pages)) if pages[k].publisher or pages[k].sample]
    if sum(before[k] < TAIL_STARTS * total for k in marks) > 1:
        return None
    for m in marks:
        after = [k for k in story if k > m]
        if before[m] < TAIL_STARTS * total or len(after) > LONGEST_TAIL:
            continue
        closing = next((k for k in after if pages[k].named(CLOSING)), None)
        if closing is None or any(pages[k].first or pages[k].sample for k in range(m, closing)):
            return m
    return None


def outside_story(pages):
    """The chapters among an epub's pages that are not part of its story, with what each one is."""
    found = {k: "a publisher's or author's page" for k, p in enumerate(pages) if p.chapter and p.publisher}
    story = {k for k, p in enumerate(pages) if p.chapter and k not in found and not p.named(REFERENCE)}
    start = tail(pages, story) if story else None
    if start is None:
        return found if story else {}
    return {**found, **{k: "after the end of the story" for k in sorted(story) if k > start or (k == start and pages[k].sample)}}
