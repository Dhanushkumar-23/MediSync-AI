import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, Ban, Check, Clock, PackageCheck, Truck, XCircle } from 'lucide-react';
import { useNavigate, useParams } from 'react-router-dom';
import { api, extractErrorMessage } from '@/services/api';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/components/ToastContext';
import { TransferRequest } from '@/types';
import { Button, Card, CardHeader, ErrorState, Input, LoadingState, Modal, StatusBadge } from '@/components/ui';

export const TransferDetailPage: React.FC = () => {
  const { id } = useParams();
  const navigate = useNavigate();
  const { hasRole } = useAuth();
  const { addToast } = useToast();
  const queryClient = useQueryClient();

  const [approveOpen, setApproveOpen] = useState(false);
  const [approveQtys, setApproveQtys] = useState<Record<number, string>>({});
  const [approveComment, setApproveComment] = useState('');
  const [rejectOpen, setRejectOpen] = useState(false);
  const [rejectReason, setRejectReason] = useState('');
  const [cancelOpen, setCancelOpen] = useState(false);
  const [cancelReason, setCancelReason] = useState('');

  const canCreate = hasRole('super_admin', 'facility_admin', 'pharmacist', 'supply_chain_manager');
  const canApprove = hasRole('super_admin', 'facility_admin', 'supply_chain_manager');

  const { data: tr, isLoading, isError, error } = useQuery({
    queryKey: ['transfer', id],
    queryFn: async () => (await api.get<TransferRequest>(`/transfers/${id}`)).data,
  });

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['transfer', id] });
    queryClient.invalidateQueries({ queryKey: ['transfers'] });
    queryClient.invalidateQueries({ queryKey: ['predictions'] });
  };

  const openApprove = () => {
    if (!tr) return;
    const map: Record<number, string> = {};
    for (const it of tr.items) {
      map[it.id] = String(it.requested_quantity);
    }
    setApproveQtys(map);
    setApproveComment('');
    setApproveOpen(true);
  };

  const approveMutation = useMutation({
    mutationFn: () =>
      api.post(`/transfers/${id}/approve`, {
        items: (tr?.items || []).map((it) => ({
          item_id: it.id,
          approved_quantity: Number(approveQtys[it.id] || it.requested_quantity),
        })),
        comment: approveComment || 'Approved from detail view',
      }),
    onSuccess: () => {
      invalidate();
      addToast('Transfer approved and source batch stock reserved.', 'success');
      setApproveOpen(false);
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const rejectMutation = useMutation({
    mutationFn: () => api.post(`/transfers/${id}/reject`, { reason: rejectReason }),
    onSuccess: () => {
      invalidate();
      addToast('Transfer rejected.', 'info');
      setRejectOpen(false);
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const cancelMutation = useMutation({
    mutationFn: () => api.post(`/transfers/${id}/cancel`, { comment: cancelReason || 'Cancelled from detail view' }),
    onSuccess: () => {
      invalidate();
      addToast('Transfer cancelled.', 'info');
      setCancelOpen(false);
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const dispatchMutation = useMutation({
    mutationFn: () => api.post(`/transfers/${id}/dispatch`, { comment: 'Simulated dispatch executed' }),
    onSuccess: () => {
      invalidate();
      addToast('Simulated dispatch completed.', 'success');
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const receiveMutation = useMutation({
    mutationFn: () => api.post(`/transfers/${id}/receive`, { comment: 'Receipt confirmed at destination' }),
    onSuccess: () => {
      invalidate();
      addToast('Receipt confirmed and destination predictions recalculated.', 'success');
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  if (isLoading) return <LoadingState />;
  if (isError || !tr) return <ErrorState message={extractErrorMessage(error)} />;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Button size="sm" variant="outline" onClick={() => navigate('/transfers')}>
            <ArrowLeft className="h-4 w-4" /> Back
          </Button>
          <div>
            <div className="flex items-center gap-2">
              <span className="font-mono text-sm font-bold text-navy-700">{tr.transfer_code}</span>
              <StatusBadge status={tr.status} />
            </div>
            <h1 className="text-lg font-bold text-slate-900">
              {tr.source_facility_name} → {tr.destination_facility_name}
            </h1>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          {canApprove && tr.status === 'pending_approval' && (
            <>
              <Button onClick={openApprove}>
                <Check className="h-4 w-4" /> Approve Transfer
              </Button>
              <Button variant="danger" onClick={() => { setRejectReason(''); setRejectOpen(true); }}>
                <XCircle className="h-4 w-4" /> Reject
              </Button>
            </>
          )}
          {canCreate && ['pending_approval', 'approved'].includes(tr.status) && (
            <Button variant="outline" onClick={() => { setCancelReason(''); setCancelOpen(true); }}>
              <Ban className="h-4 w-4" /> Cancel
            </Button>
          )}
          {canCreate && tr.status === 'approved' && (
            <Button onClick={() => dispatchMutation.mutate()}>
              <Truck className="h-4 w-4" /> Simulate Dispatch
            </Button>
          )}
          {canCreate && ['dispatched', 'in_transit'].includes(tr.status) && (
            <Button variant="success" onClick={() => receiveMutation.mutate()}>
              <PackageCheck className="h-4 w-4" /> Confirm Receipt
            </Button>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-4">
        <Card className="p-4 text-xs">
          <div className="text-slate-500">Requested By</div>
          <div className="mt-1 font-semibold text-slate-900">{tr.requested_by_name}</div>
          <div className="text-slate-500">{new Date(tr.created_at).toLocaleString()}</div>
        </Card>
        <Card className="p-4 text-xs">
          <div className="text-slate-500">Approved By</div>
          <div className="mt-1 font-semibold text-slate-900">{tr.approved_by_name || 'Pending'}</div>
        </Card>
        <Card className="p-4 text-xs">
          <div className="text-slate-500">Simulated Route</div>
          <div className="mt-1 font-semibold text-slate-900">
            {tr.distance_km ? `${tr.distance_km} km · ~${tr.estimated_travel_hours} hrs` : 'Standard'}
          </div>
          <div className="text-slate-500">
            {tr.estimated_transport_cost ? `Est. INR ${tr.estimated_transport_cost}` : ''}
          </div>
        </Card>
        <Card className="p-4 text-xs">
          <div className="text-slate-500">Expected Arrival / Receipt</div>
          <div className="mt-1 font-semibold text-slate-900">
            {tr.received_at
              ? `Received ${new Date(tr.received_at).toLocaleString()}`
              : tr.expected_arrival_at
              ? new Date(tr.expected_arrival_at).toLocaleString()
              : 'Pending dispatch'}
          </div>
        </Card>
      </div>

      <Card>
        <CardHeader title="Transfer Line Items" subtitle="Medicine batches and quantities tracked across workflow states" />
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-slate-600">
              <tr>
                <th className="px-4 py-2.5">Medicine</th>
                <th className="px-4 py-2.5">Batch #</th>
                <th className="px-4 py-2.5">Expiry</th>
                <th className="px-4 py-2.5">Requested</th>
                <th className="px-4 py-2.5">Approved</th>
                <th className="px-4 py-2.5">Dispatched</th>
                <th className="px-4 py-2.5">Received</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {tr.items.map((it) => (
                <tr key={it.id}>
                  <td className="px-4 py-2.5 font-semibold text-slate-900">{it.medicine_name}</td>
                  <td className="px-4 py-2.5 font-mono">{it.batch_number}</td>
                  <td className="px-4 py-2.5">{it.expiry_date}</td>
                  <td className="px-4 py-2.5">{it.requested_quantity}</td>
                  <td className="px-4 py-2.5">{it.approved_quantity ?? '—'}</td>
                  <td className="px-4 py-2.5">{it.dispatched_quantity ?? '—'}</td>
                  <td className="px-4 py-2.5 font-bold text-emerald-700">{it.received_quantity ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card>
        <CardHeader title="Audit Status Timeline" subtitle="Every status transition is recorded with user and timestamp" />
        <div className="space-y-3 p-5">
          {tr.status_history.map((h) => (
            <div key={h.id} className="flex items-start gap-3 border-l-2 border-navy-200 pl-4 text-xs">
              <Clock className="mt-0.5 h-4 w-4 text-navy-600" />
              <div>
                <div className="flex items-center gap-2">
                  <StatusBadge status={h.to_status} />
                  <span className="font-semibold text-slate-900">{h.changed_by_name}</span>
                  <span className="text-slate-400">{new Date(h.created_at).toLocaleString()}</span>
                </div>
                {h.comment && <p className="mt-1 text-slate-600">{h.comment}</p>}
              </div>
            </div>
          ))}
        </div>
      </Card>

      <Modal open={approveOpen} onClose={() => setApproveOpen(false)} title={`Approve ${tr.transfer_code}`}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            approveMutation.mutate();
          }}
          className="space-y-3"
        >
          {tr.items.map((it) => (
            <div key={it.id} className="rounded-lg border border-slate-200 p-3 text-xs">
              <div className="font-semibold text-slate-900">
                {it.medicine_name} · {it.batch_number}
              </div>
              <div className="mt-2 flex items-center justify-between gap-3">
                <span className="text-slate-500">Requested: {it.requested_quantity}</span>
                <div className="w-36">
                  <label className="mb-0.5 block text-[11px] font-medium text-slate-700">Approved Qty</label>
                  <Input
                    type="number"
                    min={1}
                    max={it.requested_quantity}
                    value={approveQtys[it.id] ?? String(it.requested_quantity)}
                    onChange={(e) => setApproveQtys({ ...approveQtys, [it.id]: e.target.value })}
                    required
                  />
                </div>
              </div>
            </div>
          ))}
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Approval Comment</label>
            <Input value={approveComment} onChange={(e) => setApproveComment(e.target.value)} placeholder="Approved for dispatch..." />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={() => setApproveOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={approveMutation.isPending}>
              Approve & Reserve
            </Button>
          </div>
        </form>
      </Modal>

      <Modal open={rejectOpen} onClose={() => setRejectOpen(false)} title={`Reject ${tr.transfer_code}`}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            rejectMutation.mutate();
          }}
          className="space-y-3"
        >
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Rejection Reason</label>
            <Input value={rejectReason} onChange={(e) => setRejectReason(e.target.value)} required placeholder="Explain rejection reason..." />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={() => setRejectOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="danger" disabled={rejectMutation.isPending}>
              Confirm Reject
            </Button>
          </div>
        </form>
      </Modal>

      <Modal open={cancelOpen} onClose={() => setCancelOpen(false)} title={`Cancel ${tr.transfer_code}`}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            cancelMutation.mutate();
          }}
          className="space-y-3"
        >
          <p className="text-xs text-slate-600">Cancelling releases any reserved stock back to donor usable inventory.</p>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Cancellation Reason</label>
            <Input value={cancelReason} onChange={(e) => setCancelReason(e.target.value)} placeholder="Optional cancellation reason..." />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={() => setCancelOpen(false)}>
              Keep Transfer
            </Button>
            <Button type="submit" variant="danger" disabled={cancelMutation.isPending}>
              Confirm Cancel
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
