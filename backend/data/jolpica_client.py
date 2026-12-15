"""Jolpica F1 client for schedules, race results, qualifying and standings."""
import logging
import os
import time
from typing import Any, Dict, List

import requests

logger = logging.getLogger(__name__)
_LAST_REQUEST = 0.0
JOLPICA_API_KEY = os.getenv("JOLPICA_API_KEY", "")
JOLPICA_BASE_URL = "https://api.jolpi.ca/ergast/f1"


class JolpicaClient:
    def __init__(self):
        self.api_key = JOLPICA_API_KEY
        self.base_url = JOLPICA_BASE_URL
        self.available = True
        self.last_raw_response: Dict[str, Any] | None = None

    def _get_headers(self) -> Dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}

    def _get_collection(self, path: str, collection: str) -> List[Dict[str, Any]] | None:
        global _LAST_REQUEST
        self.last_raw_response = None
        try:
            delay = 0.35 - (time.monotonic() - _LAST_REQUEST)
            if delay > 0:
                time.sleep(delay)
            response = None
            for attempt in range(5):
                _LAST_REQUEST = time.monotonic()
                response = requests.get(f"{self.base_url}/{path.strip('/')}/", headers=self._get_headers(),
                                        params={"limit": 100}, timeout=20)
                if response.status_code != 429:
                    break
                time.sleep(min(30.0, float(response.headers.get("Retry-After", 2 ** attempt))))
            response.raise_for_status()
            body = response.json()
            self.last_raw_response = body
            data = body.get("MRData", body.get("data", body)) if isinstance(body, dict) else {}
            race_table = data.get("RaceTable", {})
            if collection == "Races":
                return race_table.get("Races", [])
            if collection in {"Results", "QualifyingResults"}:
                races = race_table.get("Races", [])
                field = "Results" if collection == "Results" else "QualifyingResults"
                return races[0].get(field, []) if races else []
            if collection == "Drivers":
                return data.get("DriverTable", {}).get("Drivers", [])
            if collection == "DriverStandings":
                lists = data.get("StandingsTable", {}).get("StandingsLists", [])
                return lists[0].get("DriverStandings", []) if lists else []
            return None
        except Exception as exc:
            logger.error("Failed to fetch Jolpica %s: %s", path, exc)
            return []

    def get_calendar(self, season: int = 2025) -> List[Dict[str, Any]]:
        return self._get_collection(f"{season}/races", "Races")

    def get_drivers(self, season: int = 2025) -> List[Dict[str, Any]]:
        return self._get_collection(f"{season}/drivers", "Drivers")

    def get_qualifying_results(self, season: int, round_num: int) -> List[Dict[str, Any]]:
        return self._get_collection(f"{season}/{round_num}/qualifying", "QualifyingResults")

    def get_race_results(self, season: int, round_num: int) -> List[Dict[str, Any]]:
        return self._get_collection(f"{season}/{round_num}/results", "Results")

    def get_driver_standings(self, season: int = 2025) -> List[Dict[str, Any]]:
        return self._get_collection(f"{season}/driverstandings", "DriverStandings")


jolpica_client = JolpicaClient()
