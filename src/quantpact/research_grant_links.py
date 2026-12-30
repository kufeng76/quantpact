"""Read daily grant associations under the existing budget lock, without acquiring it again."""
import json

from .local_io import private_bytes
from .research_api import ResearchError


def _path(root):
    return root.parent / "research" / "daily-jobs.json"


def links(root):
    try:
        return json.loads(private_bytes(_path(root)))
    except FileNotFoundError:
        return {}


def check_access(root, run_id, job, issue):
    """Called under the budget lock. Older standalone R28 runs default to borrowed."""
    records = links(root)
    if job is not None:
        record = records.get(job)
        if (not record or record["settled"] or record["run_id"] != run_id
                or record["issue"] != issue.model_dump(mode="json")):
            raise ResearchError("RESEARCH_REQUIRED")
    if any(r["run_id"] == run_id and r["owned"] and key != job for key, r in records.items()):
        raise ResearchError("RESEARCH_OWNED")
