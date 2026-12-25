import sys


def safe_console() -> None:
    """Karakter yang tidak bisa ditulis konsol (mis. cp1252) diganti '?', bukan memicu galat
    yang bisa menghentikan batch."""
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if reconf is not None:
            try:
                reconf(errors="replace")
            except (ValueError, OSError):
                pass
