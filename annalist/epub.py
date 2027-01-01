import hashlib
import html
import posixpath
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from dataclasses import dataclass, replace
from html.parser import HTMLParser
from pathlib import Path

from .boundaries import detect_volumes
from .files import last_chapter, read_json, state_paths, write_atomic, write_json
from .names import name_key
from .story import Page, outside_story


OPF_NS = {"opf": "http://www.idpf.org/2007/opf"}


CONTAINER_NS = {"c": "urn:oasis:names:tc:opendocument:xmlns:container"}


BLOCK_TAGS = {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "br", "blockquote", "tr", "section", "article", "hr"}


class TextExtractor(HTMLParser):
    def __init__(self, anchors=()):
        super().__init__(convert_charrefs=True)
        self.anchors = set(anchors)
        self.starts = []
        self.paragraphs = []
        self.current = []
        self.title = ""
        self.in_title = False
        self.skip_depth = 0

    def flush(self):
        text = re.sub(r"\s+", " ", "".join(self.current)).strip()
        if text:
            self.paragraphs.append(text)
        self.current = []

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if name in ("id", "name") and value in self.anchors:
                self.anchors.discard(value)
                self.starts.append((value, len(self.paragraphs)))
        if tag in ("script", "style"):
            self.skip_depth += 1
        elif tag == "title":
            self.in_title = True
        elif tag in BLOCK_TAGS:
            self.flush()

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip_depth = max(0, self.skip_depth - 1)
        elif tag == "title":
            self.in_title = False
        elif tag in BLOCK_TAGS:
            self.flush()

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        elif not self.skip_depth:
            self.current.append(data)


def html_to_text(markup, anchors=()):
    parser = TextExtractor(anchors)
    body = re.search(r"<body[^>]*>(.*)</body>", markup, re.S | re.I)
    head_title = re.search(r"<title[^>]*>(.*?)</title>", markup, re.S | re.I)
    parser.feed(body.group(1) if body else markup)
    parser.close()
    parser.flush()
    title = html.unescape(re.sub(r"\s+", " ", head_title.group(1))).strip() if head_title else ""
    return title, parser.paragraphs, parser.starts


DC_NS = {"dc": "http://purl.org/dc/elements/1.1/"}


NCX_NS = {"ncx": "http://www.daisy.org/z3986/2005/ncx/"}


XHTML_NS = "{http://www.w3.org/1999/xhtml}"


@dataclass(frozen=True)
class TocEntry:
    label: str
    href: str
    anchor: str
    children: tuple


@dataclass(frozen=True)
class Package:
    title: str
    spine: tuple
    toc: tuple


def toc_entry(label, base, href, children):
    path, _, anchor = (href or "").partition("#")
    return TocEntry(re.sub(r"\s+", " ", label).strip(),
                    posixpath.normpath(posixpath.join(posixpath.dirname(base), path)) if path else "", anchor, children)


def ncx_entries(node, base):
    out = []
    for point in node.findall("ncx:navPoint", NCX_NS):
        label = point.find("ncx:navLabel/ncx:text", NCX_NS)
        content = point.find("ncx:content", NCX_NS)
        out.append(toc_entry((label.text or "") if label is not None else "", base,
                             content.get("src") if content is not None else "", ncx_entries(point, base)))
    return tuple(out)


def nav_entries(ol, base):
    out = []
    for li in ol.findall(f"{XHTML_NS}li"):
        link = li.find(f"{XHTML_NS}a")
        if link is None:
            link = li.find(f"{XHTML_NS}span")
        child = li.find(f"{XHTML_NS}ol")
        out.append(toc_entry("".join(link.itertext()) if link is not None else "", base,
                             link.get("href") if link is not None else "", nav_entries(child, base) if child is not None else ()))
    return tuple(out)


