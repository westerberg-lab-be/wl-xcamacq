"""`python -m wl_xspectator.page --config FILE --folder DIR`: serves the behavior page's rows and pictures.

The folder is a simulated session's (`source.write_folder`), played at the pace it happened; the program goes on
serving what it holds after the folder's end. A config or folder it cannot use stops it with the reason.
"""

from __future__ import annotations

import argparse
import math
import sys
import threading

from wl_xspectator.page import SettingsError, load_settings
from wl_xspectator.page.server import PageServer
from wl_xspectator.page.source import FolderError, FolderSource
from wl_xspectator.page.store import Picture, Store
from wl_xspectator.pagemsg import PageFormatError, PageTable, unpack


def check_folder(settings, source: FolderSource) -> None:
    """The labels against every table in the folder, before anything is served."""
    for message in source.messages():
        try:
            read = unpack(message)
        except PageFormatError:
            continue
        if isinstance(read, PageTable):
            settings.check_labels(read)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m wl_xspectator.page", description=__doc__.splitlines()[0])
    parser.add_argument("--config", required=True, help="the page program's config, as page/example.toml")
    parser.add_argument("--folder", required=True, help="a simulated session's folder")
    args = parser.parse_args(argv)
    try:
        settings = load_settings(args.config)
        source = FolderSource(args.folder, 1.0)
        check_folder(settings, source)
        store = Store(settings)
        server = PageServer(settings, store)
    except (SettingsError, FolderError, OSError) as e:
        print(f"page: {e}", file=sys.stderr)
        return 1

    failed: list[Exception] = []

    def feed() -> None:
        try:
            for item in source:
                (store.add_picture if isinstance(item, Picture) else store.add_message)(item)
        except Exception as e:  # a page that silently stopped being fed would look like a quiet animal
            failed.append(e)
            server.shutdown()
            return
        print(f"page: the folder ended: {store.bad_messages} bad messages, {store.bad_pictures} bad pictures, "
              f"{store.steps_without_table} steps without their table, "
              f"{store.pictures_without_table} pictures before any table", file=sys.stderr, flush=True)

    print(f"serving http://{settings.bind}:{server.server_port}", flush=True)
    threading.Thread(target=feed, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()
    if failed:
        print(f"page: {failed[0]}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
