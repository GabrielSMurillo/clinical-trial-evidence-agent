import type { Metadata } from 'next';
import { Inter } from 'next/font/google';
import './globals.css';

const inter = Inter({ subsets: ['latin'] });

export const metadata: Metadata = {
  title: 'Clinical Trial Evidence Agent | ADK · MCP · FinOps · Guardrails',
  description:
    'HealthTech multi-agent workbench demonstrating Google ADK, MCP SDK 2.x, CI Agent Evals, LLM FinOps routing, and RBAC/PHI guardrails over public and synthetic clinical data.',
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body className={inter.className}>{children}</body>
    </html>
  );
}
