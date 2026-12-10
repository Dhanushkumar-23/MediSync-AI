import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  Activity,
  AlertTriangle,
  ArrowLeftRight,
  Building2,
  Clock,
  Package,
  Pill,
  ShoppingCart,
  TrendingDown,
  TrendingUp,
  Truck,
} from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api, extractErrorMessage } from '@/services/api';
import { DashboardData, Facility, MedicineCategory } from '@/types';
import {
  Card,
  CardHeader,
  ErrorState,
  Input,
  LoadingState,
  RiskBadge,
  Select,
} from '@/components/ui';

const PIE_COLORS = ['#0f2544', '#1a4278', '#10b981', '#f59e0b', '#ef4444', '#6366f1'];

export const DashboardPage: React.FC = () => {
  const navigate = useNavigate();
  const [facilityId, setFacilityId] = useState<string>('');
  const [categoryId, setCategoryId] = useState<string>('');
  const [days, setDays] = useState<number>(30);
  const [search, setSearch] = useState<string>('');

  const { data: facilitiesRes } = useQuery({
    queryKey: ['facilities-list-brief'],
    queryFn: async () => (await api.get<{ items: Facility[] }>('/facilities?page_size=50')).data,
  });

  const { data: categories = [] } = useQuery({
    queryKey: ['medicine-categories'],
    queryFn: async () => (await api.get<MedicineCategory[]>('/medicines/categories')).data,
  });

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['dashboard-analytics', facilityId, categoryId, days, search],
    queryFn: async () => {
      const params = new URLSearchParams({ days: String(days) });
      if (facilityId) params.set('facility_id', facilityId);
      if (categoryId) params.set('category_id', categoryId);
      if (search.trim()) params.set('search', search.trim());
      return (await api.get<DashboardData>(`/analytics/dashboard?${params.toString()}`)).data;
    },
  });

  if (isLoading) return <LoadingState message="Computing network-wide supply intelligence..." />;
  if (isError || !data) return <ErrorState message={extractErrorMessage(error)} onRetry={() => refetch()} />;

  const k = data.kpis;
  const kpiCards = [
    {
      label: 'Healthcare Facilities',
      value: k.total_facilities,
      sub: 'Active network nodes',
      icon: Building2,
      tone: 'text-navy-700 bg-navy-50',
      to: '/facilities',
    },
    {
      label: 'Medicines Tracked',
      value: k.total_medicines,
      sub: 'Generic specifications',
      icon: Pill,
      tone: 'text-sky-700 bg-sky-50',
      to: '/medicines',
    },
    {
      label: 'Total Usable Stock',
      value: k.total_available_stock.toLocaleString(),
      sub: 'Available across batches',
      icon: Package,
      tone: 'text-emerald-700 bg-emerald-50',
      to: '/inventory',
    },
    {
      label: 'Critical Stockout Alerts',
      value: k.critical_stockout_alerts,
      sub: 'Immediate shortage risk',
      icon: AlertTriangle,
      tone: 'text-red-700 bg-red-50',
      to: '/predictions?risk=critical',
    },
    {
      label: 'Predicted Shortages',
      value: k.predicted_shortages,
      sub: 'Critical / High / Medium',
      icon: Activity,
      tone: 'text-amber-700 bg-amber-50',
      to: '/predictions',
    },
    {
      label: 'Near-Expiry Batches',
      value: k.near_expiry_batches,
      sub: 'Expiring within 60 days',
      icon: Clock,
      tone: 'text-amber-700 bg-amber-50',
      to: '/expiry',
    },
    {
      label: 'Potential Wastage Risk',
      value: `${k.potential_wastage_units.toLocaleString()} units`,
      sub: `Est. INR ${k.potential_wastage_value.toLocaleString()}`,
      icon: TrendingDown,
      tone: 'text-red-700 bg-red-50',
      to: '/expiry',
    },
    {
      label: 'Surplus Availability',
      value: `${k.surplus_medicine_units.toLocaleString()} units`,
      sub: `${k.open_redistribution_recommendations} AI transfer matches`,
      icon: TrendingUp,
      tone: 'text-emerald-700 bg-emerald-50',
      to: '/redistribution',
    },
    {
      label: 'Pending Transfers',
      value: k.pending_transfer_requests,
      sub: 'Active workflow pipeline',
      icon: Truck,
      tone: 'text-navy-700 bg-navy-50',
      to: '/transfers',
    },
    {
      label: 'Procurement Needed',
      value: k.pending_procurement_recommendations,
      sub: 'After redistribution check',
      icon: ShoppingCart,
      tone: 'text-violet-700 bg-violet-50',
      to: '/procurement',
    },
  ];

  return (
    <div className="space-y-6">
      {/* Header + Filters */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Executive Supply Intelligence Dashboard</h1>
          <p className="text-xs text-slate-500">
            Real-time multi-facility stock visibility, predictive shortage alerts, expiry wastage risk, and redistribution readiness
          </p>
        </div>
        <div className="grid w-full grid-cols-1 gap-2.5 sm:grid-cols-4 lg:w-auto">
          <Select value={facilityId} onChange={(e) => setFacilityId(e.target.value)} aria-label="Filter by facility">
            <option value="">All Facilities</option>
            {(facilitiesRes?.items || []).map((f) => (
              <option key={f.id} value={f.id}>
                {f.code} — {f.city}
              </option>
            ))}
          </Select>
          <Select value={categoryId} onChange={(e) => setCategoryId(e.target.value)} aria-label="Filter by category">
            <option value="">All Categories</option>
            {categories.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </Select>
          <Select value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label="Date window">
            <option value={7}>Last 7 Days</option>
            <option value={15}>Last 15 Days</option>
            <option value={30}>Last 30 Days</option>
            <option value={90}>Last 90 Days</option>
          </Select>
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter medicine..."
            aria-label="Filter medicine"
          />
        </div>
      </div>

      {/* 10 Clickable KPI Cards */}
      <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-5">
        {kpiCards.map((c) => {
          const Icon = c.icon;
          return (
            <Card key={c.label} onClick={() => navigate(c.to)} className="p-4">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="text-xs font-medium text-slate-500">{c.label}</p>
                  <p className="mt-1.5 text-xl font-bold text-slate-900">{c.value}</p>
                  <p className="mt-0.5 text-[11px] text-slate-500">{c.sub}</p>
                </div>
                <div className={`rounded-xl p-2 ${c.tone}`}>
                  <Icon className="h-4 w-4" />
                </div>
              </div>
            </Card>
          );
        })}
      </div>

      {/* Charts Row 1: Inventory Distribution & Shortage Horizons */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <Card className="lg:col-span-7">
          <CardHeader
            title="Facility-wise Stock Availability & Near-Expiry Exposure"
            subtitle="Usable vs reserved vs 30-day near-expiry inventory across facilities"
          />
          <div className="h-72 p-4">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.facility_distribution}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="facility_code" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="usable_stock" name="Usable Stock" fill="#1a4278" radius={[4, 4, 0, 0]} />
                <Bar dataKey="near_expiry_stock" name="Expiring <=30d" fill="#f59e0b" radius={[4, 4, 0, 0]} />
                <Bar dataKey="reserved_stock" name="Reserved" fill="#64748b" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="lg:col-span-5">
          <CardHeader
            title="Predicted Shortages (7 / 15 / 30 Days)"
            subtitle="Facility-medicine pairs projected to run out within horizon"
          />
          <div className="h-72 p-4">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.shortage_horizons}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="horizon" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="critical" name="Critical / High" fill="#ef4444" radius={[4, 4, 0, 0]} />
                <Bar dataKey="at_risk" name="Total At Risk" fill="#f59e0b" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      {/* Charts Row 2: Consumption Trend & Expiry Risk Distribution */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <Card className="lg:col-span-7">
          <CardHeader
            title={`Network Consumption Trend (${days} Days)`}
            subtitle="Aggregated daily dispensed units from historical consumption records"
          />
          <div className="h-64 p-4">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={data.consumption_trends}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="date" tick={{ fontSize: 10 }} tickFormatter={(v) => String(v).slice(5)} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Area type="monotone" dataKey="quantity" name="Units Consumed" stroke="#0f766e" fill="#99f6e4" fillOpacity={0.5} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="lg:col-span-5">
          <CardHeader
            title="Medicine Expiry Risk Distribution"
            subtitle="Batches & projected unused units by expiry horizon"
          />
          <div className="h-64 p-4">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.expiry_distribution}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="label" tick={{ fontSize: 10 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="batch_count" name="Batches" fill="#1a4278" radius={[4, 4, 0, 0]} />
                <Bar dataKey="units_at_risk" name="Units at Risk" fill="#ef4444" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      {/* Charts Row 3: Redistribution Activity & Procurement Requirements */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <Card className="lg:col-span-5">
          <CardHeader title="Redistribution & Transfer Activity" subtitle="Pipeline breakdown by transfer status" />
          <div className="h-64 p-4">
            {data.redistribution_activity.length === 0 ? (
              <div className="flex h-full flex-col items-center justify-center text-center text-xs text-slate-500">
                <ArrowLeftRight className="mb-2 h-8 w-8 text-slate-300" />
                No formal transfers initiated yet. Visit Redistribution to convert AI recommendations into transfer requests.
              </div>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={data.redistribution_activity}
                    dataKey="count"
                    nameKey="status"
                    cx="50%"
                    cy="50%"
                    outerRadius={80}
                    label
                  >
                    {data.redistribution_activity.map((_, idx) => (
                      <Cell key={idx} fill={PIE_COLORS[idx % PIE_COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                </PieChart>
              </ResponsiveContainer>
            )}
          </div>
        </Card>

        <Card className="lg:col-span-7">
          <CardHeader
            title="Top Procurement Requirements (Post-Redistribution)"
            subtitle="Suggested order quantities where redistribution cannot fully cover horizon demand"
          />
          <div className="h-64 p-4">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.procurement_requirements} layout="vertical">
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis type="number" tick={{ fontSize: 11 }} />
                <YAxis type="category" dataKey="medicine" width={170} tick={{ fontSize: 10 }} />
                <Tooltip />
                <Bar dataKey="suggested_qty" name="Suggested Qty" fill="#4f46e5" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      {/* Critical Medicine Risk Indicators Table */}
      <Card>
        <CardHeader
          title="Critical Medicine Risk Indicators"
          subtitle="Highest-urgency facility-medicine pairs sorted by days remaining"
          action={
            <button onClick={() => navigate('/redistribution')} className="text-xs font-semibold text-navy-700 hover:underline">
              View Redistribution Matches →
            </button>
          }
        />
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-slate-600">
              <tr>
                <th className="px-5 py-3 font-semibold">Facility</th>
                <th className="px-5 py-3 font-semibold">Medicine</th>
                <th className="px-5 py-3 font-semibold">Criticality</th>
                <th className="px-5 py-3 font-semibold">Usable Stock</th>
                <th className="px-5 py-3 font-semibold">Avg Daily Demand</th>
                <th className="px-5 py-3 font-semibold">Est. Days Left</th>
                <th className="px-5 py-3 font-semibold">Risk</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data.critical_indicators.map((item, idx) => (
                <tr key={idx} className="hover:bg-slate-50">
                  <td className="px-5 py-3 font-medium text-slate-900">{item.facility_name}</td>
                  <td className="px-5 py-3 text-slate-700">{item.medicine_name}</td>
                  <td className="px-5 py-3 capitalize text-slate-600">{item.criticality}</td>
                  <td className="px-5 py-3 font-semibold text-slate-900">{item.usable_stock}</td>
                  <td className="px-5 py-3 text-slate-600">{item.avg_daily} / day</td>
                  <td className="px-5 py-3 font-semibold text-slate-900">
                    {item.days_remaining != null ? `${item.days_remaining} days` : 'N/A'}
                  </td>
                  <td className="px-5 py-3">
                    <RiskBadge risk={item.risk_level} />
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
