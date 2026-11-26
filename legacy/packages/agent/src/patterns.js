const COMMON_ALLOW_KEYS = ['y', '1', '\r'];
const COMMON_DENY_KEYS = ['n', '2', '\x1b'];

export const TOOL_PATTERNS = {
  codex: {
    match: /(?:Allow|Approve)\s+(?:command|tool|edit)|\bpress\s+(?:y|enter)\s+to\s+(?:allow|approve)|\[(?:y|Y)\/(?:n|N)\]\s*$/im,
    extract: (text) => ({
      title: 'Codex approval requested',
      detail: tail(text),
    }),
    allowKeys: COMMON_ALLOW_KEYS,
    denyKeys: COMMON_DENY_KEYS,
  },
  'claude-code': {
    match: /Do you want to (?:proceed|allow)|Allow (?:tool|command)|Yes, and don't ask again/im,
    extract: (text) => ({
      title: 'Claude Code approval requested',
      detail: tail(text),
    }),
    allowKeys: ['1', 'y', '\r'],
    denyKeys: ['2', 'n', '\x1b'],
  },
  opencode: {
    match: /(?:Permission|Approval)\s+(?:required|requested)|allow\s+once|allow\s+always/im,
    extract: (text) => ({
      title: 'OpenCode approval requested',
      detail: tail(text),
    }),
    allowKeys: ['a', '1', '\r'],
    denyKeys: ['r', 'd', '\x1b'],
  },
  generic: {
    match: /(?:\[(?:y|Y)\/(?:n|N)\]|\((?:yes|y)\/(?:no|n)\)|approve\??|allow\??)\s*$/im,
    extract: (text) => ({
      title: 'Approval requested',
      detail: tail(text),
    }),
    allowKeys: COMMON_ALLOW_KEYS,
    denyKeys: COMMON_DENY_KEYS,
  },
};

export function stripAnsi(text) {
  return text.replace(/\x1b\[[0-9;?]*[a-zA-Z]|\x1b\][^\x07]*\x07|\x1b[()][0-2]|\r/g, '');
}

export function detectApproval(tool, chunk) {
  const clean = stripAnsi(chunk);
  const patterns = tool && TOOL_PATTERNS[tool]
    ? { [tool]: TOOL_PATTERNS[tool], generic: TOOL_PATTERNS.generic }
    : TOOL_PATTERNS;
  for (const [name, p] of Object.entries(patterns)) {
    if (p.match.test(clean)) {
      return { tool: name, ...p.extract(clean) };
    }
  }
  return null;
}

export function keysFor(tool, decision) {
  const p = TOOL_PATTERNS[tool] ?? TOOL_PATTERNS.generic;
  const keys = decision === 'deny' ? p.denyKeys : p.allowKeys;
  return keys[0];
}

function tail(text, lines = 30) {
  const arr = text.split('\n').filter((l) => l.trim().length > 0);
  return arr.slice(-lines).join('\n').slice(-4000);
}