"""
WildSquare EII Microservice
Serves Ecosystem Integrity Index data from The Landbanking Group via Google Earth Engine.
"""

import os
import json
import hashlib
import time
from typing import Optional
from functools import lru_cache

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
import ee

# ─── App setup ───────────────────────────────────────────────────────────────
app = FastAPI(
    title="WildSquare EII Service",
    description="Ecosystem Integrity Index from The Landbanking Group via GEE",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    allow_headers=["*"],
)

# ─── GEE initialization ───────────────────────────────────────────────────────
_gee_initialized = False

def init_gee():
    global _gee_initialized
    if _gee_initialized:
        return

    # Try service account credentials from environment variable first
    gee_creds_json = os.environ.get("GEE_SERVICE_ACCOUNT_JSON")
    gee_project = os.environ.get("GEE_PROJECT_ID", "gee-wildsquare")

    if gee_creds_json:
        # Try JSON first, then base64-encoded JSON (Render mangles \n in env vars)
        try:
            creds_dict = json.loads(gee_creds_json)
        except json.JSONDecodeError:
            import base64
            creds_dict = json.loads(base64.b64decode(gee_creds_json))
        # Write to temp file (ee requires a file path)
        import tempfile
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            json.dump(creds_dict, f)
            creds_path = f.name
        service_account = creds_dict["client_email"]
    else:
        # Fallback to local file for development
        creds_path = "/home/ubuntu/gee_credentials.json"
        with open(creds_path) as f:
            creds_dict = json.load(f)
        service_account = creds_dict["client_email"]

    credentials = ee.ServiceAccountCredentials(service_account, creds_path)
    ee.Initialize(credentials=credentials, project=gee_project)
    _gee_initialized = True
    print(f"GEE initialized with project: {gee_project}")


# ─── Simple in-memory cache ───────────────────────────────────────────────────
_cache: dict = {}
CACHE_TTL = 60 * 60 * 24 * 7  # 7 days


def cache_key(lat: float, lng: float, polygon: Optional[str]) -> str:
    key = f"{round(lat, 4)}_{round(lng, 4)}_{polygon or ''}"
    return hashlib.md5(key.encode()).hexdigest()


def get_cached(key: str):
    entry = _cache.get(key)
    if entry and (time.time() - entry["ts"]) < CACHE_TTL:
        return entry["data"]
    return None


def set_cached(key: str, data: dict):
    _cache[key] = {"data": data, "ts": time.time()}


# ─── EII computation ─────────────────────────────────────────────────────────
def compute_eii(lat: float, lng: float, polygon_geojson: Optional[str] = None) -> dict:
    """Compute EII stats for a point or polygon using the eii package."""
    init_gee()

    from eii.client import get_stats

    if polygon_geojson:
        # Use provided polygon
        geojson = json.loads(polygon_geojson)
        if geojson.get("type") == "FeatureCollection":
            coords = geojson["features"][0]["geometry"]["coordinates"]
            geom_type = geojson["features"][0]["geometry"]["type"]
        elif geojson.get("type") == "Feature":
            coords = geojson["geometry"]["coordinates"]
            geom_type = geojson["geometry"]["type"]
        else:
            coords = geojson["coordinates"]
            geom_type = geojson["type"]

        if geom_type == "Polygon":
            geometry = ee.Geometry.Polygon(coords)
        elif geom_type == "MultiPolygon":
            geometry = ee.Geometry.MultiPolygon(coords)
        else:
            # Fallback to buffer around centroid
            geometry = ee.Geometry.Point([lng, lat]).buffer(3000)
    else:
        # Buffer 3km around point
        geometry = ee.Geometry.Point([lng, lat]).buffer(3000)

    stats = get_stats(geometry, stats=["mean", "min", "max"], include_components=True)

    values = stats.get("values", {})
    eii_vals = values.get("eii", {})
    functional = values.get("functional_integrity", {})
    structural = values.get("structural_integrity", {})
    compositional = values.get("compositional_integrity", {})

    # Convert 0-1 scale to 0-100
    def to_100(v):
        if v is None:
            return None
        return round(float(v) * 100, 1)

    eii_mean = to_100(eii_vals.get("mean"))

    # Quality label
    if eii_mean is None:
        quality = "Sin datos"
    elif eii_mean >= 75:
        quality = "Muy alta"
    elif eii_mean >= 55:
        quality = "Alta"
    elif eii_mean >= 35:
        quality = "Moderada"
    elif eii_mean >= 15:
        quality = "Baja"
    else:
        quality = "Muy baja"

    return {
        "eii": {
            "mean": eii_mean,
            "min": to_100(eii_vals.get("min")),
            "max": to_100(eii_vals.get("max")),
            "quality": quality,
        },
        "components": {
            "functional_integrity": {
                "mean": to_100(functional.get("mean")),
                "label": "Integridad Funcional (NPP)",
                "description": "Productividad primaria neta relativa al potencial natural del ecosistema"
            },
            "structural_integrity": {
                "mean": to_100(structural.get("mean")),
                "label": "Integridad Estructural",
                "description": "Área de hábitat central sin efecto de borde ni fragmentación"
            },
            "compositional_integrity": {
                "mean": to_100(compositional.get("mean")),
                "label": "Integridad Composicional (BII)",
                "description": "Biodiversity Intactness Index — integridad de la comunidad biótica"
            }
        },
        "sources": [
            {
                "name": "Ecosystem Integrity Index (EII) v1",
                "authors": "Leutner et al. (2026)",
                "url": "https://ecosystemintegrityindex.org",
                "license": "CC BY 4.0"
            },
            {
                "name": "Google Earth Engine",
                "url": "https://earthengine.google.com"
            }
        ],
        "resolution_m": 300,
        "geometry_type": stats.get("geometry_type", "unknown")
    }


# ─── Routes ───────────────────────────────────────────────────────────────────
@app.get("/health")
def health():
    return {"status": "ok", "service": "WildSquare EII Microservice"}


@app.get("/eii")
def get_eii(
    lat: float = Query(..., description="Latitude of territory centroid"),
    lng: float = Query(..., description="Longitude of territory centroid"),
    polygon: Optional[str] = Query(None, description="GeoJSON polygon string (optional)")
):
    """
    Get Ecosystem Integrity Index for a territory.
    Returns EII value (0-100) and its three components.
    Results are cached for 7 days.
    """
    key = cache_key(lat, lng, polygon)
    cached = get_cached(key)
    if cached:
        return {**cached, "cached": True}

    try:
        result = compute_eii(lat, lng, polygon)
        set_cached(key, result)
        return {**result, "cached": False}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"EII computation failed: {str(e)}")


@app.get("/eii/test")
def test_eii():
    """Test endpoint with a known location in Spain (Extremadura)."""
    return get_eii(lat=39.5, lng=-6.0)
