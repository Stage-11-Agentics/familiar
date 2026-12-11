"""Writes the patterns `build.py` prints into familiar/no_ais.json (keeping its about, normalize and examples) and the
phone's byte copy, ios/Familiar/no_ais.json. Usage, from the repo root:
    uv run python scripts/no_ais/build.py > /tmp/no_ais_patterns.json
    uv run python scripts/no_ais/write.py /tmp/no_ais_patterns.json
then `uv run pytest tests/test_w15_phrases.py tests/test_w15_rules.py` (the corpora and the byte copy)."""
import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[2]
server, phone = root / "familiar" / "no_ais.json", root / "ios" / "Familiar" / "no_ais.json"
data = json.loads(server.read_text())
data["patterns"] = json.loads(Path(sys.argv[1]).read_text())
text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
server.write_text(text)
phone.write_text(text)
print(len(data["patterns"]), "patterns;", server.stat().st_size, "bytes; the phone's copy written too")
