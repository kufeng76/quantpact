"""Rebuild the review evidence at preparation, submission and acceptance. No verdicts."""
from .daily_chart_facts import rows
from .daily_counterfacts import examples
from .daily_dispute import witnesses
from .daily_proof import verify


def attach(body, evidence, *, stable=False):
    """Never carry derived facts across drafts, or silently accept a mismatched chart series."""
    rendered = rows(body, evidence)
    labels = witnesses(body)
    for role, view in rendered.items():
        item = labels[role]
        if item["note"] != view["note"] or item["period"] not in (None, view["period"]):
            raise ValueError("图示说明与实际版面不一致")
        # An unverified starting point may have no fact row in the review,
        # but the bound chart still includes its original time slot.
        item["period"] = view["period"]
    body.update(verification=verify(evidence), witnesses=labels,
                rendered=rendered, experiments=examples(evidence))
    from .daily_variants import masks
    if stable or masks(body["references"]) is not None:
        from . import daily_review_map
        daily_review_map.attach(body, evidence)
