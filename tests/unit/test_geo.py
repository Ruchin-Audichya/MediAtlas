from shared.utils.geo import haversine_km, normalize_medicine_name


def test_haversine_distance_between_mumbai_points_is_small() -> None:
    distance = haversine_km(19.076, 72.8777, 19.0822, 72.8811)
    assert 0.6 <= distance <= 0.9


def test_normalize_medicine_name() -> None:
    assert normalize_medicine_name(" Dolo-650 ") == "dolo650"

