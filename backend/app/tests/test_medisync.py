"""Comprehensive automated test suite for MediSync AI."""
from datetime import date, timedelta

from app.forecasting.engine import compute_forecast_series
from app.models import (
    Facility,
    InventoryBatch,
    Medicine,
    RedistributionRecommendation,
    StockoutPrediction,
)
from app.tests.conftest import auth_header


# ---------------------------------------------------------------------------
# 1. Authentication & Role-Based Access Control
# ---------------------------------------------------------------------------

def test_auth_valid_invalid_and_unauthorized(client):
    # Unauthorized access blocked
    assert client.get("/api/facilities").status_code == 401

    # Invalid login blocked
    bad = client.post("/api/auth/login", json={"username": "superadmin", "password": "WrongPassword1"})
    assert bad.status_code == 401

    # Valid login succeeds with role & token
    ok = client.post("/api/auth/login", json={"username": "superadmin", "password": "SuperAdmin@123"})
    assert ok.status_code == 200
    body = ok.json()
    assert body["user"]["role"]["name"] == "super_admin"
    assert body["access_token"]


def test_role_permissions_enforced_on_backend(client):
    viewer_hdr = auth_header(client, "viewer", "Viewer@123")
    pharma_hdr = auth_header(client, "pharmacist", "Pharma@123")
    supply_hdr = auth_header(client, "supplychain", "Supply@123")
    admin_hdr = auth_header(client, "superadmin", "SuperAdmin@123")

    # Viewer can read dashboard & predictions
    assert client.get("/api/analytics/dashboard", headers=viewer_hdr).status_code == 200
    assert client.get("/api/predictions/stockouts", headers=viewer_hdr).status_code == 200

    # Viewer cannot modify inventory, settings, or approve transfers
    assert client.post(
        "/api/inventory/consume",
        headers=viewer_hdr,
        json={"facility_id": 1, "medicine_id": 1, "quantity": 1},
    ).status_code == 403
    assert client.put("/api/settings/stockout_critical_days", headers=viewer_hdr, json={"value": "4"}).status_code == 403

    # Pharmacist assigned to Facility A cannot consume stock at Facility B (id=2)
    fac_b = client.get("/api/facilities", headers=pharma_hdr).json()["items"][1]
    assert fac_b["code"] == "FAC-B"
    res_other = client.post(
        "/api/inventory/consume",
        headers=pharma_hdr,
        json={"facility_id": fac_b["id"], "medicine_id": 1, "quantity": 1},
    )
    assert res_other.status_code == 403

    # Supply chain manager cannot modify system settings (only super_admin)
    assert client.put("/api/settings/stockout_critical_days", headers=supply_hdr, json={"value": "4"}).status_code == 403
    assert client.put("/api/settings/stockout_critical_days", headers=admin_hdr, json={"value": "5"}).status_code == 200


# ---------------------------------------------------------------------------
# 2. Inventory, FEFO Consumption, Negative Stock, Expiry & Reservation Validation
# ---------------------------------------------------------------------------

