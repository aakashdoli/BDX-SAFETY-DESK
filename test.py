import httpx
import json

BASE_URL = "http://localhost:8000"

def test_health():
    r = httpx.get(f"{BASE_URL}/")
    print("Health check:", r.json())

def test_structure_report():
    payload = {
        "raw_text": (
            "yeah the locking lug on the scoop of digger 171 looks really worn "
            "might fail"
        ),
        "language": "en",
    }
    r = httpx.post(f"{BASE_URL}/structure-report", json=payload, timeout=30)
    r.raise_for_status()
    print("\nStructured report:")
    print(json.dumps(r.json(), indent=2))

if __name__ == "__main__":
    test_health()
    test_structure_report()
