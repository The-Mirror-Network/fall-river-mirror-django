Adjudicate the following new anchors for The Fall River Mirror storyline desk.

Return JSON with this shape only:
{
  "decisions": [
    {
      "anchor_id": 1234,
      "action": "assign | create | candidate",
      "storyline_id": 17,
      "pool_anchor_ids": [1101],
      "relation": "opens | continues | escalates | resolves | reopens | contradicts",
      "structural": "none | reopen | resolve | parent_child | split | merge",
      "related_storyline_ids": [],
      "new_storyline": {"title": "", "question": "", "summary": "", "cast": [], "sensitivity_tags": []},
      "updated_summary": "",
      "added_sensitivity_tags": [],
      "reason": "",
      "confidence": 0.0
    }
  ]
}

Rules:
- storyline_id and pool_anchor_ids must be among the candidates shown for that anchor.
- sensitivity_tags and added_sensitivity_tags must be from the allowed taxonomy only.
- reopen only on a resolved storyline; resolve only on open or dormant.
- If confidence is below 0.5, still return the decision; the desk will park it.

NEW ANCHORS AND CANDIDATES:
{payload}