def test_inventory_receipt_fefo_negative_and_expiry_validation(client, db_session):
    admin_hdr = auth_header(client, "superadmin", "SuperAdmin@123")
    fac_a = db_session.query(Facility).filter(Facility.code == "FAC-A").first()
    med_y = db_session.query(Medicine).filter(Medicine.generic_code == "MED-Y").first()
    today = date.today()

    # Cannot receive expired batch
    bad_exp = client.post(
        "/api/inventory/receive",
        headers=admin_hdr,
        json={
            "facility_id": fac_a.id,
            "medicine_id": med_y.id,
            "batch_number": "EXPIRED-TEST-01",
            "quantity": 10,
            "manufacturing_date": (today - timedelta(days=365)).isoformat(),
            "expiry_date": (today - timedelta(days=1)).isoformat(),
            "storage_condition": "room_temp",
        },
    )
    assert bad_exp.status_code == 400

    # Receive an earlier-expiring batch (20 days) and a later-expiring batch (200 days)
    r1 = client.post(
        "/api/inventory/receive",
        headers=admin_hdr,
        json={
            "facility_id": fac_a.id,
            "medicine_id": med_y.id,
            "batch_number": "FEFO-EARLY",
            "quantity": 12,
            "manufacturing_date": (today - timedelta(days=30)).isoformat(),
            "expiry_date": (today + timedelta(days=20)).isoformat(),
            "storage_condition": "room_temp",
        },
    )
    assert r1.status_code == 201
    early_batch_id = r1.json()["id"]

    # Reservation validation: cannot reserve more than available
    bad_res = client.post(
        "/api/inventory/reserve",
        headers=admin_hdr,
        json={"batch_id": early_batch_id, "quantity": 999, "action": "reserve"},
    )
    assert bad_res.status_code == 400

    # Reserve 2 units, then release 2 units
    assert client.post(
        "/api/inventory/reserve",
        headers=admin_hdr,
        json={"batch_id": early_batch_id, "quantity": 2, "action": "reserve"},
    ).status_code == 200
    assert client.post(
        "/api/inventory/reserve",
        headers=admin_hdr,
        json={"batch_id": early_batch_id, "quantity": 2, "action": "release"},
    ).status_code == 200

    # Consume 5 units -> FEFO must deduct from FEFO-EARLY (20d expiry) first
    cons = client.post(
        "/api/inventory/consume",
        headers=admin_hdr,
        json={"facility_id": fac_a.id, "medicine_id": med_y.id, "quantity": 5},
    )
    assert cons.status_code == 200
    early_after = client.get(f"/api/inventory/batches/{early_batch_id}", headers=admin_hdr).json()
    assert early_after["current_quantity"] == 7

    # Prevent negative stock / consuming beyond available
    neg = client.post(
        "/api/inventory/consume",
        headers=admin_hdr,
        json={"facility_id": fac_a.id, "medicine_id": med_y.id, "quantity": 50000},
    )
    assert neg.status_code == 400


# ---------------------------------------------------------------------------
# 3. Prediction Engine & Forecasting Fallbacks
# ---------------------------------------------------------------------------

def test_forecasting_fallbacks_and_insufficient_data():
    today = date.today()
    # 0 observations
    empty_res = compute_forecast_series([], [], horizon=7)
    assert empty_res["is_insufficient_data"] is True
    assert empty_res["avg_daily_demand"] == 0.0

    # 4 observations (<7) -> fallback with insufficient data flag
    short_dates = [today - timedelta(days=i) for i in range(4, 0, -1)]
    short_res = compute_forecast_series(short_dates, [2.0, 4.0, 2.0, 4.0], horizon=7)
    assert short_res["is_insufficient_data"] is True
    assert short_res["avg_daily_demand"] == 3.0

    # 30 observations -> ML/statistical backtested selection without insufficient flag
    long_dates = [today - timedelta(days=i) for i in range(30, 0, -1)]
    long_vals = [5.0 + (i % 3) for i in range(30)]
    long_res = compute_forecast_series(long_dates, long_vals, horizon=30, requested_method="auto")
    assert long_res["is_insufficient_data"] is False
    assert long_res["mae"] is not None
    assert len(long_res["preds"]) == 30


def test_demo_facility_a_medicine_x_stockout_prediction(client, db_session):
    admin_hdr = auth_header(client, "superadmin", "SuperAdmin@123")
    fac_a = db_session.query(Facility).filter(Facility.code == "FAC-A").first()
    med_x = db_session.query(Medicine).filter(Medicine.generic_code == "MED-X").first()

    preds = client.get(
        f"/api/predictions/stockouts?facility_id={fac_a.id}&medicine_id={med_x.id}",
        headers=admin_hdr,
    ).json()
    assert len(preds) == 1
    p = preds[0]
    assert p["current_usable_stock"] == 5
    assert p["risk_level"] == "critical"
    assert 2.5 <= p["estimated_days_remaining"] <= 5.5
    assert p["predicted_stockout_date"] is not None


