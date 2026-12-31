def repair_budget(db, source, issue_ids):
    """Carry unresolved repair targets through regressions in their descendant code."""
    return db.execute("""WITH RECURSIVE lineage AS (
        SELECT id,parent_generation_id FROM code_generation WHERE id=%s
        UNION
        SELECT g.id,g.parent_generation_id FROM code_generation g JOIN lineage l ON g.id=l.parent_generation_id
    ), previous_targets AS (
        SELECT jsonb_object_keys(r.issue_counts) AS scenario_id FROM verification_repair r
        JOIN lineage l ON r.generation_id=l.id
    )
    SELECT scenario_id,attempts,(scenario_id=ANY(%s) AND report->>'generation_id'=%s) AS current_failure
    FROM verification_issue WHERE document_id=%s AND NOT resolved AND (
        (scenario_id=ANY(%s) AND report->>'generation_id'=%s)
        OR scenario_id IN (SELECT scenario_id FROM previous_targets))""",
        (source["id"], issue_ids, str(source["id"]), source["document_id"], issue_ids, str(source["id"]))).fetchall()


def can_attempt_repair(issues):
    eligible = any(issue["current_failure"] and issue["attempts"] < 3 for issue in issues)
    masked_exhaustion = any(not issue["current_failure"] and issue["attempts"] >= 3 for issue in issues)
    return eligible and not masked_exhaustion


def repair_issue_ids(results):
    incomplete = any(result.get("incomplete_steps") for result in results)
    return [result["id"] for result in results if result.get("defect")
            and (not incomplete or result.get("mismatch_steps"))]
