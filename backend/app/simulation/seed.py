"""Deterministic synthetic data generator and 3-facility demo scenario seeder."""
from datetime import date, datetime, timedelta, timezone
import json
import math
import random
from typing import Dict, List

import numpy as np
from sqlalchemy.orm import Session

from app.analytics.expiry import run_expiry_intelligence
from app.core.database import Base, SessionLocal, engine
from app.core.security import (
    ROLE_FACILITY_ADMIN,
    ROLE_PHARMACIST,
    ROLE_SUPER_ADMIN,
    ROLE_SUPPLY_CHAIN_MANAGER,
    ROLE_VIEWER,
    get_password_hash,
)
from app.forecasting.engine import run_stockout_predictions
from app.models import (
    AuditLog,
    ConsumptionRecord,
    ExpiryRisk,
    Facility,
    FacilityTransportDetail,
    Forecast,
    InventoryBatch,
    InventoryTransaction,
    Medicine,
    MedicineCategory,
    Notification,
    PurchaseOrder,
    PurchaseOrderItem,
    RedistributionRecommendation,
    Role,
    StockoutPrediction,
    Supplier,
    SystemSetting,
    TransferItem,
    TransferRequest,
    TransferStatusHistory,
    User,
)
from app.optimization.redistribution import generate_redistribution_recommendations


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a)) * 1.18, 1)  # road detour factor