def read_toc(zf, opf_dir, manifest):
    for item in manifest.values():
        if "nav" in (item.get("properties") or "").split():
            path = posixpath.join(opf_dir, item.get("href"))
            root = ET.fromstring(zf.read(path))
            for nav in root.iter(f"{XHTML_NS}nav"):
                kind = nav.get("{http://www.idpf.org/2007/ops}type") or "toc"
                ol = nav.find(f"{XHTML_NS}ol")
                if kind == "toc" and ol is not None:
                    return nav_entries(ol, path)
    for item in manifest.values():
        if item.get("media-type") == "application/x-dtbncx+xml":
            path = posixpath.join(opf_dir, item.get("href"))
            nav_map = ET.fromstring(zf.read(path)).find("ncx:navMap", NCX_NS)
            return ncx_entries(nav_map, path) if nav_map is not None else ()
    return ()


def read_package(zf):
    container = ET.fromstring(zf.read("META-INF/container.xml"))
    opf_path = container.find(".//c:rootfile", CONTAINER_NS).get("full-path")
    opf_dir = posixpath.dirname(opf_path)
    opf = ET.fromstring(zf.read(opf_path))
    manifest = {item.get("id"): item for item in opf.find("opf:manifest", OPF_NS)}
    spine = []
    for itemref in opf.find("opf:spine", OPF_NS):
        if itemref.get("linear") == "no":
            continue
        item = manifest[itemref.get("idref")]
        if "nav" in (item.get("properties") or "").split():
            continue
        spine.append(posixpath.join(opf_dir, item.get("href")))
    title = opf.find("opf:metadata/dc:title", {**OPF_NS, **DC_NS})
    return Package(title=(title.text or "").strip() if title is not None else "", spine=tuple(spine),
                   toc=read_toc(zf, opf_dir, manifest))


GUTENBERG_START = re.compile(r"^\*{3}\s*START OF (?:THE |THIS )?PROJECT GUTENBERG", re.I)


GUTENBERG_END = re.compile(r"^(?:\*{3}\s*)?END OF (?:THE |THIS )?PROJECT GUTENBERG", re.I)


ENDING_TITLE = re.compile(r"\b(?:epilogue|afterword|the end|finale)\b", re.I)


ENDING_TEXT = re.compile(r"\b(?:THE END|The End|FINIS)\W*$")


def cut(items, at):
    bounds = [0, *at, len(items)]
    return [items[a:b] for a, b in zip(bounds, bounds[1:])]


def strip_gutenberg(blocks):
    flat = [(i, p) for i, paragraphs in enumerate(blocks) for p in paragraphs]
    start = next((k for k, (_, p) in enumerate(flat) if GUTENBERG_START.match(p)), -1)
    end = next((k for k, (_, p) in enumerate(flat) if k > start and GUTENBERG_END.match(p)), None)
    kept = {}
    for i, p in flat[start + 1:end]:
        kept.setdefault(i, []).append(p)
    return [kept.get(i, []) for i in range(len(blocks))], end is not None


HEADING_WORDS = 12
OPENING_WORDS = 8
FILE_CODE = re.compile(r"(?=[^\W_]*\d)(?=[^\W_]*[^\W\d_])[^\W_]+|(?=\S*_)\S+|[a-z]+[A-Z][^\W_]*")


def toc_labels(entries, out=None):
    out = {} if out is None else out
    for e in entries:
        if e.anchor:
            out.setdefault(e.href, {}).setdefault(e.anchor, e.label)
        toc_labels(e.children, out)
    return out


def toc_pieces(segments):
    """Anchored segments of one document as chapter pieces. A segment of headings alone (a part title,
    a book title) is not a chapter: it joins the next piece, or the last one at the end of the document."""
    pieces, pending = [], []
    for anchor, paragraphs in segments:
        if all(len(p.split()) <= HEADING_WORDS for p in paragraphs):
            pending += paragraphs
        else:
            pieces.append((anchor, pending + paragraphs))
            pending = []
    if pending and pieces:
        pieces[-1] = (pieces[-1][0], pieces[-1][1] + pending)
    return pieces


