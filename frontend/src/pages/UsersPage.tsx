import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Edit3, Plus, UserCheck, UserX } from 'lucide-react';
import { api, extractErrorMessage } from '@/services/api';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/components/ToastContext';
import { Facility, Role, User } from '@/types';
import {
  Badge,
  Button,
  Card,
  ConfirmDialog,
  ErrorState,
  Input,
  LoadingState,
  Modal,
  Pagination,
  Select,
  StatusBadge,
} from '@/components/ui';

export const UsersPage: React.FC = () => {
  const { user: currentUser, hasRole } = useAuth();
  const { addToast } = useToast();
  const queryClient = useQueryClient();
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');
  const [roleFilter, setRoleFilter] = useState('');
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<User | null>(null);
  const [confirmToggleUser, setConfirmToggleUser] = useState<User | null>(null);

  const isSuperAdmin = hasRole('super_admin');

  const [form, setForm] = useState({
    username: '',
    email: '',
    full_name: '',
    password: '',
    role_name: 'pharmacist',
    assigned_facility_id: currentUser?.assigned_facility_id ? String(currentUser.assigned_facility_id) : '',
    phone: '',
  });

  const { data: roles = [] } = useQuery({
    queryKey: ['roles'],
    queryFn: async () => (await api.get<Role[]>('/roles')).data,
  });

  const { data: facilitiesRes } = useQuery({
    queryKey: ['facilities-brief'],
    queryFn: async () => (await api.get<{ items: Facility[] }>('/facilities?page_size=50')).data,
  });

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['users', page, search, roleFilter],
    queryFn: async () => {
      const p = new URLSearchParams({ page: String(page), page_size: '20' });
      if (search.trim()) p.set('search', search.trim());
      if (roleFilter) p.set('role_name', roleFilter);
      return (await api.get<{ items: User[]; total: number }>(`/users?${p.toString()}`)).data;
    },
  });

  const saveMutation = useMutation({
    mutationFn: async () => {
      if (editing) {
        const payload: Record<string, unknown> = {
          email: form.email,
          full_name: form.full_name,
          phone: form.phone,
          role_name: form.role_name,
        };
        if (isSuperAdmin) {
          payload.assigned_facility_id = form.assigned_facility_id ? Number(form.assigned_facility_id) : null;
        }
        if (form.password.trim()) {
          payload.password = form.password.trim();
        }
        return (await api.put<User>(`/users/${editing.id}`, payload)).data;
      }
      return (
        await api.post<User>('/users', {
          ...form,
          assigned_facility_id: form.assigned_facility_id ? Number(form.assigned_facility_id) : null,
        })
      ).data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['users'] });
      addToast(editing ? 'User updated successfully.' : 'User created successfully.', 'success');
      setModalOpen(false);
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const toggleActiveMutation = useMutation({
    mutationFn: (u: User) => api.put(`/users/${u.id}`, { is_active: !u.is_active }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['users'] });
      addToast('User status updated.', 'success');
      setConfirmToggleUser(null);
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const openCreate = () => {
    setEditing(null);
    setForm({
      username: '',
      email: '',
      full_name: '',
      password: '',
      role_name: 'pharmacist',
      assigned_facility_id: currentUser?.assigned_facility_id ? String(currentUser.assigned_facility_id) : '',
      phone: '',
    });
    setModalOpen(true);
  };

  const openEdit = (u: User) => {
    setEditing(u);
    setForm({
      username: u.username,
      email: u.email,
      full_name: u.full_name,
      password: '',
      role_name: u.role.name,
      assigned_facility_id: u.assigned_facility_id ? String(u.assigned_facility_id) : '',
      phone: u.phone || '',
    });
    setModalOpen(true);
  };

  const assignableRoles = isSuperAdmin
    ? roles
    : roles.filter((r) => !['super_admin', 'supply_chain_manager'].includes(r.name));

  if (isLoading) return <LoadingState message="Loading user accounts..." />;
  if (isError) return <ErrorState message={extractErrorMessage(error)} onRetry={() => refetch()} />;

  const users = data?.items || [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900">User Management & Role Permissions</h1>
          <p className="text-xs text-slate-500">
            Manage RBAC user accounts, facility assignments, and active statuses
          </p>
        </div>
        <Button onClick={openCreate}>
          <Plus className="h-4 w-4" /> Create User
        </Button>
      </div>

      <Card className="p-4">
        <div className="flex flex-wrap gap-3">
          <Input
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search username, full name, or email..."
            className="max-w-sm"
          />
          <Select
            value={roleFilter}
            onChange={(e) => {
              setRoleFilter(e.target.value);
              setPage(1);
            }}
            className="w-56"
          >
            <option value="">All Roles</option>
            {roles.map((r) => (
              <option key={r.id} value={r.name}>
                {r.display_name}
              </option>
            ))}
          </Select>
        </div>
      </Card>

      <Card>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-slate-600">
              <tr>
                <th className="px-4 py-3">User</th>
                <th className="px-4 py-3">Email</th>
                <th className="px-4 py-3">Role</th>
                <th className="px-4 py-3">Assigned Facility</th>
                <th className="px-4 py-3">Last Login</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {users.map((u) => (
                <tr key={u.id} className="hover:bg-slate-50">
                  <td className="px-4 py-3">
                    <div className="font-semibold text-slate-900">{u.full_name}</div>
                    <div className="font-mono text-[11px] text-slate-500">@{u.username}</div>
                  </td>
                  <td className="px-4 py-3 text-slate-600">{u.email}</td>
                  <td className="px-4 py-3">
                    <Badge tone="navy">{u.role.display_name}</Badge>
                  </td>
                  <td className="px-4 py-3 text-slate-700">
                    {u.assigned_facility ? `${u.assigned_facility.code} · ${u.assigned_facility.city}` : 'Network-Wide'}
                  </td>
                  <td className="px-4 py-3 text-slate-500">
                    {u.last_login_at ? new Date(u.last_login_at).toLocaleString() : 'Never'}
                  </td>
                  <td className="px-4 py-3">
                    <StatusBadge status={u.is_active ? 'active' : 'inactive'} />
                  </td>
                  <td className="px-4 py-3 text-right">
                    <div className="flex justify-end gap-1">
                      <Button size="sm" variant="ghost" onClick={() => openEdit(u)} title="Edit user">
                        <Edit3 className="h-3.5 w-3.5" />
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => setConfirmToggleUser(u)}>
                        {u.is_active ? (
                          <>
                            <UserX className="h-3.5 w-3.5 text-red-600" /> Deactivate
                          </>
                        ) : (
                          <>
                            <UserCheck className="h-3.5 w-3.5 text-emerald-600" /> Activate
                          </>
                        )}
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <Pagination page={page} pageSize={20} total={data?.total || 0} onPageChange={setPage} />
      </Card>

      <Modal open={modalOpen} onClose={() => setModalOpen(false)} title={editing ? `Edit @${editing.username}` : 'Create User Account'}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            saveMutation.mutate();
          }}
          className="space-y-3"
        >
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Username</label>
              <Input value={form.username} disabled={Boolean(editing)} onChange={(e) => setForm({ ...form, username: e.target.value })} required />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Full Name</label>
              <Input value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} required />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Email</label>
              <Input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} required />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                {editing ? 'New Password (optional)' : 'Password (min 8 chars + digit)'}
              </label>
              <Input type="password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} required={!editing} />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Role</label>
              <Select value={form.role_name} onChange={(e) => setForm({ ...form, role_name: e.target.value })}>
                {assignableRoles.map((r) => (
                  <option key={r.id} value={r.name}>
                    {r.display_name}
                  </option>
                ))}
              </Select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Assigned Facility</label>
              <Select
                value={form.assigned_facility_id}
                disabled={!isSuperAdmin}
                onChange={(e) => setForm({ ...form, assigned_facility_id: e.target.value })}
              >
                <option value="">Network-Wide (None)</option>
                {(facilitiesRes?.items || []).map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.code} — {f.city}
                  </option>
                ))}
              </Select>
            </div>
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Phone</label>
            <Input value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} placeholder="+91-..." />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={() => setModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={saveMutation.isPending}>
              {editing ? 'Save Changes' : 'Create Account'}
            </Button>
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        open={Boolean(confirmToggleUser)}
        onClose={() => setConfirmToggleUser(null)}
        onConfirm={() => confirmToggleUser && toggleActiveMutation.mutate(confirmToggleUser)}
        title={confirmToggleUser?.is_active ? 'Deactivate User' : 'Activate User'}
        message={`Are you sure you want to ${confirmToggleUser?.is_active ? 'deactivate' : 'activate'} @${confirmToggleUser?.username}?`}
        confirmLabel={confirmToggleUser?.is_active ? 'Deactivate' : 'Activate'}
        variant={confirmToggleUser?.is_active ? 'danger' : 'primary'}
        loading={toggleActiveMutation.isPending}
      />
    </div>
  );
};
