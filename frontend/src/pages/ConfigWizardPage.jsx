import React, { useEffect, useState } from 'react';
import { devicesApi, templatesApi, configJobsApi } from '../api/client';
import { LiveTerminal } from '../components/LiveTerminal';
import { Terminal, CheckCircle, AlertTriangle, ArrowRight, ArrowLeft, Play, ShieldAlert } from 'lucide-react';

export const ConfigWizardPage = () => {
  const [currentStep, setCurrentStep] = useState(1);
  const [devices, setDevices] = useState([]);
  const [templates, setTemplates] = useState([]);
  const [selectedDeviceIds, setSelectedDeviceIds] = useState([]);
  const [configMode, setConfigMode] = useState('template'); // 'template' or 'raw'
  const [selectedTemplateId, setSelectedTemplateId] = useState('');
  const [templateVariables, setTemplateVariables] = useState({});
  const [rawCommands, setRawCommands] = useState('');
  const [previewConfig, setPreviewConfig] = useState('');
  const [previewErrors, setPreviewErrors] = useState([]);
  const [activeJob, setActiveJob] = useState(null);
  const [isExecuting, setIsExecuting] = useState(false);

  useEffect(() => {
    devicesApi.list().then((res) => setDevices(Array.isArray(res.data) ? res.data : (res.data?.items || [])));
    templatesApi.list().then((res) => {
      const tmpls = Array.isArray(res.data) ? res.data : (res.data?.items || []);
      setTemplates(tmpls);
      if (tmpls.length > 0) {
        setSelectedTemplateId(tmpls[0].id);
      }
    });
  }, []);

  const toggleSelectDevice = (id) => {
    setSelectedDeviceIds((prev) =>
      prev.includes(id) ? prev.filter((dId) => dId !== id) : [...prev, id]
    );
  };

  const handleSelectAllDevices = () => {
    if (selectedDeviceIds.length === devices.length) {
      setSelectedDeviceIds([]);
    } else {
      setSelectedDeviceIds(devices.map((d) => d.id));
    }
  };

  // Step 3: Generate Preview
  const handleGeneratePreview = async () => {
    if (configMode === 'raw') {
      setPreviewConfig(rawCommands);
      setPreviewErrors([]);
      setCurrentStep(3);
      return;
    }

    try {
      const res = await templatesApi.preview({
        template_id: Number(selectedTemplateId),
        variables: templateVariables,
      });
      setPreviewConfig(res.data.rendered_config);
      setPreviewErrors(res.data.errors || []);
      setCurrentStep(3);
    } catch (err) {
      alert('Preview generation failed: ' + (err.response?.data?.detail || err.message));
    }
  };

  // Step 4: Execute Job
  const handleExecuteJob = async () => {
    setIsExecuting(true);
    setCurrentStep(4);
    try {
      const payload = {
        device_ids: selectedDeviceIds,
        template_id: configMode === 'template' ? Number(selectedTemplateId) : null,
        raw_commands: configMode === 'raw' ? rawCommands : null,
        variables: configMode === 'template' ? templateVariables : {},
        dry_run: false,
      };
      const res = await configJobsApi.submit(payload);
      setActiveJob(res.data);

      // Start Polling Job Progress
      const jobId = res.data.job_id;
      const interval = setInterval(async () => {
        try {
          const pollRes = await configJobsApi.get(jobId);
          setActiveJob(pollRes.data);
          if (pollRes.data.status === 'completed' || pollRes.data.status === 'failed') {
            setIsExecuting(false);
            clearInterval(interval);
          }
        } catch {
          clearInterval(interval);
          setIsExecuting(false);
        }
      }, 1500);
    } catch (err) {
      alert('Failed submitting configuration job: ' + (err.response?.data?.detail || err.message));
      setIsExecuting(false);
    }
  };

  const selectedTemplate = templates.find((t) => t.id === Number(selectedTemplateId));

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Switch Configuration Wizard</h1>
          <p className="page-subtitle">Multi-vendor automated configuration push with pre-change backup and rollback safety</p>
        </div>
      </div>

      {/* ── Progress Step Bar ────────────────────────────────────────── */}
      <div className="wizard-steps card" style={{ padding: '1rem 2rem' }}>
        {[
          { num: 1, label: 'Target Switches' },
          { num: 2, label: 'Configuration & Variables' },
          { num: 3, label: 'Diff & Preview' },
          { num: 4, label: 'Execution & Live Stream' },
        ].map((s) => (
          <div
            key={s.num}
            className={`wizard-step ${currentStep === s.num ? 'active' : ''} ${currentStep > s.num ? 'completed' : ''}`}
          >
            <div className="step-num">{currentStep > s.num ? '✓' : s.num}</div>
            <span>{s.label}</span>
          </div>
        ))}
      </div>

      {/* ── STEP 1: Select Target Devices ───────────────────────────── */}
      {currentStep === 1 && (
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.5rem' }}>
            <div>
              <h3>Step 1: Select Target Switches ({selectedDeviceIds.length} Selected)</h3>
              <p style={{ fontSize: '0.85rem', color: '#9ca3af' }}>
                Select switches to apply configuration. Atomic locks ensure no overlapping changes.
              </p>
            </div>
            <button className="btn btn-secondary" onClick={handleSelectAllDevices}>
              {selectedDeviceIds.length === devices.length ? 'Deselect All' : 'Select All Switches'}
            </button>
          </div>

          <div className="table-container" style={{ marginBottom: '1.5rem' }}>
            <table className="table">
              <thead>
                <tr>
                  <th style={{ width: '40px' }}>Select</th>
                  <th>Hostname</th>
                  <th>IP Address</th>
                  <th>Vendor</th>
                  <th>Model / OS</th>
                  <th>Site</th>
                </tr>
              </thead>
              <tbody>
                {devices.length === 0 ? (
                  <tr>
                    <td colSpan={6} style={{ textAlign: 'center', padding: '2rem', color: '#9ca3af' }}>
                      No switches registered. Please sync inventory or seed virtual lab switches.
                    </td>
                  </tr>
                ) : (
                  devices.map((d) => (
                    <tr
                      key={d.id}
                      style={{ cursor: 'pointer' }}
                      onClick={() => toggleSelectDevice(d.id)}
                    >
                      <td>
                        <input
                          type="checkbox"
                          checked={selectedDeviceIds.includes(d.id)}
                          onChange={() => {}}
                          style={{ cursor: 'pointer', transform: 'scale(1.2)' }}
                        />
                      </td>
                      <td style={{ fontWeight: '600' }}>{d.hostname}</td>
                      <td style={{ fontFamily: 'var(--font-mono)', fontSize: '0.85rem' }}>{d.ip_address}</td>
                      <td>
                        <span className="badge badge-info">{d.vendor}</span>
                      </td>
                      <td>{d.hardware || d.model || 'Switch'}</td>
                      <td>{d.location || d.site || 'Global DC'}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>

          <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
            <button
              className="btn btn-primary"
              disabled={selectedDeviceIds.length === 0}
              onClick={() => setCurrentStep(2)}
            >
              <span>Next: Select Configuration</span>
              <ArrowRight size={16} />
            </button>
          </div>
        </div>
      )}

      {/* ── STEP 2: Configure Template & Variables ───────────────────── */}
      {currentStep === 2 && (
        <div className="card">
          <h3 style={{ marginBottom: '1rem' }}>Step 2: Configuration Mode & Parameters</h3>

          <div style={{ display: 'flex', gap: '1rem', marginBottom: '1.5rem' }}>
            <button
              className={`btn ${configMode === 'template' ? 'btn-primary' : 'btn-secondary'}`}
              onClick={() => setConfigMode('template')}
            >
              Jinja2 Template Engine
            </button>
            <button
              className={`btn ${configMode === 'raw' ? 'btn-primary' : 'btn-secondary'}`}
              onClick={() => setConfigMode('raw')}
            >
              Raw CLI Commands
            </button>
          </div>

          {configMode === 'template' ? (
            <div>
              <div style={{ marginBottom: '1.5rem' }}>
                <label style={{ fontSize: '0.875rem', fontWeight: '600', display: 'block', marginBottom: '6px' }}>
                  Select Template
                </label>
                <select
                  className="select"
                  value={selectedTemplateId}
                  onChange={(e) => {
                    setSelectedTemplateId(e.target.value);
                    setTemplateVariables({});
                  }}
                >
                  {templates.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.name} ({t.vendor}) — {t.description}
                    </option>
                  ))}
                </select>
              </div>

              {/* Dynamic Variables Form based on schema */}
              <div style={{ background: 'var(--bg-input)', padding: '1.25rem', borderRadius: '8px', marginBottom: '1.5rem' }}>
                <h4 style={{ fontSize: '0.9rem', marginBottom: '0.75rem', color: '#3b82f6' }}>Template Parameters</h4>
                {selectedTemplate?.variables_schema?.properties ? (
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem' }}>
                    {Object.entries(selectedTemplate.variables_schema.properties).map(([key, prop]) => (
                      <div key={key}>
                        <label style={{ fontSize: '0.8rem', color: '#9ca3af', display: 'block', marginBottom: '4px' }}>
                          {prop.title || key} {selectedTemplate.variables_schema?.required?.includes(key) && <span style={{ color: '#ef4444' }}>*</span>}
                        </label>
                        <input
                          className="input"
                          placeholder={prop.description || `Enter ${key}...`}
                          value={templateVariables[key] || ''}
                          onChange={(e) => setTemplateVariables({ ...templateVariables, [key]: e.target.value })}
                        />
                      </div>
                    ))}
                  </div>
                ) : (
                  <div>
                    <label style={{ fontSize: '0.8rem', color: '#9ca3af', display: 'block', marginBottom: '4px' }}>
                      JSON Variables
                    </label>
                    <textarea
                      className="textarea"
                      placeholder='{"vlan_id": 100, "vlan_name": "CORP"}'
                      rows={3}
                      value={JSON.stringify(templateVariables, null, 2)}
                      onChange={(e) => {
                        try {
                          setTemplateVariables(JSON.parse(e.target.value));
                        } catch {}
                      }}
                    />
                  </div>
                )}
              </div>
            </div>
          ) : (
            <div style={{ marginBottom: '1.5rem' }}>
              <label style={{ fontSize: '0.875rem', fontWeight: '600', display: 'block', marginBottom: '6px' }}>
                Raw Switch Commands (One command per line)
              </label>
              <textarea
                className="textarea"
                rows={6}
                placeholder="vlan 200&#10;name WIRELESS_GUEST&#10;interface Gi0/1&#10;switchport mode access&#10;switchport access vlan 200"
                value={rawCommands}
                onChange={(e) => setRawCommands(e.target.value)}
                style={{ fontFamily: 'var(--font-mono)' }}
              />
            </div>
          )}

          <div style={{ display: 'flex', justifyContent: 'space-between' }}>
            <button className="btn btn-secondary" onClick={() => setCurrentStep(1)}>
              <ArrowLeft size={16} /> Back
            </button>
            <button className="btn btn-primary" onClick={handleGeneratePreview}>
              Next: Review Diff Preview <ArrowRight size={16} />
            </button>
          </div>
        </div>
      )}

      {/* ── STEP 3: Review Diff Preview ─────────────────────────────── */}
      {currentStep === 3 && (
        <div className="card">
          <h3 style={{ marginBottom: '0.5rem' }}>Step 3: Configuration Preview & Pre-Flight Check</h3>
          <p style={{ fontSize: '0.85rem', color: '#9ca3af', marginBottom: '1.5rem' }}>
            Review the final rendered configuration set before dispatching to target switches. Pre-change snapshots will be captured automatically.
          </p>

          {previewErrors.length > 0 && (
            <div style={{ background: 'var(--status-critical-bg)', border: '1px solid var(--status-critical)', padding: '1rem', borderRadius: '8px', marginBottom: '1rem' }}>
              <div style={{ fontWeight: '600', color: '#f87171', display: 'flex', alignItems: 'center', gap: '6px' }}>
                <AlertTriangle size={16} /> Template Rendering Error
              </div>
              <ul style={{ paddingLeft: '1.5rem', marginTop: '0.5rem', color: '#fca5a5', fontSize: '0.85rem' }}>
                {previewErrors.map((err, i) => (
                  <li key={i}>{err}</li>
                ))}
              </ul>
            </div>
          )}

          <div style={{ marginBottom: '1.5rem' }}>
            <LiveTerminal output={previewConfig} title="Rendered Configuration Commands" />
          </div>

          <div style={{ display: 'flex', justifyContent: 'space-between' }}>
            <button className="btn btn-secondary" onClick={() => setCurrentStep(2)}>
              <ArrowLeft size={16} /> Back
            </button>
            <button
              className="btn btn-primary"
              disabled={previewErrors.length > 0}
              onClick={handleExecuteJob}
            >
              <Play size={16} /> Dispatch Configuration to {selectedDeviceIds.length} Switches
            </button>
          </div>
        </div>
      )}

      {/* ── STEP 4: Live Execution Stream ───────────────────────────── */}
      {currentStep === 4 && (
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.5rem' }}>
            <div>
              <h3>Step 4: Live Orchestration Stream</h3>
              <p style={{ fontSize: '0.85rem', color: '#9ca3af' }}>
                Job ID: <span style={{ fontFamily: 'var(--font-mono)', color: '#3b82f6' }}>{activeJob?.job_id}</span>
              </p>
            </div>
            <div>
              <span className={`badge ${activeJob?.status === 'completed' ? 'badge-ok' : activeJob?.status === 'failed' ? 'badge-critical' : 'badge-warning'}`}>
                {activeJob?.status || 'Processing'}
              </span>
            </div>
          </div>

          {/* Progress Counters */}
          <div className="stats-grid" style={{ marginBottom: '1.5rem' }}>
            <div className="stat-card">
              <div>
                <div className="stat-val" style={{ color: '#ffffff' }}>{activeJob?.total_devices || selectedDeviceIds.length}</div>
                <div className="stat-label">Total Targets</div>
              </div>
            </div>
            <div className="stat-card">
              <div>
                <div className="stat-val" style={{ color: '#10b981' }}>{activeJob?.success_count || 0}</div>
                <div className="stat-label">Successful</div>
              </div>
            </div>
            <div className="stat-card">
              <div>
                <div className="stat-val" style={{ color: '#ef4444' }}>{activeJob?.failed_count || 0}</div>
                <div className="stat-label">Failed / Timed Out</div>
              </div>
            </div>
          </div>

          {/* Per-Device Terminal Logs */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem', marginBottom: '1.5rem' }}>
            {activeJob?.results?.length === 0 ? (
              <LiveTerminal output="[Celery config queue]: Connecting to switch SSH sockets..." isRunning={isExecuting} />
            ) : (
              activeJob?.results?.map((res) => {
                const targetDev = devices.find((d) => d.id === res.device_id);
                return (
                  <div key={res.id}>
                    <div style={{ fontSize: '0.85rem', fontWeight: '600', marginBottom: '4px', display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <span>{targetDev?.hostname || `Device #${res.device_id}`}</span>
                      <span className={`badge ${res.status === 'success' ? 'badge-ok' : 'badge-critical'}`}>
                        {res.status}
                      </span>
                      {res.execution_duration_ms && (
                        <span style={{ fontSize: '0.75rem', color: '#9ca3af' }}>{res.execution_duration_ms}ms</span>
                      )}
                    </div>
                    <LiveTerminal output={res.output_log || res.error_message} title={`SSH Output: ${targetDev?.hostname}`} isRunning={false} />
                  </div>
                );
              })
            )}
          </div>

          {!isExecuting && (
            <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
              <button
                className="btn btn-primary"
                onClick={() => {
                  setCurrentStep(1);
                  setSelectedDeviceIds([]);
                  setActiveJob(null);
                }}
              >
                Start New Configuration Job
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
