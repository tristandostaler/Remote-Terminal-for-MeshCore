/**
 * Markdown for assistant replies: CommonMark plus GitHub extensions (tables,
 * task lists, strikethrough, bare links), via react-markdown + remark-gfm.
 *
 * Safety: react-markdown builds React elements and never renders raw HTML
 * (`skipHtml`), so model output cannot inject markup. Links only open for
 * http(s), mailto and in-app `#` targets; anything else shows as plain text.
 * Images are shown as links rather than loaded, so a reply cannot make the
 * browser fetch arbitrary remote URLs.
 *
 * A reply that is entirely JSON is shown pretty-printed as a code block.
 */

import { useState, type ReactNode } from 'react';
import Markdown, { type Components } from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { Check, Copy, ImageIcon } from 'lucide-react';

import { cn } from '@/lib/utils';

const SAFE_HREF = /^(https?:|mailto:|#)/i;

/** Pretty-print a reply that is a bare JSON object or array; otherwise return it unchanged. */
export function normalizeReply(text: string): string {
  const trimmed = text.trim();
  if (!/^[[{]/.test(trimmed) || !/[\]}]$/.test(trimmed)) return text;
  try {
    return '```json\n' + JSON.stringify(JSON.parse(trimmed), null, 2) + '\n```';
  } catch {
    return text;
  }
}

function textOf(node: ReactNode): string {
  if (typeof node === 'string' || typeof node === 'number') return String(node);
  if (Array.isArray(node)) return node.map(textOf).join('');
  if (node && typeof node === 'object' && 'props' in node) {
    return textOf((node as { props: { children?: ReactNode } }).props.children);
  }
  return '';
}

function CodeBlock({ language, children }: { language: string; children: ReactNode }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(textOf(children).replace(/\n$/, ''));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // clipboard refused: nothing to do
    }
  };
  return (
    <div className="overflow-hidden rounded-lg border border-border bg-muted/60">
      <div className="flex items-center justify-between border-b border-border/70 px-2.5 py-1 text-[0.6875rem] text-muted-foreground">
        <span className="font-mono">{language || 'text'}</span>
        <button
          type="button"
          onClick={() => void copy()}
          aria-label="Copy code"
          className="flex items-center gap-1 rounded px-1 py-0.5 hover:bg-accent hover:text-foreground"
        >
          {copied ? <Check className="h-3 w-3" /> : <Copy className="h-3 w-3" />}
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <pre className="overflow-x-auto p-2.5 font-mono text-xs leading-relaxed">
        <code>{children}</code>
      </pre>
    </div>
  );
}

const components: Components = {
  h1: ({ children }) => <h3 className="mt-3 text-lg font-semibold first:mt-0">{children}</h3>,
  h2: ({ children }) => <h3 className="mt-3 text-base font-semibold first:mt-0">{children}</h3>,
  h3: ({ children }) => <h4 className="mt-2 font-semibold first:mt-0">{children}</h4>,
  h4: ({ children }) => <h5 className="mt-2 font-semibold first:mt-0">{children}</h5>,
  h5: ({ children }) => <h6 className="mt-2 font-medium first:mt-0">{children}</h6>,
  h6: ({ children }) => (
    <h6 className="mt-2 font-medium text-muted-foreground first:mt-0">{children}</h6>
  ),
  p: ({ children }) => <p>{children}</p>,
  a: ({ href, children }) =>
    href && SAFE_HREF.test(href) ? (
      <a
        href={href}
        target={href.startsWith('#') ? undefined : '_blank'}
        rel="noreferrer"
        className="text-primary underline underline-offset-2 hover:opacity-80"
      >
        {children}
      </a>
    ) : (
      <span>{children}</span>
    ),
  img: ({ src, alt }) => {
    const url = typeof src === 'string' ? src : '';
    const label = alt || 'image';
    return url && /^https?:/i.test(url) ? (
      <a
        href={url}
        target="_blank"
        rel="noreferrer"
        className="inline-flex items-center gap-1 text-primary underline underline-offset-2"
      >
        <ImageIcon className="h-3.5 w-3.5" aria-hidden="true" />
        {label}
      </a>
    ) : (
      <span>{label}</span>
    );
  },
  ul: ({ children, className }) => (
    <ul
      className={cn(
        'space-y-0.5 pl-5',
        className?.includes('contains-task-list') ? 'list-none pl-1' : 'list-disc'
      )}
    >
      {children}
    </ul>
  ),
  ol: ({ children, start }) => (
    <ol start={start} className="list-decimal space-y-0.5 pl-5">
      {children}
    </ol>
  ),
  li: ({ children, className }) => (
    <li className={cn('pl-0.5', className?.includes('task-list-item') && '[&>ul]:pl-6')}>
      {children}
    </li>
  ),
  input: ({ checked, type }) =>
    type === 'checkbox' ? (
      <input
        type="checkbox"
        checked={checked ?? false}
        readOnly
        disabled
        className="mr-1.5 h-3.5 w-3.5 align-[-0.15em] accent-primary"
      />
    ) : null,
  blockquote: ({ children }) => (
    <blockquote className="border-l-2 border-primary/50 pl-3 text-muted-foreground">
      {children}
    </blockquote>
  ),
  hr: () => <hr className="my-3 border-border" />,
  del: ({ children }) => <del className="text-muted-foreground">{children}</del>,
  table: ({ children }) => (
    <div className="max-w-full overflow-x-auto rounded-lg border border-border">
      <table className="w-full border-collapse text-xs sm:text-sm">{children}</table>
    </div>
  ),
  thead: ({ children }) => <thead className="bg-muted/60">{children}</thead>,
  th: ({ children, style }) => (
    <th
      style={style}
      className="whitespace-nowrap border-b border-border px-2.5 py-1.5 text-left font-semibold"
    >
      {children}
    </th>
  ),
  td: ({ children, style }) => (
    <td style={style} className="border-b border-border/60 px-2.5 py-1.5 align-top">
      {children}
    </td>
  ),
  tr: ({ children }) => (
    <tr className="transition-colors [&:last-child>td]:border-b-0 hover:bg-muted/30">{children}</tr>
  ),
  pre: ({ children }) => <>{children}</>,
  code: ({ className, children }) => {
    const language = /language-([\w+-]+)/.exec(className ?? '')?.[1];
    const text = textOf(children);
    // Fenced blocks carry a language class or span lines; everything else is inline.
    if (language !== undefined || text.includes('\n')) {
      return <CodeBlock language={language ?? ''}>{children}</CodeBlock>;
    }
    return <code className="rounded bg-muted px-1 py-0.5 font-mono text-[0.85em]">{children}</code>;
  },
};

export function AssistantMarkdown({ text }: { text: string }) {
  return (
    <div className="space-y-2 break-words text-sm leading-relaxed">
      <Markdown remarkPlugins={[remarkGfm]} components={components} skipHtml>
        {normalizeReply(text)}
      </Markdown>
    </div>
  );
}
