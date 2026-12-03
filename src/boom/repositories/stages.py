from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.boom.models import BoomStage
from src.boom.models.enums import StageName


def create(db: Session, **kwargs) -> BoomStage:
    stage = BoomStage(**kwargs)
    db.add(stage)
    db.flush()
    return stage


def list_for_run(db: Session, run_id: str) -> List[BoomStage]:
    return list(
        db.execute(
            select(BoomStage).where(BoomStage.run_id == run_id).order_by(BoomStage.sequence)
        ).scalars()
    )


def get_by_run_and_name(db: Session, *, run_id: str, name: StageName) -> Optional[BoomStage]:
    return db.execute(
        select(BoomStage).where(BoomStage.run_id == run_id, BoomStage.name == name)
    ).scalar_one_or_none()
