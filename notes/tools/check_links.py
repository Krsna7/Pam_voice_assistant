"""Check every relative markdown link under notes/. Run: python3 notes/tools/check_links.py"""
import os, re, sys
from pathlib import Path
root = Path(__file__).resolve().parents[1]
bad = []
for f in root.rglob("*.md"):
    text = f.read_text()
    for m in re.finditer(r"\]\(([^)\s#]+\.md)(?:#[^)]*)?\)", text):
        t = os.path.normpath(os.path.join(f.parent, m.group(1)))
        if not os.path.exists(t):
            bad.append((str(f.relative_to(root)), m.group(1)))
print("broken links:", bad or "none")
sys.exit(1 if bad else 0)
