from shared.models.medicine import CATALOG_BY_NAME
from shared.schemas.substitute import SubstituteCandidate


def test_substitute_score_weights_are_bounded() -> None:
    source = CATALOG_BY_NAME["dolo650"]
    candidate = CATALOG_BY_NAME["crocin"]
    overlap = set(source.side_effect_profile) & set(candidate.side_effect_profile)
    union = set(source.side_effect_profile) | set(candidate.side_effect_profile)
    similarity = len(overlap) / len(union)
    score = 1.0 * 0.4 + 0.8 * 0.2 + 0.9 * 0.2 + similarity * 0.2
    result = SubstituteCandidate(
        medicine_name=candidate.name,
        active_ingredient=candidate.active_ingredient,
        score=round(score, 4),
        availability_score=1.0,
        price_score=0.8,
        distance_score=0.9,
        side_effect_similarity=similarity,
        median_price=22.0,
        nearby_stock=250,
    )
    assert 0 <= result.score <= 1
    assert result.score > 0.9

