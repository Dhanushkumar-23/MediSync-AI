import React, { useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Activity, AlertCircle, Lock, ShieldCheck, User as UserIcon } from 'lucide-react';
import { useAuth } from '@/context/AuthContext';
import { extractErrorMessage } from '@/services/api';
import { Button, Card, Input } from '@/components/ui';

const DEMO_ACCOUNTS = [
  { role: 'Super Administrator', username: 'superadmin', password: 'SuperAdmin@123', scope: 'Full Network' },
  { role: 'Facility Administrator', username: 'facilityadmin', password: 'FacAdmin@123', scope: 'Facility A (Pune)' },
  { role: 'Pharmacist / Inv. Mgr', username: 'pharmacist', password: 'Pharma@123', scope: 'Facility A (Pune)' },
  { role: 'Supply Chain Manager', username: 'supplychain', password: 'Supply@123', scope: 'Network Logistics' },
  { role: 'Viewer / Analyst', username: 'viewer', password: 'Viewer@123', scope: 'Read-Only Analytics' },
];

export const LoginPage: React.FC = () => {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const expired = params.get('expired') === '1';

  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      const user = await login(username.trim(), password);
      if (user.role.name === 'pharmacist') {
        navigate('/inventory');
      } else if (user.role.name === 'supply_chain_manager') {
        navigate('/redistribution');
      } else {
        navigate('/');
      }
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-br from-navy-900 via-slate-900 to-navy-800 p-4">
      <div className="grid w-full max-w-4xl grid-cols-1 overflow-hidden rounded-2xl bg-white shadow-2xl md:grid-cols-12">
        {/* Brand Panel */}
        <div className="flex flex-col justify-between bg-navy-800 p-8 text-white md:col-span-5">
          <div>
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald-500/20 text-emerald-400 ring-1 ring-emerald-400/30">
                <Activity className="h-6 w-6" />
              </div>
              <div>
                <h1 className="text-lg font-bold tracking-tight">MediSync AI</h1>
                <p className="text-xs text-slate-300">Supply Intelligence Platform</p>
              </div>
            </div>
            <h2 className="mt-8 text-xl font-semibold leading-snug">
              Predict medicine shortages before they occur. Redistribute surplus before it expires.
            </h2>
            <p className="mt-3 text-xs leading-relaxed text-slate-300">
              Multi-facility healthcare supply-chain decision support connecting hospitals, PHCs, and central medical warehouses across a shared intelligence network.
            </p>
          </div>
          <div className="mt-8 rounded-xl border border-white/10 bg-white/5 p-3.5 text-[11px] text-slate-300">
            <div className="flex items-center gap-1.5 font-semibold text-emerald-300">
              <ShieldCheck className="h-4 w-4" /> Operational Prototype Notice
            </div>
            <p className="mt-1">
              Uses deterministic simulated facility, consumption, and logistics data. All transfers require human authorization.
            </p>
          </div>
        </div>

        {/* Form + Demo Accounts */}
        <div className="p-8 md:col-span-7">
          <h2 className="text-xl font-bold text-slate-900">Sign in to MediSync AI</h2>
          <p className="mt-1 text-xs text-slate-500">Enter your credentials or select a demo role below</p>

          {expired && (
            <div className="mt-4 flex items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>Your session has expired. Please sign in again.</span>
            </div>
          )}

          {error && (
            <div className="mt-4 flex items-center gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="mt-5 space-y-4">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Username or Email</label>
              <div className="relative">
                <UserIcon className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                <Input
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="e.g. superadmin"
                  className="pl-9"
                  required
                />
              </div>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Password</label>
              <div className="relative">
                <Lock className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                <Input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  className="pl-9"
                  required
                />
              </div>
            </div>
            <Button type="submit" className="w-full" size="lg" disabled={submitting}>
              {submitting ? 'Signing in...' : 'Sign In'}
            </Button>
          </form>

          <Card className="mt-6 bg-slate-50 p-3.5">
            <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Demo Role Accounts (Click to Fill)
            </div>
            <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
              {DEMO_ACCOUNTS.map((acc) => (
                <button
                  key={acc.username}
                  type="button"
                  onClick={() => {
                    setUsername(acc.username);
                    setPassword(acc.password);
                  }}
                  className="flex items-center justify-between rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-left text-xs transition hover:border-navy-400 hover:bg-navy-50/40"
                >
                  <div>
                    <div className="font-semibold text-slate-800">{acc.role}</div>
                    <div className="text-[10px] text-slate-500">{acc.scope}</div>
                  </div>
                  <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-700">
                    {acc.username}
                  </span>
                </button>
              ))}
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
};
