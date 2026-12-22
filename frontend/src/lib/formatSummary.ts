const LATEX_SYMBOLS: Record<string, string> = {
  ge: '≥',
  geq: '≥',
  le: '≤',
  leq: '≤',
  mu: 'μ',
  pm: '±',
  times: '×',
};

/** Turns the light Markdown and LaTeX that Gemini sometimes returns into plain text. */
export function formatSummary(text: string): string {
  return text
    .replace(/\$\\([a-z]+)\s*([^$\n]*)\$/g, (match, name: string, rest: string) =>
      name in LATEX_SYMBOLS ? `${LATEX_SYMBOLS[name]}${rest}` : match
    )
    .replace(/\*\*(.+?)\*\*/g, '$1')
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/^[ \t]*[-*]\s+/gm, '• ');
}
