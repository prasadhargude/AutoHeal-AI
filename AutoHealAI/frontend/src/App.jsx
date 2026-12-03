import React, { useCallback, useEffect, useState } from 'react';
import './styles/platform.css';
import { api } from './api/client';
import { matchRoute, useAppRouter } from './router';
import { Layout } from './components/Layout';
import { NAV_SECTIONS } from './navSections';
import { OverviewPage } from './pages/OverviewPage';
import { ServiceMonitoringPage } from './pages/ServiceMonitoringPage';
import { IncidentsPage } from './pages/IncidentsPage';
import { IncidentDetailPage } from './pages/IncidentDetailPage';
import { OrchestrationPage } from './pages/OrchestrationPage';
import { FaultLabPage } from './pages/FaultLabPage';
import { RecoveryOperationsPage } from './pages/RecoveryOperationsPage';
import { ReportsCenterPage } from './pages/ReportsCenterPage';
import { AuditLogsPage } from './pages/AuditLogsPage';
import { ModelsEvaluationPage } from './pages/ModelsEvaluationPage';
import { SettingsPage } from './pages/SettingsPage';

export default function App() {
  const { pathname, search, navigate } = useAppRouter();
  const { section, param } = matchRoute(pathname);

  const [theme, setTheme] = useState(() => {
    try {
      return localStorage.getItem('autoheal_theme') || 'dark';
    } catch {
      return 'dark';
    }
  });
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [overview, setOverview] = useState(null);
  const [telemetry, setTelemetry] = useState(null);
  const [overviewLoading, setOverviewLoading] = useState(true);
  const [overviewError, setOverviewError] = useState(null);

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
    try {
      localStorage.setItem('autoheal_theme', theme);
    } catch {
      // ignore storage failure
    }
  }, [theme]);

  const loadGlobalData = useCallback(async () => {
    try {
      const [ovRes, telRes] = await Promise.all([
        api.getOverview(),
        api.getTelemetryMetrics().catch(() => null),
      ]);
      setOverview(ovRes);
      if (telRes) setTelemetry(telRes);
      setOverviewError(null);
    } catch (err) {
      setOverviewError(err);
    } finally {
      setOverviewLoading(false);
    }
  }, []);

  useEffect(() => {
    const initialTimer = setTimeout(() => {
      loadGlobalData();
    }, 0);
    if (!autoRefresh) return () => clearTimeout(initialTimer);
    const id = setInterval(loadGlobalData, 10000);
    return () => {
      clearTimeout(initialTimer);
      clearInterval(id);
    };
  }, [autoRefresh, loadGlobalData]);

  // Determine page title, subtitle, and breadcrumbs
  const navMeta = NAV_SECTIONS.find((n) => n.id === section) || NAV_SECTIONS[0];
  let pageTitle = navMeta.label;
  let pageSubtitle = navMeta.sub;
  let breadcrumbs = [{ label: navMeta.label }];

  if (section === 'services' && param) {
    pageTitle = `Service Detail: ${param}`;
    pageSubtitle = 'Probe history, dependencies, error rates, and service-specific incidents';
    breadcrumbs = [{ label: 'Service Monitoring', path: '/services' }, { label: param }];
  } else if (section === 'incidents' && param) {
    pageTitle = `Incident Investigation: ${param}`;
    pageSubtitle = 'End-to-end diagnostic evidence, policy rationale, execution trace, and verification proof';
    breadcrumbs = [{ label: 'Incidents', path: '/incidents' }, { label: param }];
  } else if (section === 'reports' && param) {
    pageTitle = `Report Preview: ${param}`;
    pageSubtitle = 'Official stored PDF artifact inspection, SHA-256 verification, and download';
    breadcrumbs = [{ label: 'Reports Center', path: '/reports' }, { label: param }];
  }

  const activeIncidents = (overview?.incident_summary?.recent || []).filter(
    (i) => i.status === 'DETECTED' || i.status === 'DIAGNOSED'
  );

  let content;
  if (section === 'services') {
    content = <ServiceMonitoringPage selectedService={param} onNavigate={navigate} />;
  } else if (section === 'incidents' && param) {
    content = <IncidentDetailPage incidentId={param} onNavigate={navigate} />;
  } else if (section === 'incidents') {
    content = <IncidentsPage onNavigate={navigate} />;
  } else if (section === 'orchestration') {
    content = (
      <OrchestrationPage
        initialIncidentId={search.get('incident_id') || param}
        onNavigate={navigate}
      />
    );
  } else if (section === 'fault-lab') {
    content = <FaultLabPage onNavigate={navigate} />;
  } else if (section === 'recovery') {
    content = <RecoveryOperationsPage onNavigate={navigate} />;
  } else if (section === 'reports') {
    content = <ReportsCenterPage selectedIncidentId={param} onNavigate={navigate} />;
  } else if (section === 'audit') {
    content = (
      <AuditLogsPage
        initialIncidentId={search.get('incident_id')}
        onNavigate={navigate}
      />
    );
  } else if (section === 'models') {
    content = <ModelsEvaluationPage />;
  } else if (section === 'settings') {
    content = <SettingsPage />;
  } else {
    content = (
      <OverviewPage
        overview={overview}
        telemetry={telemetry}
        loading={overviewLoading}
        error={overviewError}
        onRetry={loadGlobalData}
        onNavigate={navigate}
      />
    );
  }

  return (
    <Layout
      activeSection={navMeta.id}
      breadcrumbs={breadcrumbs}
      pageTitle={pageTitle}
      pageSubtitle={pageSubtitle}
      environmentLabel={overview?.environment || 'Lab environment'}
      systemHealth={overview?.environment_health || 'UNKNOWN'}
      activeIncidents={activeIncidents}
      lastUpdatedUtc={overview?.timestamp_utc}
      autoRefresh={autoRefresh}
      onToggleAutoRefresh={() => setAutoRefresh((v) => !v)}
      onManualRefresh={loadGlobalData}
      theme={theme}
      onToggleTheme={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))}
      onNavigate={navigate}
    >
      {content}
    </Layout>
  );
}
