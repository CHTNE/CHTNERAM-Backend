"""Import AstrBot CHTNEReagentManager JSON storage into the API database."""

import argparse
import json
import math
import sys
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.database import Base  # noqa: E402
from app.models import Branch, QQBranchBinding, Reagent  # noqa: E402
from app.services import generate_reagent_id  # noqa: E402

VALID_UNITS = {"g", "kg", "ml", "l"}


def read_json(path: Path, default: object) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return default


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="迁移 AstrBot 试剂管理插件数据")
    parser.add_argument("data_dir", type=Path, help="包含三个 JSON 文件的插件数据目录")
    parser.add_argument(
        "--database-url",
        default="sqlite:///./data/chtneram.db",
        help="目标数据库 URL",
    )
    parser.add_argument("--overwrite", action="store_true", help="覆盖数据库中同 ID 的试剂")
    return parser.parse_args()


def add_branch(db: Session, name: object) -> bool:
    if not isinstance(name, str) or not name.strip():
        return False
    name = name.strip()
    if db.get(Branch, name) is None:
        db.add(Branch(name=name))
        db.flush()
        return True
    return False


def migrate(data_dir: Path, database_url: str, overwrite: bool = False) -> dict[str, int]:
    if not data_dir.is_dir():
        raise FileNotFoundError(f"数据目录不存在：{data_dir}")
    engine = create_engine(
        database_url,
        connect_args={"check_same_thread": False} if database_url.startswith("sqlite") else {},
    )
    Base.metadata.create_all(engine)
    result = {"branches": 0, "reagents": 0, "bindings": 0, "skipped": 0}

    branches = read_json(data_dir / "branches.json", [])
    reagents = read_json(data_dir / "reagents.json", [])
    bindings = read_json(data_dir / "bindings.json", {})

    with Session(engine) as db:
        if isinstance(branches, list):
            for name in branches:
                result["branches"] += int(add_branch(db, name))

        if isinstance(reagents, list):
            for item in reagents:
                if not isinstance(item, dict):
                    result["skipped"] += 1
                    continue
                try:
                    name = str(item.get("name", "")).strip()
                    branch = str(item.get("branch", "")).strip()
                    remaining = float(item.get("remaining", item.get("stock", 0)))
                    unit = str(item.get("unit", item.get("spec_unit", "g"))).lower()
                    if (
                        not name
                        or not branch
                        or unit not in VALID_UNITS
                        or not math.isfinite(remaining)
                        or remaining < 0
                    ):
                        raise ValueError
                except (TypeError, ValueError):
                    result["skipped"] += 1
                    continue

                result["branches"] += int(add_branch(db, branch))
                reagent_id = str(item.get("id", "")).strip()[:8]
                if not reagent_id:
                    reagent_id = generate_reagent_id(db)
                target = db.get(Reagent, reagent_id)
                if target and not overwrite:
                    result["skipped"] += 1
                    continue
                values = {
                    "name": name,
                    "branch": branch,
                    "remaining": remaining,
                    "unit": unit,
                    "purity": item.get("purity") or None,
                    "manufacturer": item.get("manufacturer") or None,
                }
                if target:
                    for key, value in values.items():
                        setattr(target, key, value)
                else:
                    db.add(Reagent(id=reagent_id, **values))
                result["reagents"] += 1

        if isinstance(bindings, dict):
            for sender_id, branch_name in bindings.items():
                qq = str(sender_id).strip()
                branch = str(branch_name).strip() if isinstance(branch_name, str) else ""
                if not qq or not branch:
                    result["skipped"] += 1
                    continue
                result["branches"] += int(add_branch(db, branch))
                binding = db.get(QQBranchBinding, qq)
                if binding:
                    if overwrite:
                        binding.branch = branch
                        result["bindings"] += 1
                    else:
                        result["skipped"] += 1
                else:
                    db.add(QQBranchBinding(qq=qq, branch=branch))
                    result["bindings"] += 1
        db.commit()
    engine.dispose()
    return result


if __name__ == "__main__":
    args = parse_args()
    counts = migrate(args.data_dir.resolve(), args.database_url, args.overwrite)
    print(
        "迁移完成：新增分社 {branches}，写入试剂 {reagents}，写入 QQ 绑定 {bindings}，"
        "跳过 {skipped}。".format(**counts)
    )

