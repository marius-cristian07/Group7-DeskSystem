"""Optional LAN liveness endpoint for the Pico, backed by the loopback API."""
from http.client import HTTPConnection, HTTPException
import json

from fastapi import FastAPI, HTTPException as HTTPError

from .config import BACKEND_PORT

app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)


@app.get("/api/health")
def health():
    connection = HTTPConnection("127.0.0.1", BACKEND_PORT, timeout=2)
    try:
        connection.request("GET", "/api/health")
        response = connection.getresponse()
        if response.status == 200 and json.loads(response.read(256)) == {"status": "ok"}:
            return {"status": "ok"}
    except (OSError, HTTPException, ValueError):
        pass
    finally:
        connection.close()
    raise HTTPError(503, "Local backend unavailable")
