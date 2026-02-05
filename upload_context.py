import argparse
import os
from execute import index_file


def main():
    parser = argparse.ArgumentParser(description="Upload and index a PDF/TXT file into Supabase.")
    parser.add_argument("file", help="Path to the PDF/TXT file")
    parser.add_argument("group", help="Group slug or id")
    parser.add_argument("--title", help="Optional display title (defaults to filename)")
    args = parser.parse_args()

    file_path = os.path.abspath(args.file)
    if not os.path.isfile(file_path):
        raise SystemExit(f"File not found: {file_path}")

    index_file(file_path, args.group, args.title)


if __name__ == "__main__":
    main()
