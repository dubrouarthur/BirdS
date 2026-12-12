"""Install only in the Atelier image. Use the existing public-IP-only HTTPS gate for Bird."""
from pathlib import Path


def install(path):
    source = path.read_text()
    anchor = 'PKG_HOSTS = frozenset(h for r in PACKAGES for h in REGISTRIES[r])'
    extra = """
if PACKAGES and os.environ.get("RUNNER_BIRD_RELAY") == "1":
    PKG_HOSTS = PKG_HOSTS | {"www.askbird.io"}
"""
    if source.count(anchor) != 1:
        raise ValueError("unexpected runner gate")
    if extra not in source:
        source = source.replace(anchor, anchor + extra)
        compile(source, str(path), "exec")
        path.write_text(source)


if __name__ == "__main__":
    install(Path("/opt/bird-runner/runner.py"))
