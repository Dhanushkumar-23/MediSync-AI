import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Ban, Check, PackageCheck, RefreshCw, ShoppingCart } from 'lucide-react';
import { api, extractErrorMessage } from '@/services/api';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/components/ToastContext';
import { Facility, ProcurementRecommendation, PurchaseOrder, Supplier } from '@/types';
import {
  Badge,
  Button,
  Card,
  ConfirmDialog,
  EmptyState,
  ErrorState,
  Input,
  LoadingState,
  Modal,
  RiskBadge,
  Select,
  StatusBadge,
} from '@/components/ui';

export const ProcurementPage: React.FC = () => {
  const { hasRole } = useAuth();
  const { addToast } = useToast();
  const queryClient = useQueryClient();

  const [tab, setTab] = useState<'recs' | 'orders'>('recs');
  const [facilityId, setFacilityId] = useState('');
  const [raiseTarget, setRaiseTarget] = useState<ProcurementRecommendation | null>(null);
  const [orderQty, setOrderQty] = useState('20');
  const [supplierId, setSupplierId] = useState('');
  const [cancelTarget, setCancelTarget] = useState<PurchaseOrder | null>(null);

  const canCreate = hasRole('super_admin', 'facility_admin', 'pharmacist', 'supply_chain_manager');
  const canApprove = hasRole('super_admin', 'facility_admin', 'supply_chain_manager');
  const canReceive = hasRole('super_admin', 'facility_admin', 'pharmacist');

  const { data: facilitiesRes } = useQuery({
    queryKey: ['facilities-brief'],
    queryFn: async () => (await api.get<{ items: Facility[] }>('/facilities?page_size=50')).data,
  });

  const { data: suppliers = [] } = useQuery({
    queryKey: ['suppliers'],
    queryFn: async () => (await api.get<Supplier[]>('/suppliers')).data,
  });

  const { data: recs = [], isLoading, isError, error, refetch } = useQuery({
    queryKey: ['procurement-recs', facilityId],
    queryFn: async () => {
      const q = facilityId ? `?facility_id=${facilityId}` : '';
      return (await api.get<ProcurementRecommendation[]>(`/procurement/recommendations${q}`)).data;
    },
  });

  const { data: orders = [] } = useQuery({
    queryKey: ['purchase-orders', facilityId],
    queryFn: async () => {
      const q = facilityId ? `?facility_id=${facilityId}` : '';
      return (await api.get<PurchaseOrder[]>(`/procurement/orders${q}`)).data;
    },
  });

  const generateMutation = useMutation({
    mutationFn: () => {
      const q = facilityId ? `?facility_id=${facilityId}` : '';
      return api.post(`/procurement/generate${q}`);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['procurement-recs'] });
      addToast('Procurement plan regenerated from live forecasts and redistribution coverage.', 'success');
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const createPoMutation = useMutation({
    mutationFn: () => {
      if (!raiseTarget) throw new Error('No recommendation selected');
      return api.post('/procurement/orders', {
        facility_id: raiseTarget.facility_id,
        supplier_id: Number(supplierId || raiseTarget.supplier_id || suppliers[0]?.id || 1),
        priority: raiseTarget.priority,
        reason: raiseTarget.reason,
        items: [
          {
            medicine_id: raiseTarget.medicine_id,
            ordered_quantity: Number(orderQty),
            suggested_quantity: raiseTarget.suggested_order_quantity,
            reorder_point: raiseTarget.reorder_point,
            reason: raiseTarget.reason,
          },
        ],
      });
    },
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ['purchase-orders'] });
      queryClient.invalidateQueries({ queryKey: ['procurement-recs'] });
      addToast(`Purchase Order ${res.data.po_number} created.`, 'success');
      setRaiseTarget(null);
      setTab('orders');
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const cancelPoMutation = useMutation({
    mutationFn: (id: number) => api.post(`/procurement/orders/${id}/cancel?reason=Cancelled%20via%20Procurement%20Planner`),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['purchase-orders'] });
      queryClient.invalidateQueries({ queryKey: ['procurement-recs'] });
      addToast('Purchase Order cancelled.', 'info');
      setCancelTarget(null);
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const approvePoMutation = useMutation({
    mutationFn: (id: number) => api.post(`/procurement/orders/${id}/approve`),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['purchase-orders'] });
      addToast('Purchase Order approved.', 'success');
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const receivePoMutation = useMutation({
    mutationFn: (id: number) => api.post(`/procurement/orders/${id}/receive`),
    onSuccess: () => {
      queryClient.invalidateQueries();
      addToast('Simulated PO received into inventory batch & predictions updated.', 'success');
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  if (isLoading) return <LoadingState message="Calculating reorder points and procurement quantities..." />;
  if (isError) return <ErrorState message={extractErrorMessage(error)} onRetry={() => refetch()} />;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Intelligent Procurement Planner</h1>
          <p className="text-xs text-slate-500">
            ROP = Avg Daily Demand × Lead Time + Safety Stock, deducting confirmed incoming stock and feasible redistribution
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Select value={facilityId} onChange={(e) => setFacilityId(e.target.value)} className="w-52">
            <option value="">All Facilities</option>
            {(facilitiesRes?.items || []).map((f) => (
              <option key={f.id} value={f.id}>
                {f.code} — {f.city}
              </option>
            ))}
          </Select>
          {canCreate ? (
            <Button variant="outline" onClick={() => generateMutation.mutate()} disabled={generateMutation.isPending}>
              <RefreshCw className={`h-3.5 w-3.5 ${generateMutation.isPending ? 'animate-spin' : ''}`} /> Generate Plan
            </Button>
          ) : (
            <Button variant="outline" onClick={() => refetch()}>
              <RefreshCw className="h-3.5 w-3.5" /> Refresh Plan
            </Button>
          )}
        </div>
      </div>

      <div className="flex gap-2">
        <Button size="sm" variant={tab === 'recs' ? 'primary' : 'outline'} onClick={() => setTab('recs')}>
          Procurement Recommendations ({recs.length})
        </Button>
        <Button size="sm" variant={tab === 'orders' ? 'primary' : 'outline'} onClick={() => setTab('orders')}>
          Purchase Orders ({orders.length})
        </Button>
      </div>

      {tab === 'recs' ? (
        recs.length === 0 ? (
          <EmptyState
            title="No procurement needed"
            description="Current usable stock, incoming replenishment, and redistribution cover all reorder points."
          />
        ) : (
          <Card>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-slate-600">
                  <tr>
                    <th className="px-4 py-3">Facility</th>
                    <th className="px-4 py-3">Medicine</th>
                    <th className="px-4 py-3">Usable / Redist Cov.</th>
                    <th className="px-4 py-3">ROP (Lead)</th>
                    <th className="px-4 py-3">Suggested Order</th>
                    <th className="px-4 py-3">Supplier & Cost</th>
                    <th className="px-4 py-3">Priority</th>
                    {canCreate && <th className="px-4 py-3 text-right">Action</th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {recs.map((r, i) => (
                    <tr key={`${r.facility_id}-${r.medicine_id}-${i}`} className="hover:bg-slate-50">
                      <td className="px-4 py-3 font-medium text-slate-900">{r.facility_code}</td>
                      <td className="px-4 py-3">
                        <div className="font-semibold text-slate-900">{r.medicine_name}</div>
                        <div className="max-w-xs truncate text-[10px] text-slate-500" title={r.reason}>
                          {r.reason}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <span className="font-semibold">{r.current_usable_stock}</span>
                        {r.covered_by_redistribution > 0 && (
                          <Badge tone="teal" className="ml-1.5">
                            +{r.covered_by_redistribution} redist
                          </Badge>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        {r.reorder_point} ({r.lead_time_days}d)
                      </td>
                      <td className="px-4 py-3 font-bold text-navy-800">{r.suggested_order_quantity}</td>
                      <td className="px-4 py-3">
                        <div>{r.supplier_name}</div>
                        <div className="text-[11px] text-slate-500">INR {r.estimated_cost.toLocaleString()}</div>
                      </td>
                      <td className="px-4 py-3">
                        <RiskBadge risk={r.priority} />
                      </td>
                      {canCreate && (
                        <td className="px-4 py-3 text-right">
                          <Button
                            size="sm"
                            onClick={() => {
                              setRaiseTarget(r);
                              setOrderQty(String(r.suggested_order_quantity));
                              setSupplierId(String(r.supplier_id || suppliers[0]?.id || '1'));
                            }}
                          >
                            <ShoppingCart className="h-3.5 w-3.5" /> Raise PO
                          </Button>
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        )
      ) : orders.length === 0 ? (
        <EmptyState title="No purchase orders yet" description="Raise a simulated Purchase Order from any procurement recommendation." />
      ) : (
        <Card>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-4 py-3">PO Number</th>
                  <th className="px-4 py-3">Facility</th>
                  <th className="px-4 py-3">Supplier</th>
                  <th className="px-4 py-3">Items</th>
                  <th className="px-4 py-3">Est. Cost</th>
                  <th className="px-4 py-3">Expected Delivery</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Workflow</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {orders.map((po) => (
                  <tr key={po.id} className="hover:bg-slate-50">
                    <td className="px-4 py-3 font-mono font-semibold text-navy-700">{po.po_number}</td>
                    <td className="px-4 py-3">{po.facility_name}</td>
                    <td className="px-4 py-3">{po.supplier_name}</td>
                    <td className="px-4 py-3">
                      {po.items.map((it) => `${it.medicine_name} (${it.ordered_quantity})`).join(', ')}
                    </td>
                    <td className="px-4 py-3 font-semibold">INR {po.total_estimated_cost.toLocaleString()}</td>
                    <td className="px-4 py-3">{po.expected_delivery_date || '—'}</td>
                    <td className="px-4 py-3">
                      <StatusBadge status={po.status} />
                    </td>
                    <td className="px-4 py-3 text-right">
                      <div className="flex justify-end gap-1.5">
                        {canApprove && po.status === 'pending_approval' && (
                          <Button size="sm" onClick={() => approvePoMutation.mutate(po.id)}>
                            <Check className="h-3.5 w-3.5" /> Approve
                          </Button>
                        )}
                        {canReceive && po.status === 'approved' && (
                          <Button size="sm" variant="success" onClick={() => receivePoMutation.mutate(po.id)}>
                            <PackageCheck className="h-3.5 w-3.5" /> Simulate Receipt
                          </Button>
                        )}
                        {canApprove && ['pending_approval', 'approved'].includes(po.status) && (
                          <Button size="sm" variant="ghost" onClick={() => setCancelTarget(po)}>
                            <Ban className="h-3.5 w-3.5 text-red-600" /> Cancel
                          </Button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      <Modal
        open={Boolean(raiseTarget)}
        onClose={() => setRaiseTarget(null)}
        title="Create Simulated Purchase Order"
        subtitle={raiseTarget ? `${raiseTarget.facility_name} · ${raiseTarget.medicine_name}` : ''}
      >
        {raiseTarget && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              createPoMutation.mutate();
            }}
            className="space-y-3"
          >
            <div className="rounded-lg bg-slate-50 p-3 text-xs text-slate-700">
              <div>
                <strong>Reorder Point:</strong> {raiseTarget.reorder_point} | <strong>Suggested Qty:</strong>{' '}
                {raiseTarget.suggested_order_quantity} (MOQ {raiseTarget.min_order_quantity}, Pack {raiseTarget.pack_size})
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">Order Quantity</label>
                <Input type="number" min={1} value={orderQty} onChange={(e) => setOrderQty(e.target.value)} required />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">Supplier</label>
                <Select value={supplierId} onChange={(e) => setSupplierId(e.target.value)}>
                  {suppliers.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name} ({s.default_lead_time_days}d)
                    </option>
                  ))}
                </Select>
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="outline" onClick={() => setRaiseTarget(null)}>
                Cancel
              </Button>
              <Button type="submit" disabled={createPoMutation.isPending}>
                Create Purchase Order
              </Button>
            </div>
          </form>
        )}
      </Modal>

      <ConfirmDialog
        open={Boolean(cancelTarget)}
        onClose={() => setCancelTarget(null)}
        onConfirm={() => cancelTarget && cancelPoMutation.mutate(cancelTarget.id)}
        title="Cancel Purchase Order"
        message={`Cancel Purchase Order ${cancelTarget?.po_number}?`}
        confirmLabel="Cancel PO"
        loading={cancelPoMutation.isPending}
      />
    </div>
  );
};
