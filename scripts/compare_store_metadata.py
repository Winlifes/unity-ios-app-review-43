#!/usr/bin/env python3
"""Compare one App Store metadata field against a documented reference."""

import argparse
import json
import math
import re
import unicodedata
from pathlib import Path


DEFAULT_THRESHOLDS = {
    "name": 80.0,
    "subtitle": 80.0,
    "bundle_name": 80.0,
    "description": 30.0,
    "promotional_text": 30.0,
    "keywords": 60.0,
}
NAME_FIELDS = {"name", "subtitle", "bundle_name"}


def words(text):
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return re.findall(r"[^\W_]+", normalized)


def keyword_set(text):
    terms = {" ".join(words(term)) for term in text.split(",")}
    terms.discard("")
    return terms


def edit_distance(left, right):
    previous = list(range(len(right) + 1))
    for left_index, left_character in enumerate(left, start=1):
        current = [left_index]
        for right_index, right_character in enumerate(right, start=1):
            current.append(min(
                current[-1] + 1,
                previous[right_index] + 1,
                previous[right_index - 1] + (left_character != right_character),
            ))
        previous = current
    return previous[-1]


def compare(field, current_text, reference_text, threshold):
    current_words = words(current_text)
    reference_words = words(reference_text)
    if not current_words or not reference_words:
        raise ValueError("Both files must contain a nonempty metadata value.")

    exact_match = current_words == reference_words
    samples = []
    score = None
    if field in NAME_FIELDS:
        current_name = "".join(current_words)
        reference_name = "".join(reference_words)
        exact_match = current_name == reference_name
        maximum_length = max(len(current_name), len(reference_name))
        distance = edit_distance(current_name, reference_name)
        score = 100.0 * (maximum_length - distance) / maximum_length
        metric = "normalized_character_edit_similarity"
    elif field == "keywords":
        current_terms = keyword_set(current_text)
        reference_terms = keyword_set(reference_text)
        intersection = current_terms & reference_terms
        union = current_terms | reference_terms
        exact_match = current_terms == reference_terms
        score = 100.0 * len(intersection) / len(union)
        samples = sorted(intersection)
        metric = "keyword_set_jaccard"
    else:
        metric = "current_five_word_window_coverage"
        if exact_match:
            score = 100.0
            samples = [" ".join(current_words[:5])]
        elif min(len(current_words), len(reference_words)) >= 5:
            current_windows = [
                tuple(current_words[index:index + 5])
                for index in range(len(current_words) - 4)
            ]
            reference_windows = {
                tuple(reference_words[index:index + 5])
                for index in range(len(reference_words) - 4)
            }
            matches = [
                window for window in current_windows if window in reference_windows
            ]
            score = 100.0 * len(matches) / len(current_windows)
            samples = sorted({" ".join(window) for window in matches})

    status = "needs_review"
    reason = "fewer_than_five_words"
    over_threshold = None
    if score is not None:
        over_threshold = score > threshold
        status = "within_threshold"
        reason = "within_team_threshold"
        if over_threshold:
            status = "not_accepted"
            reason = "exceeds_team_threshold"
        if exact_match:
            status = "not_accepted"
            reason = "normalized_exact_match"

    return {
        "field": field,
        "metric": metric,
        "score_percent": None if score is None else round(score, 2),
        "threshold_percent": threshold,
        "exact_match": exact_match,
        "over_threshold": over_threshold,
        "status": status,
        "reason": reason,
        "matching_samples": samples[:5],
    }


def threshold_value(value):
    threshold = float(value)
    if not math.isfinite(threshold) or not 0 <= threshold <= 100:
        raise argparse.ArgumentTypeError("Threshold must be between 0 and 100.")
    return threshold


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--field", choices=DEFAULT_THRESHOLDS, required=True)
    parser.add_argument("--current", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--threshold", type=threshold_value)
    args = parser.parse_args()
    threshold = args.threshold
    if threshold is None:
        threshold = DEFAULT_THRESHOLDS[args.field]
    try:
        current_text = args.current.read_text(encoding="utf-8-sig")
        reference_text = args.reference.read_text(encoding="utf-8-sig")
        result = compare(args.field, current_text, reference_text, threshold)
    except (OSError, UnicodeError, ValueError) as error:
        parser.error(str(error))
    result["current_file"] = str(args.current)
    result["reference_file"] = str(args.reference)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
