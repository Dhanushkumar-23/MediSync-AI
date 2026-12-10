import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Download, FileSpreadsheet, FileText } from 'lucide-react';
import { api, extractErrorMessage } from '@/services/api';
import { useToast } from '@/components/ToastContext';
import { Facility } from '@/types';
import { Button, Card, CardHeader, EmptyState, ErrorState, Input, LoadingState, Select } from '@/components/ui';

interface ReportPreview {
  report_type: string;
  title: string;
  columns: string[];
  rows: Array<Array<string | number>>;
  row_count: number;
}

export const ReportsPage: React.FC = () => {
  const { addToast } = useToast();
  const [reportType, setReportType] = useState('stockout');
  const [facilityId, setFacilityId] = useState('');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [downloading, setDownloading] = useState<'csv' | 'pdf' | null>(null);

  const { data: reportTypes = [] } = useQuery({
    queryKey: ['report-types'],
    queryFn: async () => (await api.get<Array<{ type: string; title: string }>>('/reports/types')).data,
  });

  const { data: facilitiesRes } = useQuery({
    queryKey: ['facilities-brief'],
    queryFn: async () => (await api.get<{ items: Facility[] }>('/facilities?page_size=50')).data,
  });

  const buildParams = (format: string) => {
    const p = new URLSearchParams({ format });
    if (facilityId) p.set('facility_id', facilityId);
    if (startDate) p.set('start_date', startDate);
    if (endDate) p.set('end_date', endDate);
    return p.toString();
  };

  const { data: preview, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['report-preview', reportType, facilityId, startDate, endDate],
    queryFn: async () => (await api.get<ReportPreview>(`/reports/${reportType}?${buildParams('json')}`)).data,
  });

  const handleDownload = async (fmt: 'csv' | 'pdf') => {
    setDownloading(fmt);
    try {
      const res = await api.get(`/reports/${reportType}?${buildParams(fmt)}`, { responseType: 'blob' });
      const url = window.URL.createObjectURL(new Blob([res.data]));
      const a = document.createElement('a');
      a.href = url;
      a.download = `medisync_${reportType}.${fmt}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
      addToast(`Exported ${fmt.toUpperCase()} report successfully.`, 'success');
    } catch (e) {
      addToast(extractErrorMessage(e), 'error');
    } finally {
      setDownloading(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Operational Reports & Exports</h1>
          <p className="text-xs text-slate-500">
            Generate and export all 10 live supply-chain, forecasting, expiry, redistribution, and audit reports in CSV and PDF
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" onClick={() => handleDownload('csv')} disabled={downloading !== null}>
            <FileSpreadsheet className="h-4 w-4 text-emerald-600" />
            {downloading === 'csv' ? 'Exporting...' : 'Export CSV'}
          </Button>
          <Button onClick={() => handleDownload('pdf')} disabled={downloading !== null}>
            <FileText className="h-4 w-4" />
            {downloading === 'pdf' ? 'Generating PDF...' : 'Export PDF'}
          </Button>
        </div>
      </div>

      <Card className="p-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
          <div>
            <label className="mb-1 block text-[11px] font-medium text-slate-600">Report Type</label>
            <Select value={reportType} onChange={(e) => setReportType(e.target.value)}>
              {reportTypes.map((rt) => (
                <option key={rt.type} value={rt.type}>
                  {rt.title}
                </option>
              ))}
            </Select>
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-medium text-slate-600">Facility Filter</label>
            <Select value={facilityId} onChange={(e) => setFacilityId(e.target.value)}>
              <option value="">All Facilities</option>
              {(facilitiesRes?.items || []).map((f) => (
                <option key={f.id} value={f.id}>
                  {f.code} — {f.name}
                </option>
              ))}
            </Select>
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-medium text-slate-600">Start Date</label>
            <Input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} />
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-medium text-slate-600">End Date</label>
            <Input type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} />
          </div>
        </div>
      </Card>

      {isLoading ? (
        <LoadingState message="Building report preview..." />
      ) : isError ? (
        <ErrorState message={extractErrorMessage(error)} onRetry={() => refetch()} />
      ) : !preview || preview.rows.length === 0 ? (
        <EmptyState title="No rows for this report" description="Adjust facility or date filters to view matching records." />
      ) : (
        <Card>
          <CardHeader
            title={preview.title}
            subtitle={`${preview.row_count} record(s) matched`}
            action={
              <Button size="sm" variant="ghost" onClick={() => handleDownload('csv')}>
                <Download className="h-3.5 w-3.5" /> Quick CSV
              </Button>
            }
          />
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-600">
                <tr>
                  {preview.columns.map((c) => (
                    <th key={c} className="px-4 py-2.5 font-semibold">
                      {c}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {preview.rows.slice(0, 100).map((row, idx) => (
                  <tr key={idx} className="hover:bg-slate-50">
                    {row.map((cell, cIdx) => (
                      <td key={cIdx} className="px-4 py-2 text-slate-700">
                        {String(cell)}
                      </td>
                    ))}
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
