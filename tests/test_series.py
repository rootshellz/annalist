import contextlib
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path

from annalist.epub import cmd_extract
from annalist.series import start_from
from tests import test_epub
from tests.test_build import BOOK_REPLY, build_script, MiniBuild, MINI, plan_rows, ran, site_views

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


def series_script(first=6):
    script = build_script()
    read = {first: empty_extraction("Ines brings the ledger back.", facts=[
                {"entity": "Ines Varro", "claim": "Ines carried the mended ledger up the abbey stair.", "quotes": [ARRIVAL],
                 "asserted_by": "narrator", "status": "stated"}]),
            first + 1: empty_extraction("Marek brings news of the northern lamp.",
                                entities=[{"name": "Marek Dorn", "type": "character", "aliases": [], "summary": "A messenger from the north."}],
                                facts=[{"entity": "Marek Dorn", "claim": "Marek told Ines about the northern lamp.", "quotes": [LOSS],
                                        "asserted_by": "narrator", "status": "stated"}])}
    for n, extraction in read.items():
        script["replies"][:0] = [{"purpose": "extract", "chapter": n, "reply": extraction},
                                 {"purpose": "timelines", "chapter": n, "reply": {"new": [], "erased": [], "labels": {"E1": "main", "F1": "main"}}},
                                 {"purpose": "support", "chapter": n, "reply": {"verdicts": [{"id": "F1", "verdict": "supported"}]}}]
    script["replies"][:0] = [{"purpose": "arcs", "contains": f"chapters {first} to {first + 1}", "reply": {"arcs": [{"name": "Later", "start": first}]}}]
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


    def views(self, *views, change=None):
        wiki = self.json("site/data/wiki.json")
        if change:
            change(wiki)
        path = self.book.root / "views.json"
        path.write_text(json.dumps(wiki), encoding="utf-8")
        return site_views(path, *views)

    def test_the_site_data_lists_the_books(self):
        self.assertEqual(self.json("site/data/wiki.json")["book"]["books"],
                         [{"title": "The Salt Ledger", "from": 1, "to": 5}, {"title": "The Blue Lamp Oath", "from": 6, "to": 7}])
        self.assertNotIn("books", self.alone["book"])

    def test_every_view_numbers_chapters_within_their_book(self):
        wiki = self.json("site/data/wiki.json")
        ines = next(e["id"] for e in wiki["entities"] if e["name"] == "Ines Varro")
        out = self.views("home@7", "chapter:6@7", f"{ines}@7", f"{ines}@7?tab=facts", "mysteries@7", "route:chapters@7", "route:graph:story@7",
                         "route:graph@7", "route:cat:character@7", f"hover:{ines}@7", "search:Ines@7", *(f"volume:{v['id']}@7" for v in wiki["volumes"]))
        pages = {k: v["html"] if isinstance(v, dict) else v for k, v in out.items()}
        for view, html in pages.items():
            text = re.sub(r"<[^>]*>", " ", html)
            self.assertNotRegex(text, r"(?i)(?<!Book \d, )\bch(apters?)? \d", view)
            self.assertNotRegex(text, r"(?i)\bch(apters?)? [67]\b", view)
        self.assertIn("Everything known up to Book 2, chapter 2: Nine Nights", pages["home@7"])
        self.assertIn("Book 2, ch 1", pages["chapter:6@7"])
        self.assertIn("Book 1, chapter 1 to Book 2, chapter 2", pages["route:chapters@7"])
        self.assertIn(">Book 2</text>", pages["route:graph:story@7"])

    def test_prose_that_names_a_chapter_names_its_book(self):
        texts = {"In chapter 6, she waits (ch 7).": "In Book 2, chapter 1, she waits (Book 2, ch 2).",
                 "Seen twice (ch 2, 3).": "Seen twice (Book 1, ch 2, 3).",
                 "Seen twice (ch 2, ch 7).": "Seen twice (Book 1, ch 2, Book 2, ch 2).",
                 "Over chapters 4 to 7 it burns.": "Over Book 1, chapter 4 to Book 2, chapter 2 it burns.",
                 "Over chapters 6 and 7 it burns.": "Over Book 2, chapters 1 and 2 it burns.",
                 "In chapter 6, 12 men and chapter 400 of a scroll.": "In Book 2, chapter 1, 12 men and chapter 400 of a scroll."}
        for text, wanted in texts.items():
            def change(wiki):
                wiki["entities"][0].update(name="Book", name_chapter=1, first=1, summary={"chapter": 1, "text": text})
            eid = self.json("site/data/wiki.json")["entities"][0]["id"]
            html = self.views(f"{eid}@7", change=change)[f"{eid}@7"]
            self.assertIn(wanted, re.sub(r"<[^>]*>", "", html))

    def test_a_chapter_reference_in_a_section_links_to_that_chapter(self):
        def change(wiki):
            ines = next(e for e in wiki["entities"] if e["name"] == "Ines Varro")
            ines["history"] = [{"arc": "Later", "start": 6, "end": 7, "shown": 7, "text": "She returns (ch 6)."}]
            wiki["entities"].append({**ines, "id": "book", "name": "Book", "aliases": [], "history": []})
            wiki["facts"].append({**wiki["facts"][0], "id": "x", "entity": "book"})
        ines = next(e["id"] for e in self.json("site/data/wiki.json")["entities"] if e["name"] == "Ines Varro")
        html = self.views(f"{ines}@7", change=change)[f"{ines}@7"]
        self.assertRegex(html, r'\(<a data-go="ch:6"[^>]*>Book 2, ch 1</a>\)')

    def test_a_book_the_reader_has_not_reached_keeps_its_title_hidden(self):
        out = self.views("route:home@5", "header@5", "route:home@6")
        for view in ("route:home@5", "header@5"):
            self.assertNotIn("Blue Lamp Oath", json.dumps(out[view]))
        self.assertIn("The Blue Lamp Oath", out["route:home@6"]["html"])

    def test_the_header_names_the_book_beside_the_slider(self):
        self.assertEqual(self.views("route:home@6", "slider@6")["slider@6"], {"label": "I'm on", "chapter": "Book 2, ch 1"})

    def test_a_title_that_starts_with_its_own_number_shows_only_the_books_number(self):
        def change(wiki):
            wiki["chapters"][5]["title"] = "4: THE BLUE LAMP"
        html = self.views("home@6", change=change)["home@6"]
        self.assertIn("Everything known up to Book 2, chapter 1: THE BLUE LAMP", html)

    def test_each_book_shows_its_own_printed_numbers(self):
        def change(wiki):
            for c, label in zip(wiki["chapters"], [{"name": "Prologue", "title": "Prologue"}, {"no": 1}, {"no": 2}, {"no": 3}, {"name": "Epilogue", "title": "Epilogue"}]):
                c.update(label)
            wiki["entities"][0].update(first=1, name_chapter=1, summary={"chapter": 1, "text": "Seen (ch 1, 2, 3, 6) and in chapter 5."})
        eid = self.json("site/data/wiki.json")["entities"][0]["id"]
        out = self.views("home@4", "home@7", "route:chapters@7", f"{eid}@7", change=change)
        self.assertIn("Everything known up to Book 1, chapter 3:", out["home@4"])
        self.assertIn("Everything known up to Book 2, chapter 2:", out["home@7"])
        self.assertIn("Synopses of Book 1, Prologue to Book 2, chapter 2", out["route:chapters@7"]["html"])
        self.assertIn("Seen (Book 1, Prologue, Book 1, ch 1, 2, Book 2, ch 1) and in Book 1, Epilogue.", re.sub(r"<[^>]*>", "", out[f"{eid}@7"]))

    def test_a_single_book_keeps_plain_chapter_numbers(self):
        path = self.book.root / "alone.json"
        path.write_text(json.dumps(self.alone), encoding="utf-8")
        out = site_views(path, "route:home@5", "slider@5")
        self.assertIn("Everything known up to chapter 5:", out["route:home@5"]["html"])
        self.assertEqual(out["slider@5"]["chapter"], 5)

    def test_a_book_ahead_of_the_slider_is_untitled_in_the_menu(self):
        out = self.views("route:home@5", "books@5", "route:home@6", "books@6")
        for view in ("route:home@5", "books@5"):
            self.assertNotIn("Blue Lamp Oath", json.dumps(out[view]))
        self.assertIn("Book 2<", out["books@5"]["html"])
        self.assertIn("Book 2: The Blue Lamp Oath", out["books@6"]["html"])

    def test_one_book_limits_the_slider_to_its_chapters(self):
        out = self.views("books:2@2", "books:1@7", "books:@3", "hash:n=7&b=2@1", "hash:n=3&b=2@1", "hash:n=7&b=9@1", "hash:n=6@1")
        self.assertEqual([(out[v]["b"], out[v]["n"], out[v]["min"], out[v]["max"]) for v in ("books:2@2", "books:1@7", "books:@3")],
                         [("2", 6, 6, 7), ("1", 5, 1, 5), ("", 3, 1, 7)])
        self.assertIn("n=6&b=2", out["books:2@2"]["url"])
        self.assertEqual([(out[f"hash:{h}@1"]["b"], out[f"hash:{h}@1"]["n"]) for h in ("n=7&b=2", "n=3&b=2", "n=7&b=9", "n=6")],
                         [("2", 7), ("", 3), ("", 7), ("", 6)])

    def test_a_series_keeps_the_books_word_for_a_volume(self):
        volume = self.json("site/data/wiki.json")["volumes"][1]["id"]
        out = self.views("home@7", f"volume:{volume}@6", f"volume:{volume}@5", change=lambda wiki: wiki["book"].update(volume_word="part"))
        self.assertIn("<h2>Parts</h2>", out["home@7"])
        self.assertIn("Book 2, ch 1 to 2", out["home@7"])
        self.assertIn("The part overview and character arcs unlock when you finish Book 2, chapter 2.", out[f"volume:{volume}@6"])
        self.assertIn("This part starts after Book 1, chapter 5.", out[f"volume:{volume}@5"])

    def test_a_single_book_has_no_menu(self):
        path = self.book.root / "alone.json"
        path.write_text(json.dumps(self.alone), encoding="utf-8")
        out = site_views(path, "books@5")
        self.assertTrue(out["books@5"]["hidden"])


class AloneTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.book = SeriesBuild()
        cls.own = cls.book.root / "own"
        cls.own.mkdir()
        script = series_script(first=1)
        script["replies"].insert(0, {"purpose": "book", "reply": {**BOOK_REPLY, "timeline_kind": "linear", "timeline_note": ""}})
        (cls.own / "script.json").write_text(json.dumps(script), encoding="utf-8")
        shutil.copy(cls.book.workdir / "book.json", cls.own)
        cls.unbuilt = cls.book.series(MINI, cls.book.second, extra=("--yes", "--alone", str(cls.own)), check=False)
        cls.book.run_annalist("build", str(cls.book.second), str(cls.own), "--yes")
        cls.before = cls.files(cls.own)
        cls.book.series(MINI, cls.book.second)
        cls.plain = cls.book.json("site/data/wiki.json")
        cls.dry = cls.book.series(MINI, cls.book.second, extra=("--dry-run", "--alone", str(cls.own)))
        cls.dry_left = (cls.book.workdir / "alone").exists()
        cls.added = cls.book.series(MINI, cls.book.second, extra=("--yes", "--alone", str(cls.own)))
        cls.again = cls.book.series(MINI, cls.book.second)
        cls.site = cls.book.workdir / "site"
        cls.wiki = cls.book.json("site/data/wiki.json")
        cls.page = cls.book.json("site/alone/2/data/wiki.json")

    @classmethod
    def tearDownClass(cls):
        cls.book.close()

    @staticmethod
    def files(folder):
        return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}

    def views(self, name, *views):
        return site_views(self.book.workdir / name, *views)

    def test_the_page_of_one_book_holds_only_what_that_book_says(self):
        own = json.loads((self.own / "site" / "data" / "wiki.json").read_text(encoding="utf-8"))
        for part in ("chapters", "entities", "facts", "relations", "questions", "volumes"):
            self.assertEqual(self.page[part], own[part], part)
        self.assertEqual(self.page["book"]["title"], "The Blue Lamp Oath")
        self.assertEqual(self.page["book"]["max"], 2)
        self.assertIn(6, {f["chapter"] for f in self.wiki["facts"]})

    def test_only_the_export_runs_again_and_the_series_pages_stay_the_same(self):
        self.assertEqual(ran(self.added.stdout), ["export"])
        self.assertEqual(ran(self.again.stdout), [])
        self.assertEqual({k: v for k, v in self.wiki["book"].items() if k != "alone"}, self.plain["book"])
        self.assertEqual({k: v for k, v in self.wiki.items() if k != "book"}, {k: v for k, v in self.plain.items() if k != "book"})

    def test_a_dry_run_names_the_book_and_copies_nothing(self):
        self.assertIn("book 2", self.dry.stdout)
        self.assertFalse(self.dry_left)

    def test_the_run_it_comes_from_is_left_alone(self):
        self.assertEqual(self.files(self.own), self.before)

    def test_its_chapters_open_under_their_own_numbers(self):
        texts = self.site / "alone" / "2" / "text"
        self.assertEqual(sorted(p.name for p in texts.iterdir()), ["0001.txt", "0002.txt"])
        self.assertIn(ARRIVAL, (texts / "0001.txt").read_text(encoding="utf-8"))

    def test_the_menu_offers_the_book_alone_and_hides_a_title_not_reached(self):
        got = self.views("site/data/wiki.json", "books@1", "books@6")
        offer = re.compile(r'<option value="alone:2">([^<]*)</option>')
        self.assertEqual(offer.findall(got["books@1"]["html"]), ["Book 2 alone"])
        self.assertEqual(offer.findall(got["books@6"]["html"]), ["Book 2 alone: The Blue Lamp Oath"])
        self.assertNotIn("alone:1", got["books@6"]["html"])

    def test_the_menu_of_a_series_without_such_a_book_offers_none(self):
        path = self.book.root / "plain.json"
        path.write_text(json.dumps(self.plain), encoding="utf-8")
        self.assertNotIn("alone", site_views(path, "books@6")["books@6"]["html"])

    def test_the_page_of_one_book_has_plain_chapter_numbers_and_the_same_menu(self):
        got = self.views("site/alone/2/data/wiki.json", "books@2")["books@2"]
        self.assertEqual((got["label"], got["max"], got["hidden"], got["value"]), (2, 2, False, "alone:2"))
        self.assertIn("The Salt Ledger", got["html"])

    def test_a_later_books_title_stays_hidden_on_the_page_of_one_book(self):
        page = json.loads(json.dumps(self.page))
        page["book"]["series"]["books"].append({"title": "The Third Title", "from": 8, "to": 9})
        path = self.book.root / "three.json"
        path.write_text(json.dumps(page), encoding="utf-8")
        html = site_views(path, "books@2")["books@2"]["html"]
        self.assertIn(">Book 3<", html)
        self.assertNotIn("The Third Title", html)

    def test_choosing_keeps_the_readers_place(self):
        got = self.views("site/data/wiki.json", "pick:alone:2@7", "pick:alone:2@3", "pick:2@3")
        self.assertEqual(got["pick:alone:2@7"], "alone/2/index.html#n=2")
        self.assertEqual(got["pick:alone:2@3"], "alone/2/index.html")
        self.assertIsNone(got["pick:2@3"])
        back = self.views("site/alone/2/data/wiki.json", "pick:@2", "pick:2@1", "pick:1@2")
        self.assertEqual(back, {"pick:@2": "../../index.html#n=7", "pick:2@1": "../../index.html#n=6&b=2", "pick:1@2": "../../index.html#n=5&b=1"})

    def test_a_public_export_drops_the_quotes_and_the_text_of_the_book_alone(self):
        out = self.book.root / "public"
        self.book.run_annalist("export", str(self.book.workdir), str(out), "--public")
        page = json.loads((out / "alone" / "2" / "data" / "wiki.json").read_text(encoding="utf-8"))
        self.assertFalse(page["book"]["text"])
        self.assertFalse((out / "alone" / "2" / "text").exists())
        self.assertTrue(any("quotes" in f for f in self.page["facts"]))
        self.assertFalse(any("quotes" in f for f in page["facts"]))

    def test_a_run_that_cannot_stand_alone_is_refused(self):
        self.assertNotEqual(self.unbuilt.returncode, 0)
        self.assertIn("no built site", self.unbuilt.stderr)
        first = self.book.root / "first"
        shutil.copytree(self.own, first)
        shutil.copy(self.book.workdir / "chapters.json", first)
        proc = self.book.series(MINI, self.book.second, extra=("--yes", "--alone", str(first)), check=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("none of the books", proc.stderr)
        (first / "chapters.json").write_text(json.dumps(self.book.json("chapters.json")[:5]), encoding="utf-8")
        proc = self.book.series(MINI, self.book.second, extra=("--yes", "--alone", str(first)), check=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("first book", proc.stderr)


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
