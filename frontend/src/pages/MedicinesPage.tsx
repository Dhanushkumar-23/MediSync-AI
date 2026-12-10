import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Edit3, Plus } from 'lucide-react';
import { api, extractErrorMessage } from '@/services/api';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/components/ToastContext';
import { Medicine, MedicineCategory, Supplier } from '@/types';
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
  Pagination,
  Select,
  StatusBadge,
} from '@/components/ui';

export const MedicinesPage: React.FC = () => {
  const { hasRole } = useAuth();
  const { addToast } = useToast();
  const queryClient = useQueryClient();

  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');
  const [categoryId, setCategoryId] = useState('');
  const [criticality, setCriticality] = useState('');
  const [sortBy, setSortBy] = useState('generic_name');
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<Medicine | null>(null);
  const [confirmToggleMed, setConfirmToggleMed] = useState<Medicine | null>(null);

  const canEdit = hasRole('super_admin', 'facility_admin', 'pharmacist');

  const { data: categories = [] } = useQuery({
    queryKey: ['medicine-categories'],
    queryFn: async () => (await api.get<MedicineCategory[]>('/medicines/categories')).data,
  });

  const { data: suppliers = [] } = useQuery({
    queryKey: ['suppliers'],
    queryFn: async () => (await api.get<Supplier[]>('/suppliers')).data,
  });

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['medicines', page, search, categoryId, criticality, sortBy],
    queryFn: async () => {
      const p = new URLSearchParams({
        page: String(page),
        page_size: '15',
        sort_by: sortBy,
        include_inactive: 'true',
      });
      if (search.trim()) p.set('search', search.trim());
      if (categoryId) p.set('category_id', categoryId);
      if (criticality) p.set('criticality', criticality);
      return (await api.get<{ items: Medicine[]; total: number }>(`/medicines?${p.toString()}`)).data;
    },
  });

  const [form, setForm] = useState({
    generic_code: '',
    generic_name: '',
    brand_name: '',
    category_id: '1',
    strength: '',
    dosage_form: 'Tablet',
    unit_of_measure: 'strips',
    storage_requirement: 'room_temp',
    criticality: 'essential',
    min_stock_threshold: '20',
    default_safety_stock: '15',
    approved_supplier_id: '1',
    unit_cost: '50',
    min_order_quantity: '20',
    pack_size: '10',
  });

  const saveMutation = useMutation({
    mutationFn: async () => {
      const payload = {
        ...form,
        category_id: Number(form.category_id),
        min_stock_threshold: Number(form.min_stock_threshold),
        default_safety_stock: Number(form.default_safety_stock),
        approved_supplier_id: form.approved_supplier_id ? Number(form.approved_supplier_id) : null,
        unit_cost: Number(form.unit_cost),
        min_order_quantity: Number(form.min_order_quantity),
        pack_size: Number(form.pack_size),
      };
      if (editing) return api.put(`/medicines/${editing.id}`, payload);
      return api.post('/medicines', payload);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['medicines'] });
      addToast(editing ? 'Medicine updated.' : 'Medicine added to catalogue.', 'success');
      setModalOpen(false);
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const toggleStatus = useMutation({
    mutationFn: (m: Medicine) => api.put(`/medicines/${m.id}`, { is_active: !m.is_active }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['medicines'] });
      addToast('Medicine status updated.', 'success');
      setConfirmToggleMed(null);
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const openCreate = () => {
    setEditing(null);
    setForm({
      generic_code: '',
      generic_name: '',
      brand_name: '',
      category_id: String(categories[0]?.id || 1),
      strength: '',
      dosage_form: 'Tablet',
      unit_of_measure: 'strips',
      storage_requirement: 'room_temp',
      criticality: 'essential',
      min_stock_threshold: '20',
      default_safety_stock: '15',
      approved_supplier_id: String(suppliers[0]?.id || ''),
      unit_cost: '50',
      min_order_quantity: '20',
      pack_size: '10',
    });
    setModalOpen(true);
  };

  const openEdit = (m: Medicine) => {
    setEditing(m);
    setForm({
      generic_code: m.generic_code,
      generic_name: m.generic_name,
      brand_name: m.brand_name,
      category_id: String(m.category_id),
      strength: m.strength,
      dosage_form: m.dosage_form,
      unit_of_measure: m.unit_of_measure,
      storage_requirement: m.storage_requirement,
      criticality: m.criticality,
      min_stock_threshold: String(m.min_stock_threshold),
      default_safety_stock: String(m.default_safety_stock),
      approved_supplier_id: m.approved_supplier_id ? String(m.approved_supplier_id) : '',
      unit_cost: String(m.unit_cost),
      min_order_quantity: String(m.min_order_quantity),
      pack_size: String(m.pack_size),
    });
    setModalOpen(true);
  };

  if (isLoading) return <LoadingState message="Loading medicine master catalogue..." />;
  if (isError) return <ErrorState message={extractErrorMessage(error)} onRetry={() => refetch()} />;

  const items = data?.items || [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Centralized Medicine Master Catalogue</h1>
          <p className="text-xs text-slate-500">
            Generic identifiers match medicines across all facilities with storage, safety stock, and supplier rules
          </p>
        </div>
        {canEdit && (
          <Button onClick={openCreate}>
            <Plus className="h-4 w-4" /> Add Medicine
          </Button>
        )}
      </div>

      <Card className="p-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
          <Input
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search generic, brand, code..."
          />
          <Select
            value={categoryId}
            onChange={(e) => {
              setCategoryId(e.target.value);
              setPage(1);
            }}
          >
            <option value="">All Categories</option>
            {categories.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </Select>
          <Select
            value={criticality}
            onChange={(e) => {
              setCriticality(e.target.value);
              setPage(1);
            }}
          >
            <option value="">All Criticalities</option>
            <option value="vital">Vital</option>
            <option value="essential">Essential</option>
            <option value="desirable">Desirable</option>
          </Select>
          <Select value={sortBy} onChange={(e) => setSortBy(e.target.value)}>
            <option value="generic_name">Sort by Name</option>
            <option value="code">Sort by Code</option>
            <option value="criticality">Sort by Criticality</option>
            <option value="unit_cost">Sort by Unit Cost</option>
          </Select>
        </div>
      </Card>

      {items.length === 0 ? (
        <EmptyState title="No medicines matched" description="Adjust filters or add a new medicine specification." />
      ) : (
        <Card>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-4 py-3">Code</th>
                  <th className="px-4 py-3">Generic / Brand Name</th>
                  <th className="px-4 py-3">Category</th>
                  <th className="px-4 py-3">Spec & Storage</th>
                  <th className="px-4 py-3">Criticality</th>
                  <th className="px-4 py-3">Min / Safety</th>
                  <th className="px-4 py-3">Supplier (Cost)</th>
                  <th className="px-4 py-3">Status</th>
                  {canEdit && <th className="px-4 py-3 text-right">Actions</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {items.map((m) => (
                  <tr key={m.id} className="hover:bg-slate-50">
                    <td className="px-4 py-3 font-mono font-semibold text-navy-700">{m.generic_code}</td>
                    <td className="px-4 py-3">
                      <div className="font-semibold text-slate-900">{m.generic_name}</div>
                      <div className="text-[11px] text-slate-500">{m.brand_name}</div>
                    </td>
                    <td className="px-4 py-3 text-slate-600">{m.category?.name}</td>
                    <td className="px-4 py-3">
                      <div>
                        {m.strength} · {m.dosage_form} ({m.unit_of_measure})
                      </div>
                      <div className="text-[11px] text-slate-500">{m.storage_requirement}</div>
                    </td>
                    <td className="px-4 py-3">
                      <Badge tone={m.criticality === 'vital' ? 'red' : m.criticality === 'essential' ? 'amber' : 'slate'}>
                        {m.criticality}
                      </Badge>
                    </td>
                    <td className="px-4 py-3">
                      {m.min_stock_threshold} / {m.default_safety_stock}
                    </td>
                    <td className="px-4 py-3">
                      <div>{m.approved_supplier?.name || 'Unassigned'}</div>
                      <div className="text-[11px] text-slate-500">INR {m.unit_cost} · MOQ {m.min_order_quantity}</div>
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge status={m.is_active ? 'active' : 'inactive'} />
                    </td>
                    {canEdit && (
                      <td className="px-4 py-3 text-right">
                        <div className="flex justify-end gap-1">
                          <Button size="sm" variant="ghost" onClick={() => openEdit(m)}>
                            <Edit3 className="h-3.5 w-3.5" />
                          </Button>
                          <Button size="sm" variant="ghost" onClick={() => setConfirmToggleMed(m)}>
                            {m.is_active ? 'Deactivate' : 'Activate'}
                          </Button>
                        </div>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination page={page} pageSize={15} total={data?.total || 0} onPageChange={setPage} />
        </Card>
      )}

      <Modal open={modalOpen} onClose={() => setModalOpen(false)} title={editing ? `Edit ${editing.generic_name}` : 'Add Medicine Specification'}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            saveMutation.mutate();
          }}
          className="space-y-3"
        >
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Generic Code</label>
              <Input
                value={form.generic_code}
                disabled={Boolean(editing)}
                onChange={(e) => setForm({ ...form, generic_code: e.target.value })}
                placeholder="MED-31"
                required
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Category</label>
              <Select value={form.category_id} onChange={(e) => setForm({ ...form, category_id: e.target.value })}>
                {categories.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </Select>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Generic Name</label>
              <Input value={form.generic_name} onChange={(e) => setForm({ ...form, generic_name: e.target.value })} required />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Brand Name</label>
              <Input value={form.brand_name} onChange={(e) => setForm({ ...form, brand_name: e.target.value })} required />
            </div>
          </div>
          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Strength</label>
              <Input value={form.strength} onChange={(e) => setForm({ ...form, strength: e.target.value })} required />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Dosage Form</label>
              <Input value={form.dosage_form} onChange={(e) => setForm({ ...form, dosage_form: e.target.value })} required />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Unit of Measure</label>
              <Input value={form.unit_of_measure} onChange={(e) => setForm({ ...form, unit_of_measure: e.target.value })} required />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Storage Requirement</label>
              <Select value={form.storage_requirement} onChange={(e) => setForm({ ...form, storage_requirement: e.target.value })}>
                <option value="room_temp">Room Temp (15–25°C)</option>
                <option value="cold_chain_2_8c">Cold Chain (2–8°C)</option>
                <option value="frozen">Frozen</option>
              </Select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Criticality</label>
              <Select value={form.criticality} onChange={(e) => setForm({ ...form, criticality: e.target.value })}>
                <option value="vital">Vital</option>
                <option value="essential">Essential</option>
                <option value="desirable">Desirable</option>
              </Select>
            </div>
          </div>
          <div className="grid grid-cols-5 gap-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Min Stock</label>
              <Input type="number" value={form.min_stock_threshold} onChange={(e) => setForm({ ...form, min_stock_threshold: e.target.value })} required />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Safety Stock</label>
              <Input type="number" value={form.default_safety_stock} onChange={(e) => setForm({ ...form, default_safety_stock: e.target.value })} required />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">MOQ</label>
              <Input type="number" min={1} value={form.min_order_quantity} onChange={(e) => setForm({ ...form, min_order_quantity: e.target.value })} required />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Pack Size</label>
              <Input type="number" min={1} value={form.pack_size} onChange={(e) => setForm({ ...form, pack_size: e.target.value })} required />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Unit Cost</label>
              <Input type="number" step="0.5" value={form.unit_cost} onChange={(e) => setForm({ ...form, unit_cost: e.target.value })} required />
            </div>
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Approved Supplier</label>
            <Select value={form.approved_supplier_id} onChange={(e) => setForm({ ...form, approved_supplier_id: e.target.value })}>
              {suppliers.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name} ({s.default_lead_time_days}d lead)
                </option>
              ))}
            </Select>
          </div>
          <div className="flex justify-end gap-2 pt-3">
            <Button type="button" variant="outline" onClick={() => setModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={saveMutation.isPending}>
              {saveMutation.isPending ? 'Saving...' : 'Save Medicine'}
            </Button>
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        open={Boolean(confirmToggleMed)}
        onClose={() => setConfirmToggleMed(null)}
        onConfirm={() => confirmToggleMed && toggleStatus.mutate(confirmToggleMed)}
        title={confirmToggleMed?.is_active ? 'Deactivate Medicine' : 'Activate Medicine'}
        message={`Are you sure you want to ${confirmToggleMed?.is_active ? 'deactivate' : 'activate'} ${confirmToggleMed?.generic_name}?`}
        confirmLabel={confirmToggleMed?.is_active ? 'Deactivate' : 'Activate'}
        variant={confirmToggleMed?.is_active ? 'danger' : 'primary'}
        loading={toggleStatus.isPending}
      />
    </div>
  );
};
