
import { useState, useCallback, useEffect } from 'react';

import demoDetections from './data/demoDetections';
import MaritimeMap from './components/MaritimeMap';
import GuidedDemoPanel from './components/GuidedDemoPanel';
import DemoSceneContext from './components/DemoSceneContext';
import SyntheticScenePreviews from './components/SyntheticScenePreviews';
import demoScenes from './data/demoScenes';
import { downloadDetectionsCsv, downloadDetectionsGeoJson } from './utils/detectionExport';
import GUIDED_DEMO_STEPS from './data/guidedDemoSteps';
import { downloadCaseBrief } from './utils/caseBrief';
import {
    checkBackendHealth,
    evidenceContentUrl,
    getAisStatus,
    getDetectionById,
    getDetections,
    getSummary
} from './services/api';
import './App.css';

// Validate coordinates
const isValidCoordinate = (latitude, longitude) => {
    if (
        latitude === null ||
        latitude === undefined ||
        latitude === '' ||
        longitude === null ||
        longitude === undefined ||
        longitude === ''
    ) {
        return false;
    }

    const lat = Number(latitude);
    const lng = Number(longitude);

    return (
        Number.isFinite(lat) &&
        Number.isFinite(lng) &&
        lat >= -90 &&
        lat <= 90 &&
        lng >= -180 &&
        lng <= 180
    );
};

// Display missing values
const showValue = (value) => {
    if (value === null || value === undefined || value === '') {
        return 'Not available';
    }

    return value;
};

// AIS status labels
const getAisStatusLabel = (status) => {
    switch (status) {
        case 'AIS_MATCHED':
            return 'AIS Matched';

        case 'UNMATCHED_CANDIDATE':
            return 'Unmatched Candidate';

        case 'AIS_DATA_UNAVAILABLE':
            return 'AIS Unavailable';

        default:
            return 'Not Available';
    }
};

const getAisStatusExplanation = (status) => {
    switch (status) {
        case 'AIS_MATCHED':
            return 'A corresponding AIS record was found in the loaded dataset. This does not independently confirm vessel identity.';
        case 'UNMATCHED_CANDIDATE':
            return 'No corresponding AIS record was found within applicable declared data coverage and the matching window. This remains a candidate for human review; AIS data may be incomplete.';
        case 'AIS_DATA_UNAVAILABLE':
            return 'There was insufficient applicable AIS data or declared coverage to assess a match. This is not the same as an AIS mismatch.';
        default:
            return 'AIS status is not available; no match conclusion should be inferred.';
    }
};

// Format timestamps
const formatTimestamp = (value) => {
    if (!value) {
        return 'Not available';
    }

    const date = new Date(value);

    if (Number.isNaN(date.getTime())) {
        return value;
    }

    return date.toLocaleString();
};

