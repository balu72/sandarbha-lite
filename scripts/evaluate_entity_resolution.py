"""Evaluate entity-resolution score combinations against labeled CSV pairs."""

import argparse
import csv
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Sequence

from src.core_services.entity_resolution_service import EntityResolutionService


CSV_COLUMNS = (
    "left_entity_id",
    "right_entity_id",
    "left_name",
    "right_name",
    "left_description",
    "right_description",
    "is_match",
)
DEFAULT_WEIGHTS = (0.0, 0.1, 0.2, 0.3, 0.4, 0.5)
DEFAULT_THRESHOLDS = tuple(value / 100 for value in range(50, 101, 5))


def create_template(path: Path) -> None:
    """Create an empty labeled-pair CSV without overwriting an existing file."""
    with path.open("x", encoding="utf-8", newline="") as output:
        csv.writer(output).writerow(CSV_COLUMNS)


def load_labeled_pairs(path: Path) -> List[Dict[str, Any]]:
    """Read and validate names, optional descriptions, and binary labels."""
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if reader.fieldnames is None:
            raise ValueError("CSV must include a header row")
        missing_columns = {
            "left_name",
            "right_name",
            "is_match",
        } - set(reader.fieldnames)
        if missing_columns:
            raise ValueError(
                "CSV is missing required columns: "
                + ", ".join(sorted(missing_columns))
            )

        pairs = []
        for row_number, row in enumerate(reader, start=2):
            if None in row:
                raise ValueError(f"CSV row {row_number} has extra values")
            if not any(value and value.strip() for value in row.values()):
                continue
            left_name = (row.get("left_name") or "").strip()
            right_name = (row.get("right_name") or "").strip()
            label = (row.get("is_match") or "").strip().casefold()
            if not left_name or not right_name:
                raise ValueError(f"CSV row {row_number} must include both names")
            if label not in {"true", "false"}:
                raise ValueError(
                    f"CSV row {row_number} is_match must be true or false"
                )

            normalized_left = EntityResolutionService._normalize_name(left_name)
            normalized_right = EntityResolutionService._normalize_name(right_name)
            if not normalized_left or not normalized_right:
                raise ValueError(
                    f"CSV row {row_number} names must contain letters or digits"
                )

            left_description = (row.get("left_description") or "").strip()
            right_description = (row.get("right_description") or "").strip()
            description_score = None
            if left_description and right_description:
                description_score = (
                    EntityResolutionService._description_similarity(
                        left_description,
                        right_description,
                    )
                )

            pairs.append({
                "row_number": row_number,
                "left_entity_id": (row.get("left_entity_id") or "").strip(),
                "right_entity_id": (row.get("right_entity_id") or "").strip(),
                "name_similarity": EntityResolutionService._name_similarity(
                    normalized_left,
                    normalized_right,
                ),
                "description_similarity": description_score,
                "is_match": label == "true",
            })

    if not pairs:
        raise ValueError("CSV must contain at least one labeled pair")
    if not any(pair["is_match"] for pair in pairs):
        raise ValueError("CSV must contain at least one positive match")
    if all(pair["is_match"] for pair in pairs):
        raise ValueError("CSV must contain at least one negative match")
    return pairs


