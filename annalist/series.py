import os
import shutil
import sys
from pathlib import Path

from .build import cmd_build, MIN_WORDS, Run
from .epub import chapter_shape, extract_series
from .export import ALONE
from .files import read_json, state_paths, write_json


KEPT = ("chapters.json", "chapters", "state", "cache", "corrections.json", "relate-replies.json", "answers.json", "arcs.json", "newtypes.json")


def start_from(source, workdir, epubs):
    """Copy what a read book needs to become the start of a series. Every later stage runs again on the reply cache."""
    if not state_paths(source):
        sys.exit(f"annalist series: {source} holds no read chapters")
    held = read_json(source / "chapters.json", [])
    if not any(chapter_shape(held) == chapter_shape(extract_series(epubs, MIN_WORDS, whole=k).chapters[:len(held)]) for k in range(len(epubs) + 1)):
        sys.exit(f"annalist series: {source} does not match the first of these epubs, so its read cannot start the series")
    staged = workdir.with_name(f"{workdir.name}.new-{os.getpid()}")
    try:
        staged.mkdir(parents=True)
        for name in KEPT:
            path = source / name
            if path.is_dir():
                shutil.copytree(path, staged / name)
            elif path.exists():
                shutil.copy2(path, staged / name)
        book = {k: v for k, v in read_json(source / "book.json", {}).items() if k != "title"}
        write_json(staged / "book.json", {**book, "complete": False})
        staged.rename(workdir)
    except BaseException:
        shutil.rmtree(staged, ignore_errors=True)
        raise
    print(f"annalist series: copied the read of {source} to {workdir}")


def alone_copy(source, books, chapters):
    """Which book of the series a run built from that book alone holds, and the data of its site without what only its own folder can serve."""
    wiki, held = read_json(source / "site" / "data" / "wiki.json", None), read_json(source / "chapters.json", [])
    if not wiki or not held:
        sys.exit(f"annalist series: {source} holds no built site; build that book alone first")
    words = [c["words"] for c in chapters]
    no = next((k for k, b in enumerate(books, 1) if words[b["from"] - 1:b["to"]] == [c["words"] for c in held]), None)
    if no is None:
        sys.exit(f"annalist series: the chapters of {source} are those of none of the books of this series")
    if no == 1:
        sys.exit(f"annalist series: {source} is the first book, which has no earlier books to leave out")
    book = {k: v for k, v in wiki["book"].items() if k != "review_tools"}
    return no, {**{k: v for k, v in wiki.items() if k != "checks"}, "book": book}


def add_alone(args, workdir, sources):
    run = Run(args)
    copies = [(source, *alone_copy(source, run.extraction.books, run.extraction.chapters)) for source in sources]
    for source, no, wiki in copies:
        if not args.dry_run:
            write_json(workdir / ALONE / f"{no:04d}.json", wiki)
        print(f"annalist series: the page of book {no} alone comes from {source}")


def cmd_series(args):
    workdir = Path(args.workdir).resolve()
    epubs = [Path(p).resolve() for p in args.epubs]
    if len(set(epubs)) < len(epubs):
        sys.exit("annalist series: the same epub is given twice")
    source = Path(args.source).resolve() if args.source else None
    if read_json((source or workdir) / "book.json", {}).get("last_chapter") is not None:
        sys.exit("annalist series: book.json sets last_chapter, which would cut the series short; a series cannot use it")
    if source and (workdir / "book.json").exists():
        print(f"annalist series: {workdir} is already started, so nothing is copied from {source}")
    elif source:
        start_from(source, workdir, epubs)
    args.epub, args.volumes = str(epubs[0]), None
    if args.alone:
        add_alone(args, workdir, [Path(p).resolve() for p in args.alone])
    cmd_build(args)
