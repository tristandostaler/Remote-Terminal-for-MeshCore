import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { AssistantMarkdown, normalizeReply } from '../components/assistant/AssistantMarkdown';

describe('AssistantMarkdown formats', () => {
  it('renders a GFM table in a scrollable frame', () => {
    render(
      <AssistantMarkdown
        text={'| Repeater | Packets |\n|---|---:|\n| MTL-Hill | 1,284 |\n| Laval | 902 |'}
      />
    );
    const table = screen.getByRole('table');
    expect(
      within(table)
        .getAllByRole('columnheader')
        .map((th) => th.textContent)
    ).toEqual(['Repeater', 'Packets']);
    expect(within(table).getAllByRole('row')).toHaveLength(3);
    expect(screen.getByText('1,284')).toHaveStyle({ textAlign: 'right' });
  });

  it('renders task lists, strikethrough, quotes, rules and nested lists', () => {
    const { container } = render(
      <AssistantMarkdown
        text={'- [x] sent\n- [ ] pending\n\n~~old~~ new\n\n> quoted\n\n---\n\n1. outer\n   - inner'}
      />
    );
    const boxes = screen.getAllByRole('checkbox');
    expect(boxes.map((b) => (b as HTMLInputElement).checked)).toEqual([true, false]);
    expect(screen.getByText('old').tagName).toBe('DEL');
    expect(screen.getByText('quoted').closest('blockquote')).not.toBeNull();
    expect(container.querySelector('hr')).not.toBeNull();
    expect(container.querySelector('ol li ul li')?.textContent).toBe('inner');
  });

  it('shows fenced code with its language and a copy button', () => {
    render(<AssistantMarkdown text={'```python\nprint("hi")\n```'} />);
    expect(screen.getByText('python')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Copy code' })).toBeInTheDocument();
    expect(screen.getByText('print("hi")').tagName).toBe('CODE');
  });

  it('pretty-prints a reply that is bare JSON', () => {
    expect(normalizeReply('{"a":1,"b":[2]}')).toBe(
      '```json\n{\n  "a": 1,\n  "b": [\n    2\n  ]\n}\n```'
    );
    expect(normalizeReply('{not json}')).toBe('{not json}');
    expect(normalizeReply('plain text')).toBe('plain text');
    render(<AssistantMarkdown text={'{"ok":true}'} />);
    expect(screen.getByText('json')).toBeInTheDocument();
  });

  it('turns bare URLs into links, never loads images and drops raw HTML', () => {
    const { container } = render(
      <AssistantMarkdown
        text={
          'See https://meshcore.co.uk now. ![map](https://x.test/a.png)\n\n<script>alert(1)</script><b>raw</b>'
        }
      />
    );
    expect(screen.getByRole('link', { name: 'https://meshcore.co.uk' })).toHaveAttribute(
      'href',
      'https://meshcore.co.uk'
    );
    expect(container.querySelector('img')).toBeNull();
    expect(screen.getByRole('link', { name: 'map' })).toHaveAttribute(
      'href',
      'https://x.test/a.png'
    );
    expect(container.querySelector('script')).toBeNull();
    expect(container.querySelector('b')).toBeNull();
  });
});
