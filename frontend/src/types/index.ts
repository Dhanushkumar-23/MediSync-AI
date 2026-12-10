export type RoleName =
  | 'super_admin'
  | 'facility_admin'
  | 'pharmacist'
  | 'supply_chain_manager'
  | 'viewer';

export interface Role {
  id: number;
  name: RoleName;
  display_name: string;
  description?: string;
}

export interface FacilityBrief {
  id: number;
  code: string;
  name: string;
  city: string;
  facility_type: string;
}

export interface User {
  id: number;
  username: string;
  email: string;
  full_name: string;
  phone?: string;
  is_active: boolean;
  role: Role;
  assigned_facility_id?: number | null;
  assigned_facility?: FacilityBrief | null;
  last_login_at?: string | null;
  created_at: string;
}

export interface FacilitySummaryStats {
  total_units: number;
  usable_units: number;
  reserved_units: number;
  active_batches: number;
  near_expiry_batches: number;
  critical_stockouts: number;
  high_stockouts: number;
  surplus_medicines: number;
  utilization_pct: number;
}

export interface AssignedAdminBrief {
  id: number;
  username: string;
  full_name: string;
  email: string;
  role_name: string;
}

export interface Facility {
  id: number;
  code: string;
  name: string;
  facility_type: string;
  address: string;
  city: string;
  state: string;
  latitude: number;
  longitude: number;
  contact_person: string;
  contact_phone: string;
  contact_email: string;
  storage_capacity: number;
  cold_storage_capacity: number;
  operating_status: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
  stats?: FacilitySummaryStats;
  assigned_administrators?: AssignedAdminBrief[];
}

export interface MedicineCategory {
  id: number;
  name: string;
  description?: string;
}

export interface Supplier {
  id: number;
  code: string;
  name: string;
  contact_person: string;
  email: string;
  phone: string;
  city: string;
  default_lead_time_days: number;
  reliability_score: number;
  is_active: boolean;
}

export interface Medicine {
  id: number;
  generic_code: string;
  generic_name: string;
  brand_name: string;
  category_id: number;
  strength: string;
  dosage_form: string;
  unit_of_measure: string;
  storage_requirement: string;
  criticality: 'vital' | 'essential' | 'desirable';
  min_stock_threshold: number;
  default_safety_stock: number;
  approved_supplier_id?: number | null;
  unit_cost: number;
  min_order_quantity: number;
  pack_size: number;
  is_active: boolean;
  category?: MedicineCategory;
  approved_supplier?: Supplier;
}

export interface InventoryBatch {
  id: number;
  medicine_id: number;
  facility_id: number;
  batch_number: string;
  initial_quantity: number;
  current_quantity: number;
  reserved_quantity: number;
  usable_available_quantity: number;
  received_date: string;
  manufacturing_date: string;
  expiry_date: string;
  supplier_id?: number | null;
  storage_condition: string;
  unit_cost: number;
  status: string;
  medicine_name?: string;
  medicine_generic_code?: string;
  medicine_strength?: string;
  medicine_dosage_form?: string;
  medicine_criticality?: string;
  facility_name?: string;
  facility_code?: string;
  supplier_name?: string;
  days_until_expiry?: number;
}

export interface InventoryTransaction {
  id: number;
  batch_id: number;
  facility_id: number;
  medicine_id: number;
  transaction_type: string;
  quantity_delta: number;
  reserved_delta: number;
  quantity_before: number;
  quantity_after: number;
  reference_type?: string;
  reference_id?: number;
  notes?: string;
  performed_by_name?: string;
  batch_number?: string;
  facility_name?: string;
  medicine_name?: string;
  created_at: string;
}

export interface DailyForecastPoint {
  date: string;
  historical?: number | null;
  predicted?: number | null;
}

export interface StockoutPrediction {
  id: number;
  facility_id: number;
  facility_name: string;
  facility_code: string;
  medicine_id: number;
  medicine_name: string;
  generic_code: string;
  criticality: string;
  current_usable_stock: number;
  reserved_stock: number;
  incoming_stock: number;
  avg_daily_consumption: number;
  forecast_demand_7d: number;
  forecast_demand_15d: number;
  forecast_demand_30d: number;
  estimated_days_remaining?: number | null;
  predicted_stockout_date?: string | null;
  risk_level: 'critical' | 'high' | 'medium' | 'low';
  forecast_method: string;
  uncertainty_note: string;
  observation_count: number;
  is_insufficient_data: boolean;
  recommended_action: string;
  mae?: number | null;
  rmse?: number | null;
  daily_series: DailyForecastPoint[];
  generated_at: string;
}

export interface ExpiryRisk {
  id: number;
  batch_id: number;
  batch_number: string;
  facility_id: number;
  facility_name: string;
  facility_code: string;
  medicine_id: number;
  medicine_name: string;
  generic_code: string;
  expiry_date: string;
  days_until_expiry: number;
  expiry_bucket: string;
  current_usable_quantity: number;
  expected_consumed_before_expiry: number;
  quantity_at_risk: number;
  potential_wastage_value: number;
  is_transfer_eligible: boolean;
  ineligibility_reason?: string | null;
  recommended_action: string;
  generated_at: string;
}

