"""
Keeps the Phase 1 `Job` row a run is backed by in sync with the run's
coarse-grained status, preserving Job's existing lifecycle semantics
(QUEUED/RUNNING/SUCCEEDED/FAILED/CANCELLED) without Job needing to know
Boom's finer-grained state machine exists.
"""
from datetime import datetime

from src.platform.models.enums import JobStatus
from src.platform.models.job import Job

from ..models import BoomRun
from ..models.enums import BoomRunStatus

_RUN_TO_JOB_STATUS = {
    BoomRunStatus.PENDING: JobStatus.QUEUED,
    BoomRunStatus.PLANNING: JobStatus.RUNNING,
    BoomRunStatus.ASSEMBLING: JobStatus.RUNNING,
    BoomRunStatus.BUILDING: JobStatus.RUNNING,
    BoomRunStatus.VALIDATING: JobStatus.RUNNING,
    BoomRunStatus.HEALING: JobStatus.RUNNING,
    BoomRunStatus.DEPLOYING: JobStatus.RUNNING,
    BoomRunStatus.DONE: JobStatus.SUCCEEDED,
    BoomRunStatus.FAILED: JobStatus.FAILED,
    BoomRunStatus.CANCELLED: JobStatus.CANCELLED,
}


def sync_job_from_run(job: Job, run: BoomRun, now: datetime) -> None:
    new_status = _RUN_TO_JOB_STATUS[run.status]
    if job.status != new_status:
        job.status = new_status
        if new_status == JobStatus.RUNNING and job.started_at is None:
            job.started_at = now
        if new_status in (JobStatus.SUCCEEDED, JobStatus.FAILED, JobStatus.CANCELLED):
            job.completed_at = now
    if run.status == BoomRunStatus.FAILED and run.error:
        job.error = run.error[:2000]
    if run.status == BoomRunStatus.DONE and run.result is not None:
        job.result = run.result
