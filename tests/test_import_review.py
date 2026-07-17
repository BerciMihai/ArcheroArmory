from sqlalchemy import func, select

from app.models import AccountProfile, AccountRune, ImportCandidate, ImportSession, RuneDefinition


def test_candidate_review_and_idempotent_apply(client, db_session):
    account = db_session.scalar(select(AccountProfile))
    definition = RuneDefinition(canonical_name="Known Rune", slug="known-rune", category="Enhancement")
    session = ImportSession(account_id=account.id, input_type="video", original_filename="capture.mov", file_hash="a" * 64, status="pending")
    candidate = ImportCandidate(import_session=session, detected_name="Knovn Rune", status="ambiguous", confidence=0.72)
    db_session.add_all([definition, session])
    db_session.commit()

    review = client.put(
        f"/imports/candidates/{candidate.id}",
        data={"rune_definition_id": str(definition.id), "detected_rarity": "Epic", "detected_enhancement_level": "2", "detected_equipped": "yes", "status": "accepted", "reviewer_notes": "Corrected manually"},
        headers={"HX-Request": "true"},
    )
    assert review.status_code == 200
    db_session.refresh(candidate)
    assert candidate.status == "accepted"
    assert candidate.rune_definition_id == definition.id

    first = client.post(f"/imports/{session.id}/apply", headers={"HX-Request": "true"})
    second = client.post(f"/imports/{session.id}/apply", headers={"HX-Request": "true"})
    assert first.status_code == second.status_code == 200
    assert db_session.scalar(select(func.count(AccountRune.id))) == 1
    owned = db_session.scalar(select(AccountRune))
    assert owned.enhancement_level == 2
    assert owned.equipped is True
    assert owned.detection_confidence == 0.72
