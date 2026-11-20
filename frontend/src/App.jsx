
import { useState, useEffect } from 'react';

import {
    MapContainer,
    TileLayer,
    Marker,
    Popup,
    useMap
} from 'react-leaflet';

import L from 'leaflet';
import 'leaflet/dist/leaflet.css';

import demoDetections from './data/demoDetections';
import { getDetections } from './services/api';
import './App.css';

// Fix Leaflet marker icons
delete L.Icon.Default.prototype._getIconUrl;

L.Icon.Default.mergeOptions({
    iconRetinaUrl:
        'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/images/marker-icon-2x.png',
    iconUrl:
        'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/images/marker-icon.png',
    shadowUrl:
        'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/images/marker-shadow.png'
});

// Create coloured vessel markers
const createMarkerIcon = (status, selected = false) => {
    let color = '#eab308';

    if (status === 'AIS_MATCHED') {
        color = '#22c55e';
    } else if (status === 'UNMATCHED_CANDIDATE') {
        color = '#ef4444';
    }

    const size = selected ? 24 : 16;

    return L.divIcon({
        className: 'custom-marker',
        html: `
            <div style="
                background-color: ${color};
                width: ${size}px;
                height: ${size}px;
                border-radius: 50%;
                border: ${selected ? '4px solid white' : '2px solid white'};
                box-shadow: 0 0 ${selected ? '16px' : '8px'} ${color};
            "></div>
        `,
        iconSize: [size + 4, size + 4],
        iconAnchor: [(size + 4) / 2, (size + 4) / 2]
    });
};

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

// Map legend
function MapLegend() {
    return (
        <div className="map-legend-control">
            <div className="map-legend">
                <h4>Map Legend</h4>

                <div className="legend-item">
                    <span className="legend-dot matched"></span>
                    AIS Matched
                </div>

                <div className="legend-item">
                    <span className="legend-dot unmatched"></span>
                    Unmatched Candidate
                </div>

                <div className="legend-item">
                    <span className="legend-dot unavailable"></span>
                    AIS Data Unavailable
                </div>

                <div className="legend-item">
                    <span className="legend-dot selected"></span>
                    Selected Vessel
                </div>
            </div>
        </div>
    );
}

// Automatically fit map to vessel markers
function MapAutoFit({ detections }) {
    const map = useMap();

    useEffect(() => {
        if (detections.length === 0) {
            return;
        }

        const coordinates = detections.map((vessel) => [
            Number(vessel.latitude),
            Number(vessel.longitude)
        ]);

        const bounds = L.latLngBounds(coordinates);

        map.fitBounds(bounds, {
            padding: [50, 50],
            maxZoom: 10
        });
    }, [detections, map]);

    return null;
}

// Move map to selected vessel
function MapFocusOnSelection({ selectedVessel }) {
    const map = useMap();

    useEffect(() => {
        if (!selectedVessel) {
            return;
        }

        const latitude = Number(selectedVessel.latitude);
        const longitude = Number(selectedVessel.longitude);

        if (!isValidCoordinate(latitude, longitude)) {
            return;
        }

        map.flyTo(
            [latitude, longitude],
            11,
            { duration: 0.8 }
        );
    }, [selectedVessel, map]);

    return null;
}

