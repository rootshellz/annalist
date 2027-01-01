import os
import shutil
import sys
from pathlib import Path

from .build import cmd_build, MIN_WORDS
from .epub import chapter_shape, extract_series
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
    cmd_build(args)
