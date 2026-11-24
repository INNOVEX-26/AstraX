import { describe, expect, it } from "vitest";
import { buildDetectionCsv, buildDetectionGeoJson } from "./detectionExport";

describe("candidate data exports", () => {
    it("writes CSV with provenance, AIS context and spreadsheet-safe text", () => {
        const csv = buildDetectionCsv([
            {
                detection_id: "=1+1",
                scene_id: 'DEMO,"SCENE"',
                scene_data_provenance: "SYNTHETIC",
                ais_data_provenance: "SYNTHETIC",
                ais_status: "UNMATCHED_CANDIDATE",
                review_priority_score: 79,
                latitude: 13.18,
                longitude: 80.46,
            },
        ], "DEMO");

        expect(csv).toContain('"export_mode"');
        expect(csv).toContain("'=1+1");
        expect(csv).toContain('"DEMO,""SCENE"""');
        expect(csv).toContain("SYNTHETIC");
        expect(csv).toContain("UNMATCHED_CANDIDATE");
        expect(csv).toContain('"79"');
    });

    it("writes valid GeoJSON coordinates in longitude-latitude order and counts omitted records", () => {
        const geojson = JSON.parse(buildDetectionGeoJson([
            {
                detection_id: "SYNTH-SHIP-001",
                latitude: 13.2,
                longitude: 80.4,
                scene_data_provenance: "SYNTHETIC",
                ais_status: "AIS_MATCHED",
                review_priority_score: 22,
            },
            {
                detection_id: "INVALID-COORDINATE",
                latitude: 95,
                longitude: 80.4,
            },
        ], "DEMO"));

        expect(geojson.type).toBe("FeatureCollection");
        expect(geojson.features).toHaveLength(1);
        expect(geojson.features[0].geometry.coordinates).toEqual([80.4, 13.2]);
        expect(geojson.features[0].properties.scene_data_provenance).toBe("SYNTHETIC");
        expect(geojson.features[0].properties.export_mode).toBe("DEMO");
        expect(geojson.metadata.filtered_record_count).toBe(2);
        expect(geojson.metadata.excluded_without_valid_coordinates).toBe(1);
        expect(geojson.metadata.note).toMatch(/Synthetic demonstration fixtures/);
    });

    it("returns a header-only CSV and empty FeatureCollection for an empty filter result", () => {
        const csv = buildDetectionCsv([], "LIVE");
        const geojson = JSON.parse(buildDetectionGeoJson([], "LIVE"));

        expect(csv.split("\r\n")).toHaveLength(1);
        expect(geojson.features).toEqual([]);
        expect(geojson.metadata.filtered_record_count).toBe(0);
    });
});
