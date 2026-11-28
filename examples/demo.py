"""Run: python3 examples/demo.py"""
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from opsbrain import collector, newspaper, retrieval, vault  # noqa: E402
from opsbrain.claims import FileClaimStore  # noqa: E402

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)

    # 1. Collector: source -> markdown (no LLM)
    n = collector.collect(collector.fake_certificates, tmp / "state" / "certs.md", title="Certificates")
    print(f"collected {n} items\n")

    # 2. Digest for three days: new -> collapsed -> collapsed
    claims = FileClaimStore(tmp / "claims")
    day = date(2026, 1, 6)
    for i in range(3):
        d = day + timedelta(days=i)
        text = newspaper.publish(d, tmp / "state", tmp / "memory.json", claims, lambda t: None)
        print(f"--- {d} ---\n{text}\n")

    # 3. Same day twice: second run is a no-op
    again = newspaper.publish(day, tmp / "state", tmp / "memory.json", claims, lambda t: None)
    print("re-run same day posted:", again is not None, "\n")

# 4. Retrieval over the sample vault
notes = vault.load(ROOT / "sample_vault")
glossary = retrieval.parse_glossary((ROOT / "sample_vault" / "glossary.txt").read_text())
print("--- index ---")
print(retrieval.build_index(notes), "\n")
print("--- Q: how does the edge handle failover? ---")
print(retrieval.answer(retrieval.search(notes, "how does the edge handle failover?", glossary)))
