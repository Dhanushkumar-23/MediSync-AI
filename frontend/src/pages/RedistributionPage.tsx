import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowRight, CheckCircle2, RefreshCw, Send, Sparkles } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { api, extractErrorMessage } from '@/services/api';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/components/ToastContext';
import { Facility, RedistributionRecommendation } from '@/types';
import { IndiaNetworkMap } from '@/components/IndiaNetworkMap';
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  ErrorState,
  Input,
  LoadingState,
  Modal,
  Select,
  StatusBadge,
} from '@/components/ui';

export const RedistributionPage: React.FC = () => {
  const { hasRole } = useAuth();
  const { addToast } = useToast();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [statusFilter, setStatusFilter] = useState('');
  const [selectedRec, setSelectedRec] = useState<RedistributionRecommendation | null>(null);
  const [proposeTarget, setProposeTarget] = useState<RedistributionRecommendation | null>(null);
  const [proposeQty, setProposeQty] = useState('1');
  const [proposeNotes, setProposeNotes] = useState('');

  const canAct = hasRole('super_admin', 'facility_admin', 'pharmacist', 'supply_chain_manager');

  const { data: facilitiesRes } = useQuery({
    queryKey: ['facilities-for-map'],
    queryFn: async () => (await api.get<{ items: Facility[] }>('/facilities?page_size=50')).data,
  });

  const { data: recs = [], isLoading, isError, error, refetch } = useQuery({
    queryKey: ['redistribution-recs', statusFilter],
    queryFn: async () => {
      const q = statusFilter ? `?status=${statusFilter}` : '';
      return (await api.get<RedistributionRecommendation[]>(`/redistribution/recommendations${q}`)).data;
    },
  });

  const generateMutation = useMutation({
    mutationFn: () => api.post('/redistribution/generate'),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['redistribution-recs'] });
      addToast('AI redistribution matching refreshed from current stock and forecasts.', 'success');
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const proposeMutation = useMutation({
    mutationFn: () => {
      if (!proposeTarget) throw new Error('No recommendation selected');
      return api.post('/transfers', {
        recommendation_id: proposeTarget.id,
        source_facility_id: proposeTarget.source_facility_id,
        destination_facility_id: proposeTarget.destination_facility_id,
        priority: proposeTarget.priority_score >= 70 ? 'critical' : 'high',
        notes: proposeNotes || `AI redistribution proposal (Score ${proposeTarget.priority_score})`,
        items: [
          {
            medicine_id: proposeTarget.medicine_id,
            batch_id: proposeTarget.batch_id,
            requested_quantity: Number(proposeQty),
          },
        ],
      });
    },
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ['redistribution-recs'] });
      queryClient.invalidateQueries({ queryKey: ['transfers'] });
      addToast(`Transfer proposal ${res.data.transfer_code} created for approval.`, 'success');
      setProposeTarget(null);
      navigate(`/transfers/${res.data.id}`);
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const activeRec = selectedRec || recs[0] || null;

  if (isLoading) return <LoadingState message="Evaluating surplus-to-shortage redistribution matches..." />;
  if (isError) return <ErrorState message={extractErrorMessage(error)} onRetry={() => refetch()} />;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Smart Resource Redistribution Engine</h1>
          <p className="text-xs text-slate-500">
            Matches surplus donor batches to shortage facilities while protecting safety stock, shelf life, and cold-chain transit constraints
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="w-44">
            <option value="">All Statuses</option>
            <option value="recommended">Recommended</option>
            <option value="pending_approval">Pending Approval</option>
            <option value="approved">Approved</option>
            <option value="completed">Completed</option>
            <option value="cancelled">Cancelled</option>
          </Select>
          {canAct && (
            <Button onClick={() => generateMutation.mutate()} disabled={generateMutation.isPending}>
              <RefreshCw className={`h-3.5 w-3.5 ${generateMutation.isPending ? 'animate-spin' : ''}`} />
              Re-Run Optimization
            </Button>
          )}
        </div>
      </div>

      {/* Interactive Corridor Map */}
      <IndiaNetworkMap
        facilities={(facilitiesRes?.items || []).filter((f) => f.is_active)}
        recommendations={recs}
        selectedRecommendationId={activeRec?.id ?? null}
        onSelectRecommendation={(r) => setSelectedRec(r)}
      />

      {/* Selected Recommendation Explainability Card */}
      {activeRec && (
        <Card className="border-navy-200 bg-gradient-to-r from-navy-50/50 to-white p-5">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="space-y-2">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone="navy">Priority Score: {activeRec.priority_score}</Badge>
                <StatusBadge status={activeRec.status} />
                {activeRec.expiry_risk_units_saved > 0 && (
                  <Badge tone="teal">Saves {activeRec.expiry_risk_units_saved} near-expiry units</Badge>
                )}
              </div>
              <h3 className="flex flex-wrap items-center gap-2 text-base font-bold text-slate-900">
                <span>{activeRec.source_facility_name}</span>
                <ArrowRight className="h-4 w-4 text-navy-600" />
                <span>{activeRec.destination_facility_name}</span>
              </h3>
              <p className="text-xs font-medium text-slate-700">
                {activeRec.medicine_name} ({activeRec.strength} {activeRec.dosage_form}) · Batch{' '}
                <span className="font-mono font-semibold">{activeRec.batch_number}</span> (Expires {activeRec.batch_expiry_date})
              </p>
              <p className="max-w-4xl text-xs leading-relaxed text-slate-700">{activeRec.explanation}</p>
            </div>
            <div className="flex flex-col items-end gap-2">
              <div className="rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-right text-xs">
                <div className="text-slate-500">Recommended Qty</div>
                <div className="text-xl font-bold text-navy-800">{activeRec.recommended_quantity} units</div>
                <div className="text-[11px] text-emerald-700">
                  Days cover: {activeRec.destination_days_before ?? '—'}d → {activeRec.destination_days_after ?? '—'}d
                </div>
              </div>
              {canAct && activeRec.status === 'recommended' && (
                <Button
                  onClick={() => {
                    setProposeTarget(activeRec);
                    setProposeQty(String(activeRec.recommended_quantity));
                    setProposeNotes('');
                  }}
                >
                  <Send className="h-3.5 w-3.5" /> Create Transfer Proposal
                </Button>
              )}
            </div>
          </div>

          <div className="mt-4 grid grid-cols-2 gap-2.5 border-t border-slate-200/70 pt-3 text-[11px] sm:grid-cols-4">
            <div className="rounded-lg bg-white p-2.5 shadow-2xs">
              <span className="text-slate-500">Urgency Score:</span>{' '}
              <span className="font-bold text-slate-900">{activeRec.scoring_breakdown?.urgency_score ?? '—'} / 40</span>
            </div>
            <div className="rounded-lg bg-white p-2.5 shadow-2xs">
              <span className="text-slate-500">Criticality Score:</span>{' '}
              <span className="font-bold text-slate-900">{activeRec.scoring_breakdown?.criticality_score ?? '—'} / 20</span>
            </div>
            <div className="rounded-lg bg-white p-2.5 shadow-2xs">
              <span className="text-slate-500">Expiry Savings:</span>{' '}
              <span className="font-bold text-emerald-700">{activeRec.scoring_breakdown?.expiry_saving_score ?? '—'} / 20</span>
            </div>
            <div className="rounded-lg bg-white p-2.5 shadow-2xs">
              <span className="text-slate-500">Transport Efficiency:</span>{' '}
              <span className="font-bold text-navy-700">{activeRec.scoring_breakdown?.transport_efficiency_score ?? '—'} / 20</span>
            </div>
          </div>
        </Card>
      )}

      {/* Recommendations List */}
      {recs.length === 0 ? (
        <EmptyState
          title="No redistribution recommendations"
          description="Either all shortages are covered or run optimization to analyze current stock."
        />
      ) : (
        <Card>
          <CardHeader title={`All Redistribution Recommendations (${recs.length})`} subtitle="Click any row to highlight corridor on the map and inspect scoring" />
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-4 py-3">Score</th>
                  <th className="px-4 py-3">Route (Donor → Dest)</th>
                  <th className="px-4 py-3">Medicine & Batch</th>
                  <th className="px-4 py-3">Rec. Qty</th>
                  <th className="px-4 py-3">Days Before → After</th>
                  <th className="px-4 py-3">Transit (Sim.)</th>
                  <th className="px-4 py-3">Expiry Saved</th>
                  <th className="px-4 py-3">Status</th>
                  {canAct && <th className="px-4 py-3 text-right">Action</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {recs.map((r) => (
                  <tr
                    key={r.id}
                    onClick={() => setSelectedRec(r)}
                    className={`cursor-pointer hover:bg-slate-50 ${activeRec?.id === r.id ? 'bg-amber-50/50' : ''}`}
                  >
                    <td className="px-4 py-3 font-bold text-navy-700">{r.priority_score}</td>
                    <td className="px-4 py-3 font-medium text-slate-900">
                      {r.source_facility_code} → {r.destination_facility_code}
                    </td>
                    <td className="px-4 py-3">
                      <div className="font-medium text-slate-900">{r.medicine_name}</div>
                      <div className="font-mono text-[10px] text-slate-500">
                        {r.batch_number} (exp {r.batch_expiry_date})
                      </div>
                    </td>
                    <td className="px-4 py-3 font-bold">{r.recommended_quantity}</td>
                    <td className="px-4 py-3">
                      <span className="text-red-600">{r.destination_days_before ?? '—'}d</span> →{' '}
                      <span className="font-semibold text-emerald-700">{r.destination_days_after ?? '—'}d</span>
                    </td>
                    <td className="px-4 py-3 text-slate-600">
                      {r.distance_km} km ({r.estimated_travel_hours}h)
                    </td>
                    <td className="px-4 py-3">
                      {r.expiry_risk_units_saved > 0 ? (
                        <Badge tone="teal">{r.expiry_risk_units_saved} units</Badge>
                      ) : (
                        <span className="text-slate-400">0</span>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge status={r.status} />
                    </td>
                    {canAct && (
                      <td className="px-4 py-3 text-right" onClick={(e) => e.stopPropagation()}>
                        {r.status === 'recommended' ? (
                          <Button
                            size="sm"
                            onClick={() => {
                              setProposeTarget(r);
                              setProposeQty(String(r.recommended_quantity));
                              setProposeNotes('');
                            }}
                          >
                            Propose
                          </Button>
                        ) : (
                          <span className="inline-flex items-center gap-1 text-[11px] text-slate-500">
                            <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" /> Tracked
                          </span>
                        )}
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {/* Propose Transfer Modal */}
      <Modal
        open={Boolean(proposeTarget)}
        onClose={() => setProposeTarget(null)}
        title="Submit Transfer Proposal"
        subtitle={
          proposeTarget
            ? `${proposeTarget.source_facility_name} → ${proposeTarget.destination_facility_name}`
            : ''
        }
      >
        {proposeTarget && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              proposeMutation.mutate();
            }}
            className="space-y-4"
          >
            <div className="rounded-lg bg-slate-50 p-3 text-xs text-slate-700">
              <div>
                <strong>Medicine:</strong> {proposeTarget.medicine_name}
              </div>
              <div>
                <strong>Batch:</strong> {proposeTarget.batch_number} (Donor Usable: {proposeTarget.donor_available_quantity})
              </div>
              <div>
                <strong>Note:</strong> Creating a proposal does not alter stock until authorized & dispatched.
              </div>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Transfer Quantity (max {proposeTarget.donor_available_quantity})
              </label>
              <Input
                type="number"
                min={1}
                max={proposeTarget.donor_available_quantity}
                value={proposeQty}
                onChange={(e) => setProposeQty(e.target.value)}
                required
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Proposal Notes</label>
              <Input
                value={proposeNotes}
                onChange={(e) => setProposeNotes(e.target.value)}
                placeholder="Urgent shortage mitigation..."
              />
            </div>
            <div className="flex justify-end gap-2">
              <Button type="button" variant="outline" onClick={() => setProposeTarget(null)}>
                Cancel
              </Button>
              <Button type="submit" disabled={proposeMutation.isPending}>
                <Sparkles className="h-3.5 w-3.5" /> Submit Proposal
              </Button>
            </div>
          </form>
        )}
      </Modal>
    </div>
  );
};
