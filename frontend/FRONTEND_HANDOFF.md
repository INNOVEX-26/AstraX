# GARUDA NETRA – Frontend Handoff

## Project
Dark-Vessel Detection from Satellite Radar Imagery

## Team
Team AstraX – Person 3 (Frontend Developer)

## Technologies
- React.js
- Vite
- JavaScript
- CSS
- Leaflet
- React Leaflet

## Features
- Dashboard with detection statistics
- Interactive vessel map
- AIS status indicators
- Detection filtering
- Vessel details panel
- Demo and Live modes
- Synthetic demo detection records

## Setup

1. Install Node.js.
2. Open the frontend folder.
3. Run:

   npm install

4. Configure `.env`:

   VITE_API_BASE_URL=http://127.0.0.1:8000

5. Start the application:

   npm run dev

## Backend API
- GET /api/v1/health
- GET /api/v1/detections
- GET /api/v1/detections/{detection_id}
- GET /api/v1/metrics/summary

Backend integration depends on the availability of these endpoints.

## Important Notes
- Demo records are synthetic.
- AIS matching and risk scoring are handled by the backend.
- The frontend does not independently calculate AIS matching or risk scores.
- Human review is required before drawing conclusions about detections.