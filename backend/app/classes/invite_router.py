from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.classes import invites
from app.core.db import get_session

router = APIRouter(prefix="/api/invites", tags=["invites"])


@router.get("/{token}", response_model=invites.InviteInfo)
def info(token: str, session: Session = Depends(get_session)):
    return invites.invite_info(session, token)


@router.post("/{token}/accept", response_model=invites.AcceptOut)
def accept(token: str, data: invites.AcceptIn, session: Session = Depends(get_session)):
    return invites.accept_invite(session, token, data)