def seed_database(db: Session, reset: bool = False) -> Dict[str, int]:
    """Populate deterministic healthcare supply network + 3-facility demo scenario."""
    if not reset and db.query(Facility).count() > 0:
        return {"already_seeded": 1}

    if reset:
        # Delete in dependency-safe order
        for model in [
            TransferStatusHistory,
            TransferItem,
            TransferRequest,
            RedistributionRecommendation,
            ExpiryRisk,
            StockoutPrediction,
            Forecast,
            PurchaseOrderItem,
            PurchaseOrder,
            ConsumptionRecord,
            InventoryTransaction,
            InventoryBatch,
            Notification,
            AuditLog,
            FacilityTransportDetail,
            User,
            Role,
            Medicine,
            MedicineCategory,
            Supplier,
            Facility,
            SystemSetting,
        ]:
            db.query(model).delete(synchronize_session=False)
        db.commit()
        db.expire_all()

    rng = random.Random(20261206)
    np_rng = np.random.default_rng(20261206)
    today = date.today()

    # 1. System Settings
    default_settings = [
        ("stockout_critical_days", "5", "int", "Days remaining threshold for Critical stockout alert"),
        ("stockout_high_days", "10", "int", "Days remaining threshold for High stockout risk"),
        ("stockout_medium_days", "20", "int", "Days remaining threshold for Medium stockout risk"),
        ("redistribution_horizon_days", "15", "int", "Planning horizon (days) for redistribution matching"),
        ("donor_protection_days", "7", "int", "Days of local demand protected at donor facility beyond safety stock"),
        ("procurement_horizon_days", "30", "int", "Target days of supply covered by procurement recommendations"),
        ("min_destination_shelf_days", "4", "int", "Minimum usable shelf-life days required after transit"),
    ]
    for k, v, vt, desc in default_settings:
        db.add(SystemSetting(key=k, value=v, value_type=vt, description=desc))

    # 2. Roles
    roles_data = [
        (ROLE_SUPER_ADMIN, "Super Administrator", "Full network access, system settings, user & facility management, audit logs."),
        (ROLE_FACILITY_ADMIN, "Facility Administrator", "Manage assigned facility, facility users, inventory, and approve facility transfers."),
        (ROLE_PHARMACIST, "Pharmacist / Inventory Manager", "Manage medicines, batches, stock receipts, FEFO consumption, and initiate transfers."),
        (ROLE_SUPPLY_CHAIN_MANAGER, "Supply Chain Manager", "Network-wide inventory oversight, redistribution evaluation, and transfer approvals."),
        (ROLE_VIEWER, "Viewer / Analyst", "Read-only dashboards, analytics, AI recommendations, and report downloads."),
    ]
    role_map: Dict[str, Role] = {}
    for r_name, d_name, desc in roles_data:
        role = Role(name=r_name, display_name=d_name, description=desc, permissions_json=json.dumps({"role": r_name}))
        db.add(role)
        db.flush()
        role_map[r_name] = role

    # 3. 8 Healthcare Facilities across Maharashtra (India)
    facilities_spec = [
        ("FAC-A", "Facility A — Pune District Government Hospital", "Government hospital", "Sassoon Road, Shivajinagar", "Pune", "Maharashtra", 18.5204, 73.8567, "Dr. Meera Kulkarni", "+91-20-26128001", "pune.gov@medisync.demo", 18000, 3500),
        ("FAC-B", "Facility B — Mumbai Regional Medical Warehouse", "Medical warehouse", "Plot 42, MIDC Andheri East", "Mumbai", "Maharashtra", 19.0760, 72.8777, "Rajesh Deshmukh", "+91-22-28341120", "mumbai.hub@medisync.demo", 45000, 12000),
        ("FAC-C", "Facility C — Nashik Community Health Centre", "Community health centre", "Gangapur Road, Panchavati", "Nashik", "Maharashtra", 19.9975, 73.7898, "Dr. Ananya Joshi", "+91-253-2574010", "nashik.chc@medisync.demo", 12000, 2000),
        ("FAC-D", "Nagpur Central Distribution Centre", "Central distribution centre", "MIHAN Logistics Park", "Nagpur", "Maharashtra", 21.1458, 79.0882, "Vikram Patwardhan", "+91-712-2249000", "nagpur.cdc@medisync.demo", 50000, 15000),
        ("FAC-E", "Aurangabad Lifeline Private Hospital", "Private hospital", "Jalna Road, Cidco", "Chhatrapati Sambhajinagar", "Maharashtra", 19.8762, 75.3433, "Dr. Samir Shaikh", "+91-240-2485511", "aurangabad.hosp@medisync.demo", 15000, 3000),
        ("FAC-F", "Kolhapur Primary Health Centre", "Primary health centre", "Rajarampuri Main Road", "Kolhapur", "Maharashtra", 16.7050, 74.2433, "Dr. Priya Sawant", "+91-231-2523309", "kolhapur.phc@medisync.demo", 8000, 1200),
        ("FAC-G", "Solapur Civil Government Hospital", "Government hospital", "Station Road, Civil Lines", "Solapur", "Maharashtra", 17.6599, 75.9064, "Dr. Arun Shinde", "+91-217-2728812", "solapur.civil@medisync.demo", 16000, 2800),
        ("FAC-H", "Thane Metro Specialty Hospital", "Private hospital", "Ghodbunder Road, Kapurbawdi", "Thane", "Maharashtra", 19.2183, 72.9781, "Dr. Neha Gokhale", "+91-22-25449900", "thane.metro@medisync.demo", 20000, 4500),
    ]
    fac_list: List[Facility] = []
    fac_by_code: Dict[str, Facility] = {}
    for code, name, ftype, addr, city, state, lat, lon, cp, phone, email, cap, cold_cap in facilities_spec:
        f = Facility(
            code=code,
            name=name,
            facility_type=ftype,
            address=addr,
            city=city,
            state=state,
            latitude=lat,
            longitude=lon,
            contact_person=cp,
            contact_phone=phone,
            contact_email=email,
            storage_capacity=cap,
            cold_storage_capacity=cold_cap,
            operating_status="active",
            is_active=True,
        )
        db.add(f)
        db.flush()
        fac_list.append(f)
        fac_by_code[code] = f

    # 4. Pairwise Transport Details
    for f1 in fac_list:
        for f2 in fac_list:
            if f1.id == f2.id:
                continue
            dist = _haversine_km(f1.latitude, f1.longitude, f2.latitude, f2.longitude)
            travel_hrs = round(max(1.2, dist / 48.0), 1)
            cold_ok = True if (f1.cold_storage_capacity >= 2000 and f2.cold_storage_capacity >= 1200) else False
            db.add(
                FacilityTransportDetail(
                    from_facility_id=f1.id,
                    to_facility_id=f2.id,
                    distance_km=dist,
                    estimated_travel_hours=travel_hrs,
                    transport_cost_per_unit=round(1.5 + dist * 0.008, 2),
                    fixed_dispatch_cost=round(350.0 + dist * 1.4, 2),
                    cold_chain_supported=cold_ok,
                    max_travel_hours_allowed=18.0,
                    is_active=True,
                )
            )

    # 5. Demo Users for all 5 roles
    users_spec = [
        ("superadmin", "superadmin@medisync.demo", "Dr. Kavita Rao", "SuperAdmin@123", ROLE_SUPER_ADMIN, None),
        ("facilityadmin", "facilityadmin@medisync.demo", "Dr. Meera Kulkarni", "FacAdmin@123", ROLE_FACILITY_ADMIN, fac_by_code["FAC-A"].id),
        ("pharmacist", "pharmacist@medisync.demo", "Rohan Deshpande", "Pharma@123", ROLE_PHARMACIST, fac_by_code["FAC-A"].id),
        ("pharmacist_b", "pharmacist.b@medisync.demo", "Sneha Patil", "PharmaB@123", ROLE_PHARMACIST, fac_by_code["FAC-B"].id),
        ("supplychain", "supplychain@medisync.demo", "Arjun Nair", "Supply@123", ROLE_SUPPLY_CHAIN_MANAGER, None),
        ("viewer", "viewer@medisync.demo", "Aditi Verma", "Viewer@123", ROLE_VIEWER, None),
    ]
    for uname, email, fname, pwd, rname, fid in users_spec:
        db.add(
            User(
                username=uname,
                email=email,
                full_name=fname,
                hashed_password=get_password_hash(pwd),
                role_id=role_map[rname].id,
                assigned_facility_id=fid,
                phone="+91-9820012345",
                is_active=True,
            )
        )
    db.flush()

    # 6. Medicine Categories & Suppliers
    cat_names = [
        ("Antibiotics", "Broad-spectrum and targeted antimicrobial agents"),
        ("Endocrine & Insulin", "Diabetes and hormone management therapies"),
        ("Cardiovascular", "Antihypertensives, anticoagulants, and cardiac emergency drugs"),
        ("Emergency & Critical Care", "Resuscitation, vasopressors, and acute care injections"),
        ("Analgesics & Antipyretics", "Pain management and fever control"),
        ("Respiratory", "Bronchodilators and inhalation therapies"),
        ("IV Fluids & Electrolytes", "Intravenous hydration and electrolyte replacement"),
        ("Maternal & Pediatric", "Obstetric and pediatric essential medicines"),
    ]
    cat_map: Dict[str, MedicineCategory] = {}
    for cname, cdesc in cat_names:
        c = MedicineCategory(name=cname, description=cdesc)
        db.add(c)
        db.flush()
        cat_map[cname] = c

    suppliers_spec = [
        ("SUP-01", "Cipla MedSupply India", "Suresh Menon", "orders@ciplasupply.demo", "+91-22-24826000", "Mumbai", 5, 0.97),
        ("SUP-02", "Sun Pharma Institutional", "Deepak Kapoor", "inst@sunpharma.demo", "+91-265-2330001", "Vadodara", 7, 0.95),
        ("SUP-03", "Dr. Reddy's ColdChain Logistics", "Lakshmi Iyer", "coldchain@drreddys.demo", "+91-40-49002900", "Hyderabad", 4, 0.98),
        ("SUP-04", "Lupin Healthcare Distributors", "Manoj Tiwari", "dist@lupin.demo", "+91-20-66012000", "Pune", 6, 0.93),
        ("SUP-05", "Bharat Biotech & Fluids Ltd", "Ritu Sharma", "supply@bharatfluids.demo", "+91-40-23480567", "Hyderabad", 10, 0.91),
    ]
    sup_list: List[Supplier] = []
    for code, name, cp, email, phone, city, lt, rel in suppliers_spec:
        s = Supplier(
            code=code,
            name=name,
            contact_person=cp,
            email=email,
            phone=phone,
            address=f"Pharma Zone, {city}",
            city=city,
            default_lead_time_days=lt,
            reliability_score=rel,
        )
        db.add(s)
        db.flush()
        sup_list.append(s)

    # 7. 30 Medicines Catalogue (First 3 are Medicine X, Y, Z for the Demo Scenario)
    medicines_spec = [
        ("MED-X", "Ceftriaxone 1g (Medicine X)", "Monocef 1g", "Antibiotics", "1g", "Injection", "vials", "room_temp", "vital", 15, 15, 0, 85.0, 20, 10),
        ("MED-Y", "Amoxicillin 500mg (Medicine Y)", "Mox 500", "Antibiotics", "500mg", "Capsule", "strips", "room_temp", "essential", 20, 15, 0, 42.0, 30, 10),
        ("MED-Z", "Metformin 500mg (Medicine Z)", "Glycomet 500", "Endocrine & Insulin", "500mg", "Tablet", "strips", "room_temp", "essential", 20, 15, 1, 24.0, 40, 10),
        ("MED-04", "Insulin Glargine 100 IU/mL", "Lantus Cart", "Endocrine & Insulin", "100 IU/mL", "Pen", "pens", "cold_chain_2_8c", "vital", 12, 10, 2, 480.0, 10, 5),
        ("MED-05", "Epinephrine (Adrenaline) 1mg/mL", "Adrenor", "Emergency & Critical Care", "1mg/mL", "Ampoule", "ampoules", "room_temp", "vital", 15, 12, 0, 35.0, 20, 10),
        ("MED-06", "Azithromycin 500mg", "Azithral 500", "Antibiotics", "500mg", "Tablet", "strips", "room_temp", "essential", 25, 15, 0, 68.0, 30, 10),
        ("MED-07", "Paracetamol IV 1000mg/100mL", "Kabimol IV", "Analgesics & Antipyretics", "10mg/mL", "Infusion", "bottles", "room_temp", "essential", 30, 20, 4, 95.0, 24, 12),
        ("MED-08", "Oxytocin 5 IU/mL", "Syntocinon", "Maternal & Pediatric", "5 IU/mL", "Ampoule", "ampoules", "cold_chain_2_8c", "vital", 20, 15, 2, 28.0, 20, 10),
        ("MED-09", "Heparin Sodium 5000 IU/mL", "Heparin", "Cardiovascular", "5000 IU/mL", "Vial", "vials", "room_temp", "vital", 15, 10, 1, 140.0, 15, 5),
        ("MED-10", "Atorvastatin 20mg", "Atorva 20", "Cardiovascular", "20mg", "Tablet", "strips", "room_temp", "essential", 30, 20, 1, 55.0, 30, 10),
        ("MED-11", "Amlodipine 5mg", "Amlong 5", "Cardiovascular", "5mg", "Tablet", "strips", "room_temp", "essential", 30, 20, 3, 22.0, 40, 10),
        ("MED-12", "Salbutamol Nebuliser 2.5mg", "Asthalin Resp", "Respiratory", "2.5mg/2.5mL", "Respule", "respules", "room_temp", "vital", 25, 15, 0, 18.0, 30, 10),
        ("MED-13", "Budesonide 0.5mg Respules", "Budecort", "Respiratory", "0.5mg/2mL", "Respule", "respules", "room_temp", "essential", 20, 15, 0, 32.0, 20, 10),
        ("MED-14", "Normal Saline 0.9% 500mL", "NS 500", "IV Fluids & Electrolytes", "0.9%", "IV Bag", "bags", "room_temp", "vital", 50, 30, 4, 38.0, 50, 10),
        ("MED-15", "Ringer Lactate 500mL", "RL 500", "IV Fluids & Electrolytes", "500mL", "IV Bag", "bags", "room_temp", "vital", 45, 25, 4, 42.0, 50, 10),
        ("MED-16", "Meropenem 1g Injection", "Meronem 1g", "Antibiotics", "1g", "Vial", "vials", "room_temp", "vital", 10, 8, 1, 690.0, 10, 5),
        ("MED-17", "Piperacillin + Tazobactam 4.5g", "Piptaz 4.5", "Antibiotics", "4.5g", "Vial", "vials", "room_temp", "vital", 12, 10, 0, 210.0, 15, 5),
        ("MED-18", "Ondansetron 4mg/2mL", "Emeset Inj", "Emergency & Critical Care", "2mg/mL", "Ampoule", "ampoules", "room_temp", "essential", 25, 15, 0, 16.0, 30, 10),
        ("MED-19", "Pantoprazole 40mg IV", "Pan IV", "Emergency & Critical Care", "40mg", "Vial", "vials", "room_temp", "essential", 25, 15, 1, 48.0, 25, 5),
        ("MED-20", "Clopidogrel 75mg", "Clopilet 75", "Cardiovascular", "75mg", "Tablet", "strips", "room_temp", "essential", 25, 15, 1, 60.0, 30, 10),
        ("MED-21", "Norepinephrine 2mg/mL", "Norad", "Emergency & Critical Care", "2mg/mL", "Ampoule", "ampoules", "room_temp", "vital", 12, 10, 3, 125.0, 10, 5),
        ("MED-22", "Dexamethasone 4mg/mL", "Dexona Inj", "Emergency & Critical Care", "4mg/mL", "Vial", "vials", "room_temp", "essential", 20, 15, 3, 19.0, 20, 10),
        ("MED-23", "Magnesium Sulfate 50% w/v", "MgSO4", "Maternal & Pediatric", "500mg/mL", "Ampoule", "ampoules", "room_temp", "vital", 15, 12, 4, 24.0, 20, 10),
        ("MED-24", "Oral Rehydration Salts WHO", "Electral WHO", "IV Fluids & Electrolytes", "20.5g", "Sachet", "sachets", "room_temp", "essential", 60, 40, 4, 12.0, 100, 20),
        ("MED-25", "Ciprofloxacin 500mg", "Ciplox 500", "Antibiotics", "500mg", "Tablet", "strips", "room_temp", "desirable", 25, 15, 0, 34.0, 30, 10),
        ("MED-26", "Diclofenac 75mg/3mL", "Voveran Inj", "Analgesics & Antipyretics", "25mg/mL", "Ampoule", "ampoules", "room_temp", "desirable", 25, 15, 3, 15.0, 30, 10),
        ("MED-27", "Tranexamic Acid 500mg/5mL", "Pause Inj", "Maternal & Pediatric", "100mg/mL", "Ampoule", "ampoules", "room_temp", "vital", 15, 12, 2, 65.0, 20, 10),
        ("MED-28", "Furosemide 20mg/2mL", "Lasix Inj", "Cardiovascular", "10mg/mL", "Ampoule", "ampoules", "room_temp", "vital", 20, 15, 1, 14.0, 30, 10),
        ("MED-29", "Human Albumin 20% 100mL", "Albudac", "IV Fluids & Electrolytes", "20%", "Vial", "vials", "cold_chain_2_8c", "vital", 8, 6, 2, 2450.0, 6, 2),
        ("MED-30", "Zinc Sulfate 20mg Dispersible", "Zinconia", "Maternal & Pediatric", "20mg", "Tablet", "strips", "room_temp", "desirable", 35, 20, 3, 18.0, 50, 10),
    ]
    med_list: List[Medicine] = []
    med_by_code: Dict[str, Medicine] = {}
    for gcode, gname, bname, cat_name, strength, form, uom, storage, crit, min_th, safety, sup_idx, cost, moq, pack in medicines_spec:
        m = Medicine(
            generic_code=gcode,
            generic_name=gname,
            brand_name=bname,
            category_id=cat_map[cat_name].id,
            strength=strength,
            dosage_form=form,
            unit_of_measure=uom,
            storage_requirement=storage,
            criticality=crit,
            min_stock_threshold=min_th,
            default_safety_stock=safety,
            approved_supplier_id=sup_list[sup_idx].id,
            unit_cost=cost,
            min_order_quantity=moq,
            pack_size=pack,
        )
        db.add(m)
        db.flush()
        med_list.append(m)
        med_by_code[gcode] = m

    # 8. Create Special 3-Facility Demo Batches + 180-Day Consumption History
    def add_batch(fac: Facility, med: Medicine, bnum: str, qty: int, exp_days: int, rec_days_ago: int = 30) -> InventoryBatch:
        b = InventoryBatch(
            medicine_id=med.id,
            facility_id=fac.id,
            batch_number=bnum,
            initial_quantity=qty,
            current_quantity=qty,
            reserved_quantity=0,
            received_date=today - timedelta(days=rec_days_ago),
            manufacturing_date=today - timedelta(days=rec_days_ago + 60),
            expiry_date=today + timedelta(days=exp_days),
            supplier_id=med.approved_supplier_id,
            storage_condition=med.storage_requirement,
            unit_cost=float(med.unit_cost),
            status="expired" if exp_days < 0 else "active",
        )
        db.add(b)
        db.flush()
        db.add(
            InventoryTransaction(
                batch_id=b.id,
                facility_id=fac.id,
                medicine_id=med.id,
                transaction_type="receipt",
                quantity_delta=qty,
                reserved_delta=0,
                quantity_before=0,
                quantity_after=qty,
                reference_type="initial_seed",
                notes=f"Initial stock receipt {bnum}",
            )
        )
        return b

    def add_consumption_series(fac: Facility, med: Medicine, mean_daily: float, days: int = 180):
        # Deterministic realistic consumption with subtle weekday pattern
        for d_ago in range(days, 0, -1):
            c_date = today - timedelta(days=d_ago)
            dow_mult = 1.12 if c_date.weekday() < 5 else 0.78
            noise = float(np_rng.normal(0.0, max(0.2, mean_daily * 0.15)))
            qty = max(0, int(round(mean_daily * dow_mult + noise)))
            # Keep last 14 days very close to target mean so forecast matches demo expectations reliably
            if d_ago <= 14:
                qty = max(0, int(round(mean_daily)))
                if abs(mean_daily - 1.25) < 0.05:
                    qty = 1 if d_ago % 4 != 0 else 2  # exact 1.25/day average over 14d!
            if qty > 0:
                db.add(
                    ConsumptionRecord(
                        facility_id=fac.id,
                        medicine_id=med.id,
                        consumption_date=c_date,
                        quantity_consumed=qty,
                        source="clinical_dispensing",
                    )
                )

    fac_a, fac_b, fac_c = fac_by_code["FAC-A"], fac_by_code["FAC-B"], fac_by_code["FAC-C"]
    med_x, med_y, med_z = med_by_code["MED-X"], med_by_code["MED-Y"], med_by_code["MED-Z"]

    # Medicine X: Fac A = 5 (runs out in ~4 days @ 1.25/day), Fac B = 100 (45 expiring in 22d + 55 safe), Fac C = 20
    add_batch(fac_a, med_x, "MEDX-A-001", 5, exp_days=140)
    add_batch(fac_b, med_x, "MEDX-B-EXP22", 45, exp_days=22, rec_days_ago=95)
    add_batch(fac_b, med_x, "MEDX-B-SAFE", 55, exp_days=210, rec_days_ago=15)
    add_batch(fac_c, med_x, "MEDX-C-001", 20, exp_days=120)

    add_consumption_series(fac_a, med_x, 1.25, 180)  # 5 / 1.25 = 4.0 days!
    add_consumption_series(fac_b, med_x, 1.0, 180)   # local 22d demand = ~22 -> ~23 units at expiry risk; plenty surplus
    add_consumption_series(fac_c, med_x, 0.8, 180)

    # Medicine Y: Fac A = 80, Fac B = 10, Fac C = 15
    add_batch(fac_a, med_y, "MEDY-A-001", 80, exp_days=190)
    add_batch(fac_b, med_y, "MEDY-B-001", 10, exp_days=130)
    add_batch(fac_c, med_y, "MEDY-C-001", 15, exp_days=150)

    add_consumption_series(fac_a, med_y, 1.2, 180)
    add_consumption_series(fac_b, med_y, 1.5, 180)  # ~6.7 days -> High risk
    add_consumption_series(fac_c, med_y, 1.3, 180)  # ~11.5 days -> Medium/High

    # Medicine Z: Fac A = 20, Fac B = 15, Fac C = 120
    add_batch(fac_a, med_z, "MEDZ-A-001", 20, exp_days=180)
    add_batch(fac_b, med_z, "MEDZ-B-001", 15, exp_days=175)
    add_batch(fac_c, med_z, "MEDZ-C-001", 70, exp_days=28, rec_days_ago=90)
    add_batch(fac_c, med_z, "MEDZ-C-002", 50, exp_days=240, rec_days_ago=20)

    add_consumption_series(fac_a, med_z, 1.8, 180)  # ~11 days
    add_consumption_series(fac_b, med_z, 2.0, 180)  # ~7.5 days -> High risk
    add_consumption_series(fac_c, med_z, 1.0, 180)  # Surplus + near-expiry batch

    # 9. Populate >= 100 additional batches & 180d consumption across all 8 facilities and remaining 27 medicines
    batch_counter = 1
    for f_idx, fac in enumerate(fac_list):
        for m_idx, med in enumerate(med_list[3:], start=3):
            # Assign deterministic stock profiles creating realistic shortages, surpluses, and near-expiry scenarios
            scenario_roll = (f_idx * 7 + m_idx * 13) % 10
            if fac.code in {"FAC-B", "FAC-D"}:
                # Warehouses / CDCs tend to hold higher stock & occasional near-expiry batches
                qty_main = rng.randint(140, 320)
                exp_main = rng.randint(120, 360)
                mean_use = round(rng.uniform(1.5, 4.0), 2)
                add_batch(fac, med, f"{med.generic_code}-{fac.code}-B{batch_counter}", qty_main, exp_days=exp_main)
                batch_counter += 1
                if scenario_roll in {1, 4, 7}:
                    exp_near = rng.choice([6, 12, 24, 48])
                    add_batch(fac, med, f"{med.generic_code}-{fac.code}-EXP{batch_counter}", rng.randint(25, 65), exp_days=exp_near, rec_days_ago=80)
                    batch_counter += 1
                add_consumption_series(fac, med, mean_use, 180)
            elif scenario_roll in {0, 5} and m_idx < 16:
                # Critical / High shortage at clinical facility
                mean_use = round(rng.uniform(2.5, 4.5), 2)
                qty = rng.randint(6, 16)
                add_batch(fac, med, f"{med.generic_code}-{fac.code}-B{batch_counter}", qty, exp_days=rng.randint(90, 240))
                batch_counter += 1
                add_consumption_series(fac, med, mean_use, 180)
            elif scenario_roll in {2, 8}:
                # Moderate / healthy stock with occasional near-expiry batch
                mean_use = round(rng.uniform(1.2, 3.0), 2)
                qty = rng.randint(45, 110)
                add_batch(fac, med, f"{med.generic_code}-{fac.code}-B{batch_counter}", qty, exp_days=rng.randint(50, 260))
                batch_counter += 1
                add_consumption_series(fac, med, mean_use, 180)
            elif m_idx % 2 == f_idx % 2:
                # Normal operational stock
                mean_use = round(rng.uniform(1.0, 2.8), 2)
                qty = rng.randint(35, 95)
                add_batch(fac, med, f"{med.generic_code}-{fac.code}-B{batch_counter}", qty, exp_days=rng.randint(80, 300))
                batch_counter += 1
                hist_days = 5 if (f_idx == 5 and m_idx == 9) else 180
                add_consumption_series(fac, med, mean_use, hist_days)

    # Always seed one expired batch so Expiry Intelligence demonstrates expired batch quarantine/ineligibility
    add_batch(fac_list[4], med_list[6], f"{med_list[6].generic_code}-{fac_list[4].code}-EXPIRED", 12, exp_days=-4, rec_days_ago=180)

    db.flush()

    # 10. Run AI Forecasting, Expiry Intelligence, and Redistribution Recommendations
    preds = run_stockout_predictions(db)
    exps = run_expiry_intelligence(db)
    recs = generate_redistribution_recommendations(db)

    # Create a few initial notifications
    db.add(
        Notification(
            title="Critical Stockout Alert: Ceftriaxone 1g (Medicine X)",
            message="Facility A (Pune) has 5 usable units (~4.0 days remaining). Feasible redistribution identified from Facility B.",
            severity="critical",
            category="stockout",
            facility_id=fac_a.id,
            link="/redistribution",
        )
    )
    db.add(
        Notification(
            title="Near-Expiry Wastage Alert: Facility B",
            message="Batch MEDX-B-EXP22 (45 units) expires in 22 days before projected local consumption. Redistribution recommended.",
            severity="warning",
            category="expiry",
            facility_id=fac_b.id,
            link="/expiry",
        )
    )

    db.commit()

    return {
        "facilities": db.query(Facility).count(),
        "medicines": db.query(Medicine).count(),
        "batches": db.query(InventoryBatch).count(),
        "consumption_records": db.query(ConsumptionRecord).count(),
        "predictions": len(preds),
        "expiry_risks": len(exps),
        "recommendations": len(recs),
    }


if __name__ == "__main__":
    Base.metadata.create_all(bind=engine)
    session = SessionLocal()
    try:
        summary = seed_database(session, reset=False)
        print("MediSync AI Seed Summary:", summary)
    finally:
        session.close()
