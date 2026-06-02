import httpx
import json
import uuid
import sys

BASE_URL = "http://localhost:8000"

def print_header(title):
    print("\n" + "=" * 60)
    print(f" {title} ")
    print("=" * 60)

def is_swedish(text: str) -> bool:
    # Heuristics for Swedish detection
    swedish_chars = {'ä', 'å', 'ö', 'Ä', 'Å', 'Ö'}
    swedish_words = {
        "och", "på", "att", "med", "för", "inte", "en", "ett", "av", "som", "har",
        "om", "eller", "men", "ska", "sliten", "broms", "bromsar", "lastbil", "last",
        "säkrad", "remmar", "mjuk", "grävmaskin", "skopa", "låsklack", "var", "inte", "känns"
    }
    if any(char in text for char in swedish_chars):
        return True
    words = set(text.lower().replace(".", " ").replace(",", " ").split())
    if swedish_words.intersection(words):
        return True
    return False

def run_tests():
    passed_count = 0
    total_checks = 7

    # 0. Clear reports to start fresh
    try:
        httpx.post(f"{BASE_URL}/clear", timeout=5)
    except Exception as e:
        print(f"Warning: Could not clear database: {e}")

    # --- Check 1: Health check ---
    print_header("1. Health check")
    try:
        r = httpx.get(f"{BASE_URL}/", timeout=5)
        status = r.json()
        if r.status_code == 200 and status == {"status": "ok"}:
            print("PASS: GET / returned {'status': 'ok'}")
            passed_count += 1
        else:
            print(f"FAIL: GET / returned status code {r.status_code}, response: {status}")
    except Exception as e:
        print(f"FAIL: Exception during health check: {e}")

    # --- Check 2: Report structuring (English) ---
    print_header("2. Report structuring (English)")
    eng_report = None
    try:
        raw_text = "the brake on truck 44 feels soft and the load wasn't strapped properly"
        r = httpx.post(
            f"{BASE_URL}/structure-report",
            json={"raw_text": raw_text, "language": "en"},
            timeout=30
        )
        if r.status_code == 200:
            eng_report = r.json()
            required_fields = ["hazard", "machine", "risk_type", "severity", "description", "recommended_action", "missing_info", "timestamp"]
            missing_fields = []
            empty_fields = []
            for field in required_fields:
                if field not in eng_report:
                    missing_fields.append(field)
                else:
                    val = eng_report[field]
                    if val is None or val == "" or (isinstance(val, list) and len(val) == 0):
                        empty_fields.append(field)
            
            if not missing_fields and not empty_fields:
                print("PASS: All required fields are present and filled.")
                passed_count += 1
            else:
                print(f"FAIL: Missing fields: {missing_fields}, Empty fields: {empty_fields}")
            
            print("\nActual Structured Report (English):")
            print(json.dumps(eng_report, indent=2))
        else:
            print(f"FAIL: POST /structure-report returned status code {r.status_code}")
            if r.status_code == 502:
                print("Error detail:", json.dumps(r.json(), indent=2))
    except Exception as e:
        print(f"FAIL: Exception during report structuring (English): {e}")

    # --- Check 3: Report structuring (Swedish) ---
    print_header("3. Report structuring (Swedish)")
    sv_report = None
    try:
        raw_text = "the brake on truck 44 feels soft and the load wasn't strapped properly"
        r = httpx.post(
            f"{BASE_URL}/structure-report",
            json={"raw_text": raw_text, "language": "sv"},
            timeout=30
        )
        if r.status_code == 200:
            sv_report = r.json()
            
            hazard_sv = is_swedish(sv_report.get("hazard", ""))
            desc_sv = is_swedish(sv_report.get("description", ""))
            action_sv = is_swedish(sv_report.get("recommended_action", ""))
            
            risk_types = ["Quality", "Work environment", "Environment", "Traffic safety"]
            severities = ["Low", "Medium", "High"]
            
            risk_type_ok = sv_report.get("risk_type") in risk_types
            severity_ok = sv_report.get("severity") in severities
            
            # Check difference from English report if Check 2 succeeded
            diff_from_eng = True
            if eng_report:
                if sv_report.get("hazard") == eng_report.get("hazard") or \
                   sv_report.get("description") == eng_report.get("description") or \
                   sv_report.get("recommended_action") == eng_report.get("recommended_action"):
                    diff_from_eng = False

            if hazard_sv and desc_sv and action_sv and risk_type_ok and severity_ok and diff_from_eng:
                print("PASS: Hazard, description, and recommended action are in Swedish.")
                print("      Risk type and severity remain as English category labels.")
                passed_count += 1
            else:
                print("FAIL: Swedish validation failed.")
                print(f"  - Hazard is Swedish: {hazard_sv} ('{sv_report.get('hazard')}')")
                print(f"  - Description is Swedish: {desc_sv} ('{sv_report.get('description')}')")
                print(f"  - Recommended Action is Swedish: {action_sv} ('{sv_report.get('recommended_action')}')")
                print(f"  - Risk type is valid English label: {risk_type_ok} ('{sv_report.get('risk_type')}')")
                print(f"  - Severity is valid English label: {severity_ok} ('{sv_report.get('severity')}')")
                print(f"  - Different from English: {diff_from_eng}")
            
            print("\nActual Structured Report (Swedish):")
            print(json.dumps(sv_report, indent=2))
        else:
            print(f"FAIL: POST /structure-report returned status code {r.status_code}")
            if r.status_code == 502:
                print("Error detail:", json.dumps(r.json(), indent=2))
    except Exception as e:
        print(f"FAIL: Exception during report structuring (Swedish): {e}")

    # --- Check 4: Missing-info detection ---
    print_header("4. Missing-info detection")
    try:
        # Vague report that lacks machine details, exact location, date etc.
        vague_text = "something is leaking on the site near a machine"
        r = httpx.post(
            f"{BASE_URL}/structure-report",
            json={"raw_text": vague_text, "language": "en"},
            timeout=30
        )
        if r.status_code == 200:
            report = r.json()
            missing_info = report.get("missing_info", [])
            if isinstance(missing_info, list) and len(missing_info) > 0:
                print(f"PASS: missing_info list is non-empty for vague report. Found: {missing_info}")
                passed_count += 1
            else:
                print(f"FAIL: missing_info list is empty or not a list: {missing_info}")
        else:
            print(f"FAIL: POST /structure-report returned status code {r.status_code}")
    except Exception as e:
        print(f"FAIL: Exception during missing-info detection: {e}")

    # --- Check 5: Escalation logic ---
    print_header("5. Escalation logic")
    try:
        unique_id = uuid.uuid4().hex[:8]
        unique_hazard = f"uniquefirehazard-{unique_id}"
        unique_machine = f"uniquemachine-{unique_id}"
        
        sample_report = {
            "hazard": unique_hazard,
            "machine": unique_machine,
            "location": "unspecified",
            "risk_type": "Quality",
            "severity": "High",
            "description": "A unique hazard generated for testing escalation.",
            "recommended_action": "Do something unique.",
            "missing_info": [],
            "timestamp": ""
        }
        
        results = []
        for i in range(1, 4):
            r = httpx.post(f"{BASE_URL}/submit-report", json=sample_report, timeout=5)
            if r.status_code == 200:
                res_data = r.json()
                results.append((res_data.get("repeat_count"), res_data.get("escalated")))
                print(f"Submission #{i}: repeat_count={res_data.get('repeat_count')}, escalated={res_data.get('escalated')}")
            else:
                print(f"Submission #{i} failed with status code {r.status_code}")
                
        if len(results) == 3 and \
           results[0] == (1, False) and \
           results[1] == (2, False) and \
           results[2] == (3, True):
            print("PASS: Escalation logic verified (repeat_count 1->2->3, escalated False->False->True).")
            passed_count += 1
        else:
            print(f"FAIL: Escalation sequence mismatch: {results}")
    except Exception as e:
        print(f"FAIL: Exception during escalation check: {e}")

    # --- Check 6: Different hazards don't cross-count ---
    print_header("6. Different hazards don't cross-count")
    try:
        report_truck = {
            "hazard": "truck 44 brakes",
            "machine": "truck 44",
            "location": "unspecified",
            "risk_type": "Traffic safety",
            "severity": "Medium",
            "description": "Truck 44 brakes feel soft.",
            "recommended_action": "Inspect truck 44 brakes.",
            "missing_info": [],
            "timestamp": ""
        }
        
        report_digger = {
            "hazard": "digger 12 hydraulic leak",
            "machine": "digger 12",
            "location": "unspecified",
            "risk_type": "Environment",
            "severity": "Medium",
            "description": "Digger 12 hydraulic leak detected.",
            "recommended_action": "Repair leak on digger 12.",
            "missing_info": [],
            "timestamp": ""
        }
        
        r_truck = httpx.post(f"{BASE_URL}/submit-report", json=report_truck, timeout=5)
        r_digger = httpx.post(f"{BASE_URL}/submit-report", json=report_digger, timeout=5)
        
        if r_truck.status_code == 200 and r_digger.status_code == 200:
            data_truck = r_truck.json()
            data_digger = r_digger.json()
            
            rc_truck = data_truck.get("repeat_count")
            rc_digger = data_digger.get("repeat_count")
            
            print(f"Submitted 'truck 44 brakes' -> repeat_count={rc_truck}, escalated={data_truck.get('escalated')}")
            print(f"Submitted 'digger 12 hydraulic leak' -> repeat_count={rc_digger}, escalated={data_digger.get('escalated')}")
            
            if rc_truck == 1 and rc_digger == 1:
                print("PASS: Different hazards did not cross-count (both repeat_counts are 1).")
                passed_count += 1
            else:
                print(f"FAIL: Expected repeat_counts of 1, got truck={rc_truck}, digger={rc_digger}")
        else:
            print(f"FAIL: Submissions returned status codes: truck={r_truck.status_code}, digger={r_digger.status_code}")
    except Exception as e:
        print(f"FAIL: Exception during cross-count check: {e}")

    # --- Check 7: Dashboard ---
    print_header("7. Dashboard")
    try:
        r = httpx.get(f"{BASE_URL}/dashboard", timeout=5)
        if r.status_code == 200:
            dash = r.json()
            
            # Verify numbers: 3 unique reports from Check 5 + 2 from Check 6 = 5 total reports.
            # 1 escalated report (the 3rd unique submission from Check 5).
            total_ok = dash.get("total_reports") == 5
            escalated_ok = dash.get("escalated_count") == 1
            
            if total_ok and escalated_ok:
                print("PASS: Dashboard reports count and escalated count match expected values.")
                passed_count += 1
            else:
                print(f"FAIL: Dashboard numbers mismatch. Expected: total=5, escalated=1. Got: total={dash.get('total_reports')}, escalated={dash.get('escalated_count')}")
                
            print("\nActual Dashboard Response:")
            print(json.dumps(dash, indent=2))
        else:
            print(f"FAIL: GET /dashboard returned status code {r.status_code}")
    except Exception as e:
        print(f"FAIL: Exception during dashboard check: {e}")

    # --- Summary ---
    print("\n" + "=" * 60)
    print(f" SUMMARY: {passed_count} / {total_checks} checks passed")
    print("=" * 60 + "\n")
    
    if passed_count == total_checks:
        sys.exit(0)
    else:
        sys.exit(1)

if __name__ == "__main__":
    run_tests()
