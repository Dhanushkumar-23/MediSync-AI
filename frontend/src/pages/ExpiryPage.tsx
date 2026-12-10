import React, { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, ArrowRight } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { api, extractErrorMessage } from '@/services/api';
import { ExpiryRisk, Facility } from '@/types';
import { Badge, Button, Card, CardHeader, EmptyState, ErrorState, Input, LoadingState, Pagination, Select } from '@/components/ui';

export const ExpiryPage: React.FC = () => {
  const navigate = useNavigate();
  const [facilityId, setFacilityId] = useState('');
  const [bucket, setBucket] = useState('');
  const [onlyAtRisk, setOnlyAtRisk] = useState(false);
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);

  const { data: facilitiesRes } = useQuery({
    queryKey: ['facilities-brief'],
    queryFn: async () => (await api.get<{ items: Facility[] }>('/facilities?page_size=50')).data,
  });

  const { data: risks = [], isLoading, isError, error, refetch } = useQuery({
    queryKey: ['expiry-risks', facilityId, bucket, onlyAtRisk],
    queryFn: async () => {
      const p = new URLSearchParams();
      if (facilityId) p.set('facility_id', facilityId);
      if (bucket) p.set('bucket', bucket);
      if (onlyAtRisk) p.set('only_at_risk', 'true');
      return (await api.get<ExpiryRisk[]>(`/predictions/expiry?${p.toString()}`)).data;
    },
  });

  const filteredRisks = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return risks;
    return risks.filter(
      (r) =>
        r.medicine_name.toLowerCase().includes(q) ||
        r.batch_number.toLowerCase().includes(q) ||
        r.facility_code.toLowerCase().includes(q)
    );
  }, [risks, search]);

  const pageSize = 20;
  const pagedRisks = useMemo(
    () => filteredRisks.slice((page - 1) * pageSize, page * pageSize),
    [filteredRisks, page]
  );

  const summary = useMemo(() => {
    const expired = risks.filter((r) => r.expiry_bucket === 'expired').length;
    const within30 = risks.filter((r) => ['expiring_7d', 'expiring_15d', 'expiring_30d'].includes(r.expiry_bucket)).length;
    const unitsAtRisk = risks.reduce((acc, r) => acc + r.quantity_at_risk, 0);
    const valueAtRisk = risks.reduce((acc, r) => acc + r.potential_wastage_value, 0);
    return { expired, within30, unitsAtRisk, valueAtRisk };
  }, [risks]);

  const bucketChart = useMemo(() => {
    const order = ['expired', 'expiring_7d', 'expiring_15d', 'expiring_30d', 'expiring_60d', 'expiring_90d', 'safe'];
    return order.map((b) => {
      const m = risks.filter((r) => r.expiry_bucket === b);
      return {
        bucket: b.replace('expiring_', '<='),
        batches: m.length,
        unitsAtRisk: m.reduce((s, r) => s + r.quantity_at_risk, 0),
      };
    });
  }, [risks]);

  if (isLoading) return <LoadingState message="Analyzing batch expiry and FEFO consumption..." />;
  if (isError) return <ErrorState message={extractErrorMessage(error)} onRetry={() => refetch()} />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900">Medicine Expiry Intelligence & Wastage Prevention</h1>
        <p className="text-xs text-slate-500">
          FEFO-projected local consumption before expiry, financial wastage exposure, and eligible redistribution candidates
        </p>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-4">
        <Card className="p-4">
          <div className="text-xs text-slate-500">Expired Batches (Quarantine)</div>
          <div className="mt-1 text-2xl font-bold text-red-600">{summary.expired}</div>
        </Card>
        <Card className="p-4">
          <div className="text-xs text-slate-500">Expiring Within 30 Days</div>
          <div className="mt-1 text-2xl font-bold text-amber-600">{summary.within30}</div>
        </Card>
        <Card className="p-4">
          <div className="text-xs text-slate-500">Projected Unused Units</div>
          <div className="mt-1 text-2xl font-bold text-slate-900">{summary.unitsAtRisk.toLocaleString()}</div>
        </Card>
        <Card className="p-4">
          <div className="text-xs text-slate-500">Potential Wastage Value</div>
          <div className="mt-1 text-2xl font-bold text-red-700">INR {summary.valueAtRisk.toLocaleString()}</div>
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <Card className="lg:col-span-8">
          <CardHeader title="Expiry Risk Horizon Breakdown" subtitle="Batches and units projected to expire unused under FEFO" />
          <div className="h-60 p-4">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={bucketChart}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="bucket" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="batches" name="Batches" fill="#1a4278" radius={[4, 4, 0, 0]} />
                <Bar dataKey="unitsAtRisk" name="Units At Risk" fill="#ef4444" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="flex flex-col justify-between p-5 lg:col-span-4">
          <div className="space-y-3">
            <h3 className="text-sm font-semibold text-slate-900">Filter Expiry Intelligence</h3>
            <Input
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
              placeholder="Search batch or medicine..."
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
              value={bucket}
              onChange={(e) => {
                setBucket(e.target.value);
                setPage(1);
              }}
            >
              <option value="">All Expiry Windows</option>
              <option value="expired">Already Expired</option>
              <option value="expiring_7d">Expiring &lt;= 7 Days</option>
              <option value="expiring_15d">Expiring 8–15 Days</option>
              <option value="expiring_30d">Expiring 16–30 Days</option>
              <option value="expiring_60d">Expiring 31–60 Days</option>
              <option value="expiring_90d">Expiring 61–90 Days</option>
              <option value="safe">Safe (&gt; 90 Days)</option>
            </Select>
            <label className="flex items-center gap-2 text-xs text-slate-700">
              <input type="checkbox" checked={onlyAtRisk} onChange={(e) => setOnlyAtRisk(e.target.checked)} />
              Show only batches with units at wastage risk
            </label>
          </div>
          <div className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-[11px] text-amber-900">
            <div className="flex items-center gap-1.5 font-semibold">
              <AlertTriangle className="h-3.5 w-3.5" /> Safety Rule Enforced
            </div>
            Expired batches and batches with &lt;=3 days remaining shelf life are automatically flagged ineligible for inter-facility transfer.
          </div>
        </Card>
      </div>

      {filteredRisks.length === 0 ? (
        <EmptyState title="No expiry records match filter" description="Adjust filters to inspect other expiry windows." />
      ) : (
        <Card>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-4 py-3">Batch #</th>
                  <th className="px-4 py-3">Facility</th>
                  <th className="px-4 py-3">Medicine</th>
                  <th className="px-4 py-3">Days Left</th>
                  <th className="px-4 py-3">Usable / Exp. Used</th>
                  <th className="px-4 py-3">At Risk (INR)</th>
                  <th className="px-4 py-3">Transfer Eligible</th>
                  <th className="px-4 py-3">Recommended Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {pagedRisks.map((e) => (
                  <tr key={e.id} className="hover:bg-slate-50">
                    <td className="px-4 py-3 font-mono font-semibold text-navy-700">{e.batch_number}</td>
                    <td className="px-4 py-3">{e.facility_code}</td>
                    <td className="px-4 py-3 font-medium text-slate-900">{e.medicine_name}</td>
                    <td className="px-4 py-3">
                      <Badge
                        tone={
                          e.days_until_expiry < 0
                            ? 'red'
                            : e.days_until_expiry <= 15
                            ? 'red'
                            : e.days_until_expiry <= 30
                            ? 'amber'
                            : e.days_until_expiry <= 60
                            ? 'blue'
                            : 'teal'
                        }
                      >
                        {e.days_until_expiry < 0 ? `Expired (${Math.abs(e.days_until_expiry)}d)` : `${e.days_until_expiry}d`}
                      </Badge>
                    </td>
                    <td className="px-4 py-3">
                      {e.current_usable_quantity} / {e.expected_consumed_before_expiry}
                    </td>
                    <td className="px-4 py-3 font-semibold text-red-700">
                      {e.quantity_at_risk} (INR {e.potential_wastage_value.toLocaleString()})
                    </td>
                    <td className="px-4 py-3">
                      <Badge tone={e.is_transfer_eligible ? 'teal' : 'red'}>
                        {e.is_transfer_eligible ? 'Eligible' : 'Restricted'}
                      </Badge>
                    </td>
                    <td className="max-w-xs px-4 py-3 text-slate-600">
                      <div>{e.recommended_action}</div>
                      {e.is_transfer_eligible && e.quantity_at_risk > 0 && (
                        <Button size="sm" variant="ghost" className="mt-1 px-0 text-navy-700" onClick={() => navigate('/redistribution')}>
                          Find Redistribution Match <ArrowRight className="h-3 w-3" />
                        </Button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination page={page} pageSize={pageSize} total={filteredRisks.length} onPageChange={setPage} />
        </Card>
      )}
    </div>
  );
};
