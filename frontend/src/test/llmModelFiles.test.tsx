import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { api } from '../api';
import { LlmModelFiles } from '../components/bots/LlmModelFiles';
import type { Bot, LlmDownload } from '../types';

const bot = { updated_at: 1, enabled: true } as Bot;

function model(overrides: Partial<LlmDownload>): LlmDownload {
  return {
    folder: 'a__b',
    filename: 'x.gguf',
    name: 'Old model',
    size_bytes: 491_000_000,
    partial: false,
    loaded: false,
    active: false,
    used_by: [],
    ...overrides,
  };
}

describe('LlmModelFiles', () => {
  afterEach(() => vi.restoreAllMocks());

  it('offers to delete only models no bot uses, and reloads after deleting', async () => {
    const used = model({ filename: 'y.gguf', name: 'Current', used_by: ['tinyllm'] });
    vi.spyOn(api, 'getLlmModels')
      .mockResolvedValueOnce({ models: [model({}), used], free_bytes: 2e9 })
      .mockResolvedValue({ models: [used], free_bytes: 2.5e9 });
    const remove = vi
      .spyOn(api, 'deleteLlmModel')
      .mockResolvedValue({ status: 'ok', freed_bytes: 491_000_000 });
    vi.spyOn(window, 'confirm').mockReturnValue(true);

    render(<LlmModelFiles savedBot={bot} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Delete Old model' }));
    expect(screen.queryByRole('button', { name: 'Delete Current' })).toBeNull();
    await waitFor(() => expect(screen.queryByText('Old model')).toBeNull());
    expect(remove).toHaveBeenCalledWith('a__b', 'x.gguf');
    expect(screen.getByText(/used by tinyllm/)).toBeTruthy();
  });

  it('deletes nothing when the confirmation is declined', async () => {
    vi.spyOn(api, 'getLlmModels').mockResolvedValue({ models: [model({})], free_bytes: null });
    const remove = vi.spyOn(api, 'deleteLlmModel');
    vi.spyOn(window, 'confirm').mockReturnValue(false);
    render(<LlmModelFiles savedBot={bot} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Delete Old model' }));
    expect(remove).not.toHaveBeenCalled();
  });
});