function App() {

    // Demo or Live Mode
    const [dataMode, setDataMode] = useState('LIVE');

    // Live backend detections
    const [liveDetections, setLiveDetections] = useState([]);
    const [liveSummary, setLiveSummary] = useState(null);
    const [aisSourceStatus, setAisSourceStatus] = useState(null);

    // Backend connection status
    const [connectionStatus, setConnectionStatus] =
        useState('NOT_CHECKED');

    // Loading and error states
    const [loading, setLoading] = useState(false);
    const [apiError, setApiError] = useState('');

    // Last successful refresh time
    const [lastRefresh, setLastRefresh] = useState(null);

    // Filters
    const [aisFilter, setAisFilter] = useState('ALL');
    const [minReviewScore, setMinReviewScore] = useState(0);
    const [polarizationFilter, setPolarizationFilter] = useState('ALL');
    const [coastalFilter, setCoastalFilter] = useState('ALL');
    const [reviewStateFilter, setReviewStateFilter] = useState('ALL');
    const [detectorFilter, setDetectorFilter] = useState('ALL');
    const [sceneFilter, setSceneFilter] = useState('ALL');
    const [provenanceFilter, setProvenanceFilter] = useState('ALL');

    // Selected vessel
    const [selectedVessel, setSelectedVessel] = useState(null);
    const [detailError, setDetailError] = useState('');
    const [evidenceError, setEvidenceError] = useState('');

    // Active sidebar section
    const [activeSection, setActiveSection] = useState('dashboard');

    // Map tile error
    const [mapTileError, setMapTileError] = useState(false);

    // Guided presentation walkthrough (null means the intro card is shown)
    const [guidedStep, setGuidedStep] = useState(null);

    // Fetch live detections
    const refreshLiveData = useCallback(async (filters = {}) => {
        setLoading(true);
        setConnectionStatus('CHECKING');
        setApiError('');
        setSelectedVessel(null);

        try {
            await checkBackendHealth();
            const [result, summary, aisStatus] = await Promise.all([
                getDetections({ ...filters, limit: 5000 }),
                getSummary(),
                getAisStatus()
            ]);

            setLiveDetections(result);
            setLiveSummary(summary);
            setAisSourceStatus(aisStatus);
            setConnectionStatus('CONNECTED');
            setLastRefresh(new Date());

        } catch (error) {
            setLiveDetections([]);
            setLiveSummary(null);
            setAisSourceStatus(null);
            setConnectionStatus('DISCONNECTED');
            setApiError(error.message);

        } finally {
            setLoading(false);
        }
    }, []);

    useEffect(() => {
        const timer = setTimeout(() => void refreshLiveData(), 0);
        return () => clearTimeout(timer);
    }, [refreshLiveData]);

    // Switch between Demo and Live modes
    const handleModeChange = async (mode) => {
        setGuidedStep(null);
        setDataMode(mode);
        setSelectedVessel(null);

        if (mode === 'DEMO') {
            setLoading(false);
            setApiError('');
            setConnectionStatus('NOT_CHECKED');
            setLiveDetections([]);
            setLiveSummary(null);
            setAisSourceStatus(null);
            return;
        }
        void refreshLiveData({
            ais_status: aisFilter === 'ALL' ? undefined : aisFilter
        });
    };

    const selectDetection = async (detection) => {
        setSelectedVessel(detection);
        setDetailError('');
        setEvidenceError('');
        if (dataMode !== 'LIVE') return;
        try {
            const detail = await getDetectionById(detection.detection_id);
            setSelectedVessel({
                ...detection,
                ...detail,
                evidence_url: evidenceContentUrl(detail.evidence?.content_url),
                evidence_caption: detail.evidence?.data_provenance === 'SYNTHETIC'
                    ? 'Generated synthetic SAR-style evidence preview; not source Sentinel-1 imagery.'
                    : detail.evidence?.content_url
                        ? 'Uploaded evidence preview. Verify source scene and processing provenance separately.'
                        : 'Evidence image unavailable.'
            });
        } catch (error) {
            setDetailError(error.message || 'Detection details could not be loaded.');
        }
    };

    // Sidebar navigation
    const handleNavigation = (section) => {
        setActiveSection(section);

        document.getElementById(section)?.scrollIntoView({
            behavior: 'smooth',
            block: 'start'
        });
    };

    const handleGuidedStart = () => {
        setDataMode('DEMO');
        setGuidedStep(0);
        setSelectedVessel(null);
        setDetailError('');
        setEvidenceError('');
        setApiError('');
        setConnectionStatus('NOT_CHECKED');
        setLoading(false);
        setAisFilter('ALL');
        setMinReviewScore(0);
        setPolarizationFilter('ALL');
        setCoastalFilter('ALL');
        setReviewStateFilter('ALL');
        setDetectorFilter('ALL');
        setSceneFilter('ALL');
        setProvenanceFilter('ALL');
        setActiveSection('dashboard');
        document.getElementById('dashboard')?.scrollIntoView?.({ behavior: 'smooth', block: 'start' });
    };

    const handleGuidedStepChange = (nextStep) => {
        if (nextStep < 0 || nextStep >= GUIDED_DEMO_STEPS.length) return;
        setGuidedStep(nextStep);
        const step = GUIDED_DEMO_STEPS[nextStep];
        setActiveSection(step.targetSection);

        if (nextStep >= 3) {
            const focusCandidate = demoDetections.find((item) => item.detection_id === 'SYNTH-SHIP-004');
            if (focusCandidate) selectDetection(focusCandidate);
        } else {
            setSelectedVessel(null);
        }

        document.getElementById(step.targetSection)?.scrollIntoView?.({ behavior: 'smooth', block: 'start' });
    };

    const handleGuidedEnd = () => setGuidedStep(null);

    // Select detections according to mode
    const detections =
        dataMode === 'DEMO'
            ? demoDetections
            : liveDetections;

    const syntheticDemoActive = dataMode === 'LIVE' && (
        (liveSummary?.observations_by_provenance?.SYNTHETIC ?? 0) > 0 ||
        liveDetections.some((item) => item.scene_data_provenance === 'SYNTHETIC') ||
        aisSourceStatus?.data_provenance === 'SYNTHETIC'
    );

    // Dashboard summary
    const totalDetections = dataMode === 'LIVE'
        ? liveSummary?.total_detections ?? null
        : detections.length;

    const aisMatched = dataMode === 'LIVE' ? liveSummary?.ais_matched_count ?? null : detections.filter(
        vessel => vessel.ais_status === 'AIS_MATCHED'
    ).length;

    const unmatched = dataMode === 'LIVE' ? liveSummary?.unmatched_candidate_count ?? null : detections.filter(
        vessel => vessel.ais_status === 'UNMATCHED_CANDIDATE'
    ).length;

    const unavailable = dataMode === 'LIVE' ? liveSummary?.ais_unavailable_count ?? null : detections.filter(
        vessel => vessel.ais_status === 'AIS_DATA_UNAVAILABLE'
    ).length;

    const reviewRequired = dataMode === 'LIVE'
        ? liveSummary?.pending_review_count ?? null
        : detections.filter(vessel => vessel.review_state === 'PENDING_REVIEW').length;

    // Average confidence
    const confidenceValues = detections
        .filter(vessel =>
            vessel.confidence !== null &&
            vessel.confidence !== undefined &&
            vessel.confidence !== ''
        )
        .map(vessel => Number(vessel.confidence))
        .filter(value => Number.isFinite(value));

    const averageConfidence = dataMode === 'LIVE'
        ? liveSummary?.average_detector_confidence ?? null
        : confidenceValues.length
            ? confidenceValues.reduce((sum, value) => sum + value, 0) / confidenceValues.length
            : null;

    // Average review score
    const reviewScoreValues = detections
        .filter(vessel =>
            (vessel.candidate_review_priority_score ?? vessel.review_priority_score ?? vessel.risk_score) !== null &&
            (vessel.candidate_review_priority_score ?? vessel.review_priority_score ?? vessel.risk_score) !== undefined &&
            (vessel.candidate_review_priority_score ?? vessel.review_priority_score ?? vessel.risk_score) !== ''
        )
        .map(vessel => Number(vessel.candidate_review_priority_score ?? vessel.review_priority_score ?? vessel.risk_score))
        .filter(value => Number.isFinite(value));

    const averageReviewScore = dataMode === 'LIVE'
        ? liveSummary?.average_candidate_review_priority_score ?? liveSummary?.average_review_priority_score ?? null
        : reviewScoreValues.length
            ? reviewScoreValues.reduce((sum, value) => sum + value, 0) / reviewScoreValues.length
            : null;

    // Apply filters
    const filteredDetections = detections.filter((vessel) => {

        const matchesAIS =
            aisFilter === 'ALL' ||
            vessel.ais_status === aisFilter;

        const score = vessel.candidate_review_priority_score ?? vessel.review_priority_score ?? vessel.risk_score;
        const hasValidScore = score !== null && score !== undefined && score !== '' && Number.isFinite(Number(score));

        const matchesScore =
            minReviewScore === 0 ||
            (
                hasValidScore &&
                Number(score) >= minReviewScore
            );

        const matchesPolarization = polarizationFilter === 'ALL' || vessel.polarization === polarizationFilter;
        const matchesCoastal = coastalFilter === 'ALL' || vessel.coastal_classification === coastalFilter;
        const matchesReviewState = reviewStateFilter === 'ALL' || vessel.review_state === reviewStateFilter;
        const matchesDetector = detectorFilter === 'ALL' || vessel.detector === detectorFilter;
        const matchesScene = sceneFilter === 'ALL' || vessel.scene_id === sceneFilter;
        const matchesProvenance = provenanceFilter === 'ALL' || vessel.scene_data_provenance === provenanceFilter;

        return matchesAIS && matchesScore && matchesPolarization && matchesCoastal && matchesReviewState && matchesDetector && matchesScene && matchesProvenance;
    });

    // Valid map detections
    const validMapDetections = filteredDetections.filter(
        vessel =>
            isValidCoordinate(
                vessel.latitude,
                vessel.longitude
            )
    );

    const hasCandidateReviewScore = selectedVessel?.candidate_review_priority_score !== null
        && selectedVessel?.candidate_review_priority_score !== undefined;
    const selectedReviewReasons = hasCandidateReviewScore
        ? selectedVessel?.candidate_review_reasons ?? []
        : selectedVessel?.risk_reasons ?? [];
    const selectedReviewBreakdown = hasCandidateReviewScore
        ? selectedVessel?.candidate_review_breakdown ?? null
        : selectedVessel?.review_priority_breakdown ?? selectedVessel?.risk_breakdown ?? null;
    const selectedReviewFactors = selectedReviewBreakdown?.factors && typeof selectedReviewBreakdown.factors === 'object'
        ? Object.entries(selectedReviewBreakdown.factors)
        : [];

    // Reset filters
    const resetFilters = () => {
        setAisFilter('ALL');
        setMinReviewScore(0);
        setPolarizationFilter('ALL');
        setCoastalFilter('ALL');
        setReviewStateFilter('ALL');
        setDetectorFilter('ALL');
        setSceneFilter('ALL');
        setProvenanceFilter('ALL');
        if (dataMode === 'LIVE') {
            void refreshLiveData({});
        }
    };

    return (
        <div className="app-container">

            {/* Sidebar */}
            <aside className="sidebar">

                <h2>GARUDA NETRA</h2>

                <nav>

                    <a
                        href="#dashboard"
                        className={activeSection === 'dashboard' ? 'active' : ''}
                        onClick={(e) => {
                            e.preventDefault();
                            handleNavigation('dashboard');
                        }}
                    >
                        Dashboard
                    </a>

                    <a
                        href="#map"
                        className={activeSection === 'map' ? 'active' : ''}
                        onClick={(e) => {
                            e.preventDefault();
                            handleNavigation('map');
                        }}
                    >
                        {dataMode === 'LIVE' ? 'Candidate Map' : 'Vessel Map'}
                    </a>

                    <a
                        href="#detections"
                        className={activeSection === 'detections' ? 'active' : ''}
                        onClick={(e) => {
                            e.preventDefault();
                            handleNavigation('detections');
                        }}
                    >
                        {dataMode === 'LIVE' ? 'Candidates' : 'Detections'}
                    </a>

                    <a
                        href="#reports"
                        className={activeSection === 'reports' ? 'active' : ''}
                        onClick={(e) => {
                            e.preventDefault();
                            handleNavigation('reports');
                        }}
                    >
                        Reports
                    </a>

                    <a
                        href="#extensions"
                        className={activeSection === 'extensions' ? 'active' : ''}
                        onClick={(e) => {
                            e.preventDefault();
                            handleNavigation('extensions');
                        }}
                    >
                        Extensions
                    </a>

                </nav>

            </aside>

            {/* Main Content */}
            <main className="main-content">

                {/* Header */}
                <header className="top-header">

                    <div>
                        <h1>GarudaNetra Maritime Intelligence</h1>

                        <p>
                            Open, modular SAR analytics with AIS-aware human review
                        </p>
                    </div>

                </header>

                {/* Data Source Selection */}
                <section className="mode-section">

                    <div>
                        <h3>Data Source</h3>

                        <p>
                            Select the source of vessel detections.
                        </p>
                    </div>

                    <div className="mode-buttons">

                        <button
                            className={
                                dataMode === 'DEMO'
                                    ? 'mode-button active-mode'
                                    : 'mode-button'
                            }
                            onClick={() => handleModeChange('DEMO')}
                        >
                            Demo Mode
                        </button>

                        <button
                            className={
                                dataMode === 'LIVE'
                                    ? 'mode-button active-mode'
                                    : 'mode-button'
                            }
                            onClick={() => handleModeChange('LIVE')}
                        >
                            Live Mode
                        </button>

                    </div>

                </section>

                {/* Demo Warning */}
                {dataMode === 'DEMO' && (
                    <>
                        <div className="warning-banner">
                            SYNTHETIC DEMO DATA — NOT LIVE VESSEL TRACKING
                        </div>
                        <GuidedDemoPanel
                            stepIndex={guidedStep}
                            onStart={handleGuidedStart}
                            onStepChange={handleGuidedStepChange}
                            onEnd={handleGuidedEnd}
                        />
                        <DemoSceneContext scenes={demoScenes} detections={demoDetections} />
                    </>
                )}

                {syntheticDemoActive && (
                    <div className="warning-banner synthetic-live-banner" role="status">
                        SYNTHETIC DEMONSTRATION DATA ACTIVE — generated SAR-style candidates and/or AIS fixtures are not live observations. Candidates are unconfirmed and review scores are heuristics.
                    </div>
                )}

                {/* Backend Connection Status */}
                {dataMode === 'LIVE' && (

                    <section className="backend-status-panel">

                        <div className="backend-status-info">

                            <h3>Backend Connection</h3>

                            {connectionStatus === 'CHECKING' && (
                                <p className="status-checking">
                                    <span className="status-dot checking-dot"></span>
                                    Connecting to backend...
                                </p>
                            )}

                            {connectionStatus === 'CONNECTED' && (
                                <p className="status-connected">
                                    <span className="status-dot connected-dot"></span>
                                    Connected
                                </p>
                            )}

                            {connectionStatus === 'DISCONNECTED' && (
                                <p className="status-disconnected">
                                    <span className="status-dot disconnected-dot"></span>
                                    Disconnected
                                </p>
                            )}

                            {connectionStatus === 'NOT_CHECKED' && (
                                <p className="status-checking">
                                    Connection not checked
                                </p>
                            )}

                            <p className="last-refresh">
                                Last successful refresh:{' '}
                                {lastRefresh
                                    ? lastRefresh.toLocaleString()
                                    : 'Not refreshed yet'}
                            </p>

                            {aisSourceStatus && (
                                <>
                                    <p className="last-refresh">
                                        AIS source: {showValue(aisSourceStatus.source_name)} ({showValue(aisSourceStatus.data_provenance)}).
                                    </p>
                                    <p className="last-refresh">
                                        Declared AIS data envelope (UTC): {showValue(aisSourceStatus.time_start_utc)} to {showValue(aisSourceStatus.time_end_utc)}.
                                        {aisSourceStatus.bbox
                                            ? ` Latitude ${showValue(aisSourceStatus.bbox.min_latitude)}–${showValue(aisSourceStatus.bbox.max_latitude)}, longitude ${showValue(aisSourceStatus.bbox.min_longitude)}–${showValue(aisSourceStatus.bbox.max_longitude)}.`
                                            : ' Geographic envelope unavailable.'}
                                        {' '}This describes dataset availability, not guaranteed radio reception.
                                    </p>
                                </>
                            )}

                        </div>

                        <button
                            className="refresh-button"
                            onClick={() => refreshLiveData()}
                            disabled={loading}
                        >
                            {loading ? 'Loading...' : 'Refresh Live Data'}
                        </button>

                    </section>
                )}

                {/* Loading Message */}
                {dataMode === 'LIVE' && loading && (
                    <div className="connection-message">
                        Loading vessel detections from backend...
                    </div>
                )}

                {/* Error Message */}
                {dataMode === 'LIVE' && apiError && (

                    <div className="connection-error">

                        <strong>Unable to connect to backend</strong>

                        <p>{apiError}</p>

                        <p>
                            Check whether the backend server is running.
                        </p>

                        <button
                            className="refresh-button"
                            onClick={() => refreshLiveData()}
                            disabled={loading}
                        >
                            Retry Connection
                        </button>

                    </div>
                )}

                {/* Successful Connection */}
                {dataMode === 'LIVE' &&
                    connectionStatus === 'CONNECTED' &&
                    !loading && (

                        <div className="live-success">
                            Backend connected successfully.
                            Loaded {detections.length} filtered detections from {liveSummary?.total_detections ?? 0} stored records.
                        </div>
                    )}

                {/* Dashboard Summary */}
                {syntheticDemoActive && <SyntheticScenePreviews detections={liveDetections} />}
                <section
                    className="stats-container"
                    id="dashboard"
                >

                    <div className="stat-card">
                        <h3>Total Detections</h3>
                        <h2>{showValue(totalDetections)}</h2>
                    </div>

                    <div className="stat-card">
                        <h3>AIS Matched</h3>
                        <h2>{showValue(aisMatched)}</h2>
                    </div>

                    <div className="stat-card">
                        <h3>Unmatched Candidates</h3>
                        <h2>{showValue(unmatched)}</h2>
                    </div>

                    <div className="stat-card">
                        <h3>AIS Data Unavailable</h3>
                        <h2>{showValue(unavailable)}</h2>
                    </div>

                    <div className="stat-card">
                        <h3>Pending Human Review</h3>
                        <h2>{showValue(reviewRequired)}</h2>
                    </div>

                </section>

                {/* Filters */}
                <section className="filters-container">

                    <div className="filter-group">
                        <label htmlFor="provenance-filter">Scene Provenance</label>
                        <select id="provenance-filter" value={provenanceFilter} onChange={(e) => setProvenanceFilter(e.target.value)}>
                            <option value="ALL">All</option>
                            <option value="REAL">REAL</option>
                            <option value="SYNTHETIC">SYNTHETIC</option>
                            <option value="UNKNOWN">UNKNOWN</option>
                        </select>
                    </div>

                    <div className="filter-group">
                        <label htmlFor="polarization-filter">Polarization</label>
                        <select id="polarization-filter" value={polarizationFilter} onChange={(e) => setPolarizationFilter(e.target.value)}>
                            <option value="ALL">All</option><option value="VV">VV</option><option value="VH">VH</option>
                        </select>
                    </div>

                    <div className="filter-group">
                        <label htmlFor="coastal-filter">Coastal Classification</label>
                        <select id="coastal-filter" value={coastalFilter} onChange={(e) => setCoastalFilter(e.target.value)}>
                            <option value="ALL">All</option><option value="OPEN_WATER">Open water</option>
                            <option value="SHORELINE_ZONE">Shoreline zone</option><option value="LAND">Land</option>
                        </select>
                    </div>

                    <div className="filter-group">
                        <label htmlFor="review-state-filter">Human Review State</label>
                        <select id="review-state-filter" value={reviewStateFilter} onChange={(e) => setReviewStateFilter(e.target.value)}>
                            <option value="ALL">All</option><option value="PENDING_REVIEW">Pending review</option>
                        </select>
                    </div>

                    <div className="filter-group">
                        <label htmlFor="detector-filter">Detector</label>
                        <select id="detector-filter" value={detectorFilter} onChange={(e) => setDetectorFilter(e.target.value)}>
                            <option value="ALL">All</option>{[...new Set(detections.map((item) => item.detector).filter(Boolean))].sort().map((value) => <option key={value} value={value}>{value}</option>)}
                        </select>
                    </div>

                    <div className="filter-group">
                        <label htmlFor="scene-filter">Scene</label>
                        <select id="scene-filter" value={sceneFilter} onChange={(e) => setSceneFilter(e.target.value)}>
                            <option value="ALL">All</option>{[...new Set(detections.map((item) => item.scene_id).filter(Boolean))].sort().map((value) => <option key={value} value={value}>{value}</option>)}
                        </select>
                    </div>

                    <div className="filter-group">

                        <label htmlFor="ais-filter">
                            AIS Status
                        </label>

                        <select
                            id="ais-filter"
                            value={aisFilter}
                            onChange={(e) => {
                                const value = e.target.value;
                                setAisFilter(value);
                                if (dataMode === 'LIVE') {
                                    void refreshLiveData({
                                        ais_status: value === 'ALL' ? undefined : value
                                    });
                                }
                            }}
                        >
                            <option value="ALL">All</option>

                            <option value="AIS_MATCHED">
                                AIS Matched
                            </option>

                            <option value="UNMATCHED_CANDIDATE">
                                Unmatched Candidates
                            </option>

                            <option value="AIS_DATA_UNAVAILABLE">
                                AIS Data Unavailable
                            </option>
                        </select>

                    </div>

                    <div className="score-filter">

                        <label htmlFor="min-score">
                            Minimum Review-Priority Score
                        </label>

                        <input
                            id="min-score"
                            type="number"
                            min="0"
                            max="100"
                            value={minReviewScore}
                            onChange={(e) => {
                                const inputValue = e.target.value;

                                if (inputValue === '') {
                                    setMinReviewScore(0);
                                    return;
                                }

                                const value = Math.max(
                                    0,
                                    Math.min(100, Number(inputValue))
                                );

                                setMinReviewScore(value);
                            }}
                        />

                    </div>

                    <button
                        className="reset-filter-button"
                        onClick={resetFilters}
                    >
                        Reset Filters
                    </button>

                </section>

                {/* Filtered candidate export */}
                <section className="export-toolbar" aria-label="Candidate data export">
                    <div className="export-toolbar-copy">
                        <span className="export-eyebrow">ANALYST HAND-OFF</span>
                        <h2>Export filtered candidates</h2>
                        <p>
                            CSV includes all {filteredDetections.length} filtered records.
                            GeoJSON includes {validMapDetections.length} records with valid coordinates.
                            Exports retain AIS status and scene provenance.
                        </p>
                    </div>
                    <div className="export-actions">
                        <button
                            type="button"
                            className="export-action-button"
                            disabled={filteredDetections.length === 0}
                            onClick={() => downloadDetectionsCsv(filteredDetections, dataMode)}
                        >
                            Download CSV
                        </button>
                        <button
                            type="button"
                            className="export-action-button secondary"
                            disabled={validMapDetections.length === 0}
                            onClick={() => downloadDetectionsGeoJson(filteredDetections, dataMode)}
                        >
                            Download GeoJSON
                        </button>
                    </div>
                </section>

                {/* Vessel Map */}
                <section className="map-section" id="map">

                    <h2>{dataMode === 'LIVE' ? 'Maritime Candidate Map' : 'Vessel Detection Map'}</h2>

                    <div className={`map-container ${mapTileError ? 'map-container-offline' : ''}`}>

                        <MaritimeMap
                            detections={validMapDetections}
                            selectedDetection={selectedVessel}
                            onSelectDetection={selectDetection}
                            onTileStatusChange={setMapTileError}
                        />

                    </div>

                    {/* Map tile warning */}
                    {mapTileError && (
                        <p className="connection-error">
                            Basemap tiles are unavailable. The offline coordinate view keeps candidate markers visible,
                            but its grid is not a geographic basemap. Candidate coordinates remain available in the records.
                        </p>
                    )}

                    <p>
                        Showing {validMapDetections.length} of{' '}
                        {filteredDetections.length} filtered detections
                        with valid coordinates on the map.
                    </p>

                </section>

                {/* Detection Table */}
                <section
                    className="table-section"
                    id="detections"
                >

                    <h2>{dataMode === 'LIVE' ? 'Maritime Candidates' : 'Vessel Detections'}</h2>

                    <div className="table-wrapper">

                        <table>

                            <thead>
                                <tr>
                                    <th>Detection ID</th>
                                    <th>Polarization</th>
                                    <th>Coastal Class</th>
                                    <th>Acquisition Time</th>
                                    <th>Latitude</th>
                                    <th>Longitude</th>
                                    <th>Confidence</th>
                                    <th>AIS Status</th>
                                    <th>Review Priority</th>
                                    <th>Provenance</th>
                                </tr>
                            </thead>

                            <tbody>

                                {filteredDetections.map((vessel) => (

                                    <tr
                                        key={vessel.detection_id}
                                        onClick={() => {
                                            selectDetection(vessel);
                                        }}
                                        className={
                                            selectedVessel?.detection_id ===
                                            vessel.detection_id
                                                ? 'selected-row clickable-row'
                                                : 'clickable-row'
                                        }
                                    >

                                        <td>{showValue(vessel.detection_id)}</td>
                                        <td>{showValue(vessel.polarization)}</td>
                                        <td>{showValue(vessel.coastal_classification)}</td>

                                        <td>{formatTimestamp(vessel.acquisition_time_utc)}</td>

                                        <td>{showValue(vessel.latitude)}</td>

                                        <td>{showValue(vessel.longitude)}</td>

                                        <td>
                                            {vessel.confidence == null
                                                ? 'Not available'
                                                : `${(Number(vessel.confidence) * 100).toFixed(1)}%`}
                                        </td>

                                        <td>
                                            <span className={`ais-status ${vessel.ais_status || 'unknown'}`}>
                                                {getAisStatusLabel(vessel.ais_status)}
                                            </span>
                                        </td>

                                        <td>{showValue(vessel.candidate_review_priority_score ?? vessel.review_priority_score ?? vessel.risk_score)}</td>

                                        <td>{showValue(vessel.scene_data_provenance)}</td>

                                    </tr>

                                ))}

                                {/* Empty state */}
                                {filteredDetections.length === 0 && (
                                    <tr>
                                        <td
                                            colSpan="10"
                                            style={{
                                                textAlign: 'center',
                                                padding: '25px'
                                            }}
                                        >

                                            {loading ? (
                                                <p>
                                                    Loading vessel detections...
                                                </p>
                                            ) : detections.length === 0 ? (
                                                <p>
                                                    No vessel detections have been received.
                                                </p>
                                            ) : (
                                                <>
                                                    <p>
                                                        No detections match the selected filters.
                                                    </p>

                                                    <button
                                                        onClick={resetFilters}
                                                        className="reset-filter-button"
                                                    >
                                                        Clear Filters
                                                    </button>
                                                </>
                                            )}

                                        </td>
                                    </tr>
                                )}

                            </tbody>

                        </table>

                    </div>

                </section>

                {/* Vessel Details */}
                {selectedVessel && (

                    <section className="details-panel">

                        <div className="details-header">

                            <h2>Detection Details</h2>

                            <div className="details-actions">
                                <button
                                    className="case-brief-button"
                                    type="button"
                                    onClick={() => downloadCaseBrief(selectedVessel, dataMode)}
                                >
                                    Download Case Brief
                                </button>
                                <button onClick={() => setSelectedVessel(null)}>Close</button>
                            </div>

                        </div>

                        {detailError && <p className="connection-error">{detailError}</p>}

                        {selectedVessel.review_state === 'PENDING_REVIEW' && <p className="review-note"><strong>Unverified SAR candidate:</strong> pending analyst review. This record is not a confirmed vessel.</p>}

                        <h3>Detection Information</h3>

                        <div className="details-grid">

                            <p>
                                <strong>Detection ID:</strong>{' '}
                                {showValue(selectedVessel.detection_id)}
                            </p>

                            <p>
                                <strong>Scene ID:</strong>{' '}
                                {showValue(selectedVessel.scene_id)}
                            </p>

                            <p>
                                <strong>Acquisition Time:</strong>{' '}
                                {formatTimestamp(
                                    selectedVessel.acquisition_time_utc
                                )}
                            </p>

                            <p>
                                <strong>Latitude:</strong>{' '}
                                {showValue(selectedVessel.latitude)}
                            </p>

                            <p>
                                <strong>Longitude:</strong>{' '}
                                {showValue(selectedVessel.longitude)}
                            </p>

                            <p>
                                <strong>Detector:</strong>{' '}
                                {showValue(selectedVessel.detector)}
                            </p>

                            <p><strong>Polarization:</strong> {showValue(selectedVessel.polarization)}</p>
                            <p><strong>Land / shoreline class:</strong> {showValue(selectedVessel.coastal_classification)}</p>
                            <p><strong>Distance to coastline:</strong> {selectedVessel.shoreline_distance_m == null ? 'Not available' : `${selectedVessel.shoreline_distance_m} m`}</p>

                            <p>
                                <strong>Detector Version / Model:</strong>{' '}
                                {showValue(selectedVessel.detector_version)} / {showValue(selectedVessel.detector_model_name)}
                            </p>

                            <p>
                                <strong>Confidence:</strong>{' '}
                                {selectedVessel.confidence == null
                                    ? 'Not available'
                                    : `${(Number(selectedVessel.confidence) * 100).toFixed(1)}%`}
                            </p>

                            <p>
                                <strong>Estimated Length:</strong>{' '}
                                {showValue(selectedVessel.estimated_length_m)} m
                            </p>

                        </div>

                        <h3>AIS Information</h3>

                        <p className="ais-explanation">
                            <strong>Interpretation:</strong> {getAisStatusExplanation(selectedVessel.ais_status)}
                        </p>

                        <div className="details-grid">

                            <p>
                                <strong>AIS Status:</strong>{' '}
                                {getAisStatusLabel(selectedVessel.ais_status)}
                            </p>

                            <p>
                                <strong>AIS Source:</strong>{' '}
                                {showValue(selectedVessel.ais_source)}
                            </p>

                            <p>
                                <strong>AIS Provenance:</strong>{' '}
                                {showValue(selectedVessel.ais_data_provenance)}
                            </p>

                            <p>
                                <strong>AIS Match Explanation:</strong>{' '}
                                {showValue(selectedVessel.ais_status_reason)}
                            </p>

                            <p>
                                <strong>Nearest AIS MMSI:</strong>{' '}
                                {showValue(selectedVessel.nearest_ais_mmsi)}
                            </p>

                            <p>
                                <strong>Nearest AIS Distance:</strong>{' '}
                                {selectedVessel.nearest_ais_distance_km == null
                                    ? 'Not available'
                                    : `${selectedVessel.nearest_ais_distance_km} km`}
                            </p>

                            <p>
                                <strong>Nearest AIS Time:</strong>{' '}
                                {formatTimestamp(
                                    selectedVessel.nearest_ais_timestamp_utc
                                )}
                            </p>

                            <p>
                                <strong>Possible AIS Positions:</strong>{' '}
                                {showValue(selectedVessel.ais_candidate_count)}
                            </p>

                            {selectedVessel.ais_interpolation_applied && (
                                <p>
                                    AIS position interpolated; endpoint half-span metric: {showValue(selectedVessel.ais_interpolation_uncertainty_km)} km (not a confidence bound).
                                </p>
                            )}

                        </div>

                        <h3>Review Priority</h3>

                        <div className="details-grid">

                            <p>
                                <strong>{hasCandidateReviewScore ? 'Candidate Review-Priority Score:' : 'Review-Priority Score:'}</strong>{' '}
                                {showValue(selectedVessel.candidate_review_priority_score ?? selectedVessel.review_priority_score ?? selectedVessel.risk_score)}
                            </p>

                            <p><strong>Review state:</strong> {showValue(selectedVessel.review_state)}</p>
                            <p><strong>Review priority:</strong> {showValue(selectedVessel.candidate_review_priority ?? selectedVessel.review_label)}</p>

                            <p>
                                <strong>Review Label:</strong>{' '}
                                {showValue(selectedVessel.review_label)}
                            </p>

                        </div>

                        <div className="review-reasons">
                            <strong>Why this record is prioritised</strong>
                            {selectedReviewReasons.length ? (
                                <ul>
                                    {selectedReviewReasons.map((reason, index) => (
                                        <li key={`${selectedVessel.detection_id}-reason-${index}`}>{reason}</li>
                                    ))}
                                </ul>
                            ) : (
                                <p>No review explanation was supplied with this record.</p>
                            )}
                        </div>

                        <div className="score-breakdown">
                            <strong>Review-priority factor breakdown</strong>
                            {selectedReviewFactors.length ? selectedReviewFactors.map(([factor, value]) => {
                                const points = Number(value);
                                const maximum = Number(selectedReviewBreakdown?.max_points?.[factor]);
                                const percentage = Number.isFinite(points) && Number.isFinite(maximum) && maximum > 0
                                    ? Math.max(0, Math.min(100, (points / maximum) * 100))
                                    : null;
                                const label = factor.replace(/_/g, ' ').replace(/\b\w/g, (letter) => letter.toUpperCase());
                                return (
                                    <div className="score-breakdown-row" key={factor}>
                                        <div className="score-breakdown-label">
                                            <span>{label}</span>
                                            <strong>{Number.isFinite(points) ? points.toFixed(2).replace(/\.00$/, '') : showValue(value)}{maximum > 0 ? ` / ${maximum}` : ''}</strong>
                                        </div>
                                        {percentage !== null && (
                                            <div className="score-breakdown-track">
                                                <span style={{ width: `${percentage}%` }} />
                                            </div>
                                        )}
                                    </div>
                                );
                            }) : (
                                <p>Factor-level explanation is not available for this record.</p>
                            )}
                        </div>

                        <p className="review-note">
                            Review score is only a prioritisation aid.
                            It does not prove illegal activity.
                            Human review is required.
                        </p>

                        <h3>Satellite Evidence</h3>

                        {selectedVessel.evidence_url && !evidenceError ? (

                            <img
                                src={selectedVessel.evidence_url}
                                alt="Candidate evidence preview"
                                className="evidence-image"
                                onError={() => setEvidenceError('Evidence image could not be loaded.')}
                            />

                        ) : (

                            <p>{evidenceError || (selectedVessel.evidence_id ? 'Evidence metadata is available, but image access is unavailable.' : 'Evidence crop unavailable.')}</p>

                        )}

                        {selectedVessel.evidence_caption && (
                            <p className="evidence-caption">{selectedVessel.evidence_caption}</p>
                        )}

                        <p>
                            <strong>Evidence ID:</strong>{' '}
                            {showValue(selectedVessel.evidence_id)}
                        </p>

                    </section>

                )}

                {/* Reports Section */}
                <section className="table-section" id="reports">

                    <h2>Detection Reports</h2>

                    <p>
                        Overview of the vessel detection records currently loaded.

                        {dataMode === 'DEMO'
                            ? ' These are synthetic demo records, not real observations.'
                            : ' These values are calculated from the detections returned by the backend.'}
                    </p>

                    <div className="stats-container reports-grid">

                        <div className="stat-card">
                            <h3>Total Detections</h3>
                            <h2>{totalDetections}</h2>
                        </div>

                        <div className="stat-card">
                            <h3>AIS Matched</h3>
                            <h2>{aisMatched}</h2>
                        </div>

                        <div className="stat-card">
                            <h3>Unmatched Candidates</h3>
                            <h2>{unmatched}</h2>
                        </div>

                        <div className="stat-card">
                            <h3>AIS Data Unavailable</h3>
                            <h2>{unavailable}</h2>
                        </div>

                        <div className="stat-card">
                            <h3>Average Confidence</h3>

                            <h2>
                                {averageConfidence === null
                                    ? 'Not available'
                                    : `${(averageConfidence * 100).toFixed(1)}%`}
                            </h2>
                        </div>

                        <div className="stat-card">
                            <h3>Average Review-Priority Score</h3>

                            <h2>
                                {averageReviewScore === null
                                    ? 'Not available'
                                    : averageReviewScore.toFixed(1)}
                            </h2>
                        </div>

                    </div>

                    <p className="review-note">
                        Review scores are prioritisation aids, not proof of illegal
                        activity. Human review is required.
                    </p>


                {/* Open extension architecture */}
                <section className="table-section" id="extensions">
                    <h2>Open Extension Architecture</h2>
                    <p>
                        GarudaNetra is organised around replaceable interfaces so contributors can extend one workstream
                        without rewriting the whole platform. Interface availability does not mean an external provider
                        is already connected.
                    </p>

                    <div className="stats-container extension-grid">
                        <div className="stat-card extension-card">
                            <h3>Satellite Providers</h3>
                            <h2>Provider Contract</h2>
                            <p>Standardises source identity, acquisition time, metadata and scene footprint for new satellite inputs.</p>
                        </div>
                        <div className="stat-card extension-card">
                            <h3>Preprocessors</h3>
                            <h2>Processor Contract</h2>
                            <p>Defines a common output for georeferenced rasters and processing metadata, including SNAP-based workflows.</p>
                        </div>
                        <div className="stat-card extension-card">
                            <h3>Detection Engines</h3>
                            <h2>CFAR + Plugin API</h2>
                            <p>CFAR candidate generation is implemented. Detector plugins use a shared contract; the example peak detector is synthetic only.</p>
                        </div>
                        <div className="stat-card extension-card">
                            <h3>AIS Providers</h3>
                            <h2>CSV + Matcher</h2>
                            <p>CSV ingestion, declared-coverage checks and spatiotemporal matching are implemented. No live AIS provider is configured.</p>
                        </div>
                        <div className="stat-card extension-card">
                            <h3>Review Strategies</h3>
                            <h2>Explainable Heuristic</h2>
                            <p>The backend owns review-priority scoring and records its factors. Scores are prioritisation aids, not legality predictions.</p>
                        </div>
                    </div>

                    <p className="review-note">
                        The contracts are implemented and documented; external plugins still need to be developed, reviewed,
                        installed and tested. Python plugins execute with application permissions and are not sandboxed.
                    </p>
                </section>

                </section>

            </main>

        </div>
    );
}

export default App;
