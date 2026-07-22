import json
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import OperationLog, Reagent, User

MASS_CONVERSION = {"g": 1.0, "kg": 1000.0}
VOLUME_CONVERSION = {"ml": 1.0, "l": 1000.0}


def convert_quantity(value: float, from_unit: str, to_unit: str) -> float | None:
    if from_unit == to_unit:
        return value
    if from_unit in MASS_CONVERSION and to_unit in MASS_CONVERSION:
        return value * MASS_CONVERSION[from_unit] / MASS_CONVERSION[to_unit]
    if from_unit in VOLUME_CONVERSION and to_unit in VOLUME_CONVERSION:
        return value * VOLUME_CONVERSION[from_unit] / VOLUME_CONVERSION[to_unit]
    return None


def format_quantity(value: float, unit: str) -> str:
    text = str(int(value)) if value.is_integer() else f"{value:g}"
    return f"{text}{unit}"


def generate_reagent_id(db: Session) -> str:
    while True:
        value = secrets.token_hex(4)
        if db.get(Reagent, value) is None:
            return value


def generate_invitation_code(db: Session) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    while True:
        code = "-".join(
            "".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(3)
        )
        from app.models import Invitation

        if db.scalar(select(Invitation).where(Invitation.code == code)) is None:
            return code


def log_operation(
    db: Session,
    user: User | None,
    action: str,
    summary: str,
    reagent_id: str | None = None,
    details: dict | None = None,
) -> None:
    db.add(
        OperationLog(
            action=action,
            summary=summary,
            user_id=user.id if user else None,
            reagent_id=reagent_id,
            details=json.dumps(details, ensure_ascii=False) if details else None,
        )
    )
