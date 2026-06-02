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
    total_checks = 9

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
            
            # Check difference from English report if Check 2 succeeded
            diff_from_eng = True
            if eng_report:
                if sv_report.get("hazard") == eng_report.get("hazard") or \
                   sv_report.get("description") == eng_report.get("description") or \
                   sv_report.get("recommended_action") == eng_report.get("recommended_action"):
                    diff_from_eng = False

            if hazard_sv and desc_sv and action_sv and diff_from_eng:
                print("PASS: Hazard, description, and recommended action are in Swedish.")
                passed_count += 1
            else:
                print("FAIL: Swedish translation validation failed.")
                print(f"  - Hazard is Swedish: {hazard_sv} ('{sv_report.get('hazard')}')")
                print(f"  - Description is Swedish: {desc_sv} ('{sv_report.get('description')}')")
                print(f"  - Recommended Action is Swedish: {action_sv} ('{sv_report.get('recommended_action')}')")
                print(f"  - Different from English: {diff_from_eng}")
            
            print("\nActual Structured Report (Swedish):")
            print(json.dumps(sv_report, indent=2))
        else:
            print(f"FAIL: POST /structure-report returned status code {r.status_code}")
            if r.status_code == 502:
                print("Error detail:", json.dumps(r.json(), indent=2))
    except Exception as e:
        print(f"FAIL: Exception during report structuring (Swedish): {e}")

    # --- Check 4: BDX risk categories ---
    print_header("4. BDX risk categories")
    try:
        risk_types = {"Quality", "Work environment", "Environment", "Traffic safety"}
        eng_risk = eng_report.get("risk_type") if eng_report else None
        sv_risk = sv_report.get("risk_type") if sv_report else None
        
        eng_ok = eng_risk in risk_types
        sv_ok = sv_risk in risk_types
        
        if eng_ok and sv_ok:
            print(f"PASS: risk_type in both reports is a valid BDX category.")
            print(f"      English report risk_type: '{eng_risk}'")
            print(f"      Swedish report risk_type: '{sv_risk}'")
            passed_count += 1
        else:
            print("FAIL: risk_type is not one of the expected BDX categories.")
            print(f"  - English report risk_type: '{eng_risk}' (Valid: {eng_ok})")
            print(f"  - Swedish report risk_type: '{sv_risk}' (Valid: {sv_ok})")
    except Exception as e:
        print(f"FAIL: Exception during BDX risk categories check: {e}")

    # --- Check 5: Missing-info detection ---
    print_header("5. Missing-info detection")
    try:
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
        print(f"FAIL: Exception during missing-info check: {e}")

    # --- Check 6: Media field ---
    print_header("6. Media field")
    try:
        unique_id_media = uuid.uuid4().hex[:8]
        
        report_with_media = {
            "hazard": f"media-hazard-{unique_id_media}",
            "machine": "Generator 7",
            "location": "unspecified",
            "risk_type": "Quality",
            "severity": "Medium",
            "description": "Loose wiring on generator.",
            "recommended_action": "Fix wiring.",
            "missing_info": [],
            "timestamp": "",
            "media_url": "https://example.com/generator.jpg",
            "media_type": "photo"
        }
        
        report_without_media = {
            "hazard": f"no-media-hazard-{unique_id_media}",
            "machine": "Generator 8",
            "location": "unspecified",
            "risk_type": "Quality",
            "severity": "Medium",
            "description": "Loose screw on generator.",
            "recommended_action": "Fix screw.",
            "missing_info": [],
            "timestamp": ""
        }
        
        # Submit with media
        r_with = httpx.post(f"{BASE_URL}/submit-report", json=report_with_media, timeout=5)
        # Submit without media
        r_without = httpx.post(f"{BASE_URL}/submit-report", json=report_without_media, timeout=5)
        
        if r_with.status_code == 200 and r_without.status_code == 200:
            res_with = r_with.json()
            res_without = r_without.json()
            
            with_url_ok = res_with.get("media_url") == "https://example.com/generator.jpg"
            with_type_ok = res_with.get("media_type") == "photo"
            
            without_url_ok = res_without.get("media_url") == ""
            without_type_ok = res_without.get("media_type") == "photo"
            
            # Fetch /reports to confirm storage
            r_all = httpx.get(f"{BASE_URL}/reports", timeout=5)
            all_reports = r_all.json()
            
            # Find the submitted reports in store
            stored_with = next((rep for rep in all_reports if rep.get("hazard") == f"media-hazard-{unique_id_media}"), None)
            stored_without = next((rep for rep in all_reports if rep.get("hazard") == f"no-media-hazard-{unique_id_media}"), None)
            
            stored_with_ok = stored_with is not None and \
                             stored_with.get("media_url") == "https://example.com/generator.jpg" and \
                             stored_with.get("media_type") == "photo"
                             
            stored_without_ok = stored_without is not None and \
                                stored_without.get("media_url") == "" and \
                                stored_without.get("media_type") == "photo"
                                
            if with_url_ok and with_type_ok and without_url_ok and without_type_ok and stored_with_ok and stored_without_ok:
                print("PASS: media_url and media_type correctly stored, returned, and defaulted.")
                passed_count += 1
            else:
                print("FAIL: Media fields verification failed.")
                print(f"  - Submitted with media: url={res_with.get('media_url')}, type={res_with.get('media_type')}")
                print(f"  - Submitted without media: url={res_without.get('media_url')}, type={res_without.get('media_type')}")
                print(f"  - Stored with media ok: {stored_with_ok}")
                print(f"  - Stored without media ok: {stored_without_ok}")
        else:
            print(f"FAIL: Submissions returned status codes: with={r_with.status_code}, without={r_without.status_code}")
    except Exception as e:
        print(f"FAIL: Exception during media field check: {e}")

    # --- Check 7: Escalation logic ---
    print_header("7. Escalation logic")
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

    # --- Check 8: Different hazards don't cross-count ---
    print_header("8. Different hazards don't cross-count")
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

    # --- Check 9: Dashboard ---
    print_header("9. Dashboard")
    try:
        r = httpx.get(f"{BASE_URL}/dashboard", timeout=5)
        if r.status_code == 200:
            dash = r.json()
            
            # Verify numbers: 2 from Check 6 + 3 from Check 7 + 2 from Check 8 = 7 total reports.
            # 1 escalated report (the 3rd submission from Check 7).
            total_ok = dash.get("total_reports") == 7
            escalated_ok = dash.get("escalated_count") == 1
            
            if total_ok and escalated_ok:
                print("PASS: Dashboard reports count and escalated count match expected values.")
                passed_count += 1
            else:
                print(f"FAIL: Dashboard numbers mismatch. Expected: total=7, escalated=1. Got: total={dash.get('total_reports')}, escalated={dash.get('escalated_count')}")
                
            print("\nActual Dashboard Response:")
            print(json.dumps(dash, indent=2))
        else:
            print(f"FAIL: GET /dashboard returned status code {r.status_code}")
    except Exception as e:
        print(f"FAIL: Exception during dashboard check: {e}")

    # --- Summary ---
    print("\n" + "=" * 60)
    print(f" SUMMARY: {passed_count} / {total_checks} checks passed")
    print("=" * 60)
    print(f"{passed_count} / {total_checks} checks passed\n")
    
    if passed_count == total_checks:
        sys.exit(0)
    else:
        sys.exit(1)

if __name__ == "__main__":
    run_tests()