def evaluate_pairs(
    pairs: Sequence[Dict[str, Any]],
    weights: Sequence[float] = DEFAULT_WEIGHTS,
    thresholds: Sequence[float] = DEFAULT_THRESHOLDS,
) -> Dict[str, Any]:
    """Report precision and recall for each weight/threshold combination."""
    if not pairs:
        raise ValueError("at least one labeled pair is required")
    if not any(pair["is_match"] for pair in pairs):
        raise ValueError("at least one positive match is required")
    if all(pair["is_match"] for pair in pairs):
        raise ValueError("at least one negative match is required")
    if not weights or not thresholds:
        raise ValueError("at least one weight and threshold are required")

    results = []
    for description_weight in weights:
        if (
            isinstance(description_weight, bool)
            or not isinstance(description_weight, (int, float))
            or not math.isfinite(description_weight)
            or not 0.0 <= description_weight <= 1.0
        ):
            raise ValueError("description weights must be between 0 and 1")
        for threshold in thresholds:
            if (
                isinstance(threshold, bool)
                or not isinstance(threshold, (int, float))
                or not math.isfinite(threshold)
                or not 0.0 <= threshold <= 1.0
            ):
                raise ValueError("thresholds must be between 0 and 1")

            true_positive = false_positive = false_negative = 0
            for pair in pairs:
                name_score = pair["name_similarity"]
                description_score = pair["description_similarity"]
                combined_score = (
                    name_score
                    if description_score is None
                    else (
                        (1.0 - description_weight) * name_score
                        + description_weight * description_score
                    )
                )
                predicted_match = combined_score >= threshold
                if pair["is_match"] and predicted_match:
                    true_positive += 1
                elif predicted_match:
                    false_positive += 1
                elif pair["is_match"]:
                    false_negative += 1

            precision_denominator = true_positive + false_positive
            recall_denominator = true_positive + false_negative
            precision = (
                true_positive / precision_denominator
                if precision_denominator
                else 0.0
            )
            recall = (
                true_positive / recall_denominator
                if recall_denominator
                else 0.0
            )
            f1 = (
                2 * precision * recall / (precision + recall)
                if precision + recall
                else 0.0
            )
            results.append({
                "description_weight": description_weight,
                "name_weight": 1.0 - description_weight,
                "threshold": threshold,
                "true_positive": true_positive,
                "false_positive": false_positive,
                "false_negative": false_negative,
                "precision": round(precision, 4),
                "recall": round(recall, 4),
                "f1": round(f1, 4),
            })

    return {
        "pair_count": len(pairs),
        "positive_count": sum(pair["is_match"] for pair in pairs),
        "negative_count": sum(not pair["is_match"] for pair in pairs),
        "pair_scores": [
            {
                "row": pair["row_number"],
                "left_entity_id": pair["left_entity_id"],
                "right_entity_id": pair["right_entity_id"],
                "name_similarity": round(pair["name_similarity"], 4),
                "description_similarity": (
                    round(pair["description_similarity"], 4)
                    if pair["description_similarity"] is not None
                    else None
                ),
                "is_match": pair["is_match"],
            }
            for pair in pairs
        ],
        "results": results,
        "note": (
            "Grid results are exploratory and measured on the supplied labels; "
            "validate any selected weights on held-out, representative data "
            "before changing production ranking."
        ),
    }


def _parse_values(value: str, argument_name: str) -> List[float]:
    try:
        return [float(part.strip()) for part in value.split(",")]
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            f"{argument_name} must be comma-separated numbers"
        ) from error


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--create-template", type=Path)
    operation.add_argument("--input", type=Path)
    parser.add_argument(
        "--description-weights",
        default=",".join(str(weight) for weight in DEFAULT_WEIGHTS),
        help="Comma-separated description weights to evaluate (default: 0 to 0.5)",
    )
    parser.add_argument(
        "--thresholds",
        default=",".join(str(threshold) for threshold in DEFAULT_THRESHOLDS),
        help="Comma-separated score thresholds to evaluate (default: 0.5 to 1.0)",
    )
    args = parser.parse_args()

    if args.create_template:
        try:
            create_template(args.create_template)
        except OSError as error:
            parser.error(str(error))
        print(f"Created labeled-pair template: {args.create_template}")
        return 0

    try:
        pairs = load_labeled_pairs(args.input)
        weights = _parse_values(args.description_weights, "description-weights")
        thresholds = _parse_values(args.thresholds, "thresholds")
        report = evaluate_pairs(pairs, weights=weights, thresholds=thresholds)
    except (OSError, ValueError, argparse.ArgumentTypeError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