# ---------------------------------------------------------------------------
# 4. Expiry Intelligence
# ---------------------------------------------------------------------------

def test_expiry_detection_and_fefo_wastage(client, db_session):
    admin_hdr = auth_header(client, "superadmin", "SuperAdmin@123")
    fac_b = db_session.query(Facility).filter(Facility.code == "FAC-B").first()
    med_x = db_session.query(Medicine).filter(Medicine.generic_code == "MED-X").first()

    expiry_list = client.get("/api/predictions/expiry", headers=admin_hdr).json()
    buckets = {e["expiry_bucket"] for e in expiry_list}
    assert "expired" in buckets
    # Expired batches must never be marked transfer eligible
    for e in expiry_list:
        if e["expiry_bucket"] == "expired":
            assert e["is_transfer_eligible"] is False

    # Facility B Medicine X batch MEDX-B-EXP22 (45 units expiring in 22 days) must show quantity_at_risk > 0
    fac_b_med_x = [
        e for e in expiry_list
        if e["facility_id"] == fac_b.id and e["medicine_id"] == med_x.id and e["batch_number"] == "MEDX-B-EXP22"
    ]
    assert len(fac_b_med_x) == 1
    assert fac_b_med_x[0]["quantity_at_risk"] > 0
    assert fac_b_med_x[0]["is_transfer_eligible"] is True


# ---------------------------------------------------------------------------
# 5. Redistribution, Duplicate Prevention, Procurement & End-to-End 10-Step Workflow
# ---------------------------------------------------------------------------

def test_procurement_calculations(client, db_session):
    admin_hdr = auth_header(client, "superadmin", "SuperAdmin@123")
    recs = client.get("/api/procurement/recommendations", headers=admin_hdr).json()
    assert len(recs) > 0
    for r in recs:
        assert r["reorder_point"] >= r["safety_stock"]
        assert r["suggested_order_quantity"] >= r["min_order_quantity"]
        assert r["suggested_order_quantity"] % r["pack_size"] == 0


