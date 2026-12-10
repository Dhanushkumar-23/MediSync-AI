import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowRight, CheckCircle2, FlaskConical, RefreshCw } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { api, extractErrorMessage } from '@/services/api';
import { Badge, Button, ConfirmDialog, LoadingState, Modal, RiskBadge } from '@/components/ui';
import { useToast } from '@/components/ToastContext';
import { useAuth } from '@/context/AuthContext';

interface DemoScenarioResponse {
  matrix: Array<{
    medicine_code: string;
    medicine_name: string;
    medicine_id: number;
    facilities: Record<
      string,
      {
        facility_id: number;
        usable_stock: number;
        days_remaining?: number | null;
        risk_level: string;
      }
    >;
  }>;
  med_x_recommendations: Array<{
    id: number;
    recommended_quantity: number;
    status: string;
    priority_score: number;
    explanation: string;
    batch_id: number;
    source_facility_id: number;
    destination_facility_id: number;
    medicine_id: number;
  }>;
  med_x_transfers: Array<{
    id: number;
    transfer_code: string;
    status: string;
  }>;
  fac_b_med_x_expiry_risks: Array<{
    batch_id: number;
    days_until_expiry: number;
    quantity_at_risk: number;
    expiry_bucket: string;
  }>;
}

export const DemoWalkthroughModal: React.FC<{ open: boolean; onClose: () => void }> = ({ open, onClose }) => {
  const { addToast } = useToast();
  const { hasRole } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [confirmResetOpen, setConfirmResetOpen] = useState(false);

  const canWrite = hasRole('super_admin', 'facility_admin', 'pharmacist', 'supply_chain_manager');
  const canApprove = hasRole('super_admin', 'facility_admin', 'supply_chain_manager');

  const { data, isLoading } = useQuery({
    queryKey: ['demo-scenario'],
    queryFn: async () => (await api.get<DemoScenarioResponse>('/demo/scenario')).data,
    enabled: open,
  });

  const invalidateAll = () => {
    queryClient.invalidateQueries();
  };

  const resetMutation = useMutation({
    mutationFn: () => api.post('/demo/reset'),
    onSuccess: () => {
      invalidateAll();
      addToast('Demo scenario reset to pristine 3-facility state.', 'success');
      setConfirmResetOpen(false);
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const medXRec = data?.med_x_recommendations?.[0];
  const latestTransfer = data?.med_x_transfers?.[0];
  const facAMedX = data?.matrix?.find((m) => m.medicine_code === 'MED-X')?.facilities?.['FAC-A'];

  const createProposalMutation = useMutation({
    mutationFn: async () => {
      if (!medXRec) throw new Error('No Medicine X recommendation found');
      return api.post('/transfers', {
        recommendation_id: medXRec.id,
        source_facility_id: medXRec.source_facility_id,
        destination_facility_id: medXRec.destination_facility_id,
        priority: 'critical',
        notes: 'Demo Walkthrough: Medicine X redistribution Facility B -> Facility A',
        items: [
          {
            medicine_id: medXRec.medicine_id,
            batch_id: medXRec.batch_id,
            requested_quantity: medXRec.recommended_quantity,
          },
        ],
      });
    },
    onSuccess: () => {
      invalidateAll();
      addToast('Step 5 complete: Transfer proposal created (Pending Approval).', 'success');
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const approveMutation = useMutation({
    mutationFn: (id: number) => api.post(`/transfers/${id}/approve`, { comment: 'Approved in interactive demo' }),
    onSuccess: () => {
      invalidateAll();
      addToast('Step 6 complete: Transfer approved and source batch reserved.', 'success');
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const dispatchMutation = useMutation({
    mutationFn: (id: number) => api.post(`/transfers/${id}/dispatch`, { comment: 'Simulated dispatch executed' }),
    onSuccess: () => {
      invalidateAll();
      addToast('Step 7 complete: Simulated dispatch executed (In Transit).', 'success');
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const receiveMutation = useMutation({
    mutationFn: (id: number) => api.post(`/transfers/${id}/receive`, { comment: 'Receipt confirmed at Facility A' }),
    onSuccess: () => {
      invalidateAll();
      addToast('Steps 8–10 complete: Receipt confirmed, inventory updated, shortage risk reduced!', 'success');
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const stepStatus = {
    1: Boolean(facAMedX),
    2: Boolean(data?.matrix?.find((m) => m.medicine_code === 'MED-X')?.facilities?.['FAC-B']?.usable_stock),
    3: Boolean(data?.fac_b_med_x_expiry_risks?.length),
    4: Boolean(medXRec),
    5: Boolean(latestTransfer),
    6: Boolean(latestTransfer && ['approved', 'in_transit', 'dispatched', 'received'].includes(latestTransfer.status)),
    7: Boolean(latestTransfer && ['in_transit', 'dispatched', 'received'].includes(latestTransfer.status)),
    8: Boolean(latestTransfer && latestTransfer.status === 'received'),
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Interactive 3-Facility Demonstration Mode"
      subtitle="Live end-to-end Medicine X redistribution scenario across Facility A (Pune), Facility B (Mumbai), and Facility C (Nashik)"
      maxWidth="max-w-3xl"
    >
      {isLoading || !data ? (
        <LoadingState />
      ) : (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-navy-100 bg-navy-50/60 p-3.5">
            <div className="flex items-center gap-2 text-xs text-navy-900">
              <FlaskConical className="h-4 w-4 text-navy-700" />
              <span>
                <strong>Core Concept:</strong> Facility A faces a ~4-day stockout of Medicine X while Facility B holds transferable surplus + a near-expiry batch.
              </span>
            </div>
            {canWrite && (
              <Button
                size="sm"
                variant="outline"
                onClick={() => setConfirmResetOpen(true)}
                disabled={resetMutation.isPending}
              >
                <RefreshCw className={`h-3.5 w-3.5 ${resetMutation.isPending ? 'animate-spin' : ''}`} />
                Reset Demo Scenario
              </Button>
            )}
          </div>

          {/* 3x3 Live Inventory Matrix */}
          <div className="overflow-x-auto rounded-xl border border-slate-200">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-4 py-2.5 font-semibold">Medicine</th>
                  <th className="px-4 py-2.5 font-semibold">Facility A (Pune)</th>
                  <th className="px-4 py-2.5 font-semibold">Facility B (Mumbai)</th>
                  <th className="px-4 py-2.5 font-semibold">Facility C (Nashik)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.matrix.map((row) => (
                  <tr key={row.medicine_code}>
                    <td className="px-4 py-2.5 font-medium text-slate-900">{row.medicine_name}</td>
                    {['FAC-A', 'FAC-B', 'FAC-C'].map((fc) => {
                      const cell = row.facilities[fc];
                      return (
                        <td key={fc} className="px-4 py-2.5">
                          <div className="flex items-center gap-2">
                            <span className="font-bold text-slate-900">{cell?.usable_stock ?? 0}</span>
                            <span className="text-slate-500">({cell?.days_remaining ?? '—'}d)</span>
                            {cell?.risk_level && <RiskBadge risk={cell.risk_level} />}
                          </div>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Recommendation Explanation */}
          {medXRec && (
            <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-3.5 text-xs text-emerald-950">
              <div className="mb-1 flex items-center justify-between">
                <span className="font-semibold">AI Redistribution Match: Facility B → Facility A ({medXRec.recommended_quantity} units)</span>
                <Badge tone="teal">Score {medXRec.priority_score}</Badge>
              </div>
              <p className="leading-relaxed text-emerald-900">{medXRec.explanation}</p>
            </div>
          )}

          {/* 10-Step Interactive Progression */}
          <div className="space-y-2">
            <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">10-Step End-to-End Verification</h4>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {[
                { n: 1, label: '1. Stockout predicted at Facility A (~4 days)', done: stepStatus[1] },
                { n: 2, label: '2. Surplus identified at Facility B', done: stepStatus[2] },
                { n: 3, label: '3. Near-expiry batch detected at Facility B', done: stepStatus[3] },
                { n: 4, label: '4. Facility matching & explainable score ready', done: stepStatus[4] },
                { n: 5, label: '5. Create transfer proposal from recommendation', done: stepStatus[5] },
                { n: 6, label: '6. Authorize & reserve donor batch stock', done: stepStatus[6] },
                { n: 7, label: '7. Simulate dispatch (In Transit)', done: stepStatus[7] },
                { n: 8, label: '8–10. Confirm receipt & reduce shortage risk', done: stepStatus[8] },
              ].map((s) => (
                <div
                  key={s.n}
                  className={`flex items-center gap-2 rounded-lg border px-3 py-2 text-xs ${
                    s.done ? 'border-emerald-200 bg-emerald-50 text-emerald-900' : 'border-slate-200 bg-white text-slate-600'
                  }`}
                >
                  <CheckCircle2 className={`h-4 w-4 shrink-0 ${s.done ? 'text-emerald-600' : 'text-slate-300'}`} />
                  <span>{s.label}</span>
                </div>
              ))}
            </div>
          </div>

          {/* Interactive Step Action Buttons */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-4">
            <div className="flex flex-wrap gap-2">
              {canWrite && medXRec && !latestTransfer && (
                <Button onClick={() => createProposalMutation.mutate()} disabled={createProposalMutation.isPending}>
                  Step 5: Create Proposal <ArrowRight className="h-3.5 w-3.5" />
                </Button>
              )}
              {canApprove && latestTransfer?.status === 'pending_approval' && (
                <Button onClick={() => approveMutation.mutate(latestTransfer.id)} disabled={approveMutation.isPending}>
                  Step 6: Approve Transfer <ArrowRight className="h-3.5 w-3.5" />
                </Button>
              )}
              {canWrite && latestTransfer?.status === 'approved' && (
                <Button onClick={() => dispatchMutation.mutate(latestTransfer.id)} disabled={dispatchMutation.isPending}>
                  Step 7: Simulate Dispatch <ArrowRight className="h-3.5 w-3.5" />
                </Button>
              )}
              {canWrite && latestTransfer && ['dispatched', 'in_transit'].includes(latestTransfer.status) && (
                <Button variant="success" onClick={() => receiveMutation.mutate(latestTransfer.id)} disabled={receiveMutation.isPending}>
                  Steps 8–10: Confirm Receipt & Re-Forecast
                </Button>
              )}
            </div>
            <Button
              variant="outline"
              onClick={() => {
                onClose();
                navigate('/redistribution');
              }}
            >
              Open Redistribution Page
            </Button>
          </div>
        </div>
      )}
      <ConfirmDialog
        open={confirmResetOpen}
        onClose={() => setConfirmResetOpen(false)}
        onConfirm={() => resetMutation.mutate()}
        title="Reset Demonstration Scenario"
        message="This will restore all 8 facilities, 30 medicines, batches, predictions, and transfers back to the deterministic initial dataset. Continue?"
        confirmLabel="Reset Demo"
        loading={resetMutation.isPending}
      />
    </Modal>
  );
};
