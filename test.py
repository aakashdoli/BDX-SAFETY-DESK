import httpx
import json

BASE_URL = "http://localhost:8000"

SAMPLE_REPORT = {
    "hazard": "Worn locking lug on digger scoop",
    "machine": "Digger 171",
    "location": "unspecified",
    "risk_type": "Quality",
    "severity": "High",
    "description": "The locking lug on the scoop of digger 171 appears severely worn and may fail during operation.",
    "recommended_action": "Take digger 171 out of service and inspect the locking lug immediately.",
    "missing_info": ["exact location of digger", "date first noticed"],
    "timestamp": "",
}


def test_health():
    r = httpx.get(f"{BASE_URL}/")
    print("Health check:", r.json())


RAW_TEXT = (
    "yeah the locking lug on the scoop of digger 171 looks really worn might fail"
)


def test_structure_report():
    cases = [
        ("en", "=== ENGLISH ==="),
        ("sv", "=== SWEDISH ==="),
        ("pl", "=== POLISH ==="),
    ]
    for lang, header in cases:
        print(f"\n{header}")
        r = httpx.post(
            f"{BASE_URL}/structure-report",
            json={"raw_text": RAW_TEXT, "language": lang},
            timeout=30,
        )
        if not r.is_success:
            print(f"FAILED — HTTP {r.status_code}")
            print("Error detail:", json.dumps(r.json(), indent=2))
            continue
        print(json.dumps(r.json(), indent=2))


def test_escalation():
    print("\n--- Submitting same hazard 3 times to test escalation ---")
    for i in range(1, 4):
        r = httpx.post(f"{BASE_URL}/submit-report", json=SAMPLE_REPORT)
        r.raise_for_status()
        data = r.json()
        print(f"\nSubmission #{i}: repeat_count={data['repeat_count']}  escalated={data['escalated']}")

    print("\n/reports (all stored):")
    r = httpx.get(f"{BASE_URL}/reports")
    print(json.dumps(r.json(), indent=2))

    print("\n/dashboard:")
    r = httpx.get(f"{BASE_URL}/dashboard")
    print(json.dumps(r.json(), indent=2))


if __name__ == "__main__":
    test_health()
    test_structure_report()
    test_escalation()
