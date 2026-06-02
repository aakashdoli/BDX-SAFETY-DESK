import os
import json
import httpx
from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv

load_dotenv()

_api_key_check = os.environ.get("OPENROUTER_API_KEY", "")
print(f"[startup] OPENROUTER_API_KEY loaded: {len(_api_key_check)} chars")

app = FastAPI(title="BDX Safety Desk API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
MODEL = "google/gemini-2.5-flash"

_LANGUAGE_INSTRUCTION = {
    "en": (
        "Write the hazard, description, and recommended_action fields in English."
    ),
    "sv": (
        "Write the hazard, description, and recommended_action fields in Swedish. "
        "Keep risk_type and severity in English exactly as specified — they are fixed category labels."
    ),
}

_SYSTEM_PROMPT_TEMPLATE = """You are a workplace safety officer. A field worker has spoken a risk observation into their phone.
Your job is to extract and structure that rough, incomplete spoken text into a formal safety report.

LANGUAGE RULE: {language_instruction}

Fill in what you can reasonably infer from context. For fields you cannot determine, use "unspecified".

Respond with ONLY a single valid JSON object — no markdown, no explanation, no extra text.

The JSON must have exactly these fields:
{{
  "hazard": "<short title of the risk, max 10 words — in the required language>",
  "machine": "<machine, vehicle, or part involved, or 'unspecified'>",
  "location": "<location or area, or 'unspecified'>",
  "risk_type": "<MUST be one of exactly: Quality | Work environment | Environment | Traffic safety>",
  "severity": "<MUST be one of exactly: Low | Medium | High>",
  "description": "<a clean, complete sentence describing the risk — in the required language>",
  "recommended_action": "<a short suggested corrective action — in the required language>",
  "missing_info": ["<important details the worker did NOT mention, e.g. exact location, machine ID, date>"]
}}

risk_type mapping:
- Quality: defects, equipment wear, product quality issues
- Work environment: ergonomic, chemical, physical, psychological risks to workers
- Environment: spills, emissions, environmental damage
- Traffic safety: vehicle, machinery, pedestrian traffic hazards

severity guidelines:
- High: imminent danger, likely to cause serious injury or major damage soon
- Medium: could cause injury or significant damage if not addressed
- Low: minor issue, unlikely to cause immediate harm"""


def _build_system_prompt(lang: str) -> str:
    instruction = _LANGUAGE_INSTRUCTION.get(lang, _LANGUAGE_INSTRUCTION["en"])
    return _SYSTEM_PROMPT_TEMPLATE.format(language_instruction=instruction)


class ReportRequest(BaseModel):
    raw_text: str
    language: str = "en"


class StructuredReport(BaseModel):
    hazard: str
    machine: str = "unspecified"
    location: str = "unspecified"
    risk_type: str
    severity: str
    description: str
    recommended_action: str
    missing_info: list = []
    timestamp: str = ""
    media_url: str = ""
    media_type: str = "photo"




# In-memory store
_reports: list[dict] = []


def _keywords(text: str) -> set[str]:
    """Split text into lowercase words, stripping short noise words."""
    stop = {"a", "an", "the", "of", "in", "on", "at", "is", "or", "and", "to"}
    return {w for w in text.lower().split() if len(w) > 2 and w not in stop}


def _count_similar(report: dict) -> int:
    """Count stored reports that share a keyword with this report's hazard or machine."""
    probe = _keywords(report.get("hazard", "")) | _keywords(report.get("machine", ""))
    count = 0
    for r in _reports:
        existing = _keywords(r.get("hazard", "")) | _keywords(r.get("machine", ""))
        if probe & existing:
            count += 1
    return count


@app.get("/")
def health_check():
    return {"status": "ok"}


@app.post("/structure-report")
async def structure_report(request: ReportRequest):
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        raise HTTPException(status_code=500, detail="OPENROUTER_API_KEY not set")

    lang = request.language.lower().strip()
    system_prompt = _build_system_prompt(lang)

    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": request.raw_text},
        ],
        "temperature": 0.2,
    }

    async with httpx.AsyncClient(timeout=30) as client:
        try:
            response = await client.post(
                OPENROUTER_URL,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
        except httpx.RequestError as e:
            raise HTTPException(status_code=502, detail=f"Network error: {str(e)}")

    if response.status_code != 200:
        print(f"[openrouter] status={response.status_code} body={response.text}")
        raise HTTPException(
            status_code=502,
            detail={
                "openrouter_status": response.status_code,
                "openrouter_body": response.text,
            },
        )

    raw_content = response.json()["choices"][0]["message"]["content"].strip()

    # Strip markdown code fences if the model wraps the JSON
    if raw_content.startswith("```"):
        lines = raw_content.splitlines()
        raw_content = "\n".join(
            line for line in lines if not line.startswith("```")
        ).strip()

    try:
        report = json.loads(raw_content)
    except json.JSONDecodeError:
        raise HTTPException(
            status_code=502,
            detail=f"Model returned non-JSON response: {raw_content[:300]}",
        )

    required_fields = [
        "hazard", "machine", "location", "risk_type",
        "severity", "description", "recommended_action", "missing_info",
    ]
    for field in required_fields:
        if field not in report:
            report[field] = "unspecified" if field != "missing_info" else []

    report["timestamp"] = datetime.now(timezone.utc).isoformat()

    return report


@app.post("/submit-report")
def submit_report(report: StructuredReport):
    data = report.model_dump()
    if not data.get("timestamp"):
        data["timestamp"] = datetime.now(timezone.utc).isoformat()

    repeat_count = _count_similar(data) + 1  # +1 to include this new one
    data["repeat_count"] = repeat_count
    data["escalated"] = repeat_count >= 3

    _reports.append(data)
    return data


@app.get("/reports")
def get_reports():
    return _reports


@app.post("/clear")
def clear_reports():
    _reports.clear()
    return {"status": "cleared"}



@app.get("/dashboard")
def dashboard():
    total = len(_reports)
    escalated = sum(1 for r in _reports if r.get("escalated"))

    hazard_counts: dict[str, int] = {}
    for r in _reports:
        h = r.get("hazard", "unspecified")
        hazard_counts[h] = hazard_counts.get(h, 0) + 1

    top_hazards = sorted(hazard_counts.items(), key=lambda x: x[1], reverse=True)[:3]

    return {
        "total_reports": total,
        "escalated_count": escalated,
        "top_hazards": [{"hazard": h, "count": c} for h, c in top_hazards],
    }
