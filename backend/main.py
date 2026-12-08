"""
F1 Prediction Platform - Refactored Main
Simulation-first, ML-assisted architecture
"""
import os
from dotenv import load_dotenv

# Load environment variables with absolute path for robustness
env_path = os.path.join(os.path.dirname(__file__), '.env')
load_dotenv(dotenv_path=env_path)

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import logging
import api.races as races
import api.drivers as drivers
import api.constructors as constructors
import api.status as status
import api.user as user
import api.weather as weather
import api.baseline as baseline
import api.intelligence as intelligence
import api.live as live
import api.predictions as predictions

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize FastAPI app
app = FastAPI(
    title="F1 Race Intelligence API",
    description="Deterministic physics + Monte Carlo strategy simulation for Formula 1",
    version="2.0.0"
)

# CORS middleware
origins = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]

# Add production frontend URL from env
frontend_url = os.getenv("FRONTEND_URL")
if frontend_url:
    if "," in frontend_url:
        origins.extend([url.strip() for url in frontend_url.split(",") if url.strip()])
    else:
        origins.append(frontend_url)

# In development, we allow all for ease of use, but in production we are strict.
# NOTE: allow_credentials=True requires specific origins (not "*").
is_prod = os.getenv("ENV") == "production"

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins if (is_prod or os.getenv("STRICT_CORS")) else ["*"] if not os.getenv("ALLOW_CREDENTIALS", "True") == "True" else origins,
    allow_origin_regex=r"https://f1-predict-.*\.vercel\.app" if is_prod else None,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Overwrite allow_origins if credentials+all is requested (FastAPI/Starlette safety)
if not is_prod and not os.getenv("STRICT_CORS"):
    # If we want credentials AND wildcard, we actually have to be careful.
    # Starlette doesn't allow ["*"] with allow_credentials=True.
    # So we either set allow_credentials=False or use a different approach.
    pass

# Include routers
app.include_router(drivers.router, tags=["drivers"])
app.include_router(constructors.router, tags=["constructors"])
app.include_router(races.router, prefix="/api/races", tags=["races"])
app.include_router(status.router, prefix="/api", tags=["status"])
app.include_router(user.router, tags=["users"])
app.include_router(weather.router, prefix="/api", tags=["weather"])
app.include_router(baseline.router)
app.include_router(intelligence.router)
app.include_router(live.router)
app.include_router(predictions.router)

import api.live_telemetry as telemetry
import api.ws_race as ws_race
import api.compare as compare
import api.sc_hazard as sc_hazard
app.include_router(telemetry.router)
app.include_router(ws_race.router)
app.include_router(compare.router)
app.include_router(sc_hazard.router, prefix="/api")

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "version": "2.0.0",
        "architecture": "simulation-first"
    }

@app.on_event("startup")
async def startup_event():
    """Application startup"""
    logger.info("F1 Prediction API starting up...")
    logger.info("Architecture: Simulation-first, ML-assisted")

@app.on_event("shutdown")
async def shutdown_event():
    """Application shutdown"""
    logger.info("F1 Prediction API shutting down...")

if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)





