from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.modules.tenders.domain.models import ReviewStatus
from app.modules.tenders.persistence import TenderReviewEvent
from app.modules.tenders.schemas.reviews import (
    ChapterReviewUpdate,
    ClauseReviewUpdate,
    FactReviewUpdate,
)


def test_chapter_review_rejects_reversed_range() -> None:
    with pytest.raises(ValidationError, match="结束页不能早于起始页"):
        ChapterReviewUpdate(start_page=20, end_page=10, confirmed=True)


def test_confirmed_fact_requires_value() -> None:
    with pytest.raises(ValidationError, match="确认项目事实时必须填写值"):
        FactReviewUpdate(value=" ", confirmed=True)


def test_clause_review_has_explicit_decision() -> None:
    update = ClauseReviewUpdate(
        review_status=ReviewStatus.CONFIRMED,
        note="已对照否决投标条款复核",
    )

    assert update.review_status is ReviewStatus.CONFIRMED
    assert update.note == "已对照否决投标条款复核"


def test_review_event_table_is_registered() -> None:
    assert TenderReviewEvent.__tablename__ == "tender_review_events"
