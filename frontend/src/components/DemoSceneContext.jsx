export default function DemoSceneContext({ scenes, detections }) {
    return (
        <section className="demo-scene-context" aria-label="Synthetic scene context">
            <div className="demo-scene-context-header">
                <div>
                    <span className="scene-context-eyebrow">DEMO DATASET / SCENE PROVENANCE</span>
                    <h2>Synthetic scene context</h2>
                    <p>Scene-level teaching metadata for the demonstration records. No source satellite raster is bundled.</p>
                </div>
                <span className="scene-context-chip">SYNTHETIC ONLY</span>
            </div>

            <div className="scene-context-grid">
                {scenes.map((scene) => {
                    const candidateCount = detections.filter(
                        (detection) => detection.scene_id === scene.scene_id
                    ).length;

                    return (
                        <article className="demo-scene-card" key={scene.scene_id}>
                            <span className="scene-context-chip">SYNTHETIC FIXTURE</span>
                            <h3>{scene.scene_id}</h3>
                            <p>{scene.region_label}</p>
                            <div className="scene-context-facts">
                                <div className="scene-context-fact">
                                    <span>Acquisition time (UTC)</span>
                                    <strong>{scene.acquisition_time_utc}</strong>
                                </div>
                                <div className="scene-context-fact">
                                    <span>Polarizations</span>
                                    <strong>{scene.polarizations.join(' / ')}</strong>
                                </div>
                                <div className="scene-context-fact">
                                    <span>Demo candidates</span>
                                    <strong>{candidateCount}</strong>
                                </div>
                                <div className="scene-context-fact">
                                    <span>Source type</span>
                                    <strong>{scene.source_label}</strong>
                                </div>
                            </div>
                            <p className="scene-context-note">{scene.disclosure}</p>
                        </article>
                    );
                })}
            </div>
        </section>
    );
}
