from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import audit, own_key
from ..agents.gateway import AgentGateway
from ..agents.platforms import PLATFORMS
from ..db import get_db
from ..models import User
from ..security import current_user

router = APIRouter(prefix="/api/settings", tags=["settings"])


class NewKey(BaseModel):
    platform: str = Field(max_length=20)
    model: str = Field("", max_length=80)
    key: str = Field(max_length=500, repr=False)


def shown(own: own_key.OwnKey | None) -> dict | None:
    return own and {"platform": own.platform, "label": PLATFORMS[own.platform].label, "model": own.model, "ends_with": own.key[-4:]}


@router.get("/agent-key")
def get_key(own: own_key.OwnKey | None = Depends(own_key.current), _: User = Depends(current_user)):
    server = AgentGateway()
    return {"own": shown(own), "server": {"configured": server.configured, "label": server.platform.label, "model": server.platform.model},
            "platforms": [{"key": k, "label": p.label, "default_model": own_key.DEFAULT_MODELS[k]} for k, p in PLATFORMS.items()]}


@router.post("/agent-key")
def set_key(body: NewKey, response: Response, db: Session = Depends(get_db), user: User = Depends(current_user)):
    own = own_key.read(body.platform, body.model, body.key)
    own_key.check(own)
    own_key.save(response, user, own)
    audit.record(db, "agent_key.added", f"{user.name} chose to use their own {PLATFORMS[own.platform].label} key", user=user,
                 data={"platform": own.platform, "model": own.model})
    db.commit()
    return shown(own)


@router.delete("/agent-key")
def remove_key(response: Response, own: own_key.OwnKey | None = Depends(own_key.current), db: Session = Depends(get_db),
               user: User = Depends(current_user)):
    own_key.forget(response)
    if own:
        audit.record(db, "agent_key.removed", f"{user.name} stopped using their own {PLATFORMS[own.platform].label} key", user=user,
                     data={"platform": own.platform})
        db.commit()
    return {"ok": True}
