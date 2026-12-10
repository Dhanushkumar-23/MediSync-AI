import React, { useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Send, ShieldAlert, Sparkles } from 'lucide-react';
import { api, extractErrorMessage } from '@/services/api';
import { AssistantResponse, Facility } from '@/types';
import { Badge, Button, Card, CardHeader, Input, Select } from '@/components/ui';

const SAMPLE_QUESTIONS = [
  'Which medicines are likely to run out in the next seven days?',
  'Why is Facility A at risk of running out of Medicine X?',
  'Which facility can supply Medicine X?',
  'Which facilities have surplus medicine stock?',
  'Which batches are at risk of expiry?',
  'What transfers can reduce the highest shortage risk?',
  'Which medicines should be procured?',
  'What happens if no redistribution action is taken?',
  'Which facilities have the highest inventory imbalance?',
];

const CATEGORY_BADGE: Record<string, { label: string; tone: 'navy' | 'teal' | 'amber' | 'blue' | 'purple' }> = {
  historical_facts: { label: 'Historical Facts', tone: 'navy' },
  current_inventory: { label: 'Current Inventory', tone: 'blue' },
  forecasts: { label: 'Forecasts', tone: 'amber' },
  recommendations: { label: 'AI Recommendations', tone: 'teal' },
  approved_actions: { label: 'Approved Actions', tone: 'purple' },
};

export const AssistantPage: React.FC = () => {
  const [query, setQuery] = useState('');
  const [facilityId, setFacilityId] = useState('');
  const [history, setHistory] = useState<AssistantResponse[]>([]);

  const { data: facilitiesRes } = useQuery({
    queryKey: ['facilities-brief'],
    queryFn: async () => (await api.get<{ items: Facility[] }>('/facilities?page_size=50')).data,
  });

  const askMutation = useMutation({
    mutationFn: async (q: string) =>
      (
        await api.post<AssistantResponse>('/assistant/query', {
          query: q,
          facility_id: facilityId ? Number(facilityId) : null,
        })
      ).data,
    onSuccess: (res) => {
      setHistory((prev) => [res, ...prev]);
      setQuery('');
    },
  });

  const handleAsk = (text: string) => {
    if (!text.trim()) return;
    askMutation.mutate(text.trim());
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900">AI Decision Intelligence Assistant</h1>
        <p className="text-xs text-slate-500">
          Natural-language decision support grounded strictly in verified database inventory, forecasts, and optimization outputs
        </p>
      </div>

      {/* Query Bar */}
      <Card className="p-5">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            handleAsk(query);
          }}
          className="flex flex-col gap-3 sm:flex-row"
        >
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Ask about stockouts, expiry risks, donor facilities, or redistribution impact..."
            className="flex-1"
          />
          <Select value={facilityId} onChange={(e) => setFacilityId(e.target.value)} className="sm:w-52">
            <option value="">All Facilities (Network)</option>
            {(facilitiesRes?.items || []).map((f) => (
              <option key={f.id} value={f.id}>
                {f.code} — {f.city}
              </option>
            ))}
          </Select>
          <Button type="submit" disabled={askMutation.isPending || !query.trim()}>
            <Send className="h-4 w-4" /> {askMutation.isPending ? 'Analyzing DB...' : 'Ask Assistant'}
          </Button>
        </form>

        <div className="mt-4">
          <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            Example Decision-Support Queries
          </div>
          <div className="flex flex-wrap gap-2">
            {SAMPLE_QUESTIONS.map((q) => (
              <button
                key={q}
                type="button"
                onClick={() => handleAsk(q)}
                className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs text-slate-700 transition hover:border-navy-400 hover:bg-navy-50"
              >
                {q}
              </button>
            ))}
          </div>
        </div>

        {askMutation.isError && (
          <div className="mt-3 text-xs text-red-600">{extractErrorMessage(askMutation.error)}</div>
        )}
      </Card>

      {/* Responses */}
      {history.map((resp, idx) => (
        <Card key={idx} className="overflow-hidden">
          <CardHeader
            title={resp.query}
            subtitle={`Intent: ${resp.intent.replace(/_/g, ' ')}`}
            action={<Badge tone="teal">Verified Platform Data</Badge>}
          />
          <div className="space-y-4 p-5">
            <div className="flex items-start gap-2.5 rounded-xl bg-navy-50/70 p-4 text-sm text-navy-950">
              <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-navy-700" />
              <p className="leading-relaxed">{resp.summary}</p>
            </div>

            {resp.sections.map((sec, sIdx) => {
              const cat = CATEGORY_BADGE[sec.category] || { label: sec.category, tone: 'navy' as const };
              const keys = sec.items.length > 0 ? Object.keys(sec.items[0]) : [];
              return (
                <div key={sIdx} className="rounded-xl border border-slate-200">
                  <div className="flex items-center justify-between border-b border-slate-100 bg-slate-50 px-4 py-2.5">
                    <span className="text-xs font-semibold text-slate-900">{sec.title}</span>
                    <Badge tone={cat.tone}>{cat.label}</Badge>
                  </div>
                  {sec.items.length === 0 ? (
                    <div className="p-4 text-xs text-slate-500">No matching records found.</div>
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs">
                        <thead className="bg-white text-slate-500">
                          <tr>
                            {keys.map((k) => (
                              <th key={k} className="px-4 py-2 font-medium capitalize">
                                {k.replace(/_/g, ' ')}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100">
                          {sec.items.map((row, rIdx) => (
                            <tr key={rIdx}>
                              {keys.map((k) => (
                                <td key={k} className="max-w-md px-4 py-2 text-slate-800">
                                  {String(row[k] ?? '—')}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              );
            })}

            <div className="flex items-center gap-2 rounded-lg border border-amber-200 bg-amber-50/70 px-3 py-2 text-[11px] text-amber-900">
              <ShieldAlert className="h-4 w-4 shrink-0 text-amber-700" />
              <span>{resp.limitations_disclaimer}</span>
            </div>

            {resp.suggested_followups.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5 pt-1">
                <span className="text-[11px] font-medium text-slate-500">Follow-up:</span>
                {resp.suggested_followups.map((f) => (
                  <button
                    key={f}
                    type="button"
                    onClick={() => handleAsk(f)}
                    className="rounded-full border border-slate-200 bg-white px-2.5 py-0.5 text-[11px] text-navy-700 hover:bg-navy-50"
                  >
                    {f}
                  </button>
                ))}
              </div>
            )}
          </div>
        </Card>
      ))}
    </div>
  );
};
