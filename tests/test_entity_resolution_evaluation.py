from src.core_services.entity_resolution_service import EntityResolutionService


LABELED_NAME_PAIRS = [
    ("Acme, Inc.", "ACME Inc", True),
    ("Jose Alvarez", "Alvarez, Jose", True),
    ("ＡＣＭＥ Inc.", "Acme Inc", True),
    ("Acme Logistics", "Acme Holdings", False),
    ("John Smith", "Jane Smith", False),
    ("Northwind", "Zephyr", False),
]


def test_synthetic_name_pair_evaluation_at_default_threshold():
    """Track basic examples without treating them as real-world accuracy data."""
    threshold = 0.85
    counts = {"true_positive": 0, "false_positive": 0, "false_negative": 0}

    for left, right, expected_match in LABELED_NAME_PAIRS:
        normalized_left = EntityResolutionService._normalize_name(left)
        normalized_right = EntityResolutionService._normalize_name(right)
        predicted_match = (
            EntityResolutionService._name_similarity(
                normalized_left,
                normalized_right,
            )
            >= threshold
        )
        if expected_match and predicted_match:
            counts["true_positive"] += 1
        elif predicted_match:
            counts["false_positive"] += 1
        elif expected_match:
            counts["false_negative"] += 1

    precision = counts["true_positive"] / (
        counts["true_positive"] + counts["false_positive"]
    )
    recall = counts["true_positive"] / (
        counts["true_positive"] + counts["false_negative"]
    )

    assert counts == {
        "true_positive": 3,
        "false_positive": 0,
        "false_negative": 0,
    }
    assert precision == 1.0
    assert recall == 1.0
