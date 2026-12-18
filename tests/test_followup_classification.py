"""Tests for Part 9.3 follow-up intent classification and false-positive guards."""

from __future__ import annotations

from niko.agent.context.classifier import classify_followup_intent
from niko.agent.context.models import FollowUpCategory


def test_classifies_independent_and_followup_categories() -> None:
    assert classify_followup_intent("Calculator kholo").category == FollowUpCategory.INDEPENDENT_COMMAND
    assert classify_followup_intent("Search Python first program").category == FollowUpCategory.INDEPENDENT_COMMAND
    assert classify_followup_intent("Next.js tutorial search karo").category == FollowUpCategory.INDEPENDENT_COMMAND
    assert classify_followup_intent("First aid video search karo").category == FollowUpCategory.INDEPENDENT_COMMAND

    assert classify_followup_intent("Pehli wali kholo").category == FollowUpCategory.ORDINAL_FOLLOWUP
    assert classify_followup_intent("Agli wali chalao").category == FollowUpCategory.RELATIVE_SELECTION_FOLLOWUP
    assert classify_followup_intent("Wahi Google par search karo").category == FollowUpCategory.SAFE_QUERY_REUSE
    assert classify_followup_intent("Ab usmein hello world likho").category == FollowUpCategory.APPLICATION_CONTINUATION
    assert classify_followup_intent("Nahi, doosri wali").category == FollowUpCategory.CORRECTION_FOLLOWUP
    assert classify_followup_intent("Pichli search bhool jao").category == FollowUpCategory.CONTEXT_RESET
