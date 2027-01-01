# Build a series

`annalist series` builds one wiki from the books of a series, given in reading order:

```sh
annalist series runs/saga book1.epub book2.epub --dry-run
annalist series runs/saga book1.epub book2.epub --yes
```

Chapter numbers run on from book to book: when the first book has 28 chapters, the second starts at chapter 29. Every stage works on those numbers, so an entry, an alias, or an open question from one book is known in the next, and the slider hides what it has not reached, across books. Each book keeps the volumes it has when it is built alone, and `books.json` in the run holds each book's title and chapter range.

The site numbers chapters within their book, as in "Book 2, ch 5", also where a summary or an answer names a chapter. A book that prints its own chapter numbers is shown with [those](site.md#chapter-numbers). It shows a book's title only once the slider reaches that book. The menu beside the slider chooses what the slider covers:

- **Full series** runs over every chapter of every book.
- **One book** keeps the slider inside that book and takes the books before it as read, so choosing a book you have not reached moves you to its first chapter and shows everything before it.

The pages are the same in both. The choice stays in the address as `b=2`, while `n` and the file names under `site/text/` keep the run-on number. The Markdown wiki and `review.md` still use the run-on numbers everywhere.

- **Add a book** by running the same command with one more epub at the end. Only the new chapters are read. Books already read cannot change places.
- **Start from a book you have built** with `--from runs/book1`. It copies that run's read and its reply cache to the new folder, and leaves the run as it is. A dry run with `--from` makes the copy too, so it can price the build.
- **`--title`** names the series. Later, change `title` in `book.json`.
- **`complete`** in `book.json` means that the whole series is finished. A series never sets it by itself, since the end of one book is not the end of the story.
- **Pages around the story**, such as a copyright page or a sample of the next book, are left out of every book, as in a single build. A book that was already read with them keeps them, so it is not read again.
- **`last_chapter`** cannot be used in a series.

The power types and the extra character fields are chosen from the first book read. A later book adds types at its volume ends, as a long single book does, but not character fields. Add those to `extra_fields` by hand.