function App() {

    // Demo or Live Mode
    const [dataMode, setDataMode] = useState('DEMO');

    // Live backend detections
    const [liveDetections, setLiveDetections] = useState([]);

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

    // Selected vessel
    const [selectedVessel, setSelectedVessel] = useState(null);

    // Active sidebar section
    const [activeSection, setActiveSection] = useState('dashboard');

    // Map tile error
    const [mapTileError, setMapTileError] = useState(false);

    // Fetch live detections
    const refreshLiveData = async () => {
        setLoading(true);
        setConnectionStatus('CHECKING');
        setApiError('');
        setSelectedVessel(null);

        try {
            const result = await getDetections();

            setLiveDetections(result);
            setConnectionStatus('CONNECTED');
            setLastRefresh(new Date());

        } catch (error) {
            setLiveDetections([]);
            setConnectionStatus('DISCONNECTED');
            setApiError(error.message);

        } finally {
            setLoading(false);
        }
    };

    // Switch between Demo and Live modes
    const handleModeChange = async (mode) => {
        setDataMode(mode);
        setSelectedVessel(null);

        if (mode === 'DEMO') {
            setLoading(false);
            setApiError('');
            setConnectionStatus('NOT_CHECKED');
            return;
        }

        await refreshLiveData();
    };

    // Sidebar navigation
    const handleNavigation = (section) => {
        setActiveSection(section);

        document.getElementById(section)?.scrollIntoView({
            behavior: 'smooth',
            block: 'start'
        });
    };

    // Select detections according to mode
    const detections =
        dataMode === 'DEMO'
            ? demoDetections
            : liveDetections;

    // Dashboard summary
    const totalDetections = detections.length;

    const aisMatched = detections.filter(
        vessel => vessel.ais_status === 'AIS_MATCHED'
    ).length;

    const unmatched = detections.filter(
        vessel => vessel.ais_status === 'UNMATCHED_CANDIDATE'
    ).length;

    const unavailable = detections.filter(
        vessel => vessel.ais_status === 'AIS_DATA_UNAVAILABLE'
    ).length;

    // Average confidence
    const confidenceValues = detections
        .filter(vessel =>
            vessel.confidence !== null &&
            vessel.confidence !== undefined &&
            vessel.confidence !== ''
        )
        .map(vessel => Number(vessel.confidence))
        .filter(value => Number.isFinite(value));

    const averageConfidence = confidenceValues.length
        ? confidenceValues.reduce((sum, value) => sum + value, 0) /
          confidenceValues.length
        : null;

    // Average review score
    const reviewScoreValues = detections
        .filter(vessel =>
            vessel.risk_score !== null &&
            vessel.risk_score !== undefined &&
            vessel.risk_score !== ''
        )
        .map(vessel => Number(vessel.risk_score))
        .filter(value => Number.isFinite(value));

    const averageReviewScore = reviewScoreValues.length
        ? reviewScoreValues.reduce((sum, value) => sum + value, 0) /
          reviewScoreValues.length
        : null;

    // Apply filters
    const filteredDetections = detections.filter((vessel) => {

        const matchesAIS =
            aisFilter === 'ALL' ||
            vessel.ais_status === aisFilter;

        const hasValidScore =
            vessel.risk_score !== null &&
            vessel.risk_score !== undefined &&
            vessel.risk_score !== '' &&
            Number.isFinite(Number(vessel.risk_score));

        const matchesScore =
            minReviewScore === 0 ||
            (
                hasValidScore &&
                Number(vessel.risk_score) >= minReviewScore
            );

        return matchesAIS && matchesScore;
    });

    // Valid map detections
    const validMapDetections = filteredDetections.filter(
        vessel =>
            isValidCoordinate(
                vessel.latitude,
                vessel.longitude
            )
    );

    // Reset filters
    const resetFilters = () => {
        setAisFilter('ALL');
        setMinReviewScore(0);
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
                        Vessel Map
                    </a>

                    <a
                        href="#detections"
                        className={activeSection === 'detections' ? 'active' : ''}
                        onClick={(e) => {
                            e.preventDefault();
                            handleNavigation('detections');
                        }}
                    >
                        Detections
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

                </nav>

            </aside>

            {/* Main Content */}
            <main className="main-content">

                {/* Header */}
                <header className="top-header">

                    <div>
                        <h1>Dark-Vessel Detection System</h1>

                        <p>
                            Satellite-based maritime monitoring dashboard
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
                    <div className="warning-banner">
                        SYNTHETIC DEMO DATA — NOT LIVE VESSEL TRACKING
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

                        </div>

                        <button
                            className="refresh-button"
                            onClick={refreshLiveData}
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
                            onClick={refreshLiveData}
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
                            Loaded {detections.length} detections.
                        </div>
                    )}

                {/* Dashboard Summary */}
                <section
                    className="stats-container"
                    id="dashboard"
                >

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

                </section>

                {/* Filters */}
                <section className="filters-container">

                    <div className="filter-group">

                        <label htmlFor="ais-filter">
                            AIS Status
                        </label>

                        <select
                            id="ais-filter"
                            value={aisFilter}
                            onChange={(e) => setAisFilter(e.target.value)}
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
                            Minimum Review Score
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

                {/* Vessel Map */}
                <section className="map-section" id="map">

                    <h2>Vessel Detection Map</h2>

                    <div className="map-container">

                        <MapContainer
                            center={[13.3, 80.5]}
                            zoom={8}
                            scrollWheelZoom={true}
                        >

                            <TileLayer
                                attribution="&copy; OpenStreetMap contributors"
                                url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                                eventHandlers={{
                                    tileerror: () => setMapTileError(true),
                                    tileload: () => setMapTileError(false)
                                }}
                            />

                            <MapAutoFit
                                detections={validMapDetections}
                            />

                            <MapFocusOnSelection
                                selectedVessel={selectedVessel}
                            />

                            {validMapDetections.map((vessel) => (

                                <Marker
                                    key={vessel.detection_id}
                                    position={[
                                        Number(vessel.latitude),
                                        Number(vessel.longitude)
                                    ]}
                                    icon={createMarkerIcon(
                                        vessel.ais_status,
                                        selectedVessel?.detection_id ===
                                            vessel.detection_id
                                    )}
                                    eventHandlers={{
                                        click: () => {
                                            setSelectedVessel(vessel);
                                        }
                                    }}
                                >

                                    <Popup>

                                        <strong>
                                            {vessel.detection_id}
                                        </strong>

                                        <br />

                                        AIS Status: {getAisStatusLabel(vessel.ais_status)}

                                        <br />

                                        Confidence: {showValue(vessel.confidence)}

                                        <br />

                                        Review Score: {showValue(vessel.risk_score)}

                                        <br />

                                        <button
                                            onClick={() => {
                                                setSelectedVessel(vessel);
                                            }}
                                        >
                                            View Details
                                        </button>

                                    </Popup>

                                </Marker>

                            ))}

                            <MapLegend />

                        </MapContainer>

                    </div>

                    {/* Map tile warning */}
                    {mapTileError && (
                        <p className="connection-error">
                            Map tiles could not be loaded. Check your internet
                            connection. Detection coordinates and the table
                            remain available.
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

                    <h2>Vessel Detections</h2>

                    <div className="table-wrapper">

                        <table>

                            <thead>
                                <tr>
                                    <th>Detection ID</th>
                                    <th>Latitude</th>
                                    <th>Longitude</th>
                                    <th>Confidence</th>
                                    <th>AIS Status</th>
                                    <th>Review Score</th>
                                </tr>
                            </thead>

                            <tbody>

                                {filteredDetections.map((vessel) => (

                                    <tr
                                        key={vessel.detection_id}
                                        onClick={() => {
                                            setSelectedVessel(vessel);
                                        }}
                                        className={
                                            selectedVessel?.detection_id ===
                                            vessel.detection_id
                                                ? 'selected-row clickable-row'
                                                : 'clickable-row'
                                        }
                                    >

                                        <td>{showValue(vessel.detection_id)}</td>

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

                                        <td>{showValue(vessel.risk_score)}</td>

                                    </tr>

                                ))}

                                {/* Empty state */}
                                {filteredDetections.length === 0 && (
                                    <tr>
                                        <td
                                            colSpan="6"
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

                            <h2>Vessel Details</h2>

                            <button
                                onClick={() => setSelectedVessel(null)}
                            >
                                Close
                            </button>

                        </div>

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

                        </div>

                        <h3>Review Priority</h3>

                        <div className="details-grid">

                            <p>
                                <strong>Review Score:</strong>{' '}
                                {showValue(selectedVessel.risk_score)}
                            </p>

                            <p>
                                <strong>Review Label:</strong>{' '}
                                {showValue(selectedVessel.review_label)}
                            </p>

                        </div>

                        <p>
                            <strong>Review Reasons:</strong>{' '}

                            {Array.isArray(selectedVessel.risk_reasons)
                                ? selectedVessel.risk_reasons.join(', ')
                                : showValue(selectedVessel.risk_reasons)}
                        </p>

                        <p className="review-note">
                            Review score is only a prioritisation aid.
                            It does not prove illegal activity.
                            Human review is required.
                        </p>

                        <h3>Satellite Evidence</h3>

                        {selectedVessel.evidence_url ? (

                            <img
                                src={selectedVessel.evidence_url}
                                alt="Satellite evidence crop"
                                className="evidence-image"
                            />

                        ) : (

                            <p>Evidence crop unavailable.</p>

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
                            <h3>Average Review Score</h3>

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

                </section>

            </main>

        </div>
    );
}

export default App;
