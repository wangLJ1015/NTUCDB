import sys
from pathlib import Path

import pytest

# 讓測試可以 `import gate`（scripts/gate.py）。
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def _no_ci_branch_override(monkeypatch: pytest.MonkeyPatch) -> None:
    """測試用的暫存 repo 有自己的分支，不能被 CI 的 GITHUB_HEAD_REF 蓋掉。

    gate.current_branch() 在 PR 的 CI 會以 GITHUB_HEAD_REF 為準；那是執行關卡的
    PR 分支，不是測試樣本的分支。要測這個行為的測試自己用 monkeypatch.setenv 設定。
    """
    monkeypatch.delenv("GITHUB_HEAD_REF", raising=False)
