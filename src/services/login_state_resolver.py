"""Login-state resolver shared by multiple consumers."""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Literal

from src.rotation import load_state_files


LoginStateSource = Literal["root", "state_dir"]


class LoginStateResolverError(FileNotFoundError):
    """Raised when no usable login-state file can be resolved."""


@dataclass(frozen=True)
class LoginStateInfo:
    path: str
    source: LoginStateSource


def resolve_login_state_file(
    *,
    root_state_file: str | None = None,
    state_dir: str | None = None,
) -> LoginStateInfo:
    """Return the best available login state file path."""

    root = str(root_state_file or os.getenv("STATE_FILE", "xianyu_state.json")).strip()
    if root and os.path.exists(root):
        return LoginStateInfo(path=root, source="root")

    state_path = str(state_dir or os.getenv("ACCOUNT_STATE_DIR", "state")).strip()
    if state_path:
        candidates = load_state_files(state_path)
        if candidates:
            return LoginStateInfo(path=candidates[0], source="state_dir")

    raise LoginStateResolverError(f"登录状态文件不存在: {root or state_path}")
