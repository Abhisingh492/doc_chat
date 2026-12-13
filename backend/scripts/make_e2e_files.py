"""Write the small sample files used by frontend/scripts/e2e-mock.mjs.

    cd backend && .venv/bin/python -m scripts.make_e2e_files /tmp/docchat-e2e
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests.factories import make_pdf, make_png, make_xlsx  # noqa: E402


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "e2e-files")
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.pdf").write_bytes(make_pdf(scanned_page=True))
    (out / "sales.xlsx").write_bytes(make_xlsx())
    (out / "invoice.png").write_bytes(make_png())
    (out / "fake.pdf").write_bytes(make_png())  # PNG content with a .pdf name -> file_type_mismatch
    (out / "notes.txt").write_text("unsupported")
    print(f"Wrote E2E sample files to {out.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
