import argparse
import sys

from store.keys import Store
from store.log import BrokenLog


def parsed():
    parser = argparse.ArgumentParser(prog="store")
    parser.add_argument("file")
    commands = parser.add_subparsers(dest="command", required=True)
    setting = commands.add_parser("set")
    setting.add_argument("key")
    setting.add_argument("value")
    setting.add_argument("--ttl", type=float)
    commands.add_parser("get").add_argument("key")
    commands.add_parser("del").add_argument("key")
    commands.add_parser("list").add_argument("prefix", nargs="?", default="")
    commands.add_parser("compact")
    return parser.parse_args()


def run(args):
    store = Store(args.file)
    if args.command == "set":
        store.set(args.key, sys.stdin.read() if args.value == "-" else args.value, args.ttl)
    elif args.command == "get":
        print(store.get(args.key))
    elif args.command == "del":
        store.delete(args.key)
    elif args.command == "list":
        print("".join(f"{key}\n" for key in store.keys(args.prefix)), end="")
    else:
        store.compact()


try:
    run(parsed())
except KeyError as missing:
    sys.exit(f"no such key: {missing}")
except BrokenLog as broken:
    print(broken, file=sys.stderr)
    sys.exit(2)
