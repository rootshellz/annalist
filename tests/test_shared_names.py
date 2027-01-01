import unittest

from annalist.state import Knowledge


def entry(name, *aliases, etype="character"):
    return {"name": name, "type": etype, "aliases": [{"name": a, "unique": unique} for a, unique in aliases], "summary": f"{name}."}


def read(*chapters):
    kb = Knowledge()
    for n, entities in enumerate(chapters, 1):
        kb.apply({"chapter": n, "title": "", "extraction": {
            "entities": entities, "facts": [{"entity": e["name"], "claim": f"{e['name']} in chapter {n}.", "quotes": ["q"]} for e in entities]}})
    return kb


def chapters_of(kb, name):
    return [f["chapter"] for f in kb.facts if f["entity"] == name]


class SharedNameTest(unittest.TestCase):
    def test_a_new_full_name_is_not_joined_to_another_through_a_first_name_they_share(self):
        kb = read([entry("Osric Hale", ("Osric", False))], [entry("Osric Venn", ("Osric", False))])
        self.assertEqual(chapters_of(kb, "Osric Hale"), [1])
        self.assertEqual(chapters_of(kb, "Osric Venn"), [2])
        self.assertNotIn("Osric Venn", kb.entities["Osric Hale"]["aliases"])

    def test_the_short_name_then_means_whoever_was_listed_with_it_last(self):
        hale, venn, bare = entry("Osric Hale", ("Osric", False)), entry("Osric Venn", ("Osric", False)), entry("Osric")
        kb = read([hale], [venn], [bare], [hale], [bare])
        self.assertEqual(chapters_of(kb, "Osric Venn"), [2, 3])
        self.assertEqual(chapters_of(kb, "Osric Hale"), [1, 4, 5])

    def test_a_short_name_goes_to_the_namesake_seen_since(self):
        kb = read([entry("Osric Hale", ("Osric", False))], [entry("Osric the Ferryman")], [entry("Osric")])
        self.assertEqual(chapters_of(kb, "Osric Hale"), [1])
        self.assertEqual(chapters_of(kb, "Osric the Ferryman"), [2, 3])

    def test_two_namesakes_first_listed_in_one_chapter_stay_apart(self):
        kb = read([entry("Osric Hale", ("Osric", False)), entry("Osric Venn", ("Osric", False))])
        self.assertEqual(set(kb.entities), {"Osric Hale", "Osric Venn"})

    def test_a_by_name_two_pages_share_is_left_to_the_judge(self):
        kb = read([entry("Cloaked rower", ("Greycoat", False)), entry("Osric Hale")], [entry("Osric Hale", ("Greycoat", False))])
        self.assertEqual(kb.resolve("Greycoat"), "Cloaked rower")
        self.assertEqual(kb.entities["Osric Hale"]["claims"], [{"name": "Greycoat", "chapter": 2}])

    def test_an_alias_marked_unique_still_joins(self):
        kb = read([entry("Osric Hale", ("the Grey Ferryman", True))], [entry("Tobin Marsh", ("the Grey Ferryman", True))])
        self.assertEqual(set(kb.entities), {"Osric Hale"})

    def test_a_fuller_name_still_joins_the_page_of_the_short_one(self):
        kb = read([entry("Osric")], [entry("Osric Venn", ("Osric", False))])
        self.assertEqual(len(kb.entities), 1)

    def test_a_title_or_a_second_spelling_is_not_a_second_person(self):
        for other in ("Captain Hale", "Edmund Osric Hale", "Osric Haile"):
            with self.subTest(other):
                kb = read([entry("Osric Hale", ("Osric", False), ("Hale", False))], [entry(other, ("Osric", False), ("Hale", False))])
                self.assertEqual(set(kb.entities), {"Osric Hale"})


if __name__ == "__main__":
    unittest.main()
