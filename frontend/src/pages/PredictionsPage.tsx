import React, { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Activity, AlertTriangle, Play } from 'lucide-react';
import { useSearchParams } from 'react-router-dom';
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api, extractErrorMessage } from '@/services/api';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/components/ToastContext';
import { Facility, StockoutPrediction } from '@/types';
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  ErrorState,
  Input,
  LoadingState,
  Pagination,
  RiskBadge,
  Select,
} from '@/components/ui';

export const PredictionsPage: React.FC = () => {
  const { hasRole } = useAuth();
  const { addToast } = useToast();
  const [params] = useSearchParams();
  const queryClient = useQueryClient();

  const [facilityId, setFacilityId] = useState('');
  const [riskFilter, setRiskFilter] = useState(params.get('risk') || '');
  const [horizonDays, setHorizonDays] = useState('');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [method, setMethod] = useState('auto');
  const [selectedPred, setSelectedPred] = useState<StockoutPrediction | null>(null);

  const canRun = hasRole('super_admin', 'facility_admin', 'pharmacist', 'supply_chain_manager');

  const { data: facilitiesRes } = useQuery({
    queryKey: ['facilities-brief'],
    queryFn: async () => (await api.get<{ items: Facility[] }>('/facilities?page_size=50')).data,
  });

  const { data: predictions = [], isLoading, isError, error, refetch } = useQuery({
    queryKey: ['predictions', facilityId, riskFilter, horizonDays],
    queryFn: async () => {
      const p = new URLSearchParams();
      if (facilityId) p.set('facility_id', facilityId);
      if (riskFilter) p.set('risk_level', riskFilter);
      if (horizonDays) p.set('horizon_days', horizonDays);
      return (await api.get<StockoutPrediction[]>(`/predictions/stockouts?${p.toString()}`)).data;
    },
  });

  const runMutation = useMutation({
    mutationFn: () =>
      api.post('/predictions/run', {
        facility_id: facilityId ? Number(facilityId) : null,
        method,
      }),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ['predictions'] });
      queryClient.invalidateQueries({ queryKey: ['dashboard-analytics'] });
      addToast(res.data.message || 'Forecasts recalculated.', 'success');
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const filteredPredictions = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return predictions;
    return predictions.filter(
      (p) =>
        p.medicine_name.toLowerCase().includes(q) ||
        p.generic_code.toLowerCase().includes(q) ||
        p.facility_name.toLowerCase().includes(q) ||
        p.facility_code.toLowerCase().includes(q)
    );
  }, [predictions, search]);

  const pageSize = 20;
  const pagedPredictions = useMemo(
    () => filteredPredictions.slice((page - 1) * pageSize, page * pageSize),
    [filteredPredictions, page]
  );

  const activePred = selectedPred || filteredPredictions[0] || null;

  if (isLoading) return <LoadingState message="Loading predictive stockout intelligence..." />;
  if (isError) return <ErrorState message={extractErrorMessage(error)} onRetry={() => refetch()} />;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Predictive Stockout Intelligence</h1>
          <p className="text-xs text-slate-500">
            Multi-method demand forecasting (SMA, WMA, Exponential Smoothing, Ridge ML) with real holdout errors & data-sufficiency flags
          </p>
        </div>
        {canRun && (
          <div className="flex items-center gap-2">
            <Select value={method} onChange={(e) => setMethod(e.target.value)} className="w-52">
              <option value="auto">Auto-Select Best Model</option>
              <option value="sma">Simple Moving Average</option>
              <option value="wma">Weighted Moving Average</option>
              <option value="exponential_smoothing">Exponential Smoothing</option>
              <option value="ml_regression">ML Ridge Regression</option>
            </Select>
            <Button onClick={() => runMutation.mutate()} disabled={runMutation.isPending}>
              <Play className="h-3.5 w-3.5" /> {runMutation.isPending ? 'Running...' : 'Run Forecasting'}
            </Button>
          </div>
        )}
      </div>

      {/* Filters */}
      <Card className="p-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
          <Input
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search medicine or facility..."
          />
          <Select
            value={facilityId}
            onChange={(e) => {
              setFacilityId(e.target.value);
              setPage(1);
            }}
          >
            <option value="">All Facilities</option>
            {(facilitiesRes?.items || []).map((f) => (
              <option key={f.id} value={f.id}>
                {f.code} — {f.name}
              </option>
            ))}
          </Select>
          <Select
            value={riskFilter}
            onChange={(e) => {
              setRiskFilter(e.target.value);
              setPage(1);
            }}
          >
            <option value="">All Risk Levels</option>
            <option value="critical">Critical</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </Select>
          <Select
            value={horizonDays}
            onChange={(e) => {
              setHorizonDays(e.target.value);
              setPage(1);
            }}
          >
            <option value="">All Horizons</option>
            <option value="7">Stockout within 7 Days</option>
            <option value="15">Stockout within 15 Days</option>
            <option value="30">Stockout within 30 Days</option>
          </Select>
        </div>
      </Card>

      {/* Selected Prediction Chart + Explanation */}
      {activePred && (
        <Card>
          <CardHeader
            title={`Historical vs Predicted Demand — ${activePred.medicine_name} @ ${activePred.facility_name}`}
            subtitle={`Method: ${activePred.forecast_method} · ${activePred.uncertainty_note}`}
            action={<RiskBadge risk={activePred.risk_level} />}
          />
          <div className="grid grid-cols-1 gap-4 p-5 lg:grid-cols-12">
            <div className="h-64 lg:col-span-8">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={activePred.daily_series}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="date" tick={{ fontSize: 10 }} tickFormatter={(v) => String(v).slice(5)} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Line type="monotone" dataKey="historical" name="Historical Consumption" stroke="#1a4278" strokeWidth={2} dot={false} />
                  <Line type="monotone" dataKey="predicted" name="Forecasted Demand" stroke="#10b981" strokeWidth={2} strokeDasharray="5 4" dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
            <div className="space-y-3 rounded-xl bg-slate-50 p-4 text-xs lg:col-span-4">
              <div className="flex justify-between">
                <span className="text-slate-500">Usable Stock:</span>
                <span className="font-bold text-slate-900">{activePred.current_usable_stock} units</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">Incoming Replenishment:</span>
                <span className="font-semibold text-navy-700">{activePred.incoming_stock} units</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">Forecast Avg Daily Demand:</span>
                <span className="font-semibold">{activePred.avg_daily_consumption} / day</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">7d / 15d / 30d Demand:</span>
                <span className="font-semibold">
                  {activePred.forecast_demand_7d} / {activePred.forecast_demand_15d} / {activePred.forecast_demand_30d}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">Est. Days Remaining:</span>
                <span className="font-bold text-red-700">
                  {activePred.estimated_days_remaining != null ? `${activePred.estimated_days_remaining} days` : '90+ days'}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">Projected Stockout Date:</span>
                <span className="font-semibold">{activePred.predicted_stockout_date || 'None in 90d'}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">Holdout Accuracy (MAE / RMSE):</span>
                <span className="font-semibold">
                  {activePred.mae != null ? `${activePred.mae} / ${activePred.rmse}` : 'Insufficient data'}
                </span>
              </div>
              {activePred.is_insufficient_data && (
                <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 p-2 text-[11px] text-amber-800">
                  <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  <span>Insufficient historical observations ({activePred.observation_count} days).</span>
                </div>
              )}
              <div className="border-t border-slate-200 pt-2 text-[11px] text-slate-700">
                <strong>Recommended Action:</strong> {activePred.recommended_action}
              </div>
            </div>
          </div>
        </Card>
      )}

      {/* Predictions Table */}
      {filteredPredictions.length === 0 ? (
        <EmptyState title="No predictions matched" description="Adjust filters or run the forecasting engine." />
      ) : (
        <Card>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-4 py-3">Facility</th>
                  <th className="px-4 py-3">Medicine</th>
                  <th className="px-4 py-3">Usable / Incoming</th>
                  <th className="px-4 py-3">Avg Daily</th>
                  <th className="px-4 py-3">Days Left</th>
                  <th className="px-4 py-3">Stockout Date</th>
                  <th className="px-4 py-3">Method (Obs)</th>
                  <th className="px-4 py-3">Risk</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {pagedPredictions.map((p) => (
                  <tr
                    key={p.id}
                    onClick={() => setSelectedPred(p)}
                    className={`cursor-pointer hover:bg-slate-50 ${
                      activePred?.id === p.id ? 'bg-sky-50/60' : ''
                    }`}
                  >
                    <td className="px-4 py-3 font-medium text-slate-900">{p.facility_code}</td>
                    <td className="px-4 py-3">
                      <div className="font-semibold text-slate-900">{p.medicine_name}</div>
                      <div className="text-[11px] text-slate-500">{p.criticality}</div>
                    </td>
                    <td className="px-4 py-3">
                      <span className="font-bold">{p.current_usable_stock}</span> /{' '}
                      <span className="text-navy-700">{p.incoming_stock}</span>
                    </td>
                    <td className="px-4 py-3">{p.avg_daily_consumption}/day</td>
                    <td className="px-4 py-3 font-semibold">
                      {p.estimated_days_remaining != null ? `${p.estimated_days_remaining}d` : '90+d'}
                    </td>
                    <td className="px-4 py-3">{p.predicted_stockout_date || '—'}</td>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-1.5">
                        <Badge tone="slate">{p.forecast_method}</Badge>
                        {p.is_insufficient_data && <Badge tone="amber">Low Data ({p.observation_count}d)</Badge>}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <RiskBadge risk={p.risk_level} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination page={page} pageSize={pageSize} total={filteredPredictions.length} onPageChange={setPage} />
        </Card>
      )}
    </div>
  );
};
