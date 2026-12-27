import argparse

from ancy import __version__


def main() -> None:
    parser = argparse.ArgumentParser(prog="ancy", description="AI coding agent")
    parser.add_argument("--version", action="version", version=f"ancy {__version__}")
    parser.parse_args()
    parser.print_help()
