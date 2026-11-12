import sys
from pathlib import Path

# 讓測試可以 `import gate`（scripts/gate.py）。
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
