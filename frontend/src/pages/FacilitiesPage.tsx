import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Building2, Edit3, Eye, MapPin, Plus } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { api, extractErrorMessage } from '@/services/api';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/components/ToastContext';
import { Facility, RedistributionRecommendation } from '@/types';
import { IndiaNetworkMap } from '@/components/IndiaNetworkMap';
import {
  Button,
  Card,
  CardHeader,
  ConfirmDialog,
  EmptyState,
  ErrorState,
  Input,
  LoadingState,
  Modal,
  Select,
  StatusBadge,
} from '@/components/ui';

const FACILITY_TYPES = [
  'Government hospital',
  'Private hospital',
  'Primary health centre',
  'Community health centre',
  'Medical warehouse',
  'Central distribution centre',
];

export const FacilitiesPage: React.FC = () => {
  const { user, hasRole } = useAuth();
  const { addToast } = useToast();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [search, setSearch] = useState('');
  const [typeFilter, setTypeFilter] = useState('');
  const [compareIds, setCompareIds] = useState<number[]>([]);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<Facility | null>(null);
  const [confirmToggleFac, setConfirmToggleFac] = useState<Facility | null>(null);

  const [form, setForm] = useState({
    code: '',
    name: '',
    facility_type: FACILITY_TYPES[0],
    address: '',
    city: '',
    state: 'Maharashtra',
    latitude: '18.5204',
    longitude: '73.8567',
    contact_person: '',
    contact_phone: '',
    contact_email: '',
    storage_capacity: '15000',
    cold_storage_capacity: '2500',
  });

  const isSuperAdmin = hasRole('super_admin');
  const isFacAdmin = hasRole('facility_admin');
  const canCreate = isSuperAdmin;
  const canEditFacility = (f: Facility) => isSuperAdmin || (isFacAdmin && user?.assigned_facility_id === f.id);

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['facilities', search, typeFilter],
    queryFn: async () => {
      const p = new URLSearchParams({ page_size: '50', include_inactive: 'true' });
      if (search.trim()) p.set('search', search.trim());
      if (typeFilter) p.set('facility_type', typeFilter);
      return (await api.get<{ items: Facility[]; total: number }>(`/facilities?${p.toString()}`)).data;
    },
  });

  const { data: openRecs = [] } = useQuery({
    queryKey: ['redistribution-recs-map'],
    queryFn: async () => (await api.get<RedistributionRecommendation[]>('/redistribution/recommendations?status=recommended')).data,
  });

  const { data: comparison = [] } = useQuery({
    queryKey: ['facility-comparison', compareIds],
    queryFn: async () => {
      const q = compareIds.length ? `?facility_ids=${compareIds.join(',')}` : '';
      return (await api.get<Array<Record<string, any>>>(`/analytics/facility-comparison${q}`)).data;
    },
    enabled: compareIds.length >= 2,
  });

  const saveMutation = useMutation({
    mutationFn: async () => {
      const payload = {
        ...form,
        latitude: parseFloat(form.latitude),
        longitude: parseFloat(form.longitude),
        storage_capacity: parseInt(form.storage_capacity, 10),
        cold_storage_capacity: parseInt(form.cold_storage_capacity, 10),
      };
      if (editing) {
        return api.put(`/facilities/${editing.id}`, payload);
      }
      return api.post('/facilities', payload);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['facilities'] });
      addToast(editing ? 'Facility updated.' : 'Facility added to network.', 'success');
      setModalOpen(false);
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const toggleActiveMutation = useMutation({
    mutationFn: (fac: Facility) =>
      api.put(`/facilities/${fac.id}`, {
        is_active: !fac.is_active,
        operating_status: fac.is_active ? 'inactive' : 'active',
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['facilities'] });
      addToast('Facility status updated.', 'success');
      setConfirmToggleFac(null);
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const openCreate = () => {
    setEditing(null);
    setForm({
      code: '',
      name: '',
      facility_type: FACILITY_TYPES[0],
      address: '',
      city: '',
      state: 'Maharashtra',
      latitude: '18.5204',
      longitude: '73.8567',
      contact_person: '',
      contact_phone: '',
      contact_email: '',
      storage_capacity: '15000',
      cold_storage_capacity: '2500',
    });
    setModalOpen(true);
  };

  const openEdit = (f: Facility) => {
    setEditing(f);
    setForm({
      code: f.code,
      name: f.name,
      facility_type: f.facility_type,
      address: f.address,
      city: f.city,
      state: f.state,
      latitude: String(f.latitude),
      longitude: String(f.longitude),
      contact_person: f.contact_person,
      contact_phone: f.contact_phone,
      contact_email: f.contact_email,
      storage_capacity: String(f.storage_capacity),
      cold_storage_capacity: String(f.cold_storage_capacity),
    });
    setModalOpen(true);
  };

  const toggleCompare = (id: number) => {
    setCompareIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  if (isLoading) return <LoadingState message="Loading facility network..." />;
  if (isError) return <ErrorState message={extractErrorMessage(error)} onRetry={() => refetch()} />;

  const facilities = data?.items || [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Healthcare Facilities Network</h1>
          <p className="text-xs text-slate-500">
            Manage hospitals, PHCs, CHCs, and medical warehouses; inspect regional coordinates and compare stock health
          </p>
        </div>
        {canCreate && (
          <Button onClick={openCreate}>
            <Plus className="h-4 w-4" /> Add Facility
          </Button>
        )}
      </div>

      {/* Interactive Network Map */}
      <IndiaNetworkMap
        facilities={facilities.filter((f) => f.is_active)}
        recommendations={openRecs}
        onSelectFacility={(fac) => navigate(`/facilities/${fac.id}`)}
        onSelectRecommendation={() => navigate('/redistribution')}
      />

      {/* Search & Filters */}
      <Card className="p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap gap-2.5">
            <Input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search facility name, code, city..."
              className="w-64"
            />
            <Select value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)} className="w-56">
              <option value="">All Facility Types</option>
              {FACILITY_TYPES.map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </Select>
          </div>
          {compareIds.length > 0 && (
            <div className="flex items-center gap-2 text-xs text-slate-600">
              <span>{compareIds.length} selected for comparison</span>
              <Button size="sm" variant="ghost" onClick={() => setCompareIds([])}>
                Clear
              </Button>
            </div>
          )}
        </div>
      </Card>

      {/* Facility Comparison Table (when >=2 selected) */}
      {compareIds.length >= 2 && comparison.length >= 2 && (
        <Card>
          <CardHeader title="Side-by-Side Facility Inventory Comparison" subtitle="Selected facilities stock, utilization & risk profile" />
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-4 py-2.5">Facility</th>
                  <th className="px-4 py-2.5">Type</th>
                  <th className="px-4 py-2.5">Usable Stock</th>
                  <th className="px-4 py-2.5">Utilization</th>
                  <th className="px-4 py-2.5">Near-Expiry (&lt;=30d)</th>
                  <th className="px-4 py-2.5">Critical Shortages</th>
                  <th className="px-4 py-2.5">Surplus Medicines</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {comparison.map((row) => (
                  <tr key={row.facility_id}>
                    <td className="px-4 py-2.5 font-semibold text-slate-900">{row.name}</td>
                    <td className="px-4 py-2.5 text-slate-600">{row.facility_type}</td>
                    <td className="px-4 py-2.5 font-semibold">{row.total_usable_stock}</td>
                    <td className="px-4 py-2.5">{row.utilization_pct}%</td>
                    <td className="px-4 py-2.5 text-amber-700">{row.near_expiry_units} units</td>
                    <td className="px-4 py-2.5 text-red-700 font-semibold">{row.critical_shortages}</td>
                    <td className="px-4 py-2.5 text-emerald-700 font-semibold">{row.surplus_medicines_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {/* Facilities Grid */}
      {facilities.length === 0 ? (
        <EmptyState title="No facilities found" description="Try adjusting your search or filter criteria." />
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {facilities.map((fac) => (
            <Card key={fac.id} className="flex flex-col justify-between p-5">
              <div>
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2.5">
                    <div className="rounded-xl bg-navy-50 p-2 text-navy-700">
                      <Building2 className="h-5 w-5" />
                    </div>
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-xs font-bold text-navy-700">{fac.code}</span>
                        <StatusBadge status={fac.is_active ? fac.operating_status : 'inactive'} />
                      </div>
                      <h3 className="mt-0.5 text-sm font-semibold text-slate-900">{fac.name}</h3>
                    </div>
                  </div>
                  <input
                    type="checkbox"
                    checked={compareIds.includes(fac.id)}
                    onChange={() => toggleCompare(fac.id)}
                    title="Select to compare"
                    className="h-4 w-4 rounded border-slate-300 text-navy-700"
                  />
                </div>

                <div className="mt-3 space-y-1 text-xs text-slate-600">
                  <div className="flex items-center gap-1.5">
                    <MapPin className="h-3.5 w-3.5 text-slate-400" />
                    <span>
                      {fac.city}, {fac.state} · {fac.facility_type}
                    </span>
                  </div>
                  <div>
                    Contact: <span className="font-medium text-slate-800">{fac.contact_person}</span> ({fac.contact_phone})
                  </div>
                  {fac.assigned_administrators && fac.assigned_administrators.length > 0 && (
                    <div className="text-[11px] text-slate-500">
                      Assigned staff: {fac.assigned_administrators.map((a) => a.full_name).join(', ')}
                    </div>
                  )}
                </div>

                <div className="mt-4 grid grid-cols-3 gap-2 rounded-lg bg-slate-50 p-2.5 text-center text-xs">
                  <div>
                    <div className="text-[10px] text-slate-500">Usable Units</div>
                    <div className="font-bold text-slate-900">{fac.stats?.usable_units ?? 0}</div>
                  </div>
                  <div>
                    <div className="text-[10px] text-slate-500">Critical Alerts</div>
                    <div className="font-bold text-red-600">{fac.stats?.critical_stockouts ?? 0}</div>
                  </div>
                  <div>
                    <div className="text-[10px] text-slate-500">Surplus Items</div>
                    <div className="font-bold text-emerald-600">{fac.stats?.surplus_medicines ?? 0}</div>
                  </div>
                </div>
              </div>

              <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3">
                <Button size="sm" variant="outline" onClick={() => navigate(`/facilities/${fac.id}`)}>
                  <Eye className="h-3.5 w-3.5" /> Details & Inventory
                </Button>
                <div className="flex gap-1.5">
                  {canEditFacility(fac) && (
                    <Button size="sm" variant="ghost" onClick={() => openEdit(fac)}>
                      <Edit3 className="h-3.5 w-3.5" /> Edit
                    </Button>
                  )}
                  {canCreate && (
                    <Button
                      size="sm"
                      variant={fac.is_active ? 'ghost' : 'secondary'}
                      onClick={() => setConfirmToggleFac(fac)}
                    >
                      {fac.is_active ? 'Deactivate' : 'Activate'}
                    </Button>
                  )}
                </div>
              </div>
            </Card>
          ))}
        </div>
      )}

      {/* Create / Edit Facility Modal */}
      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editing ? `Edit ${editing.name}` : 'Add Healthcare Facility'}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            saveMutation.mutate();
          }}
          className="space-y-3.5"
        >
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Facility Code</label>
              <Input
                value={form.code}
                disabled={Boolean(editing)}
                onChange={(e) => setForm({ ...form, code: e.target.value })}
                placeholder="FAC-I"
                required
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Facility Type</label>
              <Select
                value={form.facility_type}
                onChange={(e) => setForm({ ...form, facility_type: e.target.value })}
              >
                {FACILITY_TYPES.map((t) => (
                  <option key={t} value={t}>
                    {t}
                  </option>
                ))}
              </Select>
            </div>
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Facility Name</label>
            <Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">City</label>
              <Input value={form.city} onChange={(e) => setForm({ ...form, city: e.target.value })} required />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">State</label>
              <Input value={form.state} onChange={(e) => setForm({ ...form, state: e.target.value })} required />
            </div>
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Address</label>
            <Input value={form.address} onChange={(e) => setForm({ ...form, address: e.target.value })} required />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Latitude</label>
              <Input type="number" step="0.0001" value={form.latitude} onChange={(e) => setForm({ ...form, latitude: e.target.value })} required />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Longitude</label>
              <Input type="number" step="0.0001" value={form.longitude} onChange={(e) => setForm({ ...form, longitude: e.target.value })} required />
            </div>
          </div>
          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Contact Person</label>
              <Input value={form.contact_person} onChange={(e) => setForm({ ...form, contact_person: e.target.value })} required />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Phone</label>
              <Input value={form.contact_phone} onChange={(e) => setForm({ ...form, contact_phone: e.target.value })} required />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Email</label>
              <Input type="email" value={form.contact_email} onChange={(e) => setForm({ ...form, contact_email: e.target.value })} required />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Storage Capacity</label>
              <Input type="number" value={form.storage_capacity} onChange={(e) => setForm({ ...form, storage_capacity: e.target.value })} required />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Cold Storage Capacity</label>
              <Input type="number" value={form.cold_storage_capacity} onChange={(e) => setForm({ ...form, cold_storage_capacity: e.target.value })} required />
            </div>
          </div>
          <div className="flex justify-end gap-2 pt-3">
            <Button type="button" variant="outline" onClick={() => setModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={saveMutation.isPending}>
              {saveMutation.isPending ? 'Saving...' : 'Save Facility'}
            </Button>
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        open={Boolean(confirmToggleFac)}
        onClose={() => setConfirmToggleFac(null)}
        onConfirm={() => confirmToggleFac && toggleActiveMutation.mutate(confirmToggleFac)}
        title={confirmToggleFac?.is_active ? 'Deactivate Facility' : 'Activate Facility'}
        message={`Are you sure you want to ${confirmToggleFac?.is_active ? 'deactivate' : 'activate'} ${confirmToggleFac?.name}?`}
        confirmLabel={confirmToggleFac?.is_active ? 'Deactivate' : 'Activate'}
        variant={confirmToggleFac?.is_active ? 'danger' : 'primary'}
        loading={toggleActiveMutation.isPending}
      />
    </div>
  );
};
