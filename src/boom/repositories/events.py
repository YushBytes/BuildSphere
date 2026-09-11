from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.boom.models import BoomEvent


def list_for_run(db: Session, run_id: str, *, after_seq: Optional[int] = None) -> List[BoomEvent]:
    stmt = select(BoomEvent).where(BoomEvent.run_id == run_id)
    if after_seq is not None:
        stmt = stmt.where(BoomEvent.seq > after_seq)
    return list(db.execute(stmt.order_by(BoomEvent.seq)).scalars())