export interface RedistributionRecommendation {
  id: number;
  source_facility_id: number;
  source_facility_name: string;
  source_facility_code: string;
  destination_facility_id: number;
  destination_facility_name: string;
  destination_facility_code: string;
  medicine_id: number;
  medicine_name: string;
  generic_code: string;
  strength: string;
  dosage_form: string;
  criticality: string;
  batch_id: number;
  batch_number: string;
  donor_available_quantity: number;
  recommended_quantity: number;
  destination_stock_before: number;
  destination_days_before?: number | null;
  destination_days_after?: number | null;
  expected_destination_shortage_date?: string | null;
  distance_km: number;
  estimated_travel_hours: number;
  estimated_transport_cost: number;
  batch_expiry_date: string;
  expiry_risk_units_saved: number;
  priority_score: number;
  risk_reduction_pct: number;
  status: string;
  explanation: string;
  scoring_breakdown: Record<string, number>;
  generated_at: string;
}

export interface TransferItem {
  id: number;
  medicine_id: number;
  medicine_name: string;
  generic_code: string;
  batch_id: number;
  batch_number: string;
  expiry_date: string;
  requested_quantity: number;
  approved_quantity?: number | null;
  dispatched_quantity?: number | null;
  received_quantity?: number | null;
}

export interface TransferHistory {
  id: number;
  from_status?: string | null;
  to_status: string;
  changed_by_name?: string;
  comment?: string;
  created_at: string;
}

export interface TransferRequest {
  id: number;
  transfer_code: string;
  recommendation_id?: number | null;
  source_facility_id: number;
  source_facility_name: string;
  source_facility_code: string;
  destination_facility_id: number;
  destination_facility_name: string;
  destination_facility_code: string;
  status: string;
  priority: string;
  distance_km?: number | null;
  estimated_travel_hours?: number | null;
  estimated_transport_cost?: number | null;
  requested_by_name?: string;
  approved_by_name?: string;
  rejection_reason?: string | null;
  notes?: string | null;
  expected_arrival_at?: string | null;
  dispatched_at?: string | null;
  received_at?: string | null;
  created_at: string;
  items: TransferItem[];
  status_history: TransferHistory[];
}

export interface ProcurementRecommendation {
  facility_id: number;
  facility_name: string;
  facility_code: string;
  medicine_id: number;
  medicine_name: string;
  generic_code: string;
  criticality: string;
  current_usable_stock: number;
  reserved_stock: number;
  incoming_po_stock: number;
  incoming_transfer_stock: number;
  covered_by_redistribution: number;
  avg_daily_demand: number;
  forecast_demand_30d: number;
  safety_stock: number;
  lead_time_days: number;
  reorder_point: number;
  suggested_order_quantity: number;
  min_order_quantity: number;
  pack_size: number;
  supplier_id?: number | null;
  supplier_name?: string;
  estimated_cost: number;
  expected_delivery_date: string;
  priority: string;
  reason: string;
}

export interface PurchaseOrder {
  id: number;
  po_number: string;
  facility_id: number;
  facility_name: string;
  supplier_id: number;
  supplier_name: string;
  status: string;
  priority: string;
  total_estimated_cost: number;
  expected_delivery_date?: string | null;
  reason?: string;
  created_at: string;
  items: Array<{
    id: number;
    medicine_id: number;
    medicine_name: string;
    suggested_quantity: number;
    ordered_quantity: number;
    received_quantity: number;
    unit_cost: number;
    line_total: number;
    reorder_point: number;
    reason?: string;
  }>;
}

export interface DashboardData {
  kpis: {
    total_facilities: number;
    total_medicines: number;
    total_available_stock: number;
    critical_stockout_alerts: number;
    predicted_shortages: number;
    near_expiry_batches: number;
    potential_wastage_units: number;
    potential_wastage_value: number;
    surplus_medicine_units: number;
    pending_transfer_requests: number;
    pending_procurement_recommendations: number;
    open_redistribution_recommendations: number;
  };
  facility_distribution: Array<{
    facility_id: number;
    facility_code: string;
    facility_name: string;
    city: string;
    usable_stock: number;
    reserved_stock: number;
    near_expiry_stock: number;
    critical_alerts: number;
  }>;
  shortage_horizons: Array<{ horizon: string; critical: number; at_risk: number }>;
  expiry_distribution: Array<{
    bucket: string;
    label: string;
    batch_count: number;
    units_at_risk: number;
    wastage_value: number;
  }>;
  consumption_trends: Array<{ date: string; quantity: number }>;
  redistribution_activity: Array<{ status: string; count: number }>;
  procurement_requirements: Array<{
    medicine: string;
    suggested_qty: number;
    estimated_cost: number;
    priority: string;
  }>;
  critical_indicators: Array<{
    facility_id: number;
    facility_name: string;
    facility_code: string;
    medicine_id: number;
    medicine_name: string;
    criticality: string;
    usable_stock: number;
    avg_daily: number;
    days_remaining?: number | null;
    risk_level: string;
  }>;
}

export interface AssistantResponse {
  query: string;
  intent: string;
  summary: string;
  sections: Array<{
    category: string;
    title: string;
    items: Array<Record<string, unknown>>;
  }>;
  limitations_disclaimer: string;
  suggested_followups: string[];
}

export interface NotificationItem {
  id: number;
  title: string;
  message: string;
  severity: string;
  category: string;
  link?: string;
  is_read: boolean;
  facility_id?: number | null;
  created_at: string;
}

export interface SystemSetting {
  key: string;
  value: string;
  value_type: string;
  description?: string;
  updated_at: string;
}
