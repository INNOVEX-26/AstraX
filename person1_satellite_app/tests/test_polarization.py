from person1_app.polarization import compare_polarization_candidates


def test_vv_vh_association_preserves_sources_and_does_not_claim_independent_support():
    vv = {"detection_id": "VV-1", "latitude": 12.0, "longitude": 80.0,
          "polarization_measurements": {"peak": 4.2}}
    vh = {"detection_id": "VH-7", "latitude": 12.0002, "longitude": 80.0,
          "polarization_measurements": {"peak": 1.1}}
    original_vv = dict(vv)
    result = compare_polarization_candidates([vv], [vh])
    assert result["summary"]["associated_pairs"] == 1
    association = result["associations"][0]
    assert association["basis"] == "center_distance"
    assert association["vv_measurements"] == {"peak": 4.2}
    assert association["vh_measurements"] == {"peak": 1.1}
    assert association["source_candidates"]["vv"] == original_vv
    assert association["independent_corroboration"] is False
    assert vv == original_vv


def test_footprint_overlap_can_associate_without_center_distance_and_keeps_unmatched():
    vv = {"detection_id": "VV-1", "latitude": 0, "longitude": 0,
          "footprint_bbox": {"min_longitude": 0, "min_latitude": 0, "max_longitude": 1, "max_latitude": 1}}
    vh = {"detection_id": "VH-1", "latitude": 5, "longitude": 5,
          "footprint_bbox": {"min_longitude": 0.5, "min_latitude": 0.5, "max_longitude": 2, "max_latitude": 2}}
    only = {"detection_id": "VH-2", "latitude": 10, "longitude": 10}
    result = compare_polarization_candidates([vv], [vh, only])
    assert result["associations"][0]["basis"] == "footprint_overlap"
    assert result["vh_only"] == [only]