def test_end_to_end_10_step_redistribution_workflow(client, db_session):
    # Reset demo to ensure pristine 3-facility state before running E2E
    admin_hdr = auth_header(client, "superadmin", "SuperAdmin@123")
    supply_hdr = auth_header(client, "supplychain", "Supply@123")
    pharma_hdr = auth_header(client, "pharmacist", "Pharma@123")

    reset_res = client.post("/api/demo/reset", headers=admin_hdr)
    assert reset_res.status_code == 200

    fac_a = db_session.query(Facility).filter(Facility.code == "FAC-A").first()
    fac_b = db_session.query(Facility).filter(Facility.code == "FAC-B").first()
    med_x = db_session.query(Medicine).filter(Medicine.generic_code == "MED-X").first()

    # Step 1-4: Verify recommendation for Facility B -> Facility A for Medicine X
    recs = client.get(
        f"/api/redistribution/recommendations?medicine_id={med_x.id}",
        headers=supply_hdr,
    ).json()
    target_recs = [
        r for r in recs
        if r["source_facility_id"] == fac_b.id and r["destination_facility_id"] == fac_a.id
    ]
    assert len(target_recs) >= 1
    rec = target_recs[0]
    assert rec["recommended_quantity"] > 0
    assert rec["expiry_risk_units_saved"] > 0
    assert "Facility B" in rec["explanation"] and "Facility A" in rec["explanation"]

    # Step 5: Create transfer proposal from recommendation
    tr_create = client.post(
        "/api/transfers",
        headers=pharma_hdr,
        json={
            "recommendation_id": rec["id"],
            "source_facility_id": rec["source_facility_id"],
            "destination_facility_id": rec["destination_facility_id"],
            "priority": "critical",
            "notes": "E2E Demo Medicine X transfer",
            "items": [
                {
                    "medicine_id": rec["medicine_id"],
                    "batch_id": rec["batch_id"],
                    "requested_quantity": rec["recommended_quantity"],
                }
            ],
        },
    )
    assert tr_create.status_code == 201, tr_create.text
    tr_id = tr_create.json()["id"]

    # Duplicate transfer for same recommendation must be rejected (409)
    dup_res = client.post(
        "/api/transfers",
        headers=pharma_hdr,
        json={
            "recommendation_id": rec["id"],
            "source_facility_id": rec["source_facility_id"],
            "destination_facility_id": rec["destination_facility_id"],
            "items": [
                {
                    "medicine_id": rec["medicine_id"],
                    "batch_id": rec["batch_id"],
                    "requested_quantity": rec["recommended_quantity"],
                }
            ],
        },
    )
    assert dup_res.status_code == 409

    # Step 6: Approve transfer (Supply Chain Manager) -> reserves donor stock
    app_res = client.post(f"/api/transfers/{tr_id}/approve", headers=supply_hdr, json={"comment": "Approved for dispatch"})
    assert app_res.status_code == 200
    assert app_res.json()["status"] == "approved"

    # Verify donor batch reserved_quantity increased
    donor_batch = client.get(f"/api/inventory/batches/{rec['batch_id']}", headers=admin_hdr).json()
    assert donor_batch["reserved_quantity"] >= rec["recommended_quantity"]

    # Step 7: Simulate Dispatch -> deducts donor stock and marks in_transit
    disp_res = client.post(f"/api/transfers/{tr_id}/dispatch", headers=supply_hdr, json={"comment": "Dispatched"})
    assert disp_res.status_code == 200
    assert disp_res.json()["status"] == "in_transit"

    # Step 8: Confirm Receipt -> adds destination batch & refreshes predictions
    recv_res = client.post(f"/api/transfers/{tr_id}/receive", headers=pharma_hdr, json={"comment": "Received at Fac A"})
    assert recv_res.status_code == 200
    assert recv_res.json()["status"] == "received"

    # Step 9 & 10: Verify updated inventory and reduced predicted shortage risk at Facility A
    pred_after = client.get(
        f"/api/predictions/stockouts?facility_id={fac_a.id}&medicine_id={med_x.id}",
        headers=admin_hdr,
    ).json()[0]
    assert pred_after["current_usable_stock"] == 5 + rec["recommended_quantity"]
    assert pred_after["risk_level"] in {"low", "medium"}
    assert pred_after["estimated_days_remaining"] > 10.0


# ---------------------------------------------------------------------------
# 6. Reports (CSV & PDF) and AI Decision Assistant
# ---------------------------------------------------------------------------

def test_reports_and_ai_assistant(client):
    viewer_hdr = auth_header(client, "viewer", "Viewer@123")

    # CSV & PDF exports work
    csv_res = client.get("/api/reports/stockout?format=csv", headers=viewer_hdr)
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]

    pdf_res = client.get("/api/reports/redistribution?format=pdf", headers=viewer_hdr)
    assert pdf_res.status_code == 200
    assert pdf_res.content.startswith(b"%PDF")

    # AI assistant returns structured DB-grounded evidence
    ai_res = client.post(
        "/api/assistant/query",
        headers=viewer_hdr,
        json={"query": "Which medicines are likely to run out in the next seven days?"},
    )
    assert ai_res.status_code == 200
    data = ai_res.json()
    assert len(data["sections"]) >= 1
    assert "never autonomously authorizes" in data["limitations_disclaimer"]

    # AI assistant accurately matches Facility A and Medicine X
    why_res = client.post(
        "/api/assistant/query",
        headers=viewer_hdr,
        json={"query": "Why is Facility A at risk of running out of Medicine X?"},
    )
    assert why_res.status_code == 200
    why_data = why_res.json()
    assert why_data["intent"] == "root_cause_shortage_explanation"
    assert "Facility A" in why_data["summary"]
    assert "Ceftriaxone" in why_data["summary"]

    # All 10 report types work
    types_res = client.get("/api/reports/types", headers=viewer_hdr)
    assert types_res.status_code == 200
    assert len(types_res.json()) == 10
    for rt in types_res.json():
        r = client.get(f"/api/reports/{rt['type']}?format=json", headers=viewer_hdr)
        assert r.status_code == 200


