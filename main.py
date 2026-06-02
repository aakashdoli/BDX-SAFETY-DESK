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
MODEL = "google/gemini-flash-1.5"

SYSTEM_PROMPT_EN = """You are a workplace safety officer. A field worker has spoken a risk observation into their phone.
Your job is to extract and structure that rough, incomplete spoken text into a formal safety report.

Fill in what you can reasonably infer from context. For fields you cannot determine, use "unspecified".

Respond with ONLY a single valid JSON object — no markdown, no explanation, no extra text.

The JSON must have exactly these fields:
{
  "hazard": "<short title of the risk, max 10 words>",
  "machine": "<machine, vehicle, or part involved, or 'unspecified'>",
  "location": "<location or area, or 'unspecified'>",
  "risk_type": "<one of: Quality | Work environment | Environment | Traffic safety>",
  "severity": "<one of: Low | Medium | High>",
  "description": "<a clean, complete sentence describing the risk in English>",
  "recommended_action": "<a short suggested corrective action in English>",
  "missing_info": ["<list of important details the worker did NOT mention, e.g. exact location, machine ID, date of observation>"]
}

risk_type mapping:
- Quality (K): defects, equipment wear, product quality issues
- Work environment (A): ergonomic, chemical, physical, psychological risks to workers
- Environment (M): spills, emissions, environmental damage
- Traffic safety (T): vehicle, machinery, pedestrian traffic hazards

severity guidelines:
- High: imminent danger, likely to cause serious injury or major damage soon
- Medium: could cause injury or significant damage if not addressed
- Low: minor issue, unlikely to cause immediate harm"""

SYSTEM_PROMPT_SV = """Du är en arbetsmiljöansvarig. En fältarbetare har talat in en riskobservation i sin telefon.
Din uppgift är att extrahera och strukturera den grova, ofullständiga talade texten till en formell säkerhetsrapport.

Fyll i vad du rimligen kan härleda från sammanhanget. För fält du inte kan fastställa, använd "unspecified".

Svara ENDAST med ett enda giltigt JSON-objekt — ingen markdown, ingen förklaring, ingen extra text.

JSON-objektet måste ha exakt dessa fält:
{
  "hazard": "<kort titel på risken, max 10 ord>",
  "machine": "<maskin, fordon eller del som är involverad, eller 'unspecified'>",
  "location": "<plats eller område, eller 'unspecified'>",
  "risk_type": "<en av: Quality | Work environment | Environment | Traffic safety>",
  "severity": "<en av: Low | Medium | High>",
  "description": "<en ren, fullständig mening som beskriver risken på svenska>",
  "recommended_action": "<en kort föreslagen korrigerande åtgärd på svenska>",
  "missing_info": ["<lista med viktig information som arbetaren INTE nämnde, t.ex. exakt plats, maskin-ID, observationsdatum>"]
}

risk_type-mappning:
- Quality (K): defekter, slitage på utrustning, kvalitetsproblem
- Work environment (A): ergonomiska, kemiska, fysiska, psykologiska risker för arbetare
- Environment (M): spill, utsläpp, miljöskador
- Traffic safety (T): fordon, maskiner, trafikrisker för fotgängare

Allvarlighetsnivåer:
- High: omedelbar fara, troligt att orsaka allvarlig skada snart
- Medium: kan orsaka skada eller betydande skada om det inte åtgärdas
- Low: mindre problem, osannolikt att orsaka omedelbar skada"""


class ReportRequest(BaseModel):
    raw_text: str
    language: str = "en"


@app.get("/")
def health_check():
    return {"status": "ok"}


@app.post("/structure-report")
async def structure_report(request: ReportRequest):
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        raise HTTPException(status_code=500, detail="OPENROUTER_API_KEY not set")

    lang = request.language.lower().strip()
    system_prompt = SYSTEM_PROMPT_SV if lang == "sv" else SYSTEM_PROMPT_EN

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
