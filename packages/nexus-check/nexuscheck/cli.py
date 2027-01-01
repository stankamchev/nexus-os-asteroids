# SPDX-License-Identifier: MIT
import argparse
import json
import os
import sys

from . import __version__, files, notes, phone, trial


def report(found, good="ok"):
    """Print it and say whether it passed."""
    for level, where, text in found:
        print(f"{'FAIL' if level == 'FAIL' else 'note'}  {where}: {text}")
    bad = sum(1 for x in found if x[0] == "FAIL")
    print(f"{bad} problem{'s' * (bad != 1)}" if bad else good)
    return 1 if bad else 0


def save(path):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path + ".new", "w") as f:
        json.dump(phone.look(), f)
    os.replace(path + ".new", path)


def against(path):
    try:
        with open(path) as f:
            return phone.compare(json.load(f), phone.look())
    except (OSError, ValueError, KeyError):
        return phone.compare(None, phone.look())


def main():
    if sys.argv[1:2] == ["as-root"]:  # the commands of others follow, so nothing here is an option
        if os.geteuid():
            sys.exit("nexus-check as-root is for the window that asks for your password")
        sys.exit(trial.as_root(sys.argv[2:]))
    if sys.argv[1:2] == ["guard"]:  # started by the guards beside an open repair
        sys.exit(trial.guard(sys.argv[2]))
    p = argparse.ArgumentParser(prog="nexus-check", description="Tests a change with fixed rules, without AI")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("files", help="are these settings or scripts whole, understood and allowed")
    f.add_argument("path", nargs="+")
    k = sub.add_parser("package", help="look into package files before they are installed")
    k.add_argument("file", nargs="+")
    o = sub.add_parser("phone", help="does the phone work as it should")
    o.add_argument("--save", metavar="FILE", help="remember how it is now")
    o.add_argument("--against", metavar="FILE", help="only say what got worse since then")
    a = p.parse_args()
    if a.cmd == "files":
        sys.exit(report([x for path in a.path for x in files.one(os.path.abspath(path), repair=False)] + files.screen([os.path.abspath(x) for x in a.path])))
    if a.cmd == "package":
        code = 0
        for file in a.file:
            print(os.path.basename(file))
            code |= report(files.package(file))
        sys.exit(code)
    if a.save:
        return save(a.save)
    sys.exit(report(against(a.against) if a.against else phone.compare(None, phone.look())))


def notes_main():
    p = argparse.ArgumentParser(prog="nexus-notes", description="What we learned about this phone, from our own notes")
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("find", help="the places that fit these words best")
    f.add_argument("words", nargs="+")
    s = sub.add_parser("show", help="one whole note")
    s.add_argument("name")
    sub.add_parser("list", help="all notes")
    a = p.parse_args()
    have = sorted({n for n, _, _ in notes.load()})
    if not have:
        sys.exit(f"there are no notes in {notes.folder()}")
    if a.cmd == "find":
        print(notes.show(notes.find(" ".join(a.words), 7000)) or "nothing in the notes fits these words")
    elif a.cmd == "list":
        print("\n".join(have))
    elif a.name not in have:
        sys.exit("no such note. There are: " + ", ".join(have))
    else:
        name = a.name if "/" in a.name else a.name + "/SKILL"
        with open(f"{notes.folder()}/{name.replace('/', '/references/') if '/SKILL' not in name else name}.md", encoding="utf-8") as x:
            print(x.read(), end="")
