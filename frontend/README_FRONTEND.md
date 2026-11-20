
# GARUDA NETRA - Frontend Documentation

## Project
React dashboard for satellite-based maritime vessel detection.

## Technologies
- React.js
- Vite
- JavaScript
- React Leaflet
- Leaflet
- CSS

## Requirements
- Node.js
- npm
- FastAPI backend

## Installation
npm install

## Environment
Create a .env file:

VITE_API_BASE_URL=http://127.0.0.1:8000

## Start Frontend
npm run dev

Frontend URL: http://localhost:5173/

## Production Build
npm run build

## Features
- Dashboard
- Interactive vessel map
- AIS status filtering
- Review score filtering
- Vessel detection table
- Vessel details
- Demo and Live modes
- Backend connection status

## API Routes
- GET /api/v1/health
- GET /api/v1/detections
- GET /api/v1/detections/{detection_id}
- GET /api/v1/metrics/summary

## Limitations
Live mode depends on the backend implementing the agreed API routes.
Demo records are synthetic and are not real vessel observations.

## Team
AstraX - GARUDA NETRA
Person 3 - Frontend Developer