def test_inventory_search_quarantine_and_transfer_cancel(client, db_session):
    admin_hdr = auth_header(client, "superadmin", "SuperAdmin@123")
    supply_hdr = auth_header(client, "supplychain", "Supply@123")
    pharma_hdr = auth_header(client, "pharmacist", "Pharma@123")

    # Partial search by medicine name returns matching batches
    search_res = client.get("/api/inventory?search=Ceftriaxone", headers=admin_hdr)
    assert search_res.status_code == 200
    assert search_res.json()["total"] >= 3

    # Duplicate medicine specification blocked on update
    med_x = db_session.query(Medicine).filter(Medicine.generic_code == "MED-X").first()
    med_y = db_session.query(Medicine).filter(Medicine.generic_code == "MED-Y").first()
    dup_upd = client.put(
        f"/api/medicines/{med_y.id}",
        headers=admin_hdr,
        json={
            "generic_name": med_x.generic_name,
            "strength": med_x.strength,
            "dosage_form": med_x.dosage_form,
            "unit_of_measure": med_x.unit_of_measure,
        },
    )
    assert dup_upd.status_code == 409

    # Create a transfer proposal, approve with modified qty, then cancel and confirm reservation released
    fac_a = db_session.query(Facility).filter(Facility.code == "FAC-A").first()
    fac_c = db_session.query(Facility).filter(Facility.code == "FAC-C").first()
    med_z = db_session.query(Medicine).filter(Medicine.generic_code == "MED-Z").first()
    donor_batch = (
        db_session.query(InventoryBatch)
        .filter(InventoryBatch.facility_id == fac_c.id, InventoryBatch.medicine_id == med_z.id, InventoryBatch.status == "active")
        .first()
    )
    tr_res = client.post(
        "/api/transfers",
        headers=pharma_hdr,
        json={
            "source_facility_id": fac_c.id,
            "destination_facility_id": fac_a.id,
            "priority": "medium",
            "items": [{"medicine_id": med_z.id, "batch_id": donor_batch.id, "requested_quantity": 10}],
        },
    )
    assert tr_res.status_code == 201
    tr = tr_res.json()
    item_id = tr["items"][0]["id"]

    # Approve with modified quantity (6 instead of 10)
    app_res = client.post(
        f"/api/transfers/{tr['id']}/approve",
        headers=supply_hdr,
        json={"items": [{"item_id": item_id, "approved_quantity": 6}], "comment": "Partial approval"},
    )
    assert app_res.status_code == 200
    assert app_res.json()["items"][0]["approved_quantity"] == 6

    b_after_app = client.get(f"/api/inventory/batches/{donor_batch.id}", headers=admin_hdr).json()
    assert b_after_app["reserved_quantity"] >= 6

    # Cancel transfer and verify reserved stock released
    can_res = client.post(
        f"/api/transfers/{tr['id']}/cancel",
        headers=supply_hdr,
        json={"comment": "Cancelled in test"},
    )
    assert can_res.status_code == 200
    assert can_res.json()["status"] == "cancelled"
    b_after_can = client.get(f"/api/inventory/batches/{donor_batch.id}", headers=admin_hdr).json()
    assert b_after_can["reserved_quantity"] == b_after_app["reserved_quantity"] - 6
