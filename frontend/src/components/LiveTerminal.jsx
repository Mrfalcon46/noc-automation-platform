import React from 'react';
import { Terminal, Copy, Check } from 'lucide-react';

export const LiveTerminal = ({ output = '', title = 'Console Output', isRunning = false }) => {
  const [copied, setCopied] = React.useState(false);

  const copyToClipboard = () => {
    navigator.clipboard.writeText(output);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="terminal">
      <div className="terminal-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
          <Terminal size={14} color="#3b82f6" />
          <span>{title}</span>
          {isRunning && (
            <span style={{ color: '#10b981', marginLeft: '8px', display: 'flex', alignItems: 'center', gap: '4px' }}>
              <span className="pulse-dot"></span> Streaming...
            </span>
          )}
        </div>
        <button
          onClick={copyToClipboard}
          style={{
            background: 'transparent',
            border: 'none',
            color: '#9ca3af',
            cursor: 'pointer',
            display: 'flex',
            alignItems: 'center',
            gap: '4px',
            fontSize: '0.75rem',
          }}
        >
          {copied ? <Check size={12} color="#10b981" /> : <Copy size={12} />}
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <pre style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-all', margin: 0, fontFamily: 'inherit' }}>
        {output || '// Waiting for switch execution log...'}
      </pre>
    </div>
  );
};
