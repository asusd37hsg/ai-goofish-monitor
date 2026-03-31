"""
扩展加载器 — 扫描 extensions/ 下的子包，自动注册 FastAPI 路由。

每个扩展子包只需暴露一个 `router` 属性（FastAPI APIRouter 实例）即可被自动发现。
"""

import importlib
import pkgutil
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi import FastAPI

_EXTENSIONS_DIR = Path(__file__).parent


def register_extensions(app: "FastAPI") -> None:
    """遍历 extensions/ 下的子包，将含有 router 的模块注册到 app。"""
    registered: list[str] = []

    for module_info in pkgutil.iter_modules([str(_EXTENSIONS_DIR)]):
        if not module_info.ispkg:
            continue

        pkg_name = module_info.name
        try:
            module = importlib.import_module(f"extensions.{pkg_name}")
        except Exception as exc:
            print(f"[extensions] 加载 {pkg_name} 失败: {exc}")
            continue

        router = getattr(module, "router", None)
        if router is None:
            continue

        prefix = getattr(module, "prefix", f"/api/ext/{pkg_name}")
        tags = getattr(module, "tags", [pkg_name])
        app.include_router(router, prefix=prefix, tags=tags)
        registered.append(pkg_name)

    if registered:
        print(f"[extensions] 已注册: {', '.join(registered)}")
