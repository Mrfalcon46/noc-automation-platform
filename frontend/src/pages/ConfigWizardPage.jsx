import React, { useEffect, useRef, useState } from 'react';
import { useSearchParams, Link } from 'react-router-dom';
import { credentialsApi, devicesApi, templatesApi, configJobsApi } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { LiveTerminal } from '../components/LiveTerminal';
import { CustomSelect } from '../components/CustomSelect';
import {
  Terminal,
  CheckCircle,
  AlertTriangle,
  ArrowRight,
  ArrowLeft,
  Play,
  ShieldAlert,
  Layers,
  Network,
  Shield,
  Clock,
  Type,
  Sliders,
  Sparkles,
  Server,
} from 'lucide-react';

export const ConfigWizardPage = () => {
  const { user } = useAuth();
  const isAdmin = user?.role === 'admin';
  const [searchParams] = useSearchParams();
  const targetIdParam = searchParams.get('target') || searchParams.get('device_id') || searchParams.get('id');
  const singleTargetId = targetIdParam ? Number(targetIdParam) : null;

  const [currentStep, setCurrentStep] = useState(singleTargetId ? 2 : 1);
  const [devices, setDevices] = useState([]);
  const [templates, setTemplates] = useState([]);
  const [credentials, setCredentials] = useState([]);
  const [defaultCredentialId, setDefaultCredentialId] = useState(null);
  const [overrideCredentialId, setOverrideCredentialId] = useState('');
  const [selectedDeviceIds, setSelectedDeviceIds] = useState(singleTargetId ? [singleTargetId] : []);
  const pollIntervalRef = useRef(null);

  useEffect(() => {
    return () => {
      if (pollIntervalRef.current) {
        clearInterval(pollIntervalRef.current);
      }
    };
  }, []);
  const [configMode, setConfigMode] = useState('guided'); // 'guided', 'template', 'raw'
  const [selectedTemplateId, setSelectedTemplateId] = useState('');
  const [templateVariables, setTemplateVariables] = useState({});
  const [rawCommands, setRawCommands] = useState('');
  const [previewConfig, setPreviewConfig] = useState('');
  const [previewErrors, setPreviewErrors] = useState([]);
  const [activeJob, setActiveJob] = useState(null);
  const [isExecuting, setIsExecuting] = useState(false);
  const [stopOnFailure, setStopOnFailure] = useState(true);
  const [skipInterfaceCheck, setSkipInterfaceCheck] = useState(false);
  const [preflightResult, setPreflightResult] = useState(null);
  const [preflightLoading, setPreflightLoading] = useState(false);
  const [devicePorts, setDevicePorts] = useState([]);
  const [loadingPorts, setLoadingPorts] = useState(false);
  const [customPortMode, setCustomPortMode] = useState(false);
  const [previewTab, setPreviewTab] = useState('commands'); // 'commands' or 'diff'
  const [diffText, setDiffText] = useState('');
  const [loadingDiff, setLoadingDiff] = useState(false);
  const [rollbackLoading, setRollbackLoading] = useState(false);
  const [activeTab, setActiveTab] = useState('wizard'); // 'wizard' | 'history'
  const [historyJobs, setHistoryJobs] = useState([]);
  const [loadingHistory, setLoadingHistory] = useState(false);
  const [selectedHistoryJob, setSelectedHistoryJob] = useState(null);

  // ── Guided Feature Builder State ────────────────────────────────
  const [guidedFeature, setGuidedFeature] = useState('vlan');
  const [vlanData, setVlanData] = useState({
    vlan_id: '100',
    name: 'DATA_VLAN',
    port: 'GigabitEthernet0/1',
    mode: 'access',
    allowed_vlans: '10,20,100',
  });
  const [interfaceData, setInterfaceData] = useState({
    interface_name: 'GigabitEthernet0/2',
    description: 'Uplink to Core Firewall',
    admin_state: 'no shutdown',
    speed: 'auto',
  });
  const [routeData, setRouteData] = useState({
    destination: '10.50.0.0',
    netmask: '255.255.255.0',
    next_hop: '10.0.0.254',
    metric: '1',
  });
  const [aclData, setAclData] = useState({
    acl_name: 'RESTRICT_GUEST',
    action: 'permit',
    protocol: 'tcp',
    source: '10.100.0.0/24',
    destination: 'any',
    port: '443',
  });
  const [servicesData, setServicesData] = useState({
    ntp_primary: 'pool.ntp.org',
    ntp_secondary: 'time.google.com',
    dns_primary: '1.1.1.1',
    syslog_host: '10.0.0.20',
  });
  const [hostnameData, setHostnameData] = useState({
    hostname: '',
    banner_motd: 'AUTHORIZED ACCESS ONLY - NOC PLATFORM',
  });

  useEffect(() => {
    devicesApi.list().then((res) => {
      const list = Array.isArray(res.data) ? res.data : (res.data?.items || []);
      setDevices(list);
      if (singleTargetId) {
        setSelectedDeviceIds([singleTargetId]);
      }
    });
    templatesApi.list().then((res) => {
      const tmpls = Array.isArray(res.data) ? res.data : (res.data?.items || []);
      setTemplates(tmpls);
      if (tmpls.length > 0) {
        setSelectedTemplateId(tmpls[0].id);
      }
    });
    credentialsApi.list().then((res) => {
      setCredentials(Array.isArray(res.data) ? res.data : []);
    }).catch(() => {});
    credentialsApi.getDefault().then((res) => {
      setDefaultCredentialId(res.data?.credential_id || null);
    }).catch(() => {});
  }, [singleTargetId]);

  useEffect(() => {
    if (selectedDeviceIds.length === 1 && typeof devicesApi.getPorts === 'function') {
      setLoadingPorts(true);
      devicesApi.getPorts(selectedDeviceIds[0])
        .then((res) => {
          const ports = Array.isArray(res.data) ? res.data : [];
          setDevicePorts(ports);
          if (ports.length > 0) {
            setCustomPortMode(false);
            const names = new Set(ports.map((p) => p.name));
            setInterfaceData((prev) =>
              names.has(prev.interface_name) ? prev : { ...prev, interface_name: ports[0].name }
            );
            setVlanData((prev) =>
              !prev.port || names.has(prev.port) ? prev : { ...prev, port: ports[0].name }
            );
          }
        })
        .catch(() => setDevicePorts([]))
        .finally(() => setLoadingPorts(false));
    } else {
      setDevicePorts([]);
    }
  }, [selectedDeviceIds]);

  const runPreflight = async (testLogin = false) => {
    if (!selectedDeviceIds.length || typeof configJobsApi.preflight !== 'function') return;
    setPreflightLoading(true);
    try {
      const res = await configJobsApi.preflight({
        device_ids: selectedDeviceIds,
        credential_id: overrideCredentialId ? Number(overrideCredentialId) : null,
        test_login: testLogin,
      });
      setPreflightResult(res.data);
    } catch {
      setPreflightResult(null);
    } finally {
      setPreflightLoading(false);
    }
  };

  useEffect(() => {
    if (currentStep === 3 && selectedDeviceIds.length > 0) {
      runPreflight(false);
    }
  }, [currentStep, selectedDeviceIds, overrideCredentialId]);

  const fetchHistory = async () => {
    setLoadingHistory(true);
    try {
      const res = await configJobsApi.list({ limit: 50 });
      setHistoryJobs(Array.isArray(res.data) ? res.data : []);
    } catch {
      setHistoryJobs([]);
    } finally {
      setLoadingHistory(false);
    }
  };

  useEffect(() => {
    if (activeTab === 'history') {
      fetchHistory();
    }
  }, [activeTab]);

  const singleTargetDevice = singleTargetId
    ? devices.find((d) => d.id === singleTargetId)
    : (selectedDeviceIds.length === 1 ? devices.find((d) => d.id === selectedDeviceIds[0]) : null);
  const isSingleDeviceMode = Boolean(singleTargetId && singleTargetDevice && selectedDeviceIds.length === 1);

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

  const formatApiError = (err) => {
    const detail = err.response?.data?.detail;
    if (Array.isArray(detail)) {
      return detail.map((d) => `${(d.loc || []).slice(-1)[0] || 'field'}: ${d.msg}`).join('; ');
    }
    return detail || err.message;
  };

  const getGuidedParams = () => {
    switch (guidedFeature) {
      case 'vlan':
        return {
          ...vlanData,
          vlan_id: Number(vlanData.vlan_id),
        };
      case 'interface':
        return interfaceData;
      case 'route':
        return {
          ...routeData,
          metric: Number(routeData.metric || 1),
        };
      case 'acl':
        return {
          ...aclData,
          port: aclData.port && String(aclData.port).toLowerCase() !== 'any' ? Number(aclData.port) : null,
        };
      case 'services':
        return servicesData;
      case 'hostname':
        return hostnameData;
      default:
        return {};
    }
  };

  // Step 3: Generate Preview (Server-side for Guided & Template modes)
  const handleGeneratePreview = async () => {
    if (configMode === 'guided') {
      if (!selectedDeviceIds.length) {
        alert('Please select at least one target switch first.');
        return;
      }
      try {
        const res = await configJobsApi.previewDiff({
          device_id: selectedDeviceIds[0],
          guided_feature: guidedFeature,
          guided_params: getGuidedParams(),
          skip_interface_check: isAdmin ? skipInterfaceCheck : false,
        });
        setPreviewConfig(res.data?.candidate_config || '');
        setDiffText(res.data?.diff || '');
        setPreviewErrors([]);
        setCurrentStep(3);
      } catch (err) {
        const msg = formatApiError(err);
        setPreviewErrors([msg]);
        alert('Guided Builder validation failed: ' + msg);
      }
      return;
    }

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
      alert('Preview generation failed: ' + formatApiError(err));
    }
  };

  // Pre-Flight: Calculate Visual Diff vs Latest Baseline
  const handleFetchDiff = async () => {
    if (!selectedDeviceIds || selectedDeviceIds.length === 0) return;
    setLoadingDiff(true);
    setPreviewTab('diff');
    try {
      const payload = {
        device_id: selectedDeviceIds[0],
        template_id: configMode === 'template' ? Number(selectedTemplateId) : null,
        raw_commands: configMode === 'raw' ? rawCommands : null,
        variables: configMode === 'template' ? templateVariables : {},
        guided_feature: configMode === 'guided' ? guidedFeature : null,
        guided_params: configMode === 'guided' ? getGuidedParams() : null,
        skip_interface_check: isAdmin && configMode === 'guided' ? skipInterfaceCheck : false,
      };
      const res = await configJobsApi.previewDiff(payload);
      setDiffText(res.data?.diff || '! No diff changes detected between baseline and candidate config.');
    } catch (err) {
      setDiffText(`! Error calculating diff: ${formatApiError(err)}`);
    } finally {
      setLoadingDiff(false);
    }
  };

  const startJobPolling = (jobId) => {
    if (pollIntervalRef.current) clearInterval(pollIntervalRef.current);
    pollIntervalRef.current = setInterval(async () => {
      try {
        const pollRes = await configJobsApi.get(jobId);
        setActiveJob(pollRes.data);
        if (
          pollRes.data.status === 'completed' ||
          pollRes.data.status === 'failed' ||
          pollRes.data.status === 'partially_failed'
        ) {
          setIsExecuting(false);
          if (pollIntervalRef.current) clearInterval(pollIntervalRef.current);
        }
      } catch {
        if (pollIntervalRef.current) clearInterval(pollIntervalRef.current);
        setIsExecuting(false);
      }
    }, 1500);
  };

  // 1-Click Rollback Handler (Admin-only, preview-first with hash verification)
  const handleRollback = async (backupId) => {
    if (!backupId) return;
    setRollbackLoading(true);
    try {
      const previewRes = await configJobsApi.rollback(backupId, { confirm: false });
      const prev = previewRes.data || {};
      const skippedText = (prev.skipped_lines || []).length
        ? `\n\nSkipped non-reversible lines:\n${prev.skipped_lines.map((s) => `- ${s.line}: ${s.reason}`).join('\n')}`
        : '';
      const driftText = prev.drift_warning ? `\n\nWARNING: ${prev.drift_warning}` : '';
      const confirmed = window.confirm(
        `Rollback commands to execute:\n\n${prev.commands || '(none)'}${skippedText}${driftText}\n\nConfirm rollback?`
      );
      if (!confirmed) {
        setRollbackLoading(false);
        return;
      }
      setIsExecuting(true);
      const res = await configJobsApi.rollback(backupId, {
        confirm: true,
        preview_hash: prev.preview_hash,
      });
      if (res.data?.rollback_job_id) {
        const pollRes = await configJobsApi.get(res.data.rollback_job_id);
        setActiveJob(pollRes.data);
        startJobPolling(res.data.rollback_job_id);
      }
    } catch (err) {
      setIsExecuting(false);
      alert('Rollback request failed: ' + (err.response?.data?.detail || err.message));
    } finally {
      setRollbackLoading(false);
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
        stop_on_failure: stopOnFailure,
        credential_id: overrideCredentialId ? Number(overrideCredentialId) : null,
        guided_feature: configMode === 'guided' ? guidedFeature : null,
        guided_params: configMode === 'guided' ? getGuidedParams() : null,
        skip_interface_check: isAdmin && configMode === 'guided' ? skipInterfaceCheck : false,
        dry_run: false,
      };
      const res = await configJobsApi.submit(payload);
      setActiveJob(res.data);
      startJobPolling(res.data.job_id);
    } catch (err) {
      alert('Failed submitting configuration job: ' + formatApiError(err));
      setIsExecuting(false);
    }
  };

  const selectedTemplate = templates.find((t) => t.id === Number(selectedTemplateId));

  const guidedCards = [
    {
      id: 'vlan',
      title: 'VLAN & Port Assignment',
      desc: 'Provision 802.1Q VLANs & assign access or trunk switchports',
      icon: Layers,
      color: '#3b82f6',
    },
    {
      id: 'interface',
      title: 'Interface State & Description',
      desc: 'Set port descriptions, enable/disable up-down state, speed',
      icon: Sliders,
      color: '#10b981',
    },
    {
      id: 'route',
      title: 'Static Routing & Next-Hop',
      desc: 'Add IPv4 static routes, gateways, and administrative metrics',
      icon: Network,
      color: '#8b5cf6',
    },
    {
      id: 'acl',
      title: 'ACL Traffic Security Filter',
      desc: 'Define permit/deny access control lists for IP/TCP/UDP traffic',
      icon: Shield,
      color: '#f59e0b',
    },
    {
      id: 'services',
      title: 'NTP, DNS & Syslog Logging',
      desc: 'Configure synchronization servers and remote logging facilities',
      icon: Clock,
      color: '#06b6d4',
    },
    {
      id: 'hostname',
      title: 'Hostname & MOTD Banner',
      desc: 'Set device system identity and regulatory compliance warnings',
      icon: Type,
      color: '#ec4899',
    },
  ];

  const getJobTerminalOutput = () => {
    if (!activeJob) {
      return isExecuting ? 'Connecting to devices and locking configuration sessions...\n' : 'Job awaiting queue...';
    }
    if (activeJob.results && activeJob.results.length > 0) {
      return activeJob.results
        .map((r) => {
          const dev = devices.find((d) => d.id === r.device_id);
          const devLabel = dev ? `${dev.hostname} (${dev.ip_address})` : `Device #${r.device_id}`;
          const header = `=== ${devLabel} [Status: ${(r.status || 'pending').toUpperCase()}] ===`;
          const details = r.output_log || r.error_message || (r.status === 'pending' ? 'Executing Netmiko driver commands...' : 'No output returned');
          return `${header}\n${details}`;
        })
        .join('\n\n');
    }
    if (activeJob.log_output) return activeJob.log_output;
    if (isExecuting) return 'Connecting to target switches and pushing configurations...\n';
    return `Job status: ${activeJob.status || 'pending'}`;
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">
            {isSingleDeviceMode ? `Switch Configuration — ${singleTargetDevice.hostname}` : 'Configuration Push Wizard'}
          </h1>
          <p className="page-subtitle">
            {isSingleDeviceMode
              ? `Targeted single-switch provisioning for ${singleTargetDevice.hostname} (${singleTargetDevice.ip_address}) • ${singleTargetDevice.vendor?.replace('_', ' ').toUpperCase()}`
              : 'Multi-vendor Jinja2 template deployment and transactional execution'}
          </p>
        </div>
        <div style={{ display: 'flex', gap: '0.75rem', alignItems: 'center', flexWrap: 'wrap' }}>
          <div style={{ display: 'flex', background: '#f1ede6', padding: '4px', borderRadius: '8px', gap: '4px', border: '1px solid var(--border-subtle)' }}>
            <button
              type="button"
              className={`btn ${activeTab === 'wizard' ? 'btn-primary' : 'btn-secondary'}`}
              style={{ fontSize: '0.82rem', padding: '0.35rem 0.85rem' }}
              onClick={() => setActiveTab('wizard')}
            >
              <Terminal size={14} /> New Configuration
            </button>
            <button
              type="button"
              className={`btn ${activeTab === 'history' ? 'btn-primary' : 'btn-secondary'}`}
              style={{ fontSize: '0.82rem', padding: '0.35rem 0.85rem' }}
              onClick={() => setActiveTab('history')}
            >
              <Clock size={14} /> Configuration History
            </button>
          </div>
          {isSingleDeviceMode && (
            <>
              <Link to="/devices" className="btn btn-secondary" title="Return to Device Inventory">
                <ArrowLeft size={15} />
                <span>Device Inventory</span>
              </Link>
              <Link to="/config-wizard" className="btn btn-secondary" title="Switch to Multi-Device Bulk Push Mode">
                <span>Bulk Mode</span>
              </Link>
            </>
          )}
        </div>
      </div>

      {/* ── Configuration History & Audit Log Tab ─────────────────── */}
      {activeTab === 'history' && (
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
            <div>
              <h3 style={{ fontSize: '1.15rem', color: 'var(--text-main)' }}>Configuration Execution History</h3>
              <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>
                Audit trail of who performed each change, when, on which switch, and what action was executed.
              </p>
            </div>
            <button className="btn btn-secondary btn-sm" onClick={fetchHistory} disabled={loadingHistory}>
              {loadingHistory ? 'Refreshing...' : 'Refresh History'}
            </button>
          </div>

          <div className="table-container">
            <table className="table">
              <thead>
                <tr>
                  <th>When</th>
                  <th>Operator (Who)</th>
                  <th>Job Type</th>
                  <th>Switch(es)</th>
                  <th>Status</th>
                  <th style={{ textAlign: 'right' }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {historyJobs.length === 0 ? (
                  <tr>
                    <td colSpan={6} style={{ textAlign: 'center', padding: '2.5rem', color: 'var(--text-dim)' }}>
                      {loadingHistory ? 'Loading configuration history...' : 'No configuration jobs recorded yet.'}
                    </td>
                  </tr>
                ) : (
                  historyJobs.map((h) => {
                    const firstBackupId = (h.results || []).find((r) => r.backup_id)?.backup_id;
                    const isExpanded = selectedHistoryJob?.id === h.id;
                    return (
                      <React.Fragment key={h.id}>
                      <tr>
                        <td style={{ fontSize: '0.82rem', whiteSpace: 'nowrap' }}>
                          {h.created_at ? new Date(h.created_at).toLocaleString() : '—'}
                        </td>
                        <td>
                          <div style={{ fontWeight: 600, fontSize: '0.85rem' }}>{h.created_by_name || 'System'}</div>
                          <div style={{ fontSize: '0.75rem', color: 'var(--text-dim)' }}>{h.created_by_email || ''}</div>
                        </td>
                        <td>
                          <span className="badge badge-info" style={{ textTransform: 'none' }}>
                            {h.job_type_label || 'Custom CLI'}
                          </span>
                        </td>
                        <td style={{ fontSize: '0.82rem', maxWidth: '240px' }}>
                          {(h.target_devices && h.target_devices.length > 0)
                            ? h.target_devices.join(', ')
                            : `${h.total_devices} switch(es)`}
                        </td>
                        <td>
                          <span className={`badge ${h.status === 'completed' ? 'badge-ok' : h.status === 'failed' ? 'badge-crit' : 'badge-warn'}`}>
                            {h.status} ({h.success_count}/{h.total_devices})
                          </span>
                        </td>
                        <td style={{ textAlign: 'right' }}>
                          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.4rem' }}>
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm"
                              onClick={() => setSelectedHistoryJob(isExpanded ? null : h)}
                            >
                              {isExpanded ? 'Hide Log' : 'View Log'}
                            </button>
                            {isAdmin && firstBackupId && (
                              <button
                                type="button"
                                className="btn btn-secondary btn-sm"
                                onClick={() => {
                                  setActiveTab('wizard');
                                  setCurrentStep(4);
                                  handleRollback(firstBackupId);
                                }}
                                disabled={rollbackLoading}
                                style={{ color: 'var(--status-warning)' }}
                              >
                                ↺ Rollback
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                      {isExpanded && (
                        <tr>
                          <td colSpan={6} style={{ padding: '0.75rem 1rem', background: 'var(--bg-card-hover)' }}>
                            <LiveTerminal
                              title={`Job #${h.id} (${h.job_type_label}) — Executed by ${h.created_by_email || 'System'}`}
                              output={
                                (h.results || []).length > 0
                                  ? h.results
                                      .map((r) => `=== Device #${r.device_id} [${r.status.toUpperCase()}] (${r.execution_duration_ms || 0}ms) ===\n${r.rendered_config || ''}\n${r.error_message ? '\nERROR: ' + r.error_message : ''}\n${r.output_log || ''}`)
                                      .join('\n\n')
                                  : h.raw_commands || 'No output recorded.'
                              }
                            />
                          </td>
                        </tr>
                      )}
                      </React.Fragment>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {activeTab === 'wizard' && (
      <>

      {/* ── Single Device Context Indicator ─────────────────────────── */}
      {isSingleDeviceMode && singleTargetDevice && (
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            padding: '0.85rem 1.25rem',
            marginBottom: '1.25rem',
            borderRadius: '8px',
            background: 'rgba(0, 102, 153, 0.08)',
            border: '1px solid rgba(0, 102, 153, 0.25)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.85rem' }}>
            <div
              style={{
                width: '36px',
                height: '36px',
                borderRadius: '50%',
                background: 'var(--primary)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                color: '#ffffff',
                flexShrink: 0,
              }}
            >
              <Server size={18} />
            </div>
            <div>
              <div style={{ fontWeight: 700, fontSize: '0.95rem', color: 'var(--primary)' }}>
                Target Switch: {singleTargetDevice.hostname} ({singleTargetDevice.ip_address})
              </div>
              <div style={{ fontSize: '0.78rem', color: 'var(--text-secondary)' }}>
                Vendor Driver: <span style={{ textTransform: 'capitalize', fontWeight: 600 }}>{singleTargetDevice.vendor?.replace('_', ' ')}</span> • Single Device Target Locked
              </div>
            </div>
          </div>
          <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center' }}>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => setCurrentStep(1)}
              title="Change target switch"
            >
              <span>Change Target</span>
            </button>
            <Link to="/config-wizard" className="btn btn-secondary btn-sm" title="Switch to Multi-Device Bulk Mode">
              <span>Switch to Bulk Mode</span>
            </Link>
          </div>
        </div>
      )}

      {/* ── Progress Step Bar ────────────────────────────────────────── */}
      <div className="wizard-steps card" style={{ padding: '1rem 2rem', marginBottom: '1.5rem' }}>
        {[
          { num: 1, label: isSingleDeviceMode ? 'Target Switch' : 'Target Switches' },
          { num: 2, label: 'Configuration & Parameters' },
          { num: 3, label: 'Diff & Safety Review' },
          { num: 4, label: 'Execution & Live Stream' },
        ].map((s) => (
          <div key={s.num} className={`step-item ${currentStep === s.num ? 'active' : ''} ${currentStep > s.num ? 'completed' : ''}`}>
            <div className="step-circle">{currentStep > s.num ? <CheckCircle size={16} /> : s.num}</div>
            <span className="step-label">{s.label}</span>
          </div>
        ))}
      </div>

      {/* ── STEP 1: Select Target Switches ───────────────────────────── */}
      {currentStep === 1 && (
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
            <div>
              <h3 style={{ fontSize: '1.2rem', color: 'var(--text-main)', marginBottom: '4px' }}>
                {isSingleDeviceMode ? `Step 1: Target Switch (${singleTargetDevice?.hostname || '1 Selected'})` : 'Step 1: Select Target Network Switches'}
              </h3>
              <p style={{ fontSize: '0.875rem', color: 'var(--text-muted)' }}>
                {isSingleDeviceMode
                  ? `Configuring single switch ${singleTargetDevice?.hostname}. You can change the target or select more switches for bulk execution.`
                  : 'Select one or more switches to receive this configuration. Changes are locked per-device via Redis to prevent concurrent collisions.'}
              </p>
            </div>
            <div style={{ display: 'flex', gap: '0.5rem' }}>
              {isSingleDeviceMode && (
                <Link to="/config-wizard" className="btn btn-secondary">
                  Switch to Bulk Mode
                </Link>
              )}
              <button className="btn btn-secondary" onClick={handleSelectAllDevices}>
                {selectedDeviceIds.length === devices.length ? 'Deselect All' : 'Select All Switches'}
              </button>
            </div>
          </div>

          <div style={{ maxHeight: '420px', overflowY: 'auto', marginBottom: '1.5rem', border: '1px solid var(--border-subtle)', borderRadius: 'var(--radius-md)' }}>
            <table className="table">
              <thead>
                <tr>
                  <th style={{ width: '40px' }}></th>
                  <th>Hostname</th>
                  <th>Management IP</th>
                  <th>Vendor & Platform</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {devices.map((d) => (
                  <tr
                    key={d.id}
                    onClick={() => toggleSelectDevice(d.id)}
                    style={{ cursor: 'pointer', background: selectedDeviceIds.includes(d.id) ? 'var(--primary-light)' : 'transparent' }}
                  >
                    <td>
                      <input
                        type="checkbox"
                        checked={selectedDeviceIds.includes(d.id)}
                        onChange={() => {}}
                      />
                    </td>
                    <td style={{ fontWeight: '600', color: 'var(--text-main)' }}>{d.hostname}</td>
                    <td style={{ fontFamily: 'var(--font-mono)', color: 'var(--text-secondary)' }}>{d.ip_address}</td>
                    <td style={{ textTransform: 'capitalize', color: 'var(--text-secondary)' }}>{d.vendor?.replace('_', ' ')}</td>
                    <td>
                      <span className={`badge ${d.status === 'online' ? 'badge-ok' : 'badge-crit'}`}>
                        {d.status}
                      </span>
                    </td>
                  </tr>
                ))}
                {devices.length === 0 && (
                  <tr>
                    <td colSpan="5" style={{ textAlign: 'center', color: 'var(--text-muted)', padding: '2rem' }}>
                      No devices available in inventory. Please synchronize from LibreNMS.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>

          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span style={{ fontSize: '0.875rem', color: 'var(--text-secondary)', fontWeight: 500 }}>
              {selectedDeviceIds.length} switch(es) selected {isSingleDeviceMode && singleTargetDevice ? `(${singleTargetDevice.hostname})` : ''}
            </span>
            <button
              className="btn btn-primary"
              disabled={selectedDeviceIds.length === 0}
              onClick={() => setCurrentStep(2)}
            >
              <span>Next: Configure Parameters</span>
              <ArrowRight size={16} />
            </button>
          </div>
        </div>
      )}

      {/* ── STEP 2: Configure Parameters ─────────────────────────────── */}
      {currentStep === 2 && (
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '1.25rem' }}>
            <div>
              <h3 style={{ fontSize: '1.2rem', color: 'var(--text-main)', marginBottom: '4px' }}>
                {isSingleDeviceMode && singleTargetDevice ? `Step 2: Configure ${singleTargetDevice.hostname}` : 'Step 2: Choose Configuration Method'}
              </h3>
              <p style={{ fontSize: '0.875rem', color: 'var(--text-muted)' }}>
                {isSingleDeviceMode && singleTargetDevice
                  ? `Targeting single switch ${singleTargetDevice.hostname} (${singleTargetDevice.ip_address}). Use guided form builder or raw commands.`
                  : 'Use our guided form builder for fast, mistake-free provisioning, or switch to raw commands for custom scripts.'}
              </p>
            </div>

            {/* Mode Switcher */}
            <div style={{ display: 'flex', background: '#f1ede6', padding: '4px', borderRadius: '8px', gap: '4px', border: '1px solid var(--border-subtle)' }}>
              <button
                className={`btn ${configMode === 'guided' ? 'btn-primary' : 'btn-secondary'}`}
                style={{ fontSize: '0.8rem', padding: '0.35rem 0.75rem' }}
                onClick={() => setConfigMode('guided')}
              >
                <Sparkles size={14} /> Guided Builder
              </button>
              <button
                className={`btn ${configMode === 'template' ? 'btn-primary' : 'btn-secondary'}`}
                style={{ fontSize: '0.8rem', padding: '0.35rem 0.75rem' }}
                onClick={() => setConfigMode('template')}
              >
                Jinja2 Templates
              </button>
              <button
                className={`btn ${configMode === 'raw' ? 'btn-primary' : 'btn-secondary'}`}
                style={{ fontSize: '0.8rem', padding: '0.35rem 0.75rem' }}
                onClick={() => setConfigMode('raw')}
              >
                Raw CLI
              </button>
            </div>
          </div>

          {/* ── Option A: Guided Feature Builder (Friendly) ─────────── */}
          {configMode === 'guided' && (
            <div>
              {/* Feature Cards Grid */}
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: '1rem', marginBottom: '1.5rem' }}>
                {guidedCards.map((card) => {
                  const Icon = card.icon;
                  const isSelected = guidedFeature === card.id;
                  return (
                    <div
                      key={card.id}
                      onClick={() => setGuidedFeature(card.id)}
                      style={{
                        padding: '1rem',
                        borderRadius: '8px',
                        border: isSelected ? '2px solid var(--primary)' : '1px solid var(--border-card)',
                        background: isSelected ? 'var(--primary-light)' : '#ffffff',
                        cursor: 'pointer',
                        transition: 'all 0.15s ease',
                        boxShadow: isSelected ? '0 2px 6px rgba(0, 102, 153, 0.12)' : 'none',
                      }}
                    >
                      <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '6px' }}>
                        <div style={{ padding: '6px', borderRadius: '6px', background: `${card.color}22`, color: card.color }}>
                          <Icon size={18} />
                        </div>
                        <h4 style={{ fontSize: '0.95rem', color: isSelected ? 'var(--primary)' : 'var(--text-main)', margin: 0, fontWeight: 600 }}>
                          {card.title}
                        </h4>
                      </div>
                      <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', margin: 0, lineHeight: 1.4 }}>
                        {card.desc}
                      </p>
                    </div>
                  );
                })}
              </div>

              {/* Dynamic Interactive Input Form */}
              <div style={{ background: '#faf9f6', padding: '1.25rem', borderRadius: '8px', border: '1px solid var(--border-card)', marginBottom: '1.5rem' }}>
                {guidedFeature === 'vlan' && (
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem' }}>
                    <div>
                      <label style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)', display: 'block', marginBottom: '4px' }}>VLAN ID (1-4094) *</label>
                      <input
                        className="input"
                        type="number"
                        min="1"
                        max="4094"
                        placeholder="e.g. 100"
                        value={vlanData.vlan_id}
                        onChange={(e) => setVlanData({ ...vlanData, vlan_id: e.target.value })}
                      />
                    </div>
                    <div>
                      <label style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)', display: 'block', marginBottom: '4px' }}>VLAN Name *</label>
                      <input
                        className="input"
                        placeholder="e.g. DATA_CORP"
                        value={vlanData.name}
                        onChange={(e) => setVlanData({ ...vlanData, name: e.target.value })}
                      />
                    </div>
                    <div>
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '4px' }}>
                        <label style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)' }}>
                          Assign to Interface (Optional) {loadingPorts ? '• syncing ports...' : ''}
                        </label>
                        {devicePorts.length > 0 && (
                          <button
                            type="button"
                            onClick={() => setCustomPortMode((v) => !v)}
                            style={{ background: 'none', border: 'none', color: 'var(--primary)', fontSize: '0.75rem', cursor: 'pointer', padding: 0 }}
                          >
                            {customPortMode ? 'Use port list' : 'Type manually'}
                          </button>
                        )}
                      </div>
                      {devicePorts.length > 0 && !customPortMode ? (
                        <select
                          className="input"
                          value={vlanData.port}
                          onChange={(e) => setVlanData({ ...vlanData, port: e.target.value })}
                        >
                          <option value="">-- None (VLAN only) --</option>
                          {devicePorts.map((p) => (
                            <option key={p.name} value={p.name}>
                              {p.name}{p.alias ? ` — ${p.alias}` : ''}{p.oper_status ? ` (${p.oper_status})` : ''}
                            </option>
                          ))}
                        </select>
                      ) : (
                        <input
                          className="input"
                          placeholder="e.g. GigabitEthernet0/0/1 or GigabitEthernet0/1"
                          value={vlanData.port}
                          onChange={(e) => setVlanData({ ...vlanData, port: e.target.value })}
                        />
                      )}
                    </div>
                    <div>
                      <label style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)', display: 'block', marginBottom: '4px' }}>Port Mode</label>
                      <CustomSelect
                        value={vlanData.mode}
                        onChange={(e) => setVlanData({ ...vlanData, mode: e.target.value })}
                        options={[
                          { value: 'access', label: 'Access (Single VLAN Endpoint)' },
                          { value: 'trunk', label: 'Trunk (Tagged Uplink)' },
                        ]}
                      />
                    </div>
                    {vlanData.mode === 'trunk' && (
                      <div style={{ gridColumn: '1 / -1' }}>
                        <label style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)', display: 'block', marginBottom: '4px' }}>Allowed VLAN List</label>
                        <input
                          className="input"
                          placeholder="e.g. 10,20,100"
                          value={vlanData.allowed_vlans}
                          onChange={(e) => setVlanData({ ...vlanData, allowed_vlans: e.target.value })}
                        />
                      </div>
                    )}
                  </div>
                )}

                {guidedFeature === 'interface' && (
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem' }}>
                    <div>
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '4px' }}>
                        <label style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)' }}>
                          Port Name * {loadingPorts ? '• syncing ports...' : ''}
                        </label>
                        {devicePorts.length > 0 && (
                          <button
                            type="button"
                            onClick={() => setCustomPortMode((v) => !v)}
                            style={{ background: 'none', border: 'none', color: 'var(--primary)', fontSize: '0.75rem', cursor: 'pointer', padding: 0 }}
                          >
                            {customPortMode ? 'Use port list' : 'Type manually'}
                          </button>
                        )}
                      </div>
                      {devicePorts.length > 0 && !customPortMode ? (
                        <select
                          className="input"
                          value={interfaceData.interface_name}
                          onChange={(e) => setInterfaceData({ ...interfaceData, interface_name: e.target.value })}
                        >
                          {devicePorts.map((p) => (
                            <option key={p.name} value={p.name}>
                              {p.name}{p.alias ? ` — ${p.alias}` : ''}{p.oper_status ? ` (${p.oper_status})` : ''}
                            </option>
                          ))}
                        </select>
                      ) : (
                        <input
                          className="input"
                          placeholder="e.g. GigabitEthernet0/0/1 or GigabitEthernet0/2"
                          value={interfaceData.interface_name}
                          onChange={(e) => setInterfaceData({ ...interfaceData, interface_name: e.target.value })}
                        />
                      )}
                    </div>
                    <div>
                      <label style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)', display: 'block', marginBottom: '4px' }}>Description *</label>
                      <input
                        className="input"
                        placeholder="e.g. Uplink to Core Router"
                        value={interfaceData.description}
                        onChange={(e) => setInterfaceData({ ...interfaceData, description: e.target.value })}
                      />
                    </div>
                    <div>
                      <label style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)', display: 'block', marginBottom: '4px' }}>Administrative State</label>
                      <CustomSelect
                        value={interfaceData.admin_state}
                        onChange={(e) => setInterfaceData({ ...interfaceData, admin_state: e.target.value })}
                        options={[
                          { value: 'no shutdown', label: 'Enabled (no shutdown)' },
                          { value: 'shutdown', label: 'Disabled (shutdown)' },
                        ]}
                      />
                    </div>
                    <div>
                      <label style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)', display: 'block', marginBottom: '4px' }}>Speed / Duplex</label>
                      <CustomSelect
                        value={interfaceData.speed}
                        onChange={(e) => setInterfaceData({ ...interfaceData, speed: e.target.value })}
                        options={[
                          { value: 'auto', label: 'Auto Negotiation' },
                          { value: '1000', label: '1 Gbps Full Duplex' },
                          { value: '10000', label: '10 Gbps Full Duplex' },
                        ]}
                      />
                    </div>
                  </div>
                )}

                {guidedFeature === 'route' && (
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem' }}>
                    <div>
                      <label style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)', display: 'block', marginBottom: '4px' }}>Destination Network IP *</label>
                      <input
                        className="input"
                        placeholder="e.g. 10.50.0.0"
                        value={routeData.destination}
                        onChange={(e) => setRouteData({ ...routeData, destination: e.target.value })}
                      />
                    </div>
                    <div>
                      <label style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)', display: 'block', marginBottom: '4px' }}>Subnet Mask *</label>
                      <input
                        className="input"
                        placeholder="e.g. 255.255.255.0"
                        value={routeData.netmask}
                        onChange={(e) => setRouteData({ ...routeData, netmask: e.target.value })}
                      />
                    </div>
                    <div>
                      <label style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)', display: 'block', marginBottom: '4px' }}>Next-Hop Gateway IP *</label>
                      <input
                        className="input"
                        placeholder="e.g. 10.0.0.254"
                        value={routeData.next_hop}
                        onChange={(e) => setRouteData({ ...routeData, next_hop: e.target.value })}
                      />
                    </div>
                    <div>
                      <label style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)', display: 'block', marginBottom: '4px' }}>Administrative Distance</label>
                      <input
                        type="number"
                        className="input"
                        placeholder="1"
                        value={routeData.metric}
                        onChange={(e) => setRouteData({ ...routeData, metric: e.target.value })}
                      />
                    </div>
                  </div>
                )}

                {guidedFeature === 'acl' && (
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem' }}>
                    <div>
                      <label style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)', display: 'block', marginBottom: '4px' }}>Access-List Name *</label>
                      <input
                        className="input"
                        placeholder="e.g. RESTRICT_GUEST"
                        value={aclData.acl_name}
                        onChange={(e) => setAclData({ ...aclData, acl_name: e.target.value })}
                      />
                    </div>
                    <div>
                      <label style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)', display: 'block', marginBottom: '4px' }}>Action</label>
                      <CustomSelect
                        value={aclData.action}
                        onChange={(e) => setAclData({ ...aclData, action: e.target.value })}
                        options={[
                          { value: 'permit', label: 'Permit (Allow Traffic)' },
                          { value: 'deny', label: 'Deny (Block Traffic)' },
                        ]}
                      />
                    </div>
                    <div>
                      <label style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)', display: 'block', marginBottom: '4px' }}>Protocol</label>
                      <CustomSelect
                        value={aclData.protocol}
                        onChange={(e) => setAclData({ ...aclData, protocol: e.target.value })}
                        options={[
                          { value: 'ip', label: 'IP (All IP Traffic)' },
                          { value: 'tcp', label: 'TCP' },
                          { value: 'udp', label: 'UDP' },
                          { value: 'icmp', label: 'ICMP (Ping)' },
                        ]}
                      />
                    </div>
                    <div>
                      <label style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)', display: 'block', marginBottom: '4px' }}>Destination Port (Optional)</label>
                      <input
                        className="input"
                        placeholder="e.g. 443, 80 or any"
                        value={aclData.port}
                        onChange={(e) => setAclData({ ...aclData, port: e.target.value })}
                      />
                    </div>
                    <div>
                      <label style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)', display: 'block', marginBottom: '4px' }}>Source IP / Wildcard</label>
                      <input
                        className="input"
                        placeholder="e.g. 10.100.0.0 0.0.0.255 or any"
                        value={aclData.source}
                        onChange={(e) => setAclData({ ...aclData, source: e.target.value })}
                      />
                    </div>
                    <div>
                      <label style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)', display: 'block', marginBottom: '4px' }}>Destination IP / Wildcard</label>
                      <input
                        className="input"
                        placeholder="e.g. any or 10.0.0.0 0.255.255.255"
                        value={aclData.destination}
                        onChange={(e) => setAclData({ ...aclData, destination: e.target.value })}
                      />
                    </div>
                  </div>
                )}

                {guidedFeature === 'services' && (
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem' }}>
                    <div>
                      <label style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)', display: 'block', marginBottom: '4px' }}>Primary NTP Server *</label>
                      <input
                        className="input"
                        placeholder="e.g. pool.ntp.org or 10.0.0.10"
                        value={servicesData.ntp_primary}
                        onChange={(e) => setServicesData({ ...servicesData, ntp_primary: e.target.value })}
                      />
                    </div>
                    <div>
                      <label style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)', display: 'block', marginBottom: '4px' }}>Secondary NTP Server</label>
                      <input
                        className="input"
                        placeholder="e.g. time.google.com"
                        value={servicesData.ntp_secondary}
                        onChange={(e) => setServicesData({ ...servicesData, ntp_secondary: e.target.value })}
                      />
                    </div>
                    <div>
                      <label style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)', display: 'block', marginBottom: '4px' }}>DNS Nameserver *</label>
                      <input
                        className="input"
                        placeholder="e.g. 1.1.1.1 or 8.8.8.8"
                        value={servicesData.dns_primary}
                        onChange={(e) => setServicesData({ ...servicesData, dns_primary: e.target.value })}
                      />
                    </div>
                    <div>
                      <label style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)', display: 'block', marginBottom: '4px' }}>Syslog Host IP *</label>
                      <input
                        className="input"
                        placeholder="e.g. 10.0.0.20"
                        value={servicesData.syslog_host}
                        onChange={(e) => setServicesData({ ...servicesData, syslog_host: e.target.value })}
                      />
                    </div>
                  </div>
                )}

                {guidedFeature === 'hostname' && (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
                    <div>
                      <label style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)', display: 'block', marginBottom: '4px' }}>Switch Hostname *</label>
                      <input
                        className="input"
                        placeholder="e.g. sw-core-01"
                        value={hostnameData.hostname}
                        onChange={(e) => setHostnameData({ ...hostnameData, hostname: e.target.value })}
                      />
                    </div>
                    <div>
                      <label style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)', display: 'block', marginBottom: '4px' }}>MOTD Login Banner Text</label>
                      <textarea
                        className="textarea"
                        rows={3}
                        placeholder="Authorized personnel only. All access is logged and audited."
                        value={hostnameData.banner_motd}
                        onChange={(e) => setHostnameData({ ...hostnameData, banner_motd: e.target.value })}
                      />
                    </div>
                  </div>
                )}

                {/* Server-Side Validation & Preview Notice */}
                <div style={{ marginTop: '1.25rem', paddingTop: '1rem', borderTop: '1px solid var(--border-divider)' }}>
                  <div style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>
                    CLI commands are strictly validated and rendered per device vendor on the server when you click <strong>Next: Review Diff Preview</strong>.
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* ── Option B: Jinja2 Templates ──────────────────────────── */}
          {configMode === 'template' && (
            <div>
              <div style={{ marginBottom: '1.5rem' }}>
                <label style={{ fontSize: '0.875rem', fontWeight: '600', color: 'var(--text-main)', display: 'block', marginBottom: '6px' }}>
                  Select Template
                </label>
                <CustomSelect
                  value={selectedTemplateId}
                  onChange={(e) => {
                    setSelectedTemplateId(e.target.value);
                    setTemplateVariables({});
                  }}
                  placeholder="Select template..."
                  options={templates.map((t) => ({
                    value: t.id,
                    label: `${t.name} (${t.vendor}) — ${t.description}`,
                  }))}
                />
              </div>

              {/* Dynamic Variables Form */}
              <div style={{ background: '#faf9f6', padding: '1.25rem', borderRadius: '8px', border: '1px solid var(--border-card)', marginBottom: '1.5rem' }}>
                <h4 style={{ fontSize: '0.9rem', marginBottom: '0.75rem', color: 'var(--primary)', fontWeight: 600 }}>Template Parameters</h4>
                {selectedTemplate?.variables_schema?.properties ? (
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem' }}>
                    {Object.entries(selectedTemplate.variables_schema.properties).map(([key, prop]) => (
                      <div key={key}>
                        <label style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)', display: 'block', marginBottom: '4px' }}>
                          {prop.title || key} {selectedTemplate.variables_schema?.required?.includes(key) && <span style={{ color: 'var(--status-critical)' }}>*</span>}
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
                    <label style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-secondary)', display: 'block', marginBottom: '4px' }}>
                      JSON Variables
                    </label>
                    <textarea
                      className="textarea"
                      placeholder='{"vlan_id": 100, "vlan_name": "CORP"}'
                      rows={3}
                      style={{ fontFamily: 'var(--font-sans)' }}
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
          )}

          {/* ── Option C: Raw CLI Commands ─────────────────────────── */}
          {configMode === 'raw' && (
            <div style={{ marginBottom: '1.5rem' }}>
              <label style={{ fontSize: '0.875rem', fontWeight: '600', color: 'var(--text-main)', display: 'block', marginBottom: '6px' }}>
                Raw Switch Commands (One command per line)
              </label>
              <textarea
                className="textarea"
                rows={6}
                placeholder="vlan 200&#10;name WIRELESS_GUEST&#10;interface Gi0/1&#10;switchport mode access&#10;switchport access vlan 200"
                value={rawCommands}
                onChange={(e) => setRawCommands(e.target.value)}
                style={{ fontFamily: 'var(--font-sans)' }}
              />
            </div>
          )}

          {isAdmin && configMode === 'guided' && (guidedFeature === 'interface' || (guidedFeature === 'vlan' && vlanData.port)) && (
            <label style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '1rem', fontSize: '0.85rem', color: 'var(--text-secondary)', cursor: 'pointer' }}>
              <input
                type="checkbox"
                checked={skipInterfaceCheck}
                onChange={(e) => setSkipInterfaceCheck(e.target.checked)}
              />
              <span>Skip interface existence check (Admin only, audited)</span>
            </label>
          )}

          {previewErrors.length > 0 && (
            <div style={{ marginBottom: '1rem', padding: '0.75rem 1rem', borderRadius: '6px', background: 'rgba(220, 38, 38, 0.08)', border: '1px solid rgba(220, 38, 38, 0.35)', color: '#991b1b', fontSize: '0.85rem' }}>
              {previewErrors.map((errMsg, idx) => (
                <div key={idx}>{errMsg}</div>
              ))}
              {previewErrors.some((m) => String(m).toLowerCase().includes('no configuration backup')) && (
                <div style={{ marginTop: '0.4rem', fontWeight: 600 }}>
                  Hint: Run Backup now first on the <Link to="/devices" style={{ textDecoration: 'underline' }}>Devices page</Link>{isAdmin ? ' or check "Skip interface existence check" above.' : '.'}
                </div>
              )}
            </div>
          )}

          <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: '1.5rem' }}>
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
          <h3 style={{ fontSize: '1.2rem', color: 'var(--text-main)', marginBottom: '0.5rem' }}>Step 3: Configuration Preview & Pre-Flight Check</h3>
          <p style={{ fontSize: '0.875rem', color: 'var(--text-muted)', marginBottom: '1.5rem' }}>
            Review the final rendered configuration set before dispatching to target switches. Pre-change snapshots will be captured automatically.
          </p>

          {previewErrors.length > 0 && (
            <div style={{ background: 'var(--status-critical-bg)', border: '1px solid var(--status-critical-border)', padding: '1rem', borderRadius: '8px', marginBottom: '1rem' }}>
              <div style={{ fontWeight: '600', color: 'var(--status-critical)', display: 'flex', alignItems: 'center', gap: '6px' }}>
                <AlertTriangle size={16} /> Template Rendering Error
              </div>
              <ul style={{ paddingLeft: '1.5rem', marginTop: '0.5rem', color: 'var(--status-critical)', fontSize: '0.85rem' }}>
                {previewErrors.map((err, i) => (
                  <li key={i}>{err}</li>
                ))}
              </ul>
            </div>
          )}

          {(() => {
            const selectedVendors = [...new Set(devices.filter((d) => selectedDeviceIds.includes(d.id)).map((d) => d.vendor))];
            if (configMode === 'guided' && selectedVendors.length > 1) {
              return (
                <div style={{ background: 'var(--primary-light)', border: '1px solid var(--border-card)', padding: '0.85rem 1rem', borderRadius: '8px', marginBottom: '1rem', fontSize: '0.85rem', color: 'var(--text-main)' }}>
                  <strong>Multi-Vendor Batch Detected ({selectedVendors.join(', ')}):</strong> Each switch will automatically receive its own vendor-native CLI syntax at execution time.
                </div>
              );
            }
            return null;
          })()}

          {/* Tab Selector between Rendered Commands and Unified Diff */}
          <div style={{ display: 'flex', gap: '8px', marginBottom: '1rem' }}>
            <button
              type="button"
              className={`btn ${previewTab === 'commands' ? 'btn-primary' : 'btn-secondary'}`}
              onClick={() => setPreviewTab('commands')}
              style={{ padding: '0.4rem 0.85rem', fontSize: '0.85rem' }}
            >
              <Terminal size={14} /> Rendered Commands
            </button>
            <button
              type="button"
              className={`btn ${previewTab === 'diff' ? 'btn-primary' : 'btn-secondary'}`}
              onClick={handleFetchDiff}
              style={{ padding: '0.4rem 0.85rem', fontSize: '0.85rem' }}
              disabled={loadingDiff}
            >
              <Sliders size={14} /> {loadingDiff ? 'Calculating Diff...' : 'Visual Unified Diff (vs Baseline)'}
            </button>
          </div>

          <div style={{ marginBottom: '1.5rem' }}>
            {previewTab === 'commands' ? (
              <LiveTerminal output={previewConfig} title="Rendered Configuration Commands" />
            ) : (
              <LiveTerminal
                output={diffText || 'Click "Visual Unified Diff" to compare against device running-config snapshot.'}
                title="Unified Diff Preview (+ Addition, - Removal)"
              />
            )}
          </div>

          {/* SSH Credential Pre-Flight Check & Job Override */}
          {(() => {
            const selectedDevs = devices.filter((d) => selectedDeviceIds.includes(d.id));
            const missingCredCount = overrideCredentialId || defaultCredentialId
              ? 0
              : selectedDevs.filter((d) => !d.credential_id).length;
            return (
              <div style={{ background: 'var(--bg-card-hover)', border: '1px solid var(--border-card)', padding: '1rem', borderRadius: '8px', marginBottom: '1rem' }}>
                <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: '0.75rem' }}>
                  <div>
                    <div style={{ fontWeight: 600, fontSize: '0.9rem', color: 'var(--text-main)', display: 'flex', alignItems: 'center', gap: '6px' }}>
                      <Shield size={16} color={missingCredCount > 0 ? 'var(--status-warn)' : 'var(--status-ok)'} />
                      <span>
                        {missingCredCount > 0
                          ? `${missingCredCount} of ${selectedDevs.length} selected switch(es) have no SSH credential assigned`
                          : `All ${selectedDevs.length} selected switch(es) have SSH credentials ready`}
                      </span>
                    </div>
                    <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginTop: '2px' }}>
                      {overrideCredentialId
                        ? 'Using selected job-level SSH credential override for all switches in this batch.'
                        : defaultCredentialId
                          ? 'Unassigned switches will automatically use your Global Default Fallback SSH Credential.'
                          : 'Select an override below or assign credentials in Device Inventory.'}
                    </div>
                  </div>
                  {isAdmin && (
                    <select
                      className="input"
                      style={{ width: '260px', padding: '0.4rem 0.65rem', fontSize: '0.84rem' }}
                      value={overrideCredentialId}
                      onChange={(e) => setOverrideCredentialId(e.target.value)}
                    >
                      <option value="">Use Assigned / Default Credential</option>
                      {credentials.map((c) => (
                        <option key={c.id} value={c.id}>
                          Override: {c.name} ({c.username})
                        </option>
                      ))}
                    </select>
                  )}
                </div>
              </div>
            );
          })()}

          {/* Blast Radius Circuit Breaker Toggle */}
          <div style={{ background: 'var(--bg-card-hover)', border: '1px solid var(--border-card)', padding: '1rem', borderRadius: '8px', marginBottom: '1.5rem' }}>
            <label style={{ display: 'flex', alignItems: 'center', gap: '10px', cursor: 'pointer', fontWeight: 500, color: 'var(--text-main)', fontSize: '0.9rem' }}>
              <input
                type="checkbox"
                checked={stopOnFailure}
                onChange={(e) => setStopOnFailure(e.target.checked)}
                style={{ width: '16px', height: '16px', cursor: 'pointer', accentColor: 'var(--primary)' }}
              />
              <span><strong>Stop batch on first switch failure</strong> (Canary / Blast Radius Circuit Breaker)</span>
            </label>
            <p style={{ margin: '4px 0 0 26px', fontSize: '0.8rem', color: 'var(--text-muted)' }}>
              If any target switch reports an error, subsequent switches in this batch are automatically aborted to prevent propagating faulty syntax across the network.
            </p>
          </div>

          <div style={{ background: 'var(--primary-light)', border: '1px solid var(--border-card)', padding: '1rem', borderRadius: '8px', marginBottom: '1.5rem', fontSize: '0.85rem' }}>
            <div style={{ fontWeight: '600', color: 'var(--primary)', marginBottom: '4px', display: 'flex', alignItems: 'center', gap: '6px' }}>
              <CheckCircle size={16} /> Automated Safety Checklist Enabled
            </div>
            <p style={{ color: 'var(--text-secondary)', margin: 0, lineHeight: 1.5 }}>
              • SSH Pre-change running-config backup saved to database.<br />
              • Atomic per-device Redis distributed locks will prevent multi-operator collisions.<br />
              • Real-time syntax error scanner active (% Invalid input / Incomplete command).
            </p>
          </div>

          {/* Preflight Readiness Check (N12) */}
          <div style={{ background: '#faf9f6', border: '1px solid var(--border-card)', padding: '1rem', borderRadius: '8px', marginBottom: '1.25rem' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.5rem' }}>
              <strong style={{ fontSize: '0.88rem', color: 'var(--text-main)' }}>
                Target Device Preflight Readiness
              </strong>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => runPreflight(true)}
                disabled={preflightLoading}
              >
                {preflightLoading ? 'Checking...' : 'Test SSH Login'}
              </button>
            </div>
            {preflightResult?.devices?.length > 0 && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '4px', fontSize: '0.82rem' }}>
                {preflightResult.devices.map((d) => (
                  <div key={d.device_id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <span>{d.hostname}</span>
                    <span className={`badge ${d.status === 'ready' ? 'badge-ok' : 'badge-warn'}`}>
                      {d.status}{d.detail && d.status !== 'ready' ? ` — ${d.detail}` : ''}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div style={{ display: 'flex', justifyContent: 'space-between' }}>
            <button className="btn btn-secondary" onClick={() => setCurrentStep(2)}>
              <ArrowLeft size={16} /> Back to Parameters
            </button>
            <button
              className="btn btn-primary"
              onClick={handleExecuteJob}
              disabled={previewErrors.length > 0 || isExecuting || (preflightResult && !preflightResult.all_ready)}
              style={{ background: 'var(--status-ok)', borderColor: 'var(--status-ok)' }}
            >
              <Play size={16} /> Commit & Deploy Configuration
            </button>
          </div>
        </div>
      )}

      {/* ── STEP 4: Execution & Live Stream ─────────────────────────── */}
      {currentStep === 4 && (
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
            <div>
              <h3 style={{ fontSize: '1.2rem', color: 'var(--text-main)' }}>Step 4: Configuration Job Execution</h3>
              <p style={{ fontSize: '0.875rem', color: 'var(--text-muted)' }}>
                Streaming live execution logs, SSH Netmiko handshakes, and backup captures
              </p>
            </div>
            {activeJob && (
              <span className={`badge ${activeJob.status === 'completed' ? 'badge-ok' : (activeJob.status === 'failed' ? 'badge-crit' : 'badge-warn')}`}>
                Job {activeJob.status?.toUpperCase()}
              </span>
            )}
          </div>

          <div style={{ marginBottom: '1.5rem' }}>
            <LiveTerminal
              output={getJobTerminalOutput()}
              title={`Live Job Output — ID: ${activeJob?.job_id || 'Queued'}`}
            />
          </div>

          {/* Per-Device Result Cards with 1-Click Rollback */}
          {activeJob?.results && activeJob.results.length > 0 && (
            <div style={{ marginBottom: '1.5rem' }}>
              <h4 style={{ fontSize: '1rem', color: 'var(--text-main)', marginBottom: '0.75rem' }}>
                Target Devices & Rollback Controls
              </h4>
              <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                {activeJob.results.map((res) => {
                  const targetDev = devices.find((d) => d.id === res.device_id);
                  const isFail = res.status === 'failed';
                  const isSuccess = res.status === 'success';
                  return (
                    <div
                      key={res.id}
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        padding: '0.75rem 1rem',
                        background: 'var(--bg-card-hover)',
                        border: '1px solid var(--border-card)',
                        borderRadius: '8px',
                      }}
                    >
                      <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                        <span className={`badge ${isSuccess ? 'badge-ok' : (isFail ? 'badge-crit' : 'badge-warn')}`}>
                          {res.status.toUpperCase()}
                        </span>
                        <strong style={{ color: 'var(--text-main)' }}>{targetDev?.hostname || `Device #${res.device_id}`}</strong>
                        <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>{targetDev?.ip_address}</span>
                        {res.execution_duration_ms > 0 && (
                          <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>({res.execution_duration_ms}ms)</span>
                        )}
                        {res.error_message && (
                          <span style={{ fontSize: '0.8rem', color: 'var(--status-critical)' }}>— {res.error_message}</span>
                        )}
                      </div>
                      {isAdmin && res.backup_id && (
                        <button
                          type="button"
                          className="btn btn-secondary"
                          onClick={() => handleRollback(res.backup_id)}
                          disabled={rollbackLoading}
                          style={{
                            padding: '0.35rem 0.75rem',
                            fontSize: '0.8rem',
                            color: 'var(--status-warning)',
                            borderColor: 'var(--status-warning-border)',
                          }}
                        >
                          ↺ 1-Click Rollback
                        </button>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {activeJob?.status === 'completed' && (
            <div style={{ background: 'var(--status-ok-bg)', border: '1px solid var(--status-ok-border)', padding: '1rem', borderRadius: '8px', color: 'var(--status-ok)', marginBottom: '1.5rem', display: 'flex', alignItems: 'center', gap: '8px', fontWeight: 500 }}>
              <CheckCircle size={20} /> All configurations successfully pushed and verified! Pre-change backups are stored in the archive.
            </div>
          )}

          {activeJob?.status === 'partially_failed' && (
            <div style={{ background: 'var(--status-warning-bg)', border: '1px solid var(--status-warning-border)', padding: '1rem', borderRadius: '8px', color: 'var(--status-warning)', marginBottom: '1.5rem', display: 'flex', alignItems: 'center', gap: '8px', fontWeight: 500 }}>
              <AlertTriangle size={20} /> Configuration push partially completed ({activeJob.success_count} succeeded, {activeJob.failed_count} failed). Review logs above.
            </div>
          )}

          {activeJob?.status === 'failed' && (
            <div style={{ background: 'var(--status-critical-bg)', border: '1px solid var(--status-critical-border)', padding: '1rem', borderRadius: '8px', color: 'var(--status-critical)', marginBottom: '1.5rem', display: 'flex', alignItems: 'center', gap: '8px', fontWeight: 500 }}>
              <AlertTriangle size={20} /> Execution encountered errors. Check device logs above.
            </div>
          )}

          <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
            <button
              className="btn btn-secondary"
              onClick={() => {
                setCurrentStep(1);
                setSelectedDeviceIds([]);
                setActiveJob(null);
              }}
            >
              Start New Configuration
            </button>
          </div>
        </div>
      )}
      </>
      )}
    </div>
  );
};
