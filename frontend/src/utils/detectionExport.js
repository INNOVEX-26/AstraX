const CSV_FIELDS = [
    "detection_id",
    "source_detection_id",
    "scene_id",
    "acquisition_time_utc",
    "latitude",
    "longitude",
    "detector",
    "detector_version",
    "confidence",
    "estimated_length_m",
    "polarization",
    "coastal_classification",
    "shoreline_distance_m",
    "geolocation_quality",
    "repeat_count",
    "review_state",
    "ais_status",
    "ais_status_reason",
    "ais_source",
    "ais_data_provenance",
    "nearest_ais_mmsi",
    "nearest_ais_distance_km",
    "nearest_ais_timestamp_utc",
    "review_priority_score",
    "scene_data_provenance",
    "evidence_id",
];

const getReviewScore = (record) =>
    record.candidate_review_priority_score ??
    record.review_priority_score ??
    record.risk_score ??
    null;

const toCellText = (value) => {
    if (value === null || value === undefined) return "";
    if (Array.isArray(value) || (typeof value === "object" && value !== null)) {
        return JSON.stringify(value);
    }
    return String(value);
};

const quoteCsvCell = (value) => {
    let text = toCellText(value);
    if (/^[=+\-@]/.test(text) && Number.isNaN(Number(text))) {
        text = "'" + text;
    }
    return '"' + text.replace(/"/g, '""') + '"';
};

export const buildDetectionCsv = (detections = [], dataMode = "UNKNOWN") => {
    const headers = ["export_mode", ...CSV_FIELDS];
    const rows = detections.map((record) => {
        const values = CSV_FIELDS.map((field) => {
            if (field === "review_priority_score") return getReviewScore(record);
            if (field === "scene_data_provenance" && !record[field] && dataMode === "DEMO") {
                return "SYNTHETIC";
            }
            return record[field];
        });
        return [dataMode, ...values].map(quoteCsvCell).join(",");
    });

    return [headers.map(quoteCsvCell).join(","), ...rows].join("\r\n");
};

const hasValidCoordinates = (record) => {
    const latitude = Number(record.latitude);
    const longitude = Number(record.longitude);
    return (
        record.latitude !== null &&
        record.latitude !== undefined &&
        record.latitude !== "" &&
        record.longitude !== null &&
        record.longitude !== undefined &&
        record.longitude !== "" &&
        Number.isFinite(latitude) &&
        Number.isFinite(longitude) &&
        latitude >= -90 &&
        latitude <= 90 &&
        longitude >= -180 &&
        longitude <= 180
    );
};

export const buildDetectionGeoJson = (detections = [], dataMode = "UNKNOWN") => {
    const features = detections.filter(hasValidCoordinates).map((record) => ({
        type: "Feature",
        geometry: {
            type: "Point",
            coordinates: [Number(record.longitude), Number(record.latitude)],
        },
        properties: {
            detection_id: record.detection_id ?? null,
            source_detection_id: record.source_detection_id ?? null,
            scene_id: record.scene_id ?? null,
            acquisition_time_utc: record.acquisition_time_utc ?? null,
            detector: record.detector ?? null,
            confidence: record.confidence ?? null,
            polarization: record.polarization ?? null,
            coastal_classification: record.coastal_classification ?? null,
            ais_status: record.ais_status ?? null,
            review_priority_score: getReviewScore(record),
            review_state: record.review_state ?? null,
            scene_data_provenance: record.scene_data_provenance ?? (dataMode === "DEMO" ? "SYNTHETIC" : "UNKNOWN"),
            ais_data_provenance: record.ais_data_provenance ?? null,
            export_mode: dataMode,
        },
    }));

    return JSON.stringify({
        type: "FeatureCollection",
        name: "GarudaNetra filtered candidate export",
        metadata: {
            export_mode: dataMode,
            filtered_record_count: detections.length,
            geojson_feature_count: features.length,
            excluded_without_valid_coordinates: detections.length - features.length,
            note: dataMode === "DEMO"
                ? "Synthetic demonstration fixtures only; not operational vessel detections."
                : "SAR-derived candidates require human review and are not confirmed vessel identities.",
        },
        features,
    }, null, 2);
};

const downloadText = (content, filename, mimeType) => {
    if (
        typeof document === "undefined" ||
        typeof URL === "undefined" ||
        typeof URL.createObjectURL !== "function"
    ) {
        throw new Error("Browser file downloads are unavailable in this environment.");
    }

    const blob = new Blob([content], { type: mimeType });
    const objectUrl = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = objectUrl;
    link.download = filename;
    link.style.display = "none";
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
};

export const downloadDetectionsCsv = (detections, dataMode) => {
    const content = buildDetectionCsv(detections, dataMode);
    const prefix = String(dataMode || "unknown").toLowerCase();
    downloadText(content, "garudanetra-" + prefix + "-candidates.csv", "text/csv;charset=utf-8");
};

export const downloadDetectionsGeoJson = (detections, dataMode) => {
    const content = buildDetectionGeoJson(detections, dataMode);
    const prefix = String(dataMode || "unknown").toLowerCase();
    downloadText(content, "garudanetra-" + prefix + "-candidates.geojson", "application/geo+json;charset=utf-8");
};
