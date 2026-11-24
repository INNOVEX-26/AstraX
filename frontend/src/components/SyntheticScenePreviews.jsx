import { useState } from 'react';
import { syntheticScenePreviewUrl } from '../services/api';

export default function SyntheticScenePreviews({ detections }) {
    const scenes = [...new Map(
        detections
            .filter((item) => item.scene_data_provenance === 'SYNTHETIC' && item.scene_id)
            .map((item) => [item.scene_id, item])
    ).values()];

    if (!scenes.length) return null;

    return (
        <section className="synthetic-scenes" aria-label="Synthetic scene previews">
            <div>
                <span className="scene-context-eyebrow">GENERATED PREVIEWS / SYNTHETIC ONLY</span>
                <h2>Synthetic scene previews</h2>
                <p>Illustrative SAR-style panels generated for this software demonstration; these are not Sentinel-1 imagery.</p>
            </div>
            <div className="synthetic-scenes-grid">
                {scenes.map((scene) => (
                    <ScenePreview key={scene.scene_id} scene={scene} />
                ))}
            </div>
        </section>
    );
}

function ScenePreview({ scene }) {
    const [unavailable, setUnavailable] = useState(false);
    return (
        <article className="synthetic-scene-card">
            <h3>{scene.scene_id}</h3>
            {unavailable ? (
                <p role="status">Scene preview unavailable. The candidate records and map remain available.</p>
            ) : (
                <img
                    src={syntheticScenePreviewUrl(scene.scene_id)}
                    alt={`Generated synthetic overview for ${scene.scene_id}`}
                    onError={() => setUnavailable(true)}
                />
            )}
        </article>
    );
}
