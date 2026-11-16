#!/usr/bin/env python3
"""P4 資料建置（ETL）的入口，實作在 backend/etl/。

    uv run --project backend python scripts/etl.py all
    uv run --project backend python scripts/etl.py all --env-file .env.prod   # production

各子指令與做法見 backend/etl/cli.py 與 docs/report/data_provenance.md。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from etl.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
