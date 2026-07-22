from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.dependencies import AdminUser, DbSession
from app.models import Invitation
from app.schemas import InvitationCreate, InvitationOut, MessageOut
from app.services import generate_invitation_code

router = APIRouter(prefix="/admin", tags=["管理员"])


@router.get("/invitations", response_model=list[InvitationOut])
def list_invitations(_: AdminUser, db: DbSession) -> list[Invitation]:
    return list(db.scalars(select(Invitation).order_by(Invitation.created_at.desc())).all())


@router.post(
    "/invitations", response_model=InvitationOut, status_code=status.HTTP_201_CREATED
)
def create_invitation(
    payload: InvitationCreate, admin: AdminUser, db: DbSession
) -> Invitation:
    now = datetime.now(UTC).replace(tzinfo=None)
    invitation = Invitation(
        code=generate_invitation_code(db),
        created_by_id=admin.id,
        max_uses=payload.max_uses,
        expires_at=(
            now + timedelta(days=payload.expires_in_days)
            if payload.expires_in_days is not None
            else None
        ),
    )
    db.add(invitation)
    db.commit()
    db.refresh(invitation)
    return invitation


@router.delete("/invitations/{invitation_id}", response_model=MessageOut)
def deactivate_invitation(
    invitation_id: int, _: AdminUser, db: DbSession
) -> MessageOut:
    invitation = db.get(Invitation, invitation_id)
    if invitation is None:
        raise HTTPException(status_code=404, detail="邀请码不存在")
    invitation.is_active = False
    db.commit()
    return MessageOut(message="邀请码已停用")

