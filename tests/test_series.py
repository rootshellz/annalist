import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path

from annalist.epub import cmd_extract
from annalist.series import start_from
from tests import test_epub
from tests.test_build import build_script, MiniBuild, MINI, plan_rows, ran

sys.path.insert(0, str(Path(__file__).resolve().parent / "data"))
from build_ladder import write_epub


ARRIVAL = "Ines Varro carried the mended Salt Ledger up the abbey stair on the first morning of spring."
LOSS = "Marek Dorn told Ines Varro that the northern lamp had burned blue for nine nights."
FILLER = " ".join(["The gulls wheeled over the quay and nobody in the town looked up from the nets."] * 25)
SEQUEL_CHAPTERS = [("The Blue Lamp", ARRIVAL), ("Nine Nights", LOSS)]


def sequel(path, title="The Blue Lamp Oath"):
    chapters = {n: {"title": name, "paragraphs": [line, FILLER]} for n, (name, line) in enumerate(SEQUEL_CHAPTERS, 1)}
    write_epub(chapters, path, title, "urn:uuid:0f0c7d55-6b0e-4d0b-8a43-2f1f3f3c9b11")
    return path


def empty_extraction(synopsis, **rows):
    return {"synopsis": synopsis, "entities": [], "facts": [], "relations": [], "questions_raised": [], "questions_resolved": [], **rows}


def series_script():
    script = build_script()
    read = {6: empty_extraction("Ines brings the ledger back.", facts=[
                {"entity": "Ines Varro", "claim": "Ines carried the mended ledger up the abbey stair.", "quotes": [ARRIVAL],
                 "asserted_by": "narrator", "status": "stated"}]),
            7: empty_extraction("Marek brings news of the northern lamp.",
                                entities=[{"name": "Marek Dorn", "type": "character", "aliases": [], "summary": "A messenger from the north."}],
                                facts=[{"entity": "Marek Dorn", "claim": "Marek told Ines about the northern lamp.", "quotes": [LOSS],
                                        "asserted_by": "narrator", "status": "stated"}])}
    for n, extraction in read.items():
        script["replies"][:0] = [{"purpose": "extract", "chapter": n, "reply": extraction},
                                 {"purpose": "timelines", "chapter": n, "reply": {"new": [], "erased": [], "labels": {"E1": "main", "F1": "main"}}},
                                 {"purpose": "support", "chapter": n, "reply": {"verdicts": [{"id": "F1", "verdict": "supported"}]}}]
    script["replies"][:0] = [{"purpose": "arcs", "contains": "chapters 6 to 7", "reply": {"arcs": [{"name": "Later", "start": 6}]}}]
    return script


class SeriesBuild(MiniBuild):
    def __init__(self):
        super().__init__(series_script())
        self.second = sequel(self.root / "second.epub")

    def series(self, *epubs, workdir=None, extra=("--yes",), check=True):
        return self.run_annalist("series", str(workdir or self.workdir), *map(str, epubs), *extra, check=check)


class SeriesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.book = SeriesBuild()
        cls.book.build()
        cls.alone = cls.book.json("site/data/wiki.json")
        book = cls.book.json("book.json")
        (cls.book.workdir / "book.json").write_text(json.dumps({**book, "complete": True}), encoding="utf-8")
        cls.target = cls.book.root / "series"
        cls.dry = cls.book.series(MINI, cls.book.second, workdir=cls.target, extra=("--from", str(cls.book.workdir), "--dry-run"))
        shutil.copy(cls.book.workdir / "script.json", cls.target)
        cls.built = cls.book.series(MINI, cls.book.second, workdir=cls.target, extra=("--from", str(cls.book.workdir), "--yes"))
        cls.again = cls.book.series(MINI, cls.book.second, workdir=cls.target)

    @classmethod
    def tearDownClass(cls):
        cls.book.close()

    def json(self, name):
        return json.loads((self.target / name).read_text(encoding="utf-8"))

    def calls(self, purpose):
        rows = [json.loads(line) for line in (self.target / "calls.jsonl").read_text(encoding="utf-8").splitlines()]
        return [r["chapter"] for r in rows if r["purpose"] == purpose]

    def test_the_second_book_continues_the_chapter_numbers(self):
        self.assertEqual([(b["title"], b["from"], b["to"]) for b in self.json("books.json")],
                         [("The Salt Ledger", 1, 5), ("The Blue Lamp Oath", 6, 7)])
        self.assertEqual([c["index"] for c in self.json("chapters.json")], list(range(1, 8)))
        self.assertIn(ARRIVAL, (self.target / "chapters" / "0006.txt").read_text(encoding="utf-8"))
        self.assertEqual([(v["name"], v["from"], v["to"]) for v in self.json("site/data/wiki.json")["volumes"]],
                         [("The Salt Ledger", 1, 5), ("The Blue Lamp Oath", 6, 7)])

    def test_a_series_started_from_a_run_reads_only_the_new_book(self):
        self.assertEqual(self.calls("extract"), [6, 7])
        self.assertIn("chapters 1-7 of 7", self.dry.stdout)
        self.assertTrue(plan_rows(self.dry.stdout)["read"].startswith("run"))

    def test_a_character_from_the_first_book_keeps_one_page_with_facts_from_both(self):
        wiki = self.json("site/data/wiki.json")
        ines = [e for e in wiki["entities"] if e["name"] == "Ines Varro"]
        self.assertEqual(len(ines), 1)
        chapters = {f["chapter"] for f in wiki["facts"] if f["entity"] == ines[0]["id"]}
        self.assertTrue({1, 6} <= chapters, chapters)

    def test_the_end_of_the_first_book_is_not_taken_for_the_end_of_the_series(self):
        self.assertFalse(self.json("book.json")["complete"])
        self.assertFalse((self.target / "ending.json").exists())

    def test_the_run_it_started_from_is_left_alone(self):
        self.assertEqual(self.book.json("site/data/wiki.json"), self.alone)
        self.assertEqual(len(self.book.json("chapters.json")), 5)
        self.assertTrue(self.book.json("book.json")["complete"])

    def test_a_rebuild_reruns_nothing(self):
        self.assertEqual(ran(self.again.stdout), [])


class SeriesRefusalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.book = SeriesBuild()
        cls.book.series(MINI)

    @classmethod
    def tearDownClass(cls):
        cls.book.close()

    def refused(self, proc, words):
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn(words, proc.stderr + proc.stdout)

    def test_a_book_added_later_is_read_after_the_ones_before_it(self):
        plan = self.book.series(MINI, self.book.second, extra=("--dry-run",)).stdout
        self.assertIn("chapters 1-7 of 7", plan)
        self.assertIn("The Blue Lamp Oath 6-7", plan)

    def test_books_already_read_cannot_change_places(self):
        self.refused(self.book.series(self.book.second, MINI, check=False), "different chapters")

    def test_build_refuses_a_series_folder(self):
        self.refused(self.book.build(check=False), "annalist series")

    def test_a_run_of_another_book_cannot_start_a_series(self):
        target = self.book.root / "other"
        proc = self.book.series(self.book.second, MINI, workdir=target, extra=("--from", str(self.book.workdir), "--yes"), check=False)
        self.refused(proc, "does not match")
        self.assertFalse(target.exists())


class SeriesPagesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.epubs = [self.root / "one.epub", self.root / "two.epub"]
        for size, path in enumerate(self.epubs, 30):
            text = [FILLER] * size
            test_epub.write_epub(path, [("Copyright", ["Copyright", *text]), *((f"Chapter {n}", [f"Chapter {n}", *text]) for n in range(1, 4))])

    def tearDown(self):
        self.tmp.cleanup()

    def extract(self, work, **options):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cmd_extract(Namespace(workdir=str(work), min_words=300, **options))
        return [c["title"] for c in json.loads((work / "chapters.json").read_text(encoding="utf-8"))], out.getvalue()

    def test_every_book_leaves_out_the_pages_around_its_story(self):
        titles, out = self.extract(self.root / "series", epubs=self.epubs)
        self.assertEqual(titles, [f"Chapter {n}" for n in (1, 2, 3)] * 2)
        self.assertEqual(out.count("Copyright"), 2)

    def test_a_first_book_read_with_every_page_keeps_them_and_the_next_leaves_them_out(self):
        source, target = self.root / "alone", self.root / "series"
        self.extract(source, epub=str(self.epubs[0]), whole_epub=True)
        (source / "state").mkdir()
        for n in range(1, 5):
            (source / "state" / f"{n:04d}.json").write_text("{}", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            start_from(source, target, self.epubs)
        titles, out = self.extract(target, epubs=self.epubs)
        self.assertEqual(titles, ["Copyright", *(f"Chapter {n}" for n in (1, 2, 3)), *(f"Chapter {n}" for n in (1, 2, 3))])
        self.assertEqual(out.count("Copyright"), 1)


if __name__ == "__main__":
    unittest.main()