def split_documents(docs, labels, min_words):
    """docs: (href, title, segments), where segments[0] is the text before the document's first TOC anchor.
    A document with two or more TOC chapters in it becomes one entry per chapter, keyed "href#anchor"."""
    out, split = [], set()
    for href, title, segments in docs:
        (_, prefix), pieces = segments[0], toc_pieces(segments[1:])
        if len(pieces) < 2:
            out.append((href, title, [p for _, paragraphs in segments for p in paragraphs]))
            continue
        previous = next((k for k in reversed(range(len(out))) if k in split or is_chapter(out[k][2], min_words)), None)
        if previous is None:
            pieces[0] = (pieces[0][0], prefix + pieces[0][1])
        else:
            out[previous] = (*out[previous][:2], out[previous][2] + prefix)
        split.update(range(len(out), len(out) + len(pieces)))
        out.extend((f"{href}#{anchor}", labels[href][anchor], paragraphs) for anchor, paragraphs in pieces)
    return out


def contents_titles(entries):
    """The contents' title for each document, from a chapter's own entry and from a part that opens in the same file."""
    leaves, parts, todo = {}, {}, list(entries)
    while todo:
        e = todo.pop(0)
        if e.href and e.label:
            (parts if e.children else leaves).setdefault(e.href, e.label)
        todo[:0] = e.children
    return leaves, parts


def title_words(text):
    return " " + " ".join(re.findall(r"[^\W_]+", name_key(text))) + " "


def agree(title, label):
    title, label = title_words(title), title_words(label)
    return bool(title.strip() and label.strip()) and (title in label or label in title)


def file_code(title):
    """Whether a file's title is a name for the file, such as "c7J", "ch022" or "The_Moor-5", and not for the chapter."""
    return bool(FILE_CODE.fullmatch(title)) and not re.fullmatch(r"chapter\d+", title, re.I)


def opening(paragraphs):
    """A chapter's heading, or its first words when it opens without one."""
    words = paragraphs[0].split() if paragraphs else []
    return " ".join(words) if len(words) <= HEADING_WORDS else " ".join(words[:OPENING_WORDS]).rstrip(" .,;:\u2014\u2026-") + "\u2026"


def chapter_titles(chapters, leaves, parts):
    """chapters: (href, the file's title, paragraphs). Some epubs give every file the book's title, or a code, so the contents
    come first, and a file's title is trusted for a chapter they leave out only when the other files' titles match them.
    A part that opens in a chapter's file gives its name only to a chapter without a title of its own. A code is never a title."""
    contents, uses = {**parts, **leaves}, Counter(title for _, title, _ in chapters)
    listed = [agree(title, contents[href]) for href, title, _ in chapters if href in contents]
    trusted = 2 * sum(listed) >= len(listed) if listed else len(chapters) < 2 or len(uses) > 1
    out = []
    for href, title, paragraphs in chapters:
        label, heading = title if "#" in href else contents.get(href), paragraphs[0] if paragraphs else ""
        own = title and not file_code(title)
        if label and not (own and trusted and uses[title] == 1 and href in parts and href not in leaves):
            unnumbered = re.search(r"[^\W\d]{2}", title) and title_words(label).endswith(title_words(title))
            out.append(title if unnumbered else label)
        elif own and (trusted or not heading or len(heading.split()) > HEADING_WORDS or heading.endswith(".")):
            out.append(title)
        else:
            out.append(opening(paragraphs) if title else heading[:80])
    return out


BOOKS_FILE = "books.json"


def story_end(titles, last_text):
    title = next((t for t in reversed(titles[-2:]) if ENDING_TITLE.search(t)), None)
    if title:
        return f"closing chapter titled {title!r}"
    return "the last chapter ends with The End" if ENDING_TEXT.search(last_text.strip()) else ""


