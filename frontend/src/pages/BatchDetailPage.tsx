import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, ShieldAlert } from 'lucide-react';
import { useNavigate, useParams } from 'react-router-dom';
import { api, extractErrorMessage } from '@/services/api';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/components/ToastContext';
import { InventoryBatch, InventoryTransaction } from '@/types';
import { Badge, Button, Card, CardHeader, ConfirmDialog, ErrorState, LoadingState, StatusBadge } from '@/components/ui';

export const BatchDetailPage: React.FC = () => {
  const { id } = useParams();
  const navigate = useNavigate();
  const { hasRole } = useAuth();
  const { addToast } = useToast();
  const queryClient = useQueryClient();
  const [confirmStatus, setConfirmStatus] = useState<'quarantined' | 'active' | null>(null);

  const canModify = hasRole('super_admin', 'facility_admin', 'pharmacist');

  const { data: batch, isLoading, isError, error } = useQuery({
    queryKey: ['batch', id],
    queryFn: async () => (await api.get<InventoryBatch>(`/inventory/batches/${id}`)).data,
  });

  const { data: txs = [] } = useQuery({
    queryKey: ['batch-txs', id],
    queryFn: async () => (await api.get<InventoryTransaction[]>(`/inventory/transactions?batch_id=${id}`)).data,
  });

  const statusMutation = useMutation({
    mutationFn: (newStatus: string) =>
      api.put(`/inventory/batches/${id}/status?new_status=${newStatus}`),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['batch', id] });
      queryClient.invalidateQueries({ queryKey: ['inventory-batches'] });
      queryClient.invalidateQueries({ queryKey: ['predictions'] });
      addToast('Batch status updated.', 'success');
      setConfirmStatus(null);
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  if (isLoading) return <LoadingState />;
  if (isError || !batch) return <ErrorState message={extractErrorMessage(error)} />;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Button size="sm" variant="outline" onClick={() => navigate('/inventory')}>
            <ArrowLeft className="h-4 w-4" /> Back
          </Button>
          <div>
            <div className="flex items-center gap-2">
              <span className="font-mono text-sm font-bold text-navy-700">{batch.batch_number}</span>
              <StatusBadge status={batch.status} />
            </div>
            <h1 className="text-lg font-bold text-slate-900">
              {batch.medicine_name} · {batch.facility_name}
            </h1>
          </div>
        </div>
        {canModify && batch.status !== 'expired' && batch.status !== 'depleted' && (
          <div>
            {batch.status === 'active' ? (
              <Button size="sm" variant="danger" onClick={() => setConfirmStatus('quarantined')}>
                <ShieldAlert className="h-3.5 w-3.5" /> Quarantine Batch
              </Button>
            ) : (
              <Button size="sm" variant="success" onClick={() => setConfirmStatus('active')}>
                Reactivate Batch
              </Button>
            )}
          </div>
        )}
      </div>

      <div className="grid grid-cols-2 gap-4 md:grid-cols-5">
        <Card className="p-4">
          <div className="text-xs text-slate-500">Initial Quantity</div>
          <div className="mt-1 text-xl font-bold text-slate-900">{batch.initial_quantity}</div>
        </Card>
        <Card className="p-4">
          <div className="text-xs text-slate-500">Current Quantity</div>
          <div className="mt-1 text-xl font-bold text-slate-900">{batch.current_quantity}</div>
        </Card>
        <Card className="p-4">
          <div className="text-xs text-slate-500">Reserved Quantity</div>
          <div className="mt-1 text-xl font-bold text-amber-700">{batch.reserved_quantity}</div>
        </Card>
        <Card className="p-4">
          <div className="text-xs text-slate-500">Usable Available</div>
          <div className="mt-1 text-xl font-bold text-emerald-700">{batch.usable_available_quantity}</div>
        </Card>
        <Card className="p-4">
          <div className="text-xs text-slate-500">Expiry Date</div>
          <div className="mt-1 text-lg font-bold text-slate-900">{batch.expiry_date}</div>
          <div className="text-xs text-slate-500">{batch.days_until_expiry} days left</div>
        </Card>
      </div>

      <Card>
        <CardHeader title="Batch Audit Transaction Trail" subtitle={`Complete movement history for ${batch.batch_number}`} />
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-slate-600">
              <tr>
                <th className="px-4 py-2.5">Timestamp</th>
                <th className="px-4 py-2.5">Transaction</th>
                <th className="px-4 py-2.5">Qty Delta</th>
                <th className="px-4 py-2.5">Reserved Delta</th>
                <th className="px-4 py-2.5">Before → After</th>
                <th className="px-4 py-2.5">User</th>
                <th className="px-4 py-2.5">Notes</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {txs.map((t) => (
                <tr key={t.id}>
                  <td className="px-4 py-2.5 text-slate-500">{new Date(t.created_at).toLocaleString()}</td>
                  <td className="px-4 py-2.5">
                    <Badge tone={t.quantity_delta >= 0 ? 'teal' : 'amber'}>{t.transaction_type}</Badge>
                  </td>
                  <td className="px-4 py-2.5 font-semibold">{t.quantity_delta}</td>
                  <td className="px-4 py-2.5">{t.reserved_delta}</td>
                  <td className="px-4 py-2.5">
                    {t.quantity_before} → {t.quantity_after}
                  </td>
                  <td className="px-4 py-2.5">{t.performed_by_name}</td>
                  <td className="px-4 py-2.5 text-slate-500">{t.notes}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <ConfirmDialog
        open={Boolean(confirmStatus)}
        onClose={() => setConfirmStatus(null)}
        onConfirm={() => confirmStatus && statusMutation.mutate(confirmStatus)}
        title={confirmStatus === 'quarantined' ? 'Quarantine Batch' : 'Reactivate Batch'}
        message={`Are you sure you want to mark batch ${batch.batch_number} as ${confirmStatus}?`}
        confirmLabel={confirmStatus === 'quarantined' ? 'Quarantine' : 'Reactivate'}
        variant={confirmStatus === 'quarantined' ? 'danger' : 'primary'}
        loading={statusMutation.isPending}
      />
    </div>
  );
};
