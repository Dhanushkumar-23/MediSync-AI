"""Forecasting & Predictive Stockout Intelligence Engine."""
from datetime import date, datetime, timedelta, timezone
import json
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.facility import Facility
from app.models.intelligence import Forecast, StockoutPrediction
from app.models.inventory import ConsumptionRecord, InventoryBatch
from app.models.medicine import Medicine
from app.models.procurement import PurchaseOrder, PurchaseOrderItem
from app.models.transfer import TransferItem, TransferRequest
from app.services.audit import get_setting_int
from app.services.inventory_service import sync_expired_batches


def _sma_forecast(series: np.ndarray, horizon: int, window: int = 14) -> np.ndarray:
    tail = series[-min(len(series), window):]
    mean_val = float(np.mean(tail)) if len(tail) > 0 else 0.0
    return np.full(horizon, max(0.0, mean_val), dtype=float)


def _wma_forecast(series: np.ndarray, horizon: int, window: int = 14) -> np.ndarray:
    tail = series[-min(len(series), window):]
    if len(tail) == 0:
        return np.zeros(horizon, dtype=float)
    weights = np.arange(1, len(tail) + 1, dtype=float)
    wma = float(np.dot(tail, weights) / weights.sum())
    return np.full(horizon, max(0.0, wma), dtype=float)


def _exp_smoothing_forecast(series: np.ndarray, horizon: int, alpha: float = 0.35) -> np.ndarray:
    if len(series) == 0:
        return np.zeros(horizon, dtype=float)
    level = float(series[0])
    for val in series[1:]:
        level = alpha * float(val) + (1.0 - alpha) * level
    # Incorporate gentle day-of-week factor when >= 14 days exist
    preds = np.full(horizon, max(0.0, level), dtype=float)
    if len(series) >= 14:
        overall = float(np.mean(series[-28:])) or 1.0
        dow_factors = {}
        n = len(series)
        for idx in range(n):
            dow = idx % 7
            dow_factors.setdefault(dow, []).append(series[idx])
        for h in range(horizon):
            dow = (n + h) % 7
            factor = (float(np.mean(dow_factors.get(dow, [overall]))) / overall) if overall > 0 else 1.0
            factor = float(np.clip(factor, 0.7, 1.35))
            preds[h] = max(0.0, level * factor)
    return preds


def _ml_regression_forecast(series: np.ndarray, dates: List[date], horizon: int) -> np.ndarray:
    """Ridge regression with trend, lag, rolling mean, and cyclical day-of-week features."""
    n = len(series)
    if n < 21:
        return _exp_smoothing_forecast(series, horizon)

    df = pd.DataFrame({"y": series.astype(float), "dt": pd.to_datetime(dates)})
    df["t"] = np.arange(n, dtype=float)
    df["dow"] = df["dt"].dt.dayofweek
    df["dow_sin"] = np.sin(2 * np.pi * df["dow"] / 7.0)
    df["dow_cos"] = np.cos(2 * np.pi * df["dow"] / 7.0)
    df["lag_1"] = df["y"].shift(1)
    df["lag_7"] = df["y"].shift(7)
    df["roll_7"] = df["y"].rolling(7).mean().shift(1)
    train = df.dropna().copy()
    if len(train) < 10:
        return _exp_smoothing_forecast(series, horizon)

    feature_cols = ["t", "dow_sin", "dow_cos", "lag_1", "lag_7", "roll_7"]
    model = Ridge(alpha=5.0)
    model.fit(train[feature_cols].values, train["y"].values)

    history = list(series.astype(float))
    last_dt = dates[-1]
    preds: List[float] = []
    for h in range(1, horizon + 1):
        fut_dt = last_dt + timedelta(days=h)
        dow = fut_dt.weekday()
        lag_1 = history[-1]
        lag_7 = history[-7] if len(history) >= 7 else float(np.mean(history))
        roll_7 = float(np.mean(history[-7:]))
        row = np.array([[
            float(n - 1 + h),
            np.sin(2 * np.pi * dow / 7.0),
            np.cos(2 * np.pi * dow / 7.0),
            lag_1,
            lag_7,
            roll_7,
        ]])
        y_hat = float(model.predict(row)[0])
        y_hat = max(0.0, min(y_hat, max(float(np.max(series)) * 2.5, 1.0)))
        preds.append(y_hat)
        history.append(y_hat)
    return np.array(preds, dtype=float)


