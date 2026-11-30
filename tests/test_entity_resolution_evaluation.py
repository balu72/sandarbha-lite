import csv

import pytest

from scripts.evaluate_entity_resolution import (
    CSV_COLUMNS,
    create_template,
    evaluate_pairs,
    load_labeled_pairs,
)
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


def test_template_contains_review_and_evaluation_columns(tmp_path):
    template = tmp_path / "entity_pairs.csv"

    create_template(template)

    with template.open(encoding="utf-8", newline="") as source:
        assert next(csv.reader(source)) == list(CSV_COLUMNS)
    with pytest.raises(FileExistsError):
        create_template(template)


def test_labeled_csv_evaluates_name_and_description_weight_grid(tmp_path):
    labeled_pairs = tmp_path / "labeled_pairs.csv"
    with labeled_pairs.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerow({
            "left_entity_id": "left-1",
            "right_entity_id": "right-1",
            "left_name": "Acme Incorporated",
            "right_name": "Acme Incorporated",
            "left_description": "Global supplier industrial fasteners",
            "right_description": "Global supplier industrial fasteners",
            "is_match": "true",
        })
        writer.writerow({
            "left_entity_id": "left-2",
            "right_entity_id": "right-2",
            "left_name": "Acme Incorporated",
            "right_name": "Acme Incorporated",
            "left_description": "Global supplier industrial fasteners",
            "right_description": "Local bakery food products",
            "is_match": "false",
        })

    pairs = load_labeled_pairs(labeled_pairs)
    report = evaluate_pairs(
        pairs,
        weights=[0.0, 0.5],
        thresholds=[0.85],
    )

    assert report["pair_count"] == 2
    assert report["positive_count"] == 1
    assert report["negative_count"] == 1
    assert [pair["row"] for pair in report["pair_scores"]] == [2, 3]
    assert report["pair_scores"][0]["description_similarity"] == 1.0
    assert report["pair_scores"][1]["description_similarity"] == 0.0
    assert report["results"] == [
        {
            "description_weight": 0.0,
            "name_weight": 1.0,
            "threshold": 0.85,
            "true_positive": 1,
            "false_positive": 1,
            "false_negative": 0,
            "precision": 0.5,
            "recall": 1.0,
            "f1": 0.6667,
        },
        {
            "description_weight": 0.5,
            "name_weight": 0.5,
            "threshold": 0.85,
            "true_positive": 1,
            "false_positive": 0,
            "false_negative": 0,
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0,
        },
    ]


def test_labeled_csv_rejects_missing_or_invalid_labels(tmp_path):
    labeled_pairs = tmp_path / "invalid_pairs.csv"
    labeled_pairs.write_text(
        "left_name,right_name,is_match\nAcme,Acme,yes\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="is_match must be true or false"):
        load_labeled_pairs(labeled_pairs)
