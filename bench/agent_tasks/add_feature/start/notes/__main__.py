import argparse

from notes import store


def main(argv=None):
    parser = argparse.ArgumentParser(prog="notes")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("add").add_argument("text")
    commands.add_parser("list")
    args = parser.parse_args(argv)
    if args.command == "add":
        store.add(args.text)
        return
    for note in store.load():
        print(f"{note['id']}. [{'x' if note['done'] else ' '}] {note['text']}")


if __name__ == "__main__":
    main()
