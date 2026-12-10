import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { RefreshCw, Save, Shield, UserCheck } from 'lucide-react';
import { api, extractErrorMessage } from '@/services/api';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/components/ToastContext';
import { SystemSetting } from '@/types';
import { Badge, Button, Card, CardHeader, Input, LoadingState } from '@/components/ui';

export const SettingsPage: React.FC = () => {
  const { user, hasRole, refreshUser } = useAuth();
  const { addToast } = useToast();
  const queryClient = useQueryClient();

  const isSuperAdmin = hasRole('super_admin');
  const canViewAudit = hasRole('super_admin', 'facility_admin', 'supply_chain_manager');

  const { data: settings = [], isLoading } = useQuery({
    queryKey: ['system-settings'],
    queryFn: async () => (await api.get<SystemSetting[]>('/settings')).data,
  });

  const { data: auditLogs = [] } = useQuery({
    queryKey: ['audit-logs'],
    queryFn: async () => (await api.get<Array<Record<string, any>>>('/audit-logs?limit=40')).data,
    enabled: canViewAudit,
  });

  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [profileForm, setProfileForm] = useState({
    full_name: user?.full_name || '',
    phone: user?.phone || '',
    current_password: '',
    new_password: '',
  });

  const updateSettingMutation = useMutation({
    mutationFn: ({ key, value }: { key: string; value: string }) => api.put(`/settings/${key}`, { value }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['system-settings'] });
      addToast('System threshold updated. Re-run AI intelligence below to apply immediately.', 'success');
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const recalcMutation = useMutation({
    mutationFn: async () => {
      await api.post('/predictions/run', { method: 'auto' });
      await api.post('/redistribution/generate');
    },
    onSuccess: () => {
      queryClient.invalidateQueries();
      addToast('All predictions, expiry risks, and redistribution matches recalculated.', 'success');
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  const profileMutation = useMutation({
    mutationFn: () =>
      api.put('/auth/me', {
        full_name: profileForm.full_name,
        phone: profileForm.phone,
        ...(profileForm.new_password
          ? { current_password: profileForm.current_password, new_password: profileForm.new_password }
          : {}),
      }),
    onSuccess: async () => {
      await refreshUser();
      setProfileForm((p) => ({ ...p, current_password: '', new_password: '' }));
      addToast('Profile updated successfully.', 'success');
    },
    onError: (e) => addToast(extractErrorMessage(e), 'error'),
  });

  if (isLoading) return <LoadingState />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900">Profile, System Thresholds & Audit Trail</h1>
        <p className="text-xs text-slate-500">
          Manage your profile credentials, configure risk/forecasting thresholds, and review system audit logs
        </p>
      </div>

      {/* User Profile Card */}
      <Card>
        <CardHeader
          title="My User Profile"
          subtitle={`Signed in as @${user?.username} (${user?.role?.display_name})`}
          action={<Badge tone="navy">{user?.assigned_facility?.name || 'Network-Wide Access'}</Badge>}
        />
        <form
          onSubmit={(e) => {
            e.preventDefault();
            profileMutation.mutate();
          }}
          className="grid grid-cols-1 gap-4 p-5 sm:grid-cols-2 lg:grid-cols-4"
        >
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Full Name</label>
            <Input value={profileForm.full_name} onChange={(e) => setProfileForm({ ...profileForm, full_name: e.target.value })} />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Phone</label>
            <Input value={profileForm.phone} onChange={(e) => setProfileForm({ ...profileForm, phone: e.target.value })} />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Current Password (optional)</label>
            <Input
              type="password"
              value={profileForm.current_password}
              onChange={(e) => setProfileForm({ ...profileForm, current_password: e.target.value })}
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">New Password (optional)</label>
            <Input
              type="password"
              value={profileForm.new_password}
              onChange={(e) => setProfileForm({ ...profileForm, new_password: e.target.value })}
            />
          </div>
          <div className="sm:col-span-2 lg:col-span-4 flex justify-end">
            <Button type="submit" disabled={profileMutation.isPending}>
              <UserCheck className="h-4 w-4" /> Save Profile
            </Button>
          </div>
        </form>
      </Card>

      {/* System Thresholds */}
      <Card>
        <CardHeader
          title="AI Risk & Optimization Thresholds"
          subtitle={
            isSuperAdmin
              ? 'Super Administrators can tune stockout risk horizons, donor protection days, and transit buffers'
              : 'Read-only view (Super Administrator role required to modify thresholds)'
          }
          action={
            isSuperAdmin && (
              <Button size="sm" variant="outline" onClick={() => recalcMutation.mutate()} disabled={recalcMutation.isPending}>
                <RefreshCw className={`h-3.5 w-3.5 ${recalcMutation.isPending ? 'animate-spin' : ''}`} /> Recalculate Intelligence
              </Button>
            )
          }
        />
        <div className="divide-y divide-slate-100">
          {settings.map((s) => {
            const val = drafts[s.key] ?? s.value;
            return (
              <div key={s.key} className="flex flex-wrap items-center justify-between gap-4 px-5 py-3.5 text-xs">
                <div>
                  <div className="font-mono font-semibold text-slate-900">{s.key}</div>
                  <div className="text-slate-500">{s.description}</div>
                </div>
                <div className="flex items-center gap-2">
                  <Input
                    value={val}
                    disabled={!isSuperAdmin}
                    onChange={(e) => setDrafts({ ...drafts, [s.key]: e.target.value })}
                    className="w-24 text-center font-semibold"
                  />
                  {isSuperAdmin && (
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => updateSettingMutation.mutate({ key: s.key, value: val })}
                    >
                      <Save className="h-3.5 w-3.5" /> Save
                    </Button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </Card>

      {/* Audit Logs */}
      {canViewAudit && (
        <Card>
          <CardHeader
            title="System Audit Logs"
            subtitle="Recent security, inventory, prediction, and transfer authorization events"
            action={<Shield className="h-4 w-4 text-navy-600" />}
          />
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-4 py-2.5">Timestamp</th>
                  <th className="px-4 py-2.5">User</th>
                  <th className="px-4 py-2.5">Action</th>
                  <th className="px-4 py-2.5">Entity</th>
                  <th className="px-4 py-2.5">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {auditLogs.map((a) => (
                  <tr key={a.id} className="hover:bg-slate-50">
                    <td className="px-4 py-2 text-slate-500">{new Date(a.created_at).toLocaleString()}</td>
                    <td className="px-4 py-2 font-medium text-slate-900">{a.user_full_name}</td>
                    <td className="px-4 py-2">
                      <Badge tone="navy">{a.action}</Badge>
                    </td>
                    <td className="px-4 py-2 text-slate-600">
                      {a.entity_type} {a.entity_id ? `#${a.entity_id}` : ''}
                    </td>
                    <td className="max-w-md truncate px-4 py-2 font-mono text-[10px] text-slate-500">
                      {a.details_json}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
};
