import json
import re
import unittest

from annalist.numbering import chapter_labels, title_number
from tests.test_build import build_script, MiniBuild, site_views


def labels(*titles, book="The Salt Ledger"):
    return [c.get("no", c.get("name")) for c in chapter_labels(titles, book)]


class TitleNumberTest(unittest.TestCase):
    def test_a_number_is_read_in_every_way_books_print_it(self):
        for title, wanted in {"4": (4, ""), "4. The Weir": (4, "The Weir"), "4: The Weir": (4, "The Weir"), "4 The Weir": (4, "The Weir"),
                              "Chapter 12": (12, ""), "CHAPTER 12 - Rain": (12, "Rain"), "Chapter 12, Rain": (12, "Rain"), "CH:01": (1, ""),
                              "IX": (9, ""), "XLII. Rain": (42, "Rain"), "Chapter CXIV": (114, ""), "One": (1, ""), "Chapter Two: Rain": (2, "Rain"),
                              "Chapter Twenty-One": (21, ""), "CHAPTER ONE HUNDRED AND SIX": (106, ""), "Chapter One Hundred": (100, ""),
                              "Chapter One Hundred Twenty-Three": (123, "")}.items():
            self.assertEqual(title_number(title), wanted, title)

    def test_words_that_only_look_like_a_number_are_not_one(self):
        for title in ("I-1. The Weir", "1-1: THE WEIR", "One Last Thing", "I Remember the Weir", "Civil", "1922: A Visitor", "3:55 p.m.", "1,000 Lamps",
                      "1.1. The Weir", "Prologue", "Mild", "c12", ""):
            self.assertIsNone(title_number(title), title)


class ChapterLabelsTest(unittest.TestCase):
    def test_chapters_between_numbers_go_by_their_name(self):
        self.assertEqual(labels("Prologue", "1: Rain", "2: Fog", "I-1. The Weir", "3: Snow", "Epilogue"),
                         ["Prologue", 1, 2, "I-1. The Weir", 3, "Epilogue"])

    def test_a_named_part_with_a_title_goes_by_its_name_alone(self):
        got = chapter_labels(["Prologue: To the Weir", "1", "Interlude One: Rain", "2", "3", "EPILOGUE - After the Flood"], "The Salt Ledger")
        self.assertEqual([got[i] for i in (0, 2, 5)], [{"name": "Prologue", "title": "To the Weir"}, {"name": "Interlude One", "title": "Rain"},
                                                       {"name": "EPILOGUE", "title": "After the Flood"}])

    def test_a_repeated_name_says_where_it_stands(self):
        self.assertEqual(labels("1", "2", "Interlude", "3", "4", "Interlude", "5"), [1, 2, "Interlude after ch 2", 3, 4, "Interlude after ch 4", 5])

    def test_a_number_the_build_skipped_does_not_shift_the_rest(self):
        self.assertEqual(labels("Chapter 1", "Chapter 2", "Chapter 4", "Chapter 5"), [1, 2, 4, 5])

    def test_the_first_chapter_of_the_next_book_keeps_no_number(self):
        self.assertEqual(labels(*(f"{n}: Rain" for n in range(1, 9)), "1: Another Rain"), [*range(1, 9), None])

    def test_a_number_repeated_by_the_next_chapter_stays_with_the_first(self):
        self.assertEqual(labels("Chapter 1", "Chapter 2", "Chapter 2, The Salt Ledger", "Chapter 3", "Chapter 4", "Chapter 5", "Chapter 6", "Chapter 7"),
                         [1, 2, None, 3, 4, 5, 6, 7])
        self.assertEqual(labels("One", "Two", *(f"Chapter {n}" for n in range(1, 13))), [None, None, *range(1, 13)])

    def test_a_title_that_cannot_stand_in_a_sentence_is_no_name(self):
        self.assertEqual(labels("1", "2", "3", "4", "5", "6", "c325", "The Salt Ledger", "A" + " long" * 12, "<b>", "file_7", "Unknown"), [*range(1, 7)] + [None] * 6)

    def test_numbers_of_no_use_are_left_alone(self):
        parts = [str(n) for n in (1, 2, 3, 4, 1, 2, 3, 4)]
        split = ["Chapter 1", "Chapter 1", "Chapter 1", "Chapter 2", "Chapter 2", "Chapter 2"]
        for titles in (parts, split, ["Rain", "Fog"], ["1", "2"], ["1930", "1931", "1932"], ["1", "10", "100", "110"],
                       ["1", "2", "3"] + ["Rain"] * 6, []):
            self.assertEqual(chapter_labels(titles, "The Salt Ledger"), [{}] * len(titles), titles)


