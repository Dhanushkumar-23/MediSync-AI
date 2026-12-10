import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { ArrowLeft, MapPin, Phone, Mail, Package } from 'lucide-react';
import { useNavigate, useParams } from 'react-router-dom';
import { api, extractErrorMessage } from '@/services/api';
import { Facility, InventoryBatch, StockoutPrediction } from '@/types';
import { Card, CardHeader, ErrorState, LoadingState, RiskBadge, StatusBadge, Button } from '@/components/ui';

export const FacilityDetailPage: React.FC = () => {
  const { id } = useParams();
  const navigate = useNavigate();

  const { data: facility, isLoading, isError, error } = useQuery({
    queryKey: ['facility', id],
    queryFn: async () => (await api.get<Facility>(`/facilities/${id}`)).data,
  });

  const { data: batches = [] } = useQuery({
    queryKey: ['facility-inventory', id],
    queryFn: async () => (await api.get<InventoryBatch[]>(`/inventory/facility/${id}`)).data,
  });

  const { data: preds = [] } = useQuery({
    queryKey: ['facility-preds', id],
    queryFn: async () => (await api.get<StockoutPrediction[]>(`/predictions/stockouts?facility_id=${id}`)).data,
  });

  if (isLoading) return <LoadingState />;
  if (isError || !facility) return <ErrorState message={extractErrorMessage(error)} />;

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <Button size="sm" variant="outline" onClick={() => navigate('/facilities')}>
          <ArrowLeft className="h-4 w-4" /> Back
        </Button>
        <div>
          <div className="flex items-center gap-2">
            <span className="font-mono text-xs font-bold text-navy-700">{facility.code}</span>
            <StatusBadge status={facility.operating_status} />
          </div>
          <h1 className="text-xl font-bold text-slate-900">{facility.name}</h1>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-4">
        <Card className="p-4">
          <p className="text-xs text-slate-500">Location & Type</p>
          <p className="mt-1 text-sm font-semibold text-slate-900">{facility.facility_type}</p>
          <p className="mt-1 flex items-center gap-1 text-xs text-slate-600">
            <MapPin className="h-3.5 w-3.5" /> {facility.address}, {facility.city}
          </p>
        </Card>
        <Card className="p-4">
          <p className="text-xs text-slate-500">Facility Contact</p>
          <p className="mt-1 text-sm font-semibold text-slate-900">{facility.contact_person}</p>
          <p className="mt-1 flex items-center gap-1 text-xs text-slate-600">
            <Phone className="h-3.5 w-3.5" /> {facility.contact_phone}
          </p>
          <p className="flex items-center gap-1 text-xs text-slate-600">
            <Mail className="h-3.5 w-3.5" /> {facility.contact_email}
          </p>
        </Card>
        <Card className="p-4">
          <p className="text-xs text-slate-500">Usable Stock & Utilization</p>
          <p className="mt-1 text-xl font-bold text-slate-900">{facility.stats?.usable_units ?? 0} units</p>
          <p className="mt-1 text-xs text-slate-500">
            {facility.stats?.utilization_pct ?? 0}% of {facility.storage_capacity.toLocaleString()} capacity
          </p>
        </Card>
        <Card className="p-4">
          <p className="text-xs text-slate-500">Risk & Surplus Summary</p>
          <p className="mt-1 text-sm font-semibold text-red-600">{facility.stats?.critical_stockouts ?? 0} Critical Alerts</p>
          <p className="text-sm font-semibold text-emerald-600">{facility.stats?.surplus_medicines ?? 0} Surplus Medicines</p>
          {facility.assigned_administrators && facility.assigned_administrators.length > 0 && (
            <p className="mt-2 text-[11px] text-slate-500">
              Assigned: {facility.assigned_administrators.map((a) => `${a.full_name} (${a.role_name})`).join(', ')}
            </p>
          )}
        </Card>
      </div>

      {/* Stockout Risk Table for Facility */}
      <Card>
        <CardHeader title="Facility Stockout Intelligence" subtitle="Current stock vs predicted demand for this facility" />
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-slate-600">
              <tr>
                <th className="px-4 py-2.5">Medicine</th>
                <th className="px-4 py-2.5">Usable Stock</th>
                <th className="px-4 py-2.5">Avg Daily Demand</th>
                <th className="px-4 py-2.5">Days Remaining</th>
                <th className="px-4 py-2.5">Method</th>
                <th className="px-4 py-2.5">Risk</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {preds.map((p) => (
                <tr key={p.id} className="hover:bg-slate-50">
                  <td className="px-4 py-2.5 font-medium text-slate-900">{p.medicine_name}</td>
                  <td className="px-4 py-2.5 font-semibold">{p.current_usable_stock}</td>
                  <td className="px-4 py-2.5">{p.avg_daily_consumption}/day</td>
                  <td className="px-4 py-2.5">{p.estimated_days_remaining ?? '—'} days</td>
                  <td className="px-4 py-2.5 text-slate-500">{p.forecast_method}</td>
                  <td className="px-4 py-2.5">
                    <RiskBadge risk={p.risk_level} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {/* Facility Batches */}
      <Card>
        <CardHeader
          title={`Facility Inventory Batches (${batches.length})`}
          subtitle="FEFO-ordered batch-level inventory"
          action={
            <Button size="sm" variant="outline" onClick={() => navigate('/inventory')}>
              <Package className="h-3.5 w-3.5" /> Manage Stock
            </Button>
          }
        />
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-slate-600">
              <tr>
                <th className="px-4 py-2.5">Batch #</th>
                <th className="px-4 py-2.5">Medicine</th>
                <th className="px-4 py-2.5">Current</th>
                <th className="px-4 py-2.5">Reserved</th>
                <th className="px-4 py-2.5">Usable</th>
                <th className="px-4 py-2.5">Expiry Date</th>
                <th className="px-4 py-2.5">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {batches.map((b) => (
                <tr key={b.id} className="cursor-pointer hover:bg-slate-50" onClick={() => navigate(`/inventory/batches/${b.id}`)}>
                  <td className="px-4 py-2.5 font-mono font-semibold text-navy-700">{b.batch_number}</td>
                  <td className="px-4 py-2.5">{b.medicine_name}</td>
                  <td className="px-4 py-2.5">{b.current_quantity}</td>
                  <td className="px-4 py-2.5">{b.reserved_quantity}</td>
                  <td className="px-4 py-2.5 font-bold">{b.usable_available_quantity}</td>
                  <td className="px-4 py-2.5">{b.expiry_date}</td>
                  <td className="px-4 py-2.5">
                    <StatusBadge status={b.status} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
};