FRONT_HEADING = re.compile(r"^(?:(?:the\s+)?(?:author|translator|editor)(?:['’]s)?\s+)?(?:preface|foreword|introduction|contents|table of contents|"
                           r"dedication|acknowledge?ments?|note(?:\s+(?:to|on)\b.*)?)\W*$", re.I)


HEADING_LINE = re.compile(r"^(?:chapter|book|part|volume)\s+(?:\d+|[ivxlc]+|[a-z]+)\b", re.I)


def front_matter(paragraphs):
    if not paragraphs:
        return False
    if FRONT_HEADING.match(paragraphs[0]) and not re.fullmatch(r"note\W*", paragraphs[0], re.I):
        return True
    return len(paragraphs) >= 5 and 2 * sum(bool(HEADING_LINE.match(p)) for p in paragraphs) >= len(paragraphs)


def is_chapter(paragraphs, min_words):
    return sum(len(p.split()) for p in paragraphs) >= min_words and not front_matter(paragraphs)


@dataclass(frozen=True)
class Extraction:
    title: str
    docs: list
    chapters: list
    texts: list
    source: dict
    toc: tuple
    skipped: list
    books: tuple = ()
    volumes: tuple = ()
    left_out: tuple = ()


def extract_book(epub, min_words=300, whole=False):
    """The epub's chapters. Without whole, the pages around the story stay out: the publisher's and author's pages, and a sample of another book."""
    with zipfile.ZipFile(epub) as zf:
        package = read_package(zf)
        labels = toc_labels(package.toc)
        docs = [(href, *html_to_text(zf.read(href).decode("utf-8"), labels.get(href, ()))) for href in package.spine]
    docs = [(href, title, list(zip([None] + [a for a, _ in starts], cut(paragraphs, [i for _, i in starts]))))
            for href, title, paragraphs, starts in docs]
    kept, gutenberg_end = strip_gutenberg([paragraphs for _, _, segments in docs for _, paragraphs in segments])
    kept = iter(kept)
    docs = split_documents([(href, title, [(a, next(kept)) for a, _ in segments]) for href, title, segments in docs],
                           labels, min_words)
    sized = [(href, title, paragraphs, sum(len(p.split()) for p in paragraphs)) for href, title, paragraphs in docs]
    kept = [k for k, (_, _, paragraphs, _) in enumerate(sized) if is_chapter(paragraphs, min_words)]
    leaves, parts = contents_titles(package.toc)
    titles = dict(zip(kept, chapter_titles([sized[k][:3] for k in kept], leaves, parts)))
    pages = [Page((title if "#" in href else leaves.get(href) or parts.get(href) or "", titles.get(k, "")),
                  paragraphs[0] if paragraphs else "", words, k in titles) for k, (href, title, paragraphs, words) in enumerate(sized)]
    outside = {} if whole else outside_story(pages)
    story = [k for k in kept if k not in outside]
    chapters = [{"index": n, "title": titles[k], "words": sized[k][3], "href": sized[k][0]} for n, k in enumerate(story, 1)]
    texts = ["\n\n".join(sized[k][2]) + "\n" for k in story]
    ending = "the Project Gutenberg end marker" if gutenberg_end else story_end(
        [c["title"] for c in chapters], "\n\n".join(sized[story[-1]][2]) if story else "")
    return Extraction(title=package.title or Path(epub).stem, docs=docs, chapters=chapters, texts=texts,
                      source={"complete": bool(ending), "complete_evidence": ending}, toc=package.toc,
                      skipped=[(href, words) for k, (href, _, _, words) in enumerate(sized) if k not in titles],
                      left_out=tuple((titles[k], sized[k][3], outside[k]) for k in kept if k in outside))