class NumberedSiteTest(unittest.TestCase):
    TITLES = ["Prologue", "1: The Missing Page", "Chapter Two", "The Weir at Night, and What Was Left There by the River", "3. The Salt Ledger"]

    @classmethod
    def setUpClass(cls):
        cls.book = MiniBuild(build_script())
        cls.book.build()
        path = cls.book.workdir / "chapters.json"
        rows = json.loads(path.read_text(encoding="utf-8"))
        for row, title in zip(rows, cls.TITLES):
            row["title"] = title
        path.write_text(json.dumps(rows), encoding="utf-8")
        cls.book.run_annalist("export", str(cls.book.workdir), str(cls.book.root / "out"))
        cls.wiki = json.loads((cls.book.root / "out" / "data" / "wiki.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.book.close()

    def views(self, *views, change=None):
        wiki = json.loads(json.dumps(self.wiki))
        if change:
            change(wiki)
        path = self.book.root / "views.json"
        path.write_text(json.dumps(wiki), encoding="utf-8")
        return site_views(path, *views)

    def text(self, view, change=None):
        out = self.views(view, change=change)[view]
        return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", "", out["html"] if isinstance(out, dict) else out))

    def test_the_site_data_carries_each_chapters_number_or_name(self):
        self.assertEqual([(c["n"], c.get("no"), c.get("name"), c["title"]) for c in self.wiki["chapters"]],
                         [(1, None, "Prologue", "Prologue"), (2, 1, None, "The Missing Page"), (3, 2, None, ""),
                          (4, None, None, self.TITLES[3]), (5, 3, None, "The Salt Ledger")])

    def test_pages_name_chapters_as_the_book_does(self):
        self.assertIn("Everything known up to Prologue", self.text("home@1"))
        self.assertNotIn("Prologue: Prologue", self.text("home@1"))
        self.assertIn("Everything known up to chapter 1: The Missing Page", self.text("home@2"))
        self.assertIn("Everything known up to the chapter after ch 2: The Weir at Night", self.text("home@4"))
        self.assertIn("Synopses of Prologue to chapter 3", self.text("route:chapters@5"))
        self.assertIn("Synopses of Prologue to the chapter after ch 2", self.text("route:chapters@4"))
        self.assertIn("<h1>Chapter 2</h1>", self.views("chapter:3@5")["chapter:3@5"])

    def test_the_header_names_the_chapter(self):
        out = self.views("route:home@1", "slider@1", "route:home@5", "slider@5")
        self.assertEqual(out["slider@1"], {"label": "I'm on", "chapter": "Prologue"})
        self.assertEqual(out["slider@5"], {"label": "I'm on chapter", "chapter": 3})

    def test_prose_uses_the_same_numbers(self):
        eid = self.wiki["entities"][0]["id"]
        for text, wanted in {"In chapter 2, she waits (ch 5).": "In chapter 1, she waits (ch 3).", "Seen (ch 1, 2, 3).": "Seen (Prologue, ch 1, 2).",
                             "Seen twice (ch 1).": "Seen twice (Prologue).", "Over chapters 2 to 5 it burns.": "Over chapters 1 to 3 it burns.",
                             "Later (ch 4).": "Later (the chapter after ch 2).", "Dark. Chapter 3 says why.": "Dark. Chapter 2 says why.", "In chapter 400 of a scroll.": "In chapter 400 of a scroll."}.items():
            self.assertIn(wanted, self.text(f"{eid}@5", lambda w: w["entities"][0].update(first=1, name_chapter=1, summary={"chapter": 1, "text": text})))

    def test_a_reference_links_to_its_chapter(self):
        def change(wiki):
            ines = next(e for e in wiki["entities"] if e["name"] == "Ines Varro")
            ines["history"] = [{"arc": "All", "start": 1, "end": 5, "shown": 5, "text": "She waits (ch 1). She leaves (ch 5)."}]
        ines = next(e["id"] for e in self.wiki["entities"] if e["name"] == "Ines Varro")
        html = self.views(f"{ines}@5", change=change)[f"{ines}@5"]
        self.assertRegex(html, r'\(<a data-go="ch:1"[^>]*>Prologue</a>\)')
        self.assertRegex(html, r'\(<a data-go="ch:5"[^>]*>ch 3</a>\)')

    def test_the_name_of_a_chapter_not_reached_stays_hidden(self):
        def change(wiki):
            wiki["chapters"][3].update(name="The Drowning of Ines", title="The Drowning of Ines")
        out = self.views("chapter:4@2", "home@2", "route:chapters@2", "chapter:4@4", change=change)
        for view in ("chapter:4@2", "home@2", "route:chapters@2"):
            self.assertNotIn("Drowning", json.dumps(out[view]))
        self.assertIn("The chapter after ch 2", out["chapter:4@2"])
        self.assertIn("The Drowning of Ines", out["chapter:4@4"])

    def test_a_title_numbered_in_two_parts_is_shown_whole(self):
        def change(wiki):
            for c in wiki["chapters"]:
                for key in ("no", "name"):
                    c.pop(key, None)
            wiki["chapters"][1]["title"] = "1-1: THE WEIR"
        self.assertIn("chapter 2: 1-1: THE WEIR", self.text("home@2", change))


if __name__ == "__main__":
    unittest.main()
