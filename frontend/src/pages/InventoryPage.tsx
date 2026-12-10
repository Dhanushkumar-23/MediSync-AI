import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowDownLeft, ArrowUpRight, History, Lock, Plus, Sliders } from 'lucide-react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { api, extractErrorMessage } from '@/services/api';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/components/ToastContext';
import { Facility, InventoryBatch, InventoryTransaction, Medicine, Supplier } from '@/types';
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
  Pagination,
  Select,
  StatusBadge,
} from '@/components/ui';

export const InventoryPage: React.FC = () => {
  const { user, hasRole } = useAuth();
  const { addToast } = useToast();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const queryClient = useQueryClient();

  const [tab, setTab] = useState<'batches' | 'history'>('batches');
  const [page, setPage] = useState(1);
  const [facilityId, setFacilityId] = useState(
    user?.assigned_facility_id ? String(user.assigned_facility_id) : ''
  );
  const [statusFilter, setStatusFilter] = useState('');
  const [expiringDays, setExpiringDays] = useState('');
  const [search, setSearch] = useState(params.get('search') || '');

  const [receiveOpen, setReceiveOpen] = useState(false);
  const [consumeOpen, setConsumeOpen] = useState(false);
  const [adjustTarget, setAdjustTarget] = useState<InventoryBatch | null>(null);
  const [reserveTarget, setReserveTarget] = useState<InventoryBatch | null>(null);

  const canModify = hasRole('super_admin', 'facility_admin', 'pharmacist');

  const { data: facilitiesRes } = useQuery({
    queryKey: ['facilities-brief'],
    queryFn: async () => (await api.get<{ items: Facility[] }>('/facilities?page_size=50')).data,
  });

  const { data: medicinesRes } = useQuery({
    queryKey: ['medicines-brief'],
    queryFn: async () => (await api.get<{ items: Medicine[] }>('/medicines?page_size=100')).data,
  });

  const { data: suppliers = [] } = useQuery({
    queryKey: ['suppliers'],
    queryFn: async () => (await api.get<Supplier[]>('/suppliers')).data,
  });

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['inventory-batches', page, facilityId, statusFilter, expiringDays, search],
    queryFn: async () => {
      const p = new URLSearchParams({ page: String(page), page_size: '20' });
      if (facilityId) p.set('facility_id', facilityId);
      if (statusFilter) p.set('status', statusFilter);
      if (expiringDays) p.set('expiring_within_days', expiringDays);
      if (search.trim()) p.set('search', search.trim());
      return (await api.get<{ items: InventoryBatch[]; total: number }>(`/inventory?${p.toString()}`)).data;
    },
  });

  const { data: txs = [] } = useQuery({
    queryKey: ['inventory-transactions', facilityId],
    queryFn: async () => {
      const p = new URLSearchParams({ limit: '100' });
      if (facilityId) p.set('facility_id', facilityId);
      return (await api.get<InventoryTransaction[]>(`/inventory/transactions?${p.toString()}`)).data;
    },
    enabled: tab === 'history',
  });

  const todayStr = new Date().toISOString().slice(0, 10);
  const nextYearStr = new Date(Date.now() + 365 * 86400000).toISOString().slice(0, 10);
  const lastMonthStr = new Date(Date.now() - 30 * 86400000).toISOString().slice(0, 10);

  const [recvForm, setRecvForm] = useState({
    facility_id: user?.assigned_facility_id ? String(user.assigned_facility_id) : '1',
    medicine_id: '1',
    batch_number: '',
    quantity: '25',
    manufacturing_date: lastMonthStr,
    expiry_date: nextYearStr,
    supplier_id: '',
    storage_condition: 'room_temp',
    unit_cost: '',
    notes: '',
  });

  const [consForm, setConsForm] = useState({
    facility_id: user?.assigned_facility_id ? String(user.assigned_facility_id) : '1',
    medicine_id: '1',
    batch_id: '',
    quantity: '5',
    notes: '',
  });

  const { data: consumeCandidateBatches = [] } = useQuery({
    queryKey: ['consume-batches', consForm.facility_id, consForm.medicine_id],
    queryFn: async () => {
      const p = new URLSearchParams({
        facility_id: consForm.facility_id,
        medicine_id: consForm.medicine_id,
        status: 'active',
        page_size: '50',
      });
      return (await api.get<{ items: InventoryBatch[] }>(`/inventory?${p.toString()}`)).data.items.filter(
        (b) => b.usable_available_quantity > 0
      );
    },
    enabled: consumeOpen && Boolean(consForm.facility_id) && Boolean(consForm.medicine_id),
  });

  const [adjForm, setAdjForm] = useState({ quantity_delta: '0', reason: '' });
  const [resForm, setResForm] = useState({ quantity: '5', action: 'reserve', notes: '' });

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['inventory-batches'] });
    queryClient.invalidateQueries({ queryKey: ['inventory-transactions'] });
    queryClient.invalidateQueries({ queryKey: ['dashboard-analytics'] });
    queryClient.invalidateQueries({ queryKey: ['predictions'] });
  };

  const receiveMutation = useMutation({
    mutationFn: () =>
      api.post('/inventory/receive', {
        facility_id: Number(recvForm.facility_id),
        medicine_id: Number(recvForm.medicine_id),
        batch_number: recvForm.batch_number,
        quantity: Number(recvForm.quantity),
        manufacturing_date: recvForm.manufacturing_date,
        expiry_date: recvForm.expiry_date,
        received_date: todayStr,
        supplier_id: recvForm.supplier_id ? Number(recvForm.supplier_id) : null,
        storage_condition: recvForm.storage_condition,
        unit_cost: recvForm.unit_cost ? Number(recvForm.unit_cost) : null,
        notes: recvForm.notes,
      }),
    onSuccess: () => {
      invalidate();
      addToast('Stock receipt recorded and predictions updated.', 'success');
      setReceiveOpen(false);
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const consumeMutation = useMutation({
    mutationFn: () =>
      api.post('/inventory/consume', {
        facility_id: Number(consForm.facility_id),
        medicine_id: Number(consForm.medicine_id),
        batch_id: consForm.batch_id ? Number(consForm.batch_id) : null,
        quantity: Number(consForm.quantity),
        notes: consForm.notes,
      }),
    onSuccess: (res) => {
      invalidate();
      addToast(res.data.message || 'FEFO consumption recorded.', 'success');
      setConsumeOpen(false);
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const adjustMutation = useMutation({
    mutationFn: () =>
      api.post('/inventory/adjust', {
        batch_id: adjustTarget!.id,
        quantity_delta: Number(adjForm.quantity_delta),
        reason: adjForm.reason,
      }),
    onSuccess: () => {
      invalidate();
      addToast('Batch stock adjusted.', 'success');
      setAdjustTarget(null);
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const reserveMutation = useMutation({
    mutationFn: () =>
      api.post('/inventory/reserve', {
        batch_id: reserveTarget!.id,
        quantity: Number(resForm.quantity),
        action: resForm.action,
        notes: resForm.notes,
      }),
    onSuccess: () => {
      invalidate();
      addToast(`Stock ${resForm.action} completed.`, 'success');
      setReserveTarget(null);
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const facilities = facilitiesRes?.items || [];
  const medicines = medicinesRes?.items || [];

  if (isLoading) return <LoadingState message="Loading batch inventory..." />;
  if (isError) return <ErrorState message={extractErrorMessage(error)} onRetry={() => refetch()} />;

  const batches = data?.items || [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Inventory & Batch Management (FEFO)</h1>
          <p className="text-xs text-slate-500">
            Batch-level stock tracking, First-Expiry-First-Out consumption, reservations, and auditable stock movements
          </p>
        </div>
        {canModify && (
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" onClick={() => setConsumeOpen(true)}>
              <ArrowUpRight className="h-4 w-4 text-amber-600" /> Record Consumption (FEFO)
            </Button>
            <Button onClick={() => setReceiveOpen(true)}>
              <Plus className="h-4 w-4" /> Receive Stock
            </Button>
          </div>
        )}
      </div>

      {/* Tabs + Filters */}
      <Card className="p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex gap-2">
            <Button size="sm" variant={tab === 'batches' ? 'primary' : 'outline'} onClick={() => setTab('batches')}>
              Batch Inventory ({data?.total || 0})
            </Button>
            <Button size="sm" variant={tab === 'history' ? 'primary' : 'outline'} onClick={() => setTab('history')}>
              <History className="h-3.5 w-3.5" /> Movement Audit History
            </Button>
          </div>
          <div className="flex flex-wrap gap-2.5">
            <Select
              value={facilityId}
              onChange={(e) => {
                setFacilityId(e.target.value);
                setPage(1);
              }}
              className="w-52"
            >
              <option value="">All Facilities</option>
              {facilities.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.code} — {f.city}
                </option>
              ))}
            </Select>
            {tab === 'batches' && (
              <>
                <Select
                  value={statusFilter}
                  onChange={(e) => {
                    setStatusFilter(e.target.value);
                    setPage(1);
                  }}
                  className="w-40"
                >
                  <option value="">All Statuses</option>
                  <option value="active">Active</option>
                  <option value="expired">Expired</option>
                  <option value="depleted">Depleted</option>
                  <option value="quarantined">Quarantined</option>
                  <option value="recalled">Recalled</option>
                </Select>
                <Select
                  value={expiringDays}
                  onChange={(e) => {
                    setExpiringDays(e.target.value);
                    setPage(1);
                  }}
                  className="w-40"
                >
                  <option value="">All Expiry Windows</option>
                  <option value="7">Expiring &lt;= 7d</option>
                  <option value="15">Expiring &lt;= 15d</option>
                  <option value="30">Expiring &lt;= 30d</option>
                  <option value="60">Expiring &lt;= 60d</option>
                  <option value="90">Expiring &lt;= 90d</option>
                </Select>
                <Input
                  value={search}
                  onChange={(e) => {
                    setSearch(e.target.value);
                    setPage(1);
                  }}
                  placeholder="Search batch #..."
                  className="w-48"
                />
              </>
            )}
          </div>
        </div>
      </Card>

      {tab === 'batches' ? (
        batches.length === 0 ? (
          <EmptyState title="No inventory batches found" description="Try changing filters or receive new stock." />
        ) : (
          <Card>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-slate-600">
                  <tr>
                    <th className="px-4 py-3">Batch #</th>
                    <th className="px-4 py-3">Facility</th>
                    <th className="px-4 py-3">Medicine</th>
                    <th className="px-4 py-3">Current</th>
                    <th className="px-4 py-3">Reserved</th>
                    <th className="px-4 py-3">Usable</th>
                    <th className="px-4 py-3">Expiry</th>
                    <th className="px-4 py-3">Status</th>
                    {canModify && <th className="px-4 py-3 text-right">Actions</th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {batches.map((b) => (
                    <tr key={b.id} className="hover:bg-slate-50">
                      <td
                        className="cursor-pointer px-4 py-3 font-mono font-semibold text-navy-700 hover:underline"
                        onClick={() => navigate(`/inventory/batches/${b.id}`)}
                      >
                        {b.batch_number}
                      </td>
                      <td className="px-4 py-3">
                        <span className="font-medium text-slate-800">{b.facility_code}</span>
                      </td>
                      <td className="px-4 py-3">
                        <div className="font-medium text-slate-900">{b.medicine_name}</div>
                        <div className="text-[11px] text-slate-500">{b.storage_condition}</div>
                      </td>
                      <td className="px-4 py-3">{b.current_quantity}</td>
                      <td className="px-4 py-3 text-amber-700">{b.reserved_quantity}</td>
                      <td className="px-4 py-3 font-bold text-slate-900">{b.usable_available_quantity}</td>
                      <td className="px-4 py-3">
                        <div>{b.expiry_date}</div>
                        <div
                          className={`text-[11px] ${
                            (b.days_until_expiry ?? 999) < 0
                              ? 'font-semibold text-red-600'
                              : (b.days_until_expiry ?? 999) <= 30
                              ? 'font-semibold text-amber-600'
                              : 'text-slate-500'
                          }`}
                        >
                          {b.days_until_expiry != null
                            ? b.days_until_expiry < 0
                              ? `${Math.abs(b.days_until_expiry)}d ago`
                              : `${b.days_until_expiry}d left`
                            : ''}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge status={b.status} />
                      </td>
                      {canModify && (
                        <td className="px-4 py-3 text-right">
                          <div className="flex justify-end gap-1">
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => {
                                setAdjustTarget(b);
                                setAdjForm({ quantity_delta: '5', reason: '' });
                              }}
                              title="Adjust stock"
                            >
                              <Sliders className="h-3.5 w-3.5" />
                            </Button>
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => {
                                setReserveTarget(b);
                                setResForm({ quantity: '1', action: 'reserve', notes: '' });
                              }}
                              title="Reserve / Release"
                            >
                              <Lock className="h-3.5 w-3.5" />
                            </Button>
                          </div>
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination page={page} pageSize={20} total={data?.total || 0} onPageChange={setPage} />
          </Card>
        )
      ) : (
        <Card>
          <CardHeader title="Auditable Stock Movement History" subtitle="Every receipt, FEFO consumption, adjustment, reservation, and transfer" />
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-4 py-2.5">Timestamp</th>
                  <th className="px-4 py-2.5">Type</th>
                  <th className="px-4 py-2.5">Facility</th>
                  <th className="px-4 py-2.5">Medicine / Batch</th>
                  <th className="px-4 py-2.5">Delta</th>
                  <th className="px-4 py-2.5">Before → After</th>
                  <th className="px-4 py-2.5">Performed By</th>
                  <th className="px-4 py-2.5">Notes</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {txs.map((t) => (
                  <tr key={t.id} className="hover:bg-slate-50">
                    <td className="px-4 py-2.5 text-slate-500">{new Date(t.created_at).toLocaleString()}</td>
                    <td className="px-4 py-2.5">
                      <Badge tone={t.quantity_delta >= 0 ? 'teal' : 'amber'}>{t.transaction_type}</Badge>
                    </td>
                    <td className="px-4 py-2.5">{t.facility_name}</td>
                    <td className="px-4 py-2.5">
                      <div className="font-medium text-slate-900">{t.medicine_name}</div>
                      <div className="font-mono text-[10px] text-slate-500">{t.batch_number}</div>
                    </td>
                    <td className={`px-4 py-2.5 font-bold ${t.quantity_delta >= 0 ? 'text-emerald-600' : 'text-red-600'}`}>
                      {t.quantity_delta > 0 ? `+${t.quantity_delta}` : t.quantity_delta}
                    </td>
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
      )}

      {/* Receive Stock Modal */}
      <Modal open={receiveOpen} onClose={() => setReceiveOpen(false)} title="Receive Medicine Batch">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            receiveMutation.mutate();
          }}
          className="space-y-3"
        >
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Facility</label>
              <Select
                value={recvForm.facility_id}
                disabled={Boolean(user?.assigned_facility_id)}
                onChange={(e) => setRecvForm({ ...recvForm, facility_id: e.target.value })}
              >
                {facilities.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.name}
                  </option>
                ))}
              </Select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Medicine</label>
              <Select
                value={recvForm.medicine_id}
                onChange={(e) => {
                  const m = medicines.find((x) => x.id === Number(e.target.value));
                  setRecvForm({
                    ...recvForm,
                    medicine_id: e.target.value,
                    storage_condition: m?.storage_requirement || 'room_temp',
                  });
                }}
              >
                {medicines.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.generic_name}
                  </option>
                ))}
              </Select>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Batch Number</label>
              <Input
                value={recvForm.batch_number}
                onChange={(e) => setRecvForm({ ...recvForm, batch_number: e.target.value })}
                placeholder="BATCH-2026-01"
                required
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Quantity</label>
              <Input type="number" min={1} value={recvForm.quantity} onChange={(e) => setRecvForm({ ...recvForm, quantity: e.target.value })} required />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Manufacturing Date</label>
              <Input type="date" value={recvForm.manufacturing_date} onChange={(e) => setRecvForm({ ...recvForm, manufacturing_date: e.target.value })} required />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Expiry Date</label>
              <Input type="date" value={recvForm.expiry_date} onChange={(e) => setRecvForm({ ...recvForm, expiry_date: e.target.value })} required />
            </div>
          </div>
          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Supplier (Optional)</label>
              <Select value={recvForm.supplier_id} onChange={(e) => setRecvForm({ ...recvForm, supplier_id: e.target.value })}>
                <option value="">Default Approved</option>
                {suppliers.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </Select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Storage Condition</label>
              <Select value={recvForm.storage_condition} onChange={(e) => setRecvForm({ ...recvForm, storage_condition: e.target.value })}>
                <option value="room_temp">Room Temp</option>
                <option value="cold_chain_2_8c">Cold Chain (2–8°C)</option>
                <option value="frozen">Frozen</option>
              </Select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Unit Cost (Optional)</label>
              <Input type="number" step="0.5" min={0} value={recvForm.unit_cost} onChange={(e) => setRecvForm({ ...recvForm, unit_cost: e.target.value })} placeholder="Auto" />
            </div>
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Notes</label>
            <Input value={recvForm.notes} onChange={(e) => setRecvForm({ ...recvForm, notes: e.target.value })} placeholder="Supplier invoice / receipt notes" />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={() => setReceiveOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={receiveMutation.isPending}>
              <ArrowDownLeft className="h-4 w-4" /> Confirm Receipt
            </Button>
          </div>
        </form>
      </Modal>

      {/* Consume Stock Modal */}
      <Modal
        open={consumeOpen}
        onClose={() => setConsumeOpen(false)}
        title="Record Medicine Consumption (FEFO)"
        subtitle="Automatically deducts from the earliest-expiring active non-expired batch"
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            consumeMutation.mutate();
          }}
          className="space-y-3"
        >
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Facility</label>
            <Select
              value={consForm.facility_id}
              disabled={Boolean(user?.assigned_facility_id)}
              onChange={(e) => setConsForm({ ...consForm, facility_id: e.target.value })}
            >
              {facilities.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.name}
                </option>
              ))}
            </Select>
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Medicine</label>
            <Select value={consForm.medicine_id} onChange={(e) => setConsForm({ ...consForm, medicine_id: e.target.value, batch_id: '' })}>
              {medicines.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.generic_name}
                </option>
              ))}
            </Select>
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Batch Allocation</label>
            <Select value={consForm.batch_id} onChange={(e) => setConsForm({ ...consForm, batch_id: e.target.value })}>
              <option value="">Automatic FEFO (Earliest Expiry First)</option>
              {consumeCandidateBatches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.batch_number} — {b.usable_available_quantity} usable (exp {b.expiry_date})
                </option>
              ))}
            </Select>
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Quantity Consumed</label>
            <Input type="number" min={1} value={consForm.quantity} onChange={(e) => setConsForm({ ...consForm, quantity: e.target.value })} required />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Notes</label>
            <Input value={consForm.notes} onChange={(e) => setConsForm({ ...consForm, notes: e.target.value })} placeholder="Ward dispensing log..." />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={() => setConsumeOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={consumeMutation.isPending}>
              Record FEFO Consumption
            </Button>
          </div>
        </form>
      </Modal>

      {/* Adjust Stock Modal */}
      <Modal
        open={Boolean(adjustTarget)}
        onClose={() => setAdjustTarget(null)}
        title={`Adjust Batch ${adjustTarget?.batch_number || ''}`}
        subtitle={`Current: ${adjustTarget?.current_quantity ?? 0}, Reserved: ${adjustTarget?.reserved_quantity ?? 0}`}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            adjustMutation.mutate();
          }}
          className="space-y-3"
        >
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Quantity Delta (positive or negative)</label>
            <Input type="number" value={adjForm.quantity_delta} onChange={(e) => setAdjForm({ ...adjForm, quantity_delta: e.target.value })} required />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Audit Reason</label>
            <Input value={adjForm.reason} onChange={(e) => setAdjForm({ ...adjForm, reason: e.target.value })} placeholder="Physical cycle count variance..." required />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={() => setAdjustTarget(null)}>
              Cancel
            </Button>
            <Button type="submit" disabled={adjustMutation.isPending}>
              Apply Adjustment
            </Button>
          </div>
        </form>
      </Modal>

      {/* Reserve / Release Modal */}
      <Modal
        open={Boolean(reserveTarget)}
        onClose={() => setReserveTarget(null)}
        title={`Reserve / Release Stock — ${reserveTarget?.batch_number || ''}`}
        subtitle={`Usable: ${reserveTarget?.usable_available_quantity ?? 0}, Currently Reserved: ${reserveTarget?.reserved_quantity ?? 0}`}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            reserveMutation.mutate();
          }}
          className="space-y-3"
        >
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Action</label>
            <Select value={resForm.action} onChange={(e) => setResForm({ ...resForm, action: e.target.value })}>
              <option value="reserve">Reserve Stock</option>
              <option value="release">Release Reserved Stock</option>
            </Select>
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Quantity</label>
            <Input type="number" min={1} value={resForm.quantity} onChange={(e) => setResForm({ ...resForm, quantity: e.target.value })} required />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Notes</label>
            <Input value={resForm.notes} onChange={(e) => setResForm({ ...resForm, notes: e.target.value })} />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={() => setReserveTarget(null)}>
              Cancel
            </Button>
            <Button type="submit" disabled={reserveMutation.isPending}>
              Submit
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
