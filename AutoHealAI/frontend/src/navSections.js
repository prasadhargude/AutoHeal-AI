import {
  IconAlertOctagon,
  IconBarChart,
  IconFileText,
  IconFlask,
  IconLayoutDashboard,
  IconScrollText,
  IconServer,
  IconSettings,
  IconShieldCheck,
  IconWorkflow,
} from './components/Icons';

export const NAV_SECTIONS = [
  { id: 'overview', path: '/overview', label: 'Overview', sub: 'Live operational summary', group: 'OPERATIONS', Icon: IconLayoutDashboard },
  { id: 'services', path: '/services', label: 'Service Monitoring', sub: 'Health, metrics & dependencies', group: 'OPERATIONS', Icon: IconServer },
  { id: 'incidents', path: '/incidents', label: 'Incidents', sub: 'Failures, diagnosis & outcomes', group: 'OPERATIONS', Icon: IconAlertOctagon },

  { id: 'orchestration', path: '/orchestration', label: 'AI Orchestration', sub: 'Model pipeline & decision flow', group: 'INTELLIGENCE & LAB', Icon: IconWorkflow },
  { id: 'fault-lab', path: '/fault-lab', label: 'Fault & Recovery Lab', sub: 'Controlled fault experiments', group: 'INTELLIGENCE & LAB', Icon: IconFlask },
  { id: 'recovery', path: '/recovery', label: 'Recovery Operations', sub: 'Policy, execution & verification', group: 'INTELLIGENCE & LAB', Icon: IconShieldCheck },

  { id: 'reports', path: '/reports', label: 'Reports Center', sub: 'Separate PDF report library', group: 'GOVERNANCE', Icon: IconFileText },
  { id: 'audit', path: '/audit', label: 'Audit & Logs', sub: 'Structured incident history', group: 'GOVERNANCE', Icon: IconScrollText },
  { id: 'models', path: '/models', label: 'Models & Evaluation', sub: 'Versions & research results', group: 'GOVERNANCE', Icon: IconBarChart },
  { id: 'settings', path: '/settings', label: 'System Configuration', sub: 'Safety, monitoring & environment', group: 'GOVERNANCE', Icon: IconSettings },
];

