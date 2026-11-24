
// Production defaults to same-origin. Local development can set
// VITE_API_BASE_URL in frontend/.env.development to point at the local API.
const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/+$/, "");

const REQUEST_TIMEOUT = 10000;

// Custom API error
export class ApiError extends Error {
    constructor(message, status = 0, code = "API_ERROR") {
        super(message);
        this.name = "ApiError";
        this.status = status;
        this.code = code;
    }
}

// Common request function
const apiRequest = async (endpoint, options = {}) => {
    const controller = new AbortController();

    let timedOut = false;

    const timeoutId = setTimeout(() => {
        timedOut = true;
        controller.abort();
    }, REQUEST_TIMEOUT);

    const externalSignal = options.signal;

    const abortRequest = () => controller.abort();

    if (externalSignal) {
        if (externalSignal.aborted) {
            controller.abort();
        } else {
            externalSignal.addEventListener("abort", abortRequest, {
                once: true
            });
        }
    }

    try {
        const response = await fetch(`${API_BASE_URL}${endpoint}`, {
            ...options,
            signal: controller.signal,
            headers: {
                Accept: "application/json",
                ...options.headers
            }
        });

        const result = await response.json().catch(() => null);

        if (!response.ok) {
            const message =
                result?.error?.message ||
                `Server request failed (${response.status})`;

            const code =
                result?.error?.code || "HTTP_ERROR";

            throw new ApiError(
                message,
                response.status,
                code
            );
        }

        return result;

    } catch (error) {

        if (error instanceof ApiError) {
            throw error;
        }

        if (externalSignal?.aborted) {
            throw error;
        }

        if (timedOut) {
            throw new ApiError(
                "Request timed out. Please try again.",
                0,
                "TIMEOUT"
            );
        }

        throw new ApiError(
            "Unable to connect to the backend. Check whether the server is running.",
            0,
            "NETWORK_ERROR"
        );

    } finally {
        clearTimeout(timeoutId);

        if (externalSignal) {
            externalSignal.removeEventListener(
                "abort",
                abortRequest
            );
        }
    }
};

// 1. Backend health check
export const checkBackendHealth = async (options = {}) => {
    return await apiRequest(
        "/api/v1/health",
        options
    );
};

// 2. Get all detections with optional filters
export const getDetections = async (
    filters = {},
    options = {}
) => {
    const params = new URLSearchParams();

    if (filters.batch_id) {
        params.append("batch_id", filters.batch_id);
    }

    if (filters.ais_status) {
        params.append("ais_status", filters.ais_status);
    }

    for (const key of ["polarization", "coastal_classification", "review_state", "data_provenance"]) {
        if (filters[key]) params.append(key, filters[key]);
    }

    const minPriority = filters.min_review_priority_score ?? filters.min_risk;
    if (minPriority !== undefined && minPriority !== null && minPriority !== "") {
        params.append("min_review_priority_score", minPriority);
    }

    if (filters.limit) {
        params.append("limit", filters.limit);
    }

    const query = params.toString();

    const endpoint = query
        ? `/api/v1/detections?${query}`
        : "/api/v1/detections";

    const result = await apiRequest(endpoint, options);

    if (Array.isArray(result)) {
        return result;
    }

    if (Array.isArray(result?.detections)) {
        return result.detections;
    }

    throw new ApiError(
        "Unexpected detections response from backend.",
        0,
        "INVALID_RESPONSE"
    );
};

// 3. Get one detection by ID
export const getDetectionById = async (
    detectionId,
    options = {}
) => {
    if (!detectionId) {
        throw new ApiError(
            "Detection ID is required.",
            0,
            "INVALID_INPUT"
        );
    }

    return await apiRequest(
        `/api/v1/detections/${encodeURIComponent(detectionId)}`,
        options
    );
};

// 4. Get dashboard summary
export const getSummary = async (options = {}) => {
    return await apiRequest(
        "/api/v1/metrics/summary",
        options
    );
};

export const getAisStatus = async (options = {}) =>
    apiRequest("/api/v1/ais/status", options);

export const getEvidence = async (evidenceId, options = {}) => {
    if (!evidenceId) {
        throw new ApiError("Evidence ID is required.", 0, "INVALID_INPUT");
    }
    return apiRequest(`/api/v1/evidence/${encodeURIComponent(evidenceId)}`, options);
};

export const evidenceContentUrl = (path) => {
    if (!path) return null;
    return `${API_BASE_URL}${path.startsWith("/") ? path : `/${path}`}`;
};

export const syntheticScenePreviewUrl = (sceneId) =>
    sceneId
        ? `${API_BASE_URL}/api/v1/demo/scenes/${encodeURIComponent(sceneId)}/preview`
        : null;
