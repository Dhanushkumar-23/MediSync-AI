import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Check, Eye, PackageCheck, Plus, Ban, Truck, XCircle } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { api, extractErrorMessage } from '@/services/api';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/components/ToastContext';
import { Facility, InventoryBatch, TransferRequest } from '@/types';
import {
  Button,
  Card,
  EmptyState,
  ErrorState,
  Input,
  LoadingState,
  Modal,
  Select,
  StatusBadge,
} from '@/components/ui';

export const TransfersPage: React.FC = () => {
  const { hasRole } = useAuth();
  const { addToast } = useToast();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [statusFilter, setStatusFilter] = useState('');
  const [createOpen, setCreateOpen] = useState(false);
  const [approveTarget, setApproveTarget] = useState<TransferRequest | null>(null);
  const [approveQtys, setApproveQtys] = useState<Record<number, string>>({});
  const [approveComment, setApproveComment] = useState('');
  const [rejectTarget, setRejectTarget] = useState<TransferRequest | null>(null);
  const [rejectReason, setRejectReason] = useState('');
  const [cancelTarget, setCancelTarget] = useState<TransferRequest | null>(null);
  const [cancelReason, setCancelReason] = useState('');

  const canCreate = hasRole('super_admin', 'facility_admin', 'pharmacist', 'supply_chain_manager');
  const canApprove = hasRole('super_admin', 'facility_admin', 'supply_chain_manager');

  const { data: facilitiesRes } = useQuery({
    queryKey: ['facilities-brief'],
    queryFn: async () => (await api.get<{ items: Facility[] }>('/facilities?page_size=50')).data,
  });

  const { data: transfers = [], isLoading, isError, error, refetch } = useQuery({
    queryKey: ['transfers', statusFilter],
    queryFn: async () => {
      const q = statusFilter ? `?status=${statusFilter}` : '';
      return (await api.get<TransferRequest[]>(`/transfers${q}`)).data;
    },
  });

  const [newForm, setNewForm] = useState({
    source_facility_id: '2',
    destination_facility_id: '1',
    batch_id: '',
    requested_quantity: '10',
    notes: '',
  });

  const { data: sourceBatches = [] } = useQuery({
    queryKey: ['source-batches', newForm.source_facility_id],
    queryFn: async () =>
      (await api.get<InventoryBatch[]>(`/inventory/facility/${newForm.source_facility_id}`)).data.filter(
        (b) => b.status === 'active' && b.usable_available_quantity > 0
      ),
    enabled: createOpen && Boolean(newForm.source_facility_id),
  });

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['transfers'] });
    queryClient.invalidateQueries({ queryKey: ['redistribution-recs'] });
    queryClient.invalidateQueries({ queryKey: ['inventory-batches'] });
    queryClient.invalidateQueries({ queryKey: ['predictions'] });
    queryClient.invalidateQueries({ queryKey: ['dashboard-analytics'] });
  };

  const createMutation = useMutation({
    mutationFn: () => {
      const b = sourceBatches.find((x) => x.id === Number(newForm.batch_id));
      if (!b) throw new Error('Please select a valid active batch.');
      return api.post('/transfers', {
        source_facility_id: Number(newForm.source_facility_id),
        destination_facility_id: Number(newForm.destination_facility_id),
        priority: 'high',
        notes: newForm.notes,
        items: [
          {
            medicine_id: b.medicine_id,
            batch_id: b.id,
            requested_quantity: Number(newForm.requested_quantity),
          },
        ],
      });
    },
    onSuccess: (res) => {
      invalidate();
      addToast(`Transfer ${res.data.transfer_code} submitted for approval.`, 'success');
      setCreateOpen(false);
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const openApproveModal = (tr: TransferRequest) => {
    const map: Record<number, string> = {};
    for (const it of tr.items) {
      map[it.id] = String(it.requested_quantity);
    }
    setApproveQtys(map);
    setApproveComment('');
    setApproveTarget(tr);
  };

  const approveMutation = useMutation({
    mutationFn: () => {
      if (!approveTarget) throw new Error('No transfer selected');
      return api.post(`/transfers/${approveTarget.id}/approve`, {
        items: approveTarget.items.map((it) => ({
          item_id: it.id,
          approved_quantity: Number(approveQtys[it.id] || it.requested_quantity),
        })),
        comment: approveComment || 'Approved by authorized reviewer',
      });
    },
    onSuccess: () => {
      invalidate();
      addToast('Transfer approved and source stock reserved.', 'success');
      setApproveTarget(null);
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const cancelMutation = useMutation({
    mutationFn: () => api.post(`/transfers/${cancelTarget!.id}/cancel`, { comment: cancelReason || 'Cancelled by authorized user' }),
    onSuccess: () => {
      invalidate();
      addToast('Transfer cancelled and any reservations released.', 'info');
      setCancelTarget(null);
      setCancelReason('');
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const rejectMutation = useMutation({
    mutationFn: () => api.post(`/transfers/${rejectTarget!.id}/reject`, { reason: rejectReason }),
    onSuccess: () => {
      invalidate();
      addToast('Transfer rejected.', 'info');
      setRejectTarget(null);
      setRejectReason('');
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const dispatchMutation = useMutation({
    mutationFn: (id: number) => api.post(`/transfers/${id}/dispatch`, { comment: 'Simulated dispatch started' }),
    onSuccess: () => {
      invalidate();
      addToast('Simulated dispatch recorded; stock deducted from donor batch.', 'success');
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const receiveMutation = useMutation({
    mutationFn: (id: number) => api.post(`/transfers/${id}/receive`, { comment: 'Receipt confirmed at destination' }),
    onSuccess: () => {
      invalidate();
      addToast('Receipt confirmed! Destination stock & predictions updated.', 'success');
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  if (isLoading) return <LoadingState message="Loading transfer requests..." />;
  if (isError) return <ErrorState message={extractErrorMessage(error)} onRetry={() => refetch()} />;

  const facilities = facilitiesRes?.items || [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Transfer Management & Approval Workflow</h1>
          <p className="text-xs text-slate-500">
            Atomic inter-facility transfer lifecycle: Pending Approval → Approved → In Transit (Simulated) → Received
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="w-44">
            <option value="">All Statuses</option>
            <option value="pending_approval">Pending Approval</option>
            <option value="approved">Approved</option>
            <option value="in_transit">In Transit</option>
            <option value="received">Received</option>
            <option value="rejected">Rejected</option>
            <option value="cancelled">Cancelled</option>
          </Select>
          {canCreate && (
            <Button onClick={() => setCreateOpen(true)}>
              <Plus className="h-4 w-4" /> New Transfer Request
            </Button>
          )}
        </div>
      </div>

      {transfers.length === 0 ? (
        <EmptyState
          title="No transfer requests yet"
          description="Create a transfer proposal manually or from the Smart Redistribution page."
        />
      ) : (
        <Card>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-4 py-3">Transfer ID</th>
                  <th className="px-4 py-3">Route</th>
                  <th className="px-4 py-3">Medicine & Batch</th>
                  <th className="px-4 py-3">Qty</th>
                  <th className="px-4 py-3">Requested By</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Workflow Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {transfers.map((tr) => {
                  const first = tr.items[0];
                  return (
                    <tr key={tr.id} className="hover:bg-slate-50">
                      <td
                        className="cursor-pointer px-4 py-3 font-mono font-semibold text-navy-700 hover:underline"
                        onClick={() => navigate(`/transfers/${tr.id}`)}
                      >
                        {tr.transfer_code}
                      </td>
                      <td className="px-4 py-3 font-medium text-slate-900">
                        {tr.source_facility_code} → {tr.destination_facility_code}
                      </td>
                      <td className="px-4 py-3">
                        {first ? (
                          <div>
                            <div className="font-medium">{first.medicine_name}</div>
                            <div className="font-mono text-[10px] text-slate-500">{first.batch_number}</div>
                          </div>
                        ) : (
                          '—'
                        )}
                      </td>
                      <td className="px-4 py-3 font-bold">
                        {first ? first.approved_quantity ?? first.requested_quantity : 0}
                      </td>
                      <td className="px-4 py-3 text-slate-600">{tr.requested_by_name}</td>
                      <td className="px-4 py-3">
                        <StatusBadge status={tr.status} />
                      </td>
                      <td className="px-4 py-3 text-right">
                        <div className="flex justify-end gap-1.5">
                          <Button size="sm" variant="ghost" onClick={() => navigate(`/transfers/${tr.id}`)}>
                            <Eye className="h-3.5 w-3.5" />
                          </Button>
                          {canApprove && tr.status === 'pending_approval' && (
                            <>
                              <Button size="sm" onClick={() => openApproveModal(tr)}>
                                <Check className="h-3.5 w-3.5" /> Approve
                              </Button>
                              <Button size="sm" variant="danger" onClick={() => setRejectTarget(tr)}>
                                <XCircle className="h-3.5 w-3.5" /> Reject
                              </Button>
                            </>
                          )}
                          {canCreate && ['pending_approval', 'approved'].includes(tr.status) && (
                            <Button size="sm" variant="outline" onClick={() => { setCancelTarget(tr); setCancelReason(''); }}>
                              <Ban className="h-3.5 w-3.5" /> Cancel
                            </Button>
                          )}
                          {canCreate && tr.status === 'approved' && (
                            <Button size="sm" onClick={() => dispatchMutation.mutate(tr.id)}>
                              <Truck className="h-3.5 w-3.5" /> Simulate Dispatch
                            </Button>
                          )}
                          {canCreate && ['dispatched', 'in_transit'].includes(tr.status) && (
                            <Button size="sm" variant="success" onClick={() => receiveMutation.mutate(tr.id)}>
                              <PackageCheck className="h-3.5 w-3.5" /> Confirm Receipt
                            </Button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {/* New Transfer Modal */}
      <Modal open={createOpen} onClose={() => setCreateOpen(false)} title="Create Manual Transfer Proposal">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMutation.mutate();
          }}
          className="space-y-3"
        >
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Source Facility</label>
              <Select
                value={newForm.source_facility_id}
                onChange={(e) => setNewForm({ ...newForm, source_facility_id: e.target.value, batch_id: '' })}
              >
                {facilities.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.code} — {f.city}
                  </option>
                ))}
              </Select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Destination Facility</label>
              <Select
                value={newForm.destination_facility_id}
                onChange={(e) => setNewForm({ ...newForm, destination_facility_id: e.target.value })}
              >
                {facilities.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.code} — {f.city}
                  </option>
                ))}
              </Select>
            </div>
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Source Active Batch</label>
            <Select
              value={newForm.batch_id}
              onChange={(e) => setNewForm({ ...newForm, batch_id: e.target.value })}
              required
            >
              <option value="">Select batch...</option>
              {sourceBatches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.batch_number} · {b.medicine_name} (Usable: {b.usable_available_quantity}, exp {b.expiry_date})
                </option>
              ))}
            </Select>
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Quantity</label>
            <Input
              type="number"
              min={1}
              value={newForm.requested_quantity}
              onChange={(e) => setNewForm({ ...newForm, requested_quantity: e.target.value })}
              required
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Notes</label>
            <Input value={newForm.notes} onChange={(e) => setNewForm({ ...newForm, notes: e.target.value })} />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={createMutation.isPending}>
              Submit Proposal
            </Button>
          </div>
        </form>
      </Modal>

      {/* Reject Reason Modal */}
      <Modal
        open={Boolean(rejectTarget)}
        onClose={() => setRejectTarget(null)}
        title={`Reject Transfer ${rejectTarget?.transfer_code || ''}`}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            rejectMutation.mutate();
          }}
          className="space-y-3"
        >
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Rejection Reason</label>
            <Input
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
              placeholder="Explain why this transfer proposal is rejected..."
              required
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={() => setRejectTarget(null)}>
              Cancel
            </Button>
            <Button type="submit" variant="danger" disabled={rejectMutation.isPending}>
              Confirm Rejection
            </Button>
          </div>
        </form>
      </Modal>

      {/* Approve & Modify Quantities Modal */}
      <Modal
        open={Boolean(approveTarget)}
        onClose={() => setApproveTarget(null)}
        title={`Approve Transfer ${approveTarget?.transfer_code || ''}`}
        subtitle={approveTarget ? `${approveTarget.source_facility_code} → ${approveTarget.destination_facility_code}` : ''}
      >
        {approveTarget && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              approveMutation.mutate();
            }}
            className="space-y-3"
          >
            {approveTarget.items.map((it) => (
              <div key={it.id} className="rounded-lg border border-slate-200 p-3 text-xs">
                <div className="font-semibold text-slate-900">
                  {it.medicine_name} · Batch <span className="font-mono">{it.batch_number}</span>
                </div>
                <div className="mt-2 flex items-center justify-between gap-3">
                  <span className="text-slate-500">Requested: {it.requested_quantity}</span>
                  <div className="w-36">
                    <label className="mb-0.5 block text-[11px] font-medium text-slate-700">Approved Qty (max {it.requested_quantity})</label>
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
              <label className="mb-1 block text-xs font-medium text-slate-700">Approval Notes</label>
              <Input value={approveComment} onChange={(e) => setApproveComment(e.target.value)} placeholder="Approved for dispatch..." />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="outline" onClick={() => setApproveTarget(null)}>
                Cancel
              </Button>
              <Button type="submit" disabled={approveMutation.isPending}>
                Approve & Reserve Stock
              </Button>
            </div>
          </form>
        )}
      </Modal>

      {/* Cancel Transfer Modal */}
      <Modal
        open={Boolean(cancelTarget)}
        onClose={() => setCancelTarget(null)}
        title={`Cancel Transfer ${cancelTarget?.transfer_code || ''}`}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            cancelMutation.mutate();
          }}
          className="space-y-3"
        >
          <p className="text-xs text-slate-600">
            Cancelling will release any reserved donor stock back to usable inventory.
          </p>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Cancellation Reason</label>
            <Input
              value={cancelReason}
              onChange={(e) => setCancelReason(e.target.value)}
              placeholder="Optional reason for cancellation..."
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={() => setCancelTarget(null)}>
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
