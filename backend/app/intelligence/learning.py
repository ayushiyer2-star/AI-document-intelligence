"""Human-in-the-loop learning: turn reviewers' corrections into extraction guidance. Pure logic."""


def format_correction_hints(corrections: list[dict], per_type: int = 8) -> dict[str, str]:
    """Group recent corrections (newest first) by document type, one example per field."""
    grouped: dict[str, list[str]] = {}
    seen: set[tuple[str, str]] = set()
    for c in corrections:
        key = (c["doc_type"], c["field"])
        if key in seen or len(grouped.get(c["doc_type"], [])) >= per_type:
            continue
        seen.add(key)
        grouped.setdefault(c["doc_type"], []).append(
            f'- "{c["field"]}": the model extracted {c["old_value"]!r}; a reviewer corrected it to {c["new_value"]!r}'
        )
    return {
        t: "Reviewers corrected these fields on earlier documents of this type; follow the same conventions:\n" + "\n".join(lines)
        for t, lines in grouped.items()
    }
