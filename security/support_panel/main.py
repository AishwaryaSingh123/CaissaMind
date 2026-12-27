"""Compatibility redirect to the authenticated in-app support page."""

from fastapi import FastAPI
from fastapi.responses import RedirectResponse

app = FastAPI(title="CaissaMinds Support Redirect", docs_url=None, redoc_url=None)


@app.get("/", include_in_schema=False)
async def support_root():
    return RedirectResponse("http://localhost:3000/support.html", status_code=307)
