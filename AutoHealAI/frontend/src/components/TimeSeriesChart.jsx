import React, { useState } from 'react';

export function TimeSeriesChart({
  title,
  unit = '',
  points = [], // [{ label, value, raw }]
  color = 'var(--accent-primary)',
  unavailableReason = null,
  sourceLabel = null,
  height = 170,
}) {
  const [hoverIdx, setHoverIdx] = useState(null);

  if (unavailableReason) {
    return (
      <div className="panel">
        <div className="panel-header">
          <h4 className="panel-title">{title}</h4>
          {sourceLabel && <span className="source-tag">{sourceLabel}</span>}
        </div>
        <div className="panel-body">
          <div className="empty-state" style={{ padding: '24px 12px' }}>
            <span className="status-badge status-neutral">NOT AVAILABLE</span>
            <p style={{ marginTop: 8 }}>{unavailableReason}</p>
          </div>
        </div>
      </div>
    );
  }

  if (!points || points.length === 0) {
    return (
      <div className="panel">
        <div className="panel-header">
          <h4 className="panel-title">{title}</h4>
          {sourceLabel && <span className="source-tag">{sourceLabel}</span>}
        </div>
        <div className="panel-body">
          <div className="empty-state" style={{ padding: '24px 12px' }}>
            <span className="status-badge status-neutral">NO SAMPLES RECORDED</span>
            <p style={{ marginTop: 8 }}>Waiting for real measurements from backend.</p>
          </div>
        </div>
      </div>
    );
  }

  const width = 520;
  const padL = 46;
  const padR = 14;
  const padT = 14;
  const padB = 26;
  const chartW = width - padL - padR;
  const chartH = height - padT - padB;

  const vals = points.map((p) => Number(p.value));
  const minVal = Math.min(...vals, 0);
  const maxVal = Math.max(...vals, minVal + 1);
  const span = maxVal - minVal || 1;

  const coords = points.map((pt, idx) => {
    const x = points.length === 1 ? padL + chartW / 2 : padL + (idx / (points.length - 1)) * chartW;
    const y = padT + chartH - ((Number(pt.value) - minVal) / span) * chartH;
    return { x, y, pt };
  });

  const pathD = coords
    .map((c, idx) => `${idx === 0 ? 'M' : 'L'} ${c.x.toFixed(1)} ${c.y.toFixed(1)}`)
    .join(' ');

  const hovered = hoverIdx !== null ? coords[hoverIdx] : null;

  return (
    <div className="panel">
      <div className="panel-header">
        <div>
          <h4 className="panel-title">{title}</h4>
          {hovered && (
            <span className="panel-subtitle mono">
              {hovered.pt.label}: <b>{Number(hovered.pt.value).toFixed(2)}{unit}</b>
            </span>
          )}
        </div>
        {sourceLabel && <span className="source-tag">{sourceLabel}</span>}
      </div>
      <div className="panel-body" style={{ paddingTop: 10, paddingBottom: 10 }}>
        <svg viewBox={`0 0 ${width} ${height}`} style={{ width: '100%', height: 'auto', display: 'block' }}>
          {/* Gridlines & Y labels */}
          {[0, 0.5, 1].map((t) => {
            const y = padT + chartH * (1 - t);
            const v = minVal + span * t;
            return (
              <g key={t}>
                <line
                  x1={padL}
                  y1={y}
                  x2={width - padR}
                  y2={y}
                  stroke="var(--border-subtle)"
                  strokeDasharray="3 3"
                />
                <text
                  x={padL - 6}
                  y={y + 3}
                  textAnchor="end"
                  fill="var(--text-muted)"
                  fontSize="10"
                  fontFamily="var(--font-mono)"
                >
                  {v.toFixed(v >= 100 ? 0 : 1)}
                </text>
              </g>
            );
          })}

          {/* Path */}
          {coords.length > 1 && (
            <path d={pathD} fill="none" stroke={color} strokeWidth="2" strokeLinejoin="round" />
          )}

          {/* Points */}
          {coords.map((c, idx) => (
            <g
              key={idx}
              onMouseEnter={() => setHoverIdx(idx)}
              onMouseLeave={() => setHoverIdx(null)}
              style={{ cursor: 'crosshair' }}
            >
              <circle
                cx={c.x}
                cy={c.y}
                r={hoverIdx === idx ? 4.5 : 2.8}
                fill={color}
                stroke="var(--bg-surface)"
                strokeWidth="1.2"
              />
            </g>
          ))}

          {/* X-axis start/end labels */}
          <text
            x={padL}
            y={height - 6}
            textAnchor="start"
            fill="var(--text-muted)"
            fontSize="10"
            fontFamily="var(--font-mono)"
          >
            {points[0]?.label}
          </text>
          {points.length > 1 && (
            <text
              x={width - padR}
              y={height - 6}
              textAnchor="end"
              fill="var(--text-muted)"
              fontSize="10"
              fontFamily="var(--font-mono)"
            >
              {points[points.length - 1]?.label}
            </text>
          )}
        </svg>
      </div>
    </div>
  );
}

