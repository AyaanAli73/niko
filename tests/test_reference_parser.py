"""Tests for Part 9.3 Hindi/Hinglish/English reference parser and negation preservation."""

from __future__ import annotations

from niko.agent.context.models import FollowUpCategory
from niko.agent.context.reference_parser import parse_contextual_reference


def test_multilingual_ordinals_and_relative_tokens() -> None:
    assert parse_contextual_reference("पहली वीडियो चलाओ").ordinal == 1
    assert parse_contextual_reference("दूसरी वाली खोलो").ordinal == 2
    assert parse_contextual_reference("तीसरी वीडियो").ordinal == 3
    assert parse_contextual_reference("pahli wali").ordinal == 1
    assert parse_contextual_reference("doosri video chalao").ordinal == 2
    assert parse_contextual_reference("teesri result").ordinal == 3
    assert parse_contextual_reference("Result number 5").ordinal == 5
    assert parse_contextual_reference("अगली वीडियो").relative_delta == 1
    assert parse_contextual_reference("pichhli wali").relative_delta == -1


def test_negation_and_correction_preservation() -> None:
    p1 = parse_contextual_reference("Nahi, pehli nahi, doosri wali.")
    assert p1.category == FollowUpCategory.CORRECTION_FOLLOWUP
    assert p1.ordinal == 2
    assert p1.negated is False

    p2 = parse_contextual_reference("Doosri video mat chalao.")
    assert p2.negated is True

    p3 = parse_contextual_reference("Usko close mat karna.")
    assert p3.negated is True

    p4 = parse_contextual_reference("Result number 0")
    assert p4.invalid_ordinal is True