def extract_series(epubs, min_words=300, title=None, whole=0):
    """The epubs of a series in reading order as one book: chapter numbers run on, and each book keeps the volumes it has alone.
    The first books, as many as whole says, keep every page of their epubs."""
    books, volumes, chapters, texts, skipped, left_out, docs = [], [], [], [], [], [], []
    for k, epub in enumerate(epubs, 1):
        one = extract_book(epub, min_words, k <= whole)
        if not one.chapters:
            sys.exit(f"{epub} has no chapters")
        start = len(chapters)
        books.append({"title": one.title, "epub": Path(epub).name, "sha1": hashlib.sha1(Path(epub).read_bytes()).hexdigest(),
                      "from": start + 1, "to": start + len(one.chapters)})
        volumes += [{**v, "from": v["from"] + start, "to": v["to"] + start} for v in detect_volumes(one)["volumes"]]
        chapters += [{**c, "index": c["index"] + start, "href": f"{k}:{c['href']}"} for c in one.chapters]
        texts += one.texts
        docs += one.docs
        skipped += [(f"{k}:{href}", words) for href, words in one.skipped]
        left_out += [(f"{one.title}: {title}", words, why) for title, words, why in one.left_out]
    return Extraction(title=title or books[0]["title"] + (" series" if len(books) > 1 else ""), docs=docs, chapters=chapters, texts=texts,
                      source={"complete": False, "complete_evidence": ""}, toc=(), skipped=skipped, books=tuple(books), volumes=tuple(volumes),
                      left_out=tuple(left_out))


def chapter_shape(chapters):
    return [(c["index"], c["words"]) for c in chapters]


def fits_read(workdir, book):
    """Whether the chapters already read in this run are the same ones in the book."""
    previous = read_json(Path(workdir) / "chapters.json", None)
    read = {int(f.stem) for f in state_paths(workdir)}
    return previous is None or not read or chapter_shape(c for c in previous if c["index"] in read) == chapter_shape(c for c in book.chapters if c["index"] in read)


def extract_for(workdir, extract, books=1, whole=False):
    """extract(k), which takes the first k of the books whole, for this run. Books read with every page of their epubs go on
    with every page, so no read is ever paid for again, and the books after them leave out what is no part of the story."""
    if whole:
        return extract(books)
    story = extract(0)
    if not story.left_out or fits_read(workdir, story):
        return story
    return next((book for k in range(1, books + 1) if fits_read(workdir, book := extract(k))), story)


def cmd_extract(args):
    workdir = Path(args.workdir)
    epubs = getattr(args, "epubs", None)
    book = extract_for(workdir, lambda whole: extract_series(epubs, args.min_words, whole=whole) if epubs else extract_book(args.epub, args.min_words, whole),
                       len(epubs or [args.epub]), getattr(args, "whole_epub", False))
    for href, words in book.skipped:
        print(f"skip {href} ({words} words)")
    for title, words, why in book.left_out:
        print(f"leave out {title!r} ({words} words): {why}")
    if not fits_read(workdir, book):
        sys.exit(f"{', '.join(map(str, epubs or [args.epub]))} extracts to different chapters than {workdir / 'chapters.json'}, which the read state was built "
                 "from; use a new workdir for this epub")
    volumes = {"source": "series", "volumes": list(book.volumes)} if epubs else detect_volumes(book, getattr(args, "volumes", None))
    end = last_chapter(workdir)
    if end is not None:
        book = replace(book, chapters=book.chapters[:end], texts=book.texts[:end])
        volumes = {**volumes, "volumes": [{**v, "to": min(v["to"], end)} for v in volumes["volumes"] if v["from"] <= end]}
    for chapter, text in zip(book.chapters, book.texts):
        write_atomic(workdir / "chapters" / f"{chapter['index']:04d}.txt", text)
    write_json(workdir / "chapters.json", book.chapters)
    write_json(workdir / "source.json", book.source)
    write_json(workdir / "volumes.json", volumes)
    if epubs:
        write_json(workdir / BOOKS_FILE, list(book.books))
    print(f"extracted {len(book.chapters)} chapters, {sum(c['words'] for c in book.chapters)} words; "
          f"{len(volumes['volumes'])} volume{'s' if len(volumes['volumes']) != 1 else ''} ({volumes['source']})")
