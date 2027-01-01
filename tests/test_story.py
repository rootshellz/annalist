import contextlib
import io
import json
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path

from annalist.epub import cmd_extract, extract_book
from annalist.story import Page, outside_story
from tests.test_build import build_script, MiniBuild
from tests.test_epub import write_epub

STORY = "The ferry crossed the weir at dusk while the keeper counted lamps along the far bank."
LONG = [STORY] * 30


def page(heading, words=3000, title="", chapter=True):
    return Page((title,), heading, words, chapter)


def short(heading):
    return page(heading, words=100, chapter=False)


BOOK = [page(f"Chapter {n}") for n in range(1, 11)]


class OutsideStoryTest(unittest.TestCase):
    def left(self, *pages):
        return sorted(outside_story(list(pages)))

    def test_publisher_and_author_pages_are_no_chapters_wherever_they_stand(self):
        for name in ("Copyright", "Praise for The Salt Ledger", "More Praise", "Also by Ada Finch", "Books by Ada Finch", "About the Author", "Reading Group Guide",
                     "Questions for Discussion", "Author’s Note", "Bibliography", "Index", "Uncopyright", "Acknowledgments", "Page List"):
            self.assertEqual(self.left(page(name, 400), *BOOK), [0], name)
            self.assertEqual(self.left(*BOOK, page(name, 400)), [10], name)

    def test_the_storys_own_pages_stay(self):
        for name in ("Prologue", "Interlude", "Dramatis Personae", "Cast of Characters", "Glossary", "Appendix", "Afterword", "Postscript", "Index of Sorrows",
                     "Praise and Blame", "About a Ferry", "Previews of Winter Rain"):
            self.assertEqual(self.left(page(name), *BOOK), [], name)
            self.assertEqual(self.left(*BOOK, page(name)), [], name)

    def test_a_sample_after_the_end_is_left_out_with_all_that_follows_it(self):
        self.assertEqual(self.left(*BOOK, page("Epilogue"), short("Acknowledgments"), page("Prologue"), page("1"), short("About the Author")), [12, 13])
        self.assertEqual(self.left(*BOOK, short("An Excerpt from The Glass Harbour"), page("One"), page("Two")), [11, 12])
        self.assertEqual(self.left(*BOOK, page("Excerpt: The Glass Harbour")), [10])

    def test_a_long_page_is_judged_by_its_own_heading_not_by_the_contents(self):
        self.assertEqual(self.left(page("April 9", title="Copyright"), *BOOK), [])
        self.assertEqual(self.left(page("Copyright", title="Opening"), *BOOK), [0])

    def test_an_epilogue_after_an_authors_page_is_still_the_story(self):
        self.assertEqual(self.left(*BOOK, page("Author’s Note", 400), page("Epilogue")), [10])
        self.assertEqual(self.left(*BOOK, page("Author’s Note", 400), page("Prologue"), page("Epilogue")), [10, 11, 12])

    def test_a_glossary_after_the_end_stays(self):
        self.assertEqual(self.left(*BOOK, short("Acknowledgments"), page("Glossary"), page("Chapter 1")), [12])

    def test_a_collection_keeps_its_last_book(self):
        books = [p for _ in range(8) for p in (*[page(f"Chapter {n}") for n in range(1, 5)], short("About the Author"))]
        self.assertEqual(self.left(*books), [])

    def test_numbers_that_start_again_are_no_reason_to_leave_chapters_out(self):
        self.assertEqual(self.left(*BOOK, page("Epilogue"), page("1"), page("2")), [])

    def test_a_document_quoted_in_the_story_is_no_sample(self):
        self.assertEqual(self.left(*BOOK, page("4"), Page(("",), "5", 400, True)), [])

    def test_a_book_of_nothing_but_such_pages_is_left_whole(self):
        self.assertEqual(self.left(page("Copyright", 400), page("Index", 400)), [])


