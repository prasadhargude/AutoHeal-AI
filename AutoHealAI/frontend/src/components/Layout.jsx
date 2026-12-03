import React, { useState } from 'react';
import {
  IconBell,
  IconChevronRight,
  IconMenu,
  IconMoon,
  IconRefresh,
  IconSun,
} from './Icons';
import { StatusBadge } from './StatusBadge';
import { NAV_SECTIONS } from '../navSections';

export function Layout({
  activeSection,
  breadcrumbs = [],
  pageTitle,
  pageSubtitle,
  headerActions = null,
  environmentLabel = 'Lab environment',
  systemHealth = 'UNKNOWN',
  activeIncidents = [],
  lastUpdatedUtc = null,
  autoRefresh = true,
  onToggleAutoRefresh,
  onManualRefresh,
  theme = 'dark',
  onToggleTheme,
  onNavigate,
  children,
}) {
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);

  const groups = ['OPERATIONS', 'INTELLIGENCE & LAB', 'GOVERNANCE'];

  return (
    <div className="platform-shell">
      <div
        className={`sidebar-backdrop ${mobileOpen ? 'open' : ''}`}
        onClick={() => setMobileOpen(false)}
      />

      <aside className={`sidebar ${collapsed ? 'collapsed' : ''} ${mobileOpen ? 'mobile-open' : ''}`}>
        <div className="sidebar-brand">
          <div
            className="brand-lockup"
            onClick={() => {
              onNavigate('/overview');
              setMobileOpen(false);
            }}
          >
            <div className="brand-mark">AH</div>
            {!collapsed && (
              <div className="brand-copy">
                <span className="brand-title">AUTOHEAL AI</span>
                <span className="brand-sub">Reliability &amp; recovery ops</span>
              </div>
            )}
          </div>
          <button
            className="icon-btn"
            onClick={() => setCollapsed((c) => !c)}
            aria-label="Toggle sidebar"
            title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            <IconMenu size={15} />
          </button>
        </div>

        <nav className="sidebar-nav" aria-label="Main Navigation">
          {groups.map((grp) => (
            <div key={grp}>
              {!collapsed && <div className="nav-group-label">{grp}</div>}
              {NAV_SECTIONS.filter((s) => s.group === grp).map((item) => {
                const IconComp = item.Icon;
                const isActive = activeSection === item.id;
                const badgeCount = item.id === 'incidents' ? activeIncidents.length : 0;

                return (
                  <button
                    key={item.id}
                    className={`nav-item ${isActive ? 'active' : ''}`}
                    onClick={() => {
                      onNavigate(item.path);
                      setMobileOpen(false);
                    }}
                    title={collapsed ? `${item.label} — ${item.sub}` : undefined}
                  >
                    <IconComp size={16} />
                    {!collapsed && (
                      <>
                        <div className="nav-item-text">
                          <span>{item.label}</span>
                          <span className="nav-item-sub">{item.sub}</span>
                        </div>
                        {badgeCount > 0 && <span className="nav-badge alert">{badgeCount}</span>}
                      </>
                    )}
                  </button>
                );
              })}
            </div>
          ))}
        </nav>

        {!collapsed && (
          <div className="sidebar-footer">
            <div>Autonomous Web App Recovery</div>
            <div style={{ marginTop: 2, opacity: 0.75 }}>v1.0.0 • AI Fault Diagnosis</div>
          </div>
        )}
      </aside>

      <div className="main-workspace">
        <header className="topbar">
          <div className="topbar-left">
            <button
              className="icon-btn mobile-menu-btn"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
            >
              <IconMenu size={16} />
            </button>
            <nav className="breadcrumbs" aria-label="Breadcrumb">
              <span>AutoHeal AI</span>
              {breadcrumbs.map((bc, idx) => (
                <React.Fragment key={idx}>
                  <IconChevronRight size={13} />
                  {bc.path ? (
                    <a
                      href={bc.path}
                      onClick={(e) => {
                        e.preventDefault();
                        onNavigate(bc.path);
                      }}
                    >
                      {bc.label}
                    </a>
                  ) : (
                    <span className="crumb-current">{bc.label}</span>
                  )}
                </React.Fragment>
              ))}
            </nav>
          </div>

          <div className="topbar-right">
            <span className="env-chip">{environmentLabel}</span>
            <StatusBadge status={systemHealth} label={`System: ${systemHealth}`} />

            <div className="notif-wrapper">
              <button
                className="icon-btn"
                onClick={() => setNotifOpen((o) => !o)}
                aria-label="Incident Notifications"
                title="Incident Alerts"
              >
                <IconBell size={15} />
              </button>
              {notifOpen && (
                <div className="notif-popover">
                  <div className="panel-header" style={{ padding: '10px 14px' }}>
                    <span style={{ fontWeight: 600, fontSize: 12.5 }}>
                      Active Alerts ({activeIncidents.length})
                    </span>
                    <button className="btn btn-sm" onClick={() => setNotifOpen(false)}>
                      Close
                    </button>
                  </div>
                  <div style={{ maxHeight: 260, overflowY: 'auto' }}>
                    {activeIncidents.length === 0 ? (
                      <div style={{ padding: 16, fontSize: 12, color: 'var(--text-muted)' }}>
                        No active open incidents.
                      </div>
                    ) : (
                      activeIncidents.map((inc) => (
                        <div
                          key={inc.incident_id}
                          style={{
                            padding: '10px 14px',
                            borderBottom: '1px solid var(--border-subtle)',
                            cursor: 'pointer',
                          }}
                          onClick={() => {
                            setNotifOpen(false);
                            onNavigate(`/incidents/${inc.incident_id}`);
                          }}
                        >
                          <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                            <code style={{ fontSize: 11.5 }}>{inc.incident_id}</code>
                            <StatusBadge status={inc.status} />
                          </div>
                          <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
                            {inc.service_name} — {inc.predicted_fault}
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>

            <button
              className="icon-btn"
              onClick={onToggleTheme}
              aria-label="Toggle color theme"
              title={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
            >
              {theme === 'dark' ? <IconSun size={15} /> : <IconMoon size={15} />}
            </button>

            <button className="btn btn-sm" onClick={onManualRefresh} title="Refresh current data">
              <IconRefresh size={13} />
              <span>
                {lastUpdatedUtc ? new Date(lastUpdatedUtc).toLocaleTimeString() : 'Sync'}
              </span>
            </button>

            <label
              style={{ display: 'inline-flex', alignItems: 'center', gap: 5, fontSize: 11.5, color: 'var(--text-secondary)', cursor: 'pointer' }}
            >
              <input
                type="checkbox"
                checked={autoRefresh}
                onChange={(e) => onToggleAutoRefresh(e.target.checked)}
              />
              Auto (10s)
            </label>
          </div>
        </header>

        <main className="page-content">
          {(pageTitle || headerActions) && (
            <div className="page-header">
              <div>
                {pageTitle && <h1 className="page-title">{pageTitle}</h1>}
                {pageSubtitle && <p className="page-subtitle">{pageSubtitle}</p>}
              </div>
              {headerActions && <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>{headerActions}</div>}
            </div>
          )}
          {children}
        </main>
      </div>
    </div>
  );
}
