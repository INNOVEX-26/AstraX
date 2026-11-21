"""Prepare a stratified, local-only SAR candidate annotation package."""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image, ImageDraw
from rasterio.windows import Window


LABELS = ["CONFIRMED_SHIP", "NON_SHIP", "UNCERTAIN", "NOT_ASSESSABLE"]


def acquisition_time(scene: dict, raster_path: Path) -> str | None:
    supplied = scene.get("acquisition_time_utc")
    if supplied:
        return str(supplied)
    source_name = str(scene.get("product_name") or raster_path.stem)
    match = re.search(r"(20\d{6})T(\d{6})", source_name)
    if not match:
        return None
    return f"{match.group(1)[:4]}-{match.group(1)[4:6]}-{match.group(1)[6:]}T{match.group(2)[:2]}:{match.group(2)[2:4]}:{match.group(2)[4:]}Z"


def choose(records: list[dict], count: int, sort_key) -> list[dict]:
    ordered = sorted(records, key=sort_key)
    if len(ordered) <= count:
        return ordered
    indices = np.linspace(0, len(ordered) - 1, count, dtype=int)
    return [ordered[i] for i in dict.fromkeys(indices.tolist())]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raster", type=Path, required=True)
    parser.add_argument("--vv", type=Path, required=True)
    parser.add_argument("--vh", type=Path, required=True)
    parser.add_argument("--vv-ranked", type=Path, required=True)
    parser.add_argument("--vh-ranked", type=Path, required=True)
    parser.add_argument("--associations-20m", type=Path, required=True)
    parser.add_argument("--scene-metadata", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--per-stratum", type=int, default=8)
    args = parser.parse_args()
    if args.output_dir.exists() and any(args.output_dir.iterdir()):
        raise FileExistsError(f"Refusing to overwrite annotation package: {args.output_dir}")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    context_dir = args.output_dir / "context_crops"
    context_dir.mkdir()
    reports = {"VV": json.loads(args.vv.read_text(encoding="utf-8")),
               "VH": json.loads(args.vh.read_text(encoding="utf-8"))}
    ranked = {"VV": json.loads(args.vv_ranked.read_text(encoding="utf-8")),
              "VH": json.loads(args.vh_ranked.read_text(encoding="utf-8"))}
    by_id = {pol: {d["detection_id"]: d for d in report["detections"]}
             for pol, report in reports.items()}
    assessment = {pol: {d["detection_id"]: d["review_assessment"]
                        for d in report.get("review", {}).get("detections", [])}
                 for pol, report in ranked.items()}
    selected: dict[tuple[str, str], dict] = {}

    def add(pol: str, record: dict, reason: str) -> None:
        key = (pol, record["detection_id"])
        if key not in selected:
            selected[key] = {"record": record, "reasons": []}
        if reason not in selected[key]["reasons"]:
            selected[key]["reasons"].append(reason)

    for pol in ("VV", "VH"):
        records = list(by_id[pol].values())
        for category in ("OPEN_WATER", "SHORELINE_ZONE"):
            group = [d for d in records if d.get("coastal_screening", {}).get("classification") == category]
            for record in choose(group, args.per_stratum,
                                 lambda d: (assessment[pol].get(d["detection_id"], {}).get("review_score", 0),
                                            (d.get("detector_details") or {}).get("pixel_count", 0), d["detection_id"])):
                add(pol, record, f"coastal_class:{category}")
        for priority in ("HIGH", "LOW"):
            group = [d for d in records if assessment[pol].get(d["detection_id"], {}).get("review_priority") == priority]
            for record in choose(group, 6,
                                 lambda d: assessment[pol].get(d["detection_id"], {}).get("review_score", 0)):
                add(pol, record, f"review_priority:{priority}")
        for record in choose(records, 6,
                             lambda d: ((d.get("detector_details") or {}).get("pixel_count", 0), d["detection_id"])):
            add(pol, record, "component_size:small_to_large_stratified")
        for record in choose(records, 6,
                             lambda d: (-(d.get("detector_details") or {}).get("pixel_count", 0), d["detection_id"])):
            add(pol, record, "component_size:larger_components")

    associations = json.loads(args.associations_20m.read_text(encoding="utf-8"))
    close_pairs = [pair for pair in associations.get("associations", [])
                   if pair.get("center_distance_m") is not None and pair["center_distance_m"] <= 20]
    for pair in choose(close_pairs, 12, lambda p: (p["center_distance_m"], p["association_id"])):
        for pol, key in (("VV", "vv_detection_id"), ("VH", "vh_detection_id")):
            source = by_id[pol].get(pair[key])
            if source:
                add(pol, source, f"vv_vh_close_pair:{pair['association_id']}:{pair['center_distance_m']:.3f}m")
    for pol in ("VV", "VH"):
        key = "vv_only" if pol == "VV" else "vh_only"
        for record in choose(associations.get(key, []), 10, lambda d: d.get("detection_id", "")):
            if record.get("detection_id") in by_id[pol]:
                add(pol, by_id[pol][record["detection_id"]], f"polarization_only_at_20m:{pol}")

    scene = json.loads(args.scene_metadata.read_text(encoding="utf-8"))
    detector_config = {"detector": "CFAR-CA-2D", "guard_radius": 2, "training_radius": 8,
                       "probability_false_alarm": 1e-5, "min_pixels": 3, "max_pixels": 5000,
                       "min_peak_to_background": 3.0, "input_scale": "linear",
                       "tile_size": 1024, "tile_overlap": 128,
                       "source": "Candidate B minimum-3 experiment settings; experimental, not a production default"}
    manifest = {"scene_id": scene.get("product_name", args.raster.stem),
                "source_raster": str(args.raster.resolve()),
                "source_raster_read_only": True,
                "acquisition_time_utc": acquisition_time(scene, args.raster),
                "detector_parameters": detector_config,
                "label_values": LABELS,
                "ground_truth_complete": False,
                "label_policy": "No labels are inferred. Every candidate begins with null human_label.",
                "generated_at_utc": datetime.now(timezone.utc).isoformat(), "records": []}
    with rasterio.open(args.raster) as raster:
        for (pol, detection_id), item in sorted(selected.items()):
            record = item["record"]
            bbox = record.get("bbox_px") or [0, 0, 0, 0]
            x0, y0, x1, y1 = [int(round(float(v))) for v in bbox]
            cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
            half = 128
            left, top = max(0, cx-half), max(0, cy-half)
            right, bottom = min(raster.width, cx+half), min(raster.height, cy+half)
            window = Window(left, top, right-left, bottom-top)
            data = raster.read(1 if pol == "VV" else 2, window=window, masked=True).astype(np.float32)
            values = data.filled(np.nan)
            valid = np.isfinite(values)
            if valid.any():
                low, high = np.percentile(values[valid], [2, 98])
                image_array = np.zeros(values.shape, np.uint8) if high <= low else (np.clip((values-low)/(high-low), 0, 1) * 255).astype(np.uint8)
            else:
                image_array = np.zeros(values.shape, np.uint8)
            crop = Image.fromarray(image_array).convert("RGB")
            draw = ImageDraw.Draw(crop)
            box_coords = (x0-left, y0-top, max(x0-left+1, x1-left), max(y0-top+1, y1-top))
            draw.rectangle(box_coords, outline=(255, 40, 20), width=2)
            filename = f"{pol}_{detection_id}_context.png"
            crop.save(context_dir / filename)
            local_evidence = f"../evidence_{pol.lower()}/{detection_id}.png"
            manifest["records"].append({
                "detection_id": detection_id, "scene_id": manifest["scene_id"],
                "polarization": pol, "latitude": record.get("latitude"), "longitude": record.get("longitude"),
                "pixel_coordinates": record.get("center_pixel"), "bbox_pixels": bbox,
                "evidence_crop": local_evidence, "full_scene_context_crop": f"context_crops/{filename}",
                "land_shoreline_status": record.get("coastal_screening", {}).get("classification"),
                "shoreline_distance_m": record.get("coastal_screening", {}).get("distance_to_coastline_m"),
                "detector_parameters": detector_config,
                "detector_confidence": record.get("confidence"),
                "system_prediction": True,
                "review_score": assessment[pol].get(detection_id, {}).get("review_score"),
                "review_priority": assessment[pol].get(detection_id, {}).get("review_priority"),
                "review_state": "PENDING_REVIEW", "selection_reasons": item["reasons"],
                "human_label": None, "annotator": None, "annotation_time_utc": None, "notes": "",
            })
    manifest_path = args.output_dir / "annotation_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    # The tool is fully local: no external scripts, network requests, or auto-labeling.
    embedded = json.dumps(manifest, ensure_ascii=False).replace("</", "<\\/")
    page = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>GarudaNetra Candidate Review</title>
<style>body{font:15px system-ui;margin:20px;background:#101820;color:#edf2f7}h1{font-size:22px}.notice{padding:12px;background:#3a2e12;color:#ffe7a0}.toolbar{position:sticky;top:0;background:#101820;padding:10px;z-index:2}.card{background:#1b2732;border:1px solid #384756;border-radius:8px;padding:12px;margin:14px 0}.images{display:flex;gap:10px;flex-wrap:wrap}.images img{max-width:420px;max-height:320px;image-rendering:auto}.meta{font-family:monospace;white-space:pre-wrap}.fields{display:flex;gap:12px;flex-wrap:wrap;margin-top:10px}input,select,textarea,button{padding:8px}textarea{width:min(700px,95%);height:50px}</style></head><body>
<h1>GarudaNetra — local SAR candidate annotation</h1><div class="notice">Candidates are experimental detector outputs. No candidate has been auto-labeled. OPEN_WATER does not mean ship. Inspect the VV/VH and context crops; choose a human label only after visual assessment.</div>
<div class="toolbar">Annotator: <input id="annotator" placeholder="name or initials"> <button id="export">Export annotations JSON</button> <span id="progress"></span></div><main id="cards"></main>
<script>const manifest=__MANIFEST__;const labels=__LABELS__;const stateKey='garudanetra:'+manifest.scene_id;let saved={};try{saved=JSON.parse(localStorage.getItem(stateKey)||'{}')}catch{};const cards=document.getElementById('cards');const person=document.getElementById('annotator');person.value=localStorage.getItem(stateKey+':annotator')||'';function updateProgress(){const n=manifest.records.filter(r=>(saved[r.detection_id+'|'+r.polarization]||{}).human_label).length;document.getElementById('progress').textContent=n+' / '+manifest.records.length+' labeled (local only)'};for(const r of manifest.records){const k=r.detection_id+'|'+r.polarization;const prior=saved[k]||{};const c=document.createElement('section');c.className='card';const title=document.createElement('h2');title.textContent=r.polarization+' '+r.detection_id+' — '+r.land_shoreline_status;c.append(title);const info=document.createElement('div');info.className='meta';info.textContent='Lat/Lon: '+r.latitude+', '+r.longitude+'\nPixels: '+JSON.stringify(r.pixel_coordinates)+' | bbox: '+JSON.stringify(r.bbox_pixels)+'\nReview: '+r.review_priority+' ('+r.review_score+') | shore distance: '+r.shoreline_distance_m+' m\nSelection: '+r.selection_reasons.join(', ');c.append(info);const images=document.createElement('div');images.className='images';for(const [label,path] of [['Candidate crop',r.evidence_crop],['Full-scene context',r.full_scene_context_crop]]){const wrap=document.createElement('figure');const cap=document.createElement('figcaption');cap.textContent=label;const img=document.createElement('img');img.src=path;img.alt=label+' for '+r.detection_id;wrap.append(cap,img);images.append(wrap)}c.append(images);const fields=document.createElement('div');fields.className='fields';const sel=document.createElement('select');sel.innerHTML='<option value="">Choose human label</option>'+labels.map(x=>'<option>'+x+'</option>').join('');sel.value=prior.human_label||'';const note=document.createElement('textarea');note.placeholder='Analyst notes';note.value=prior.notes||'';sel.onchange=save;note.onchange=save;note.onblur=save;function save(){saved[k]={detection_id:r.detection_id,scene_id:r.scene_id,polarization:r.polarization,human_label:sel.value||null,annotator:person.value||null,annotation_time_utc:sel.value?(new Date()).toISOString():null,notes:note.value};localStorage.setItem(stateKey,JSON.stringify(saved));localStorage.setItem(stateKey+':annotator',person.value);updateProgress()}person.onchange=()=>{localStorage.setItem(stateKey+':annotator',person.value);Object.values(saved).forEach(x=>x.annotator=person.value);localStorage.setItem(stateKey,JSON.stringify(saved))};fields.append(sel,note);c.append(fields);cards.append(c)}document.getElementById('export').onclick=()=>{const rows=manifest.records.map(r=>({...r,...(saved[r.detection_id+'|'+r.polarization]||{})}));const blob=new Blob([JSON.stringify({...manifest,records:rows},null,2)],{type:'application/json'});const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='candidate_annotations.json';a.click();URL.revokeObjectURL(a.href)};updateProgress();</script></body></html>"""
    page = page.replace("__MANIFEST__", embedded).replace("__LABELS__", json.dumps(LABELS))
    (args.output_dir / "index.html").write_text(page, encoding="utf-8")
    print(json.dumps({"manifest": str(manifest_path.resolve()), "review_tool": str((args.output_dir / 'index.html').resolve()),
                      "selected_records": len(manifest["records"]), "labels_assigned": 0,
                      "selection_reasons": dict(Counter(reason for r in manifest["records"] for reason in r["selection_reasons"]))}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