class ExtractStoryTest(unittest.TestCase):
    DOCS = [("Copyright", ["Copyright", *LONG]), *((f"Chapter {n}", [f"Chapter {n}", *LONG]) for n in range(1, 7)),
            ("Thanks", ["Acknowledgments", "To all."]), ("Chapter 1", ["Chapter 1", *LONG])]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.work = self.root / "work"
        write_epub(self.root / "book.epub", self.DOCS)

    def tearDown(self):
        self.tmp.cleanup()

    def extract(self, **options):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cmd_extract(Namespace(epub=str(self.root / "book.epub"), workdir=str(self.work), min_words=300, **options))
        return [c["title"] for c in json.loads((self.work / "chapters.json").read_text(encoding="utf-8"))], out.getvalue()

    def read(self, *chapters):
        (self.work / "state").mkdir(exist_ok=True)
        for n in chapters:
            (self.work / "state" / f"{n:04d}.json").write_text("{}", encoding="utf-8")

    def test_the_story_is_numbered_from_its_first_chapter_and_the_rest_is_reported(self):
        titles, out = self.extract()
        self.assertEqual(titles, [f"Chapter {n}" for n in range(1, 7)])
        self.assertRegex(out, r"leave out 'Copyright' \(\d+ words\): a publisher's or author's page")
        self.assertRegex(out, r"leave out 'Chapter 1' \(\d+ words\): after the end of the story")

    def test_the_whole_epub_can_be_asked_for(self):
        self.assertEqual(len(self.extract(whole_epub=True)[0]), 8)

    def test_a_read_made_with_every_page_goes_on_with_every_page(self):
        whole, _ = self.extract(whole_epub=True)
        for read in ((1, 2), range(1, 9)):
            self.read(*read)
            titles, out = self.extract()
            self.assertEqual(titles, whole)
            self.assertNotIn("leave out", out)

    def test_a_read_that_fits_the_story_goes_on_without_the_other_pages(self):
        self.extract()
        self.read(1, 2)
        self.assertEqual(len(self.extract()[0]), 6)

    def test_a_read_of_another_book_is_still_refused(self):
        self.extract(whole_epub=True)
        self.read(1, 2)
        write_epub(self.root / "book.epub", [(t, [*p, STORY]) for t, p in self.DOCS])
        with self.assertRaises(SystemExit):
            self.extract()

    def test_the_epub_is_judged_complete_by_the_storys_own_end(self):
        docs = [*self.DOCS[:-2], *((f"Chapter {n}", [f"Chapter {n}", *LONG]) for n in range(7, 15)), ("Epilogue", ["Epilogue", *LONG]), *self.DOCS[-2:], ("More", ["Chapter 2", *LONG]), ("More", ["Chapter 3", *LONG])]
        write_epub(self.root / "book.epub", docs)
        self.assertTrue(extract_book(self.root / "book.epub").source["complete"])
        self.assertFalse(extract_book(self.root / "book.epub", whole=True).source["complete"])


class WholeEpubBuildTest(unittest.TestCase):
    def test_the_plan_names_the_pages_left_out_before_anything_is_paid(self):
        book = MiniBuild(build_script())
        try:
            epub = book.root / "story.epub"
            write_epub(epub, ExtractStoryTest.DOCS)
            plan = lambda *options: book.run_annalist("build", str(epub), str(book.root / "other"), "--dry-run", *options).stdout
            self.assertRegex(plan(), r"left out as no part of the story: Copyright \([\d,]+ words\); Chapter 1 \([\d,]+ words\); --whole-epub keeps them")
            self.assertNotIn("left out", plan("--whole-epub"))
        finally:
            book.close()

    def test_build_passes_the_choice_on_and_extracts_again_when_it_changes(self):
        book = MiniBuild(build_script())
        try:
            plan = book.build("--dry-run").stdout
            self.assertRegex(plan, r"extract +run")
            book.build()
            self.assertRegex(book.build("--dry-run").stdout, r"extract +done")
            self.assertRegex(book.build("--dry-run", "--whole-epub").stdout, r"extract +run: input changed")
        finally:
            book.close()


if __name__ == "__main__":
    unittest.main()