def _forecast_by_method(method: str, series: np.ndarray, dates: List[date], horizon: int) -> np.ndarray:
    if method == "sma":
        return _sma_forecast(series, horizon)
    if method == "wma":
        return _wma_forecast(series, horizon)
    if method == "exponential_smoothing":
        return _exp_smoothing_forecast(series, horizon)
    if method == "ml_regression":
        return _ml_regression_forecast(series, dates, horizon)
    return _sma_forecast(series, horizon)


def compute_forecast_series(
    dates: List[date],
    quantities: List[float],
    horizon: int = 30,
    requested_method: str = "auto",
) -> Dict:
    """Run forecasting with real holdout validation and honest data-sufficiency reporting."""
    n = len(quantities)
    arr = np.array(quantities, dtype=float)

    if n == 0:
        return {
            "method": "sma_fallback",
            "avg_daily_demand": 0.0,
            "demand_std_dev": 0.0,
            "preds": np.zeros(horizon, dtype=float),
            "mae": None,
            "rmse": None,
            "is_insufficient_data": True,
            "confidence_note": "No historical consumption observations recorded. Fallback demand = 0/day.",
        }

    if n < 7:
        preds = _sma_forecast(arr, horizon, window=n)
        return {
            "method": "sma" if requested_method == "auto" else requested_method,
            "avg_daily_demand": round(float(np.mean(preds)), 3),
            "demand_std_dev": round(float(np.std(arr)), 3),
            "preds": preds,
            "mae": None,
            "rmse": None,
            "is_insufficient_data": True,
            "confidence_note": f"Insufficient historical data ({n} days < 7-day minimum). Using simple average fallback; high uncertainty.",
        }

    candidate_methods = ["sma", "wma", "exponential_smoothing"]
    if n >= 21:
        candidate_methods.append("ml_regression")

    holdout = min(7, max(3, n // 5))
    train_arr = arr[:-holdout]
    test_arr = arr[-holdout:]
    train_dates = dates[:-holdout]

    if requested_method != "auto":
        chosen = requested_method
        if chosen == "ml_regression" and n < 21:
            chosen = "exponential_smoothing"
        val_preds = _forecast_by_method(chosen, train_arr, train_dates, holdout)
        mae = float(np.mean(np.abs(test_arr - val_preds)))
        rmse = float(np.sqrt(np.mean((test_arr - val_preds) ** 2)))
    else:
        best_method = "sma"
        best_mae = float("inf")
        best_rmse = float("inf")
        for m in candidate_methods:
            val_preds = _forecast_by_method(m, train_arr, train_dates, holdout)
            m_mae = float(np.mean(np.abs(test_arr - val_preds)))
            m_rmse = float(np.sqrt(np.mean((test_arr - val_preds) ** 2)))
            if m_mae < best_mae:
                best_mae = m_mae
                best_rmse = m_rmse
                best_method = m
        chosen = best_method
        mae = best_mae
        rmse = best_rmse

    preds = _forecast_by_method(chosen, arr, dates, horizon)
    avg_daily = float(np.mean(preds))
    std_dev = float(np.std(arr[-min(n, 30):]))
    cv = (std_dev / avg_daily) if avg_daily > 0 else 0.0

    is_insufficient = n < 14
    if is_insufficient:
        note = f"Limited history ({n} days). Backtest MAE={mae:.2f} units/day over {holdout}d holdout; moderate-high uncertainty."
    elif cv > 0.6:
        note = f"High demand variability (CV={cv:.2f}). Backtest MAE={mae:.2f}, RMSE={rmse:.2f} units/day across {n} observations."
    else:
        note = f"Backtest MAE={mae:.2f}, RMSE={rmse:.2f} units/day across {n} observations (CV={cv:.2f})."

    return {
        "method": chosen,
        "avg_daily_demand": round(avg_daily, 3),
        "demand_std_dev": round(std_dev, 3),
        "preds": preds,
        "mae": round(mae, 3),
        "rmse": round(rmse, 3),
        "is_insufficient_data": is_insufficient,
        "confidence_note": note,
    }


def _get_incoming_schedule(db: Session, facility_id: int, medicine_id: int, today: date) -> Tuple[int, Dict[date, int]]:
    """Collect pending approved/dispatched/in-transit transfer items and approved POs."""
    schedule: Dict[date, int] = {}
    total = 0

    t_items = (
        db.query(TransferItem, TransferRequest)
        .join(TransferRequest, TransferItem.transfer_request_id == TransferRequest.id)
        .filter(
            TransferRequest.destination_facility_id == facility_id,
            TransferItem.medicine_id == medicine_id,
            TransferRequest.status.in_(["approved", "dispatched", "in_transit"]),
        )
        .all()
    )
    for item, tr in t_items:
        qty = item.dispatched_quantity or item.approved_quantity or item.requested_quantity
        eta = tr.expected_arrival_at.date() if tr.expected_arrival_at else (today + timedelta(days=1))
        if eta < today:
            eta = today
        schedule[eta] = schedule.get(eta, 0) + qty
        total += qty

    po_items = (
        db.query(PurchaseOrderItem, PurchaseOrder)
        .join(PurchaseOrder, PurchaseOrderItem.purchase_order_id == PurchaseOrder.id)
        .filter(
            PurchaseOrder.facility_id == facility_id,
            PurchaseOrderItem.medicine_id == medicine_id,
            PurchaseOrder.status.in_(["approved", "ordered"]),
        )
        .all()
    )
    for item, po in po_items:
        qty = max(0, item.ordered_quantity - item.received_quantity)
        if qty <= 0:
            continue
        eta = po.expected_delivery_date or (today + timedelta(days=7))
        if eta < today:
            eta = today
        schedule[eta] = schedule.get(eta, 0) + qty
        total += qty

    return total, schedule


def run_stockout_predictions(
    db: Session,
    *,
    facility_id: Optional[int] = None,
    medicine_id: Optional[int] = None,
    method: str = "auto",
) -> List[StockoutPrediction]:
    """Generate and persist fresh forecasts and stockout predictions from transactional data."""
    today = date.today()
    sync_expired_batches(db, today)

    critical_days = get_setting_int(db, "stockout_critical_days", 5)
    high_days = get_setting_int(db, "stockout_high_days", 10)
    medium_days = get_setting_int(db, "stockout_medium_days", 20)

    fac_query = db.query(Facility).filter(Facility.is_active == True)
    if facility_id is not None:
        fac_query = fac_query.filter(Facility.id == facility_id)
    facilities = fac_query.all()

    med_query = db.query(Medicine).filter(Medicine.is_active == True)
    if medicine_id is not None:
        med_query = med_query.filter(Medicine.id == medicine_id)
    medicines = med_query.all()

    # Delete existing predictions for scoped pairs so latest run stays clean
    pred_del = db.query(StockoutPrediction)
    fc_del = db.query(Forecast)
    if facility_id is not None:
        pred_del = pred_del.filter(StockoutPrediction.facility_id == facility_id)
        fc_del = fc_del.filter(Forecast.facility_id == facility_id)
    if medicine_id is not None:
        pred_del = pred_del.filter(StockoutPrediction.medicine_id == medicine_id)
        fc_del = fc_del.filter(Forecast.medicine_id == medicine_id)
    pred_del.delete(synchronize_session=False)
    fc_del.delete(synchronize_session=False)
    db.flush()

    created_predictions: List[StockoutPrediction] = []
    now_ts = datetime.now(timezone.utc)

    for fac in facilities:
        for med in medicines:
            # Batch stock at this facility
            batches = (
                db.query(InventoryBatch)
                .filter(
                    InventoryBatch.facility_id == fac.id,
                    InventoryBatch.medicine_id == med.id,
                    InventoryBatch.status == "active",
                    InventoryBatch.expiry_date >= today,
                )
                .all()
            )
            usable_stock = sum(max(0, b.current_quantity - b.reserved_quantity) for b in batches)
            reserved_stock = sum(b.reserved_quantity for b in batches)

            # Historical daily consumption aggregated by date
            rows = (
                db.query(
                    ConsumptionRecord.consumption_date,
                    func.sum(ConsumptionRecord.quantity_consumed),
                )
                .filter(
                    ConsumptionRecord.facility_id == fac.id,
                    ConsumptionRecord.medicine_id == med.id,
                )
                .group_by(ConsumptionRecord.consumption_date)
                .order_by(ConsumptionRecord.consumption_date.asc())
                .all()
            )

            # Skip pairs that have neither stock nor consumption history
            if usable_stock == 0 and reserved_stock == 0 and not rows:
                continue

            if rows:
                start_dt = rows[0][0]
                end_dt = max(rows[-1][0], today - timedelta(days=1))
                row_map = {r[0]: float(r[1]) for r in rows}
                dates_list: List[date] = []
                qty_list: List[float] = []
                cur = start_dt
                while cur <= end_dt:
                    dates_list.append(cur)
                    qty_list.append(row_map.get(cur, 0.0))
                    cur += timedelta(days=1)
                obs_count = len(rows)
            else:
                dates_list = []
                qty_list = []
                obs_count = 0

            fc_result = compute_forecast_series(dates_list, qty_list, horizon=30, requested_method=method)
            preds = fc_result["preds"]
            avg_daily = fc_result["avg_daily_demand"]
            f7 = round(float(np.sum(preds[:7])), 2)
            f15 = round(float(np.sum(preds[:15])), 2)
            f30 = round(float(np.sum(preds[:30])), 2)

            # Build chart series: last 30 historical days + next 30 predicted days
            chart_points: List[dict] = []
            if dates_list:
                tail_dates = dates_list[-30:]
                tail_qtys = qty_list[-30:]
                for d, q in zip(tail_dates, tail_qtys):
                    chart_points.append({"date": d.isoformat(), "historical": round(float(q), 2), "predicted": None})
            for i in range(30):
                fut_d = today + timedelta(days=i + 1)
                chart_points.append({"date": fut_d.isoformat(), "historical": None, "predicted": round(float(preds[i]), 2)})

            fc_model = Forecast(
                facility_id=fac.id,
                medicine_id=med.id,
                method=fc_result["method"],
                avg_daily_demand=avg_daily,
                demand_std_dev=fc_result["demand_std_dev"],
                forecast_7d=f7,
                forecast_15d=f15,
                forecast_30d=f30,
                mae=fc_result["mae"],
                rmse=fc_result["rmse"],
                confidence_note=fc_result["confidence_note"],
                observation_count=obs_count,
                is_insufficient_data=fc_result["is_insufficient_data"],
                daily_series_json=json.dumps(chart_points),
                generated_at=now_ts,
            )
            db.add(fc_model)
            db.flush()

            incoming_total, incoming_sched = _get_incoming_schedule(db, fac.id, med.id, today)

            # Calculate Days of Stock & simulate projected stockout date factoring incoming stock
            if avg_daily <= 0.001:
                days_remaining = None
                stockout_date = None
            else:
                days_remaining = round(usable_stock / avg_daily, 2)
                running = float(usable_stock)
                stockout_date = None
                for day_offset in range(0, 90):
                    sim_day = today + timedelta(days=day_offset)
                    running += incoming_sched.get(sim_day, 0)
                    daily_use = float(preds[day_offset]) if day_offset < len(preds) else avg_daily
                    running -= daily_use
                    if running <= 0:
                        stockout_date = sim_day
                        # Update days remaining if incoming replenishment delayed stockout beyond naive ratio
                        if incoming_total > 0 and day_offset > days_remaining:
                            days_remaining = float(day_offset)
                        break

            # Classify risk
            if usable_stock == 0 and avg_daily > 0:
                risk = "critical"
            elif days_remaining is not None and days_remaining <= critical_days:
                risk = "critical"
            elif days_remaining is not None and days_remaining <= high_days:
                risk = "high"
            elif days_remaining is not None and days_remaining <= medium_days:
                risk = "medium"
            elif usable_stock <= med.min_stock_threshold and avg_daily > 0:
                risk = "medium"
            else:
                risk = "low"

            if risk == "critical":
                action = (
                    f"Urgent: Initiate emergency inter-facility redistribution or expedited procurement for "
                    f"{med.generic_name} at {fac.name} ({usable_stock} units usable, ~{days_remaining or 0:.1f} days left)."
                )
            elif risk == "high":
                action = (
                    f"High risk: Review donor redistribution proposals or trigger purchase order within replenishment window."
                )
            elif risk == "medium":
                action = "Monitor consumption closely and prepare replenishment order before reaching safety stock."
            else:
                action = "Stock levels are adequate relative to forecasted demand."

            pred_model = StockoutPrediction(
                facility_id=fac.id,
                medicine_id=med.id,
                forecast_id=fc_model.id,
                current_usable_stock=usable_stock,
                reserved_stock=reserved_stock,
                incoming_stock=incoming_total,
                avg_daily_consumption=avg_daily,
                forecast_demand_7d=f7,
                forecast_demand_15d=f15,
                forecast_demand_30d=f30,
                estimated_days_remaining=days_remaining,
                predicted_stockout_date=stockout_date,
                risk_level=risk,
                forecast_method=fc_result["method"],
                uncertainty_note=fc_result["confidence_note"],
                observation_count=obs_count,
                is_insufficient_data=fc_result["is_insufficient_data"],
                recommended_action=action,
                generated_at=now_ts,
            )
            db.add(pred_model)
            created_predictions.append(pred_model)

    db.flush()
    return created_predictions
