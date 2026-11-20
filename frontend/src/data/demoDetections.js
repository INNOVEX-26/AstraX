
const demoDetections = [
    {
        detection_id: "SYNTH-SHIP-001",
        scene_id: "DEMO-SCENE-001",
        acquisition_time_utc: "2026-11-18T08:30:00Z",
        latitude: 13.05,
        longitude: 80.31,
        detector: "SAR Ship Detection",
        confidence: 0.87,
        estimated_length_m: 125,
        ais_status: "AIS_MATCHED",
        ais_source: "Synthetic AIS Dataset",
        ais_data_provenance: "SYNTHETIC",
        nearest_ais_distance_km: 0.8,
        nearest_ais_timestamp_utc: "2026-11-18T08:25:00Z",
        risk_score: 25,
        review_label: "Low Priority",
        risk_reasons: ["AIS signal matched"],
        evidence_id: "DEMO-EVIDENCE-001"
    },
    {
        detection_id: "SYNTH-SHIP-002",
        scene_id: "DEMO-SCENE-002",
        acquisition_time_utc: "2026-11-18T09:15:00Z",
        latitude: 13.10,
        longitude: 80.42,
        detector: "SAR Ship Detection",
        confidence: 0.76,
        estimated_length_m: 95,
        ais_status: "UNMATCHED_CANDIDATE",
        ais_source: "Synthetic AIS Dataset",
        ais_data_provenance: "SYNTHETIC",
        nearest_ais_distance_km: 12.5,
        nearest_ais_timestamp_utc: null,
        risk_score: 65,
        review_label: "Medium Priority",
        risk_reasons: ["No matching AIS signal"],
        evidence_id: "DEMO-EVIDENCE-002"
    },
    {
        detection_id: "SYNTH-SHIP-003",
        scene_id: "DEMO-SCENE-003",
        acquisition_time_utc: "2026-11-18T10:00:00Z",
        latitude: 13.70,
        longitude: 80.80,
        detector: "SAR Ship Detection",
        confidence: 0.69,
        estimated_length_m: 75,
        ais_status: "AIS_DATA_UNAVAILABLE",
        ais_source: null,
        ais_data_provenance: "SYNTHETIC",
        nearest_ais_distance_km: null,
        nearest_ais_timestamp_utc: null,
        risk_score: 40,
        review_label: "Low Priority",
        risk_reasons: ["AIS data unavailable"],
        evidence_id: "DEMO-EVIDENCE-003"
    }
];

export default demoDetections;
