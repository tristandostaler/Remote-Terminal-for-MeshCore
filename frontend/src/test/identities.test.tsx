import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { IdentitiesView } from '../components/IdentitiesView';
import { notifyIdentitiesChanged, useIdentityUnreadCount } from '../stores/identityStore';
import type { IdentitiesResponse, Identity, IdentityMessage } from '../types';

const api = vi.hoisted(() => ({
  getIdentities: vi.fn(),
  getIdentityMessages: vi.fn(),
  markIdentityRead: vi.fn(),
  createIdentity: vi.fn(),
  deleteIdentity: vi.fn(),
  advertiseIdentity: vi.fn(),
  updateIdentity: vi.fn(),
}));
vi.mock('../api', () => ({ api }));

const KEY = 'ab'.repeat(32);

function identity(overrides: Partial<Identity> = {}): Identity {
  return {
    public_key: KEY,
    name: 'Second',
    enabled: true,
    listen_only: false,
    created_at: 1,
    last_advert_at: null,
    message_count: 1,
    unread_count: 1,
    ...overrides,
  };
}

function response(overrides: Partial<IdentitiesResponse> = {}): IdentitiesResponse {
  return {
    identities: [identity()],
    raw_packet_unsupported: false,
    key_export_enabled: false,
    ...overrides,
  };
}

function message(overrides: Partial<IdentityMessage> = {}): IdentityMessage {
  return {
    id: 7,
    identity_key: KEY,
    contact_key: 'cd'.repeat(32),
    sender_name: 'Ann',
    text: 'hello there',
    sender_timestamp: 1_700_000_000,
    received_at: 1_700_000_001,
    path: '',
    path_len: 0,
    rssi: null,
    snr: null,
    ack_state: 'sent',
    read: true,
    ...overrides,
  };
}

beforeEach(() => {
  Object.values(api).forEach((fn) => fn.mockReset().mockResolvedValue({}));
  api.getIdentities.mockResolvedValue(response());
  api.getIdentityMessages.mockResolvedValue([message()]);
});

describe('IdentitiesView', () => {
  it('shows received messages and marks unread ones read', async () => {
    api.getIdentityMessages.mockResolvedValueOnce([message({ read: false })]);
    render(<IdentitiesView contacts={[]} />);
    expect(await screen.findByText('hello there')).toBeInTheDocument();
    expect(screen.getByText('Ann')).toBeInTheDocument();
    expect(screen.getByText('Acknowledged')).toBeInTheDocument();
    await waitFor(() => expect(api.markIdentityRead).toHaveBeenCalledWith(KEY, 7));
    expect(api.markIdentityRead).toHaveBeenCalledTimes(1);
  });

  it('refetches when a message arrives', async () => {
    render(<IdentitiesView contacts={[]} />);
    await screen.findByText('hello there');
    api.getIdentityMessages.mockResolvedValue([message({ id: 8, text: 'second' }), message()]);
    act(() => notifyIdentitiesChanged());
    expect(await screen.findByText('second')).toBeInTheDocument();
  });

  it('says when the radio firmware cannot acknowledge', async () => {
    api.getIdentities.mockResolvedValue(response({ raw_packet_unsupported: true }));
    render(<IdentitiesView contacts={[]} />);
    expect(await screen.findByRole('alert')).toHaveTextContent('v1.16.0');
  });

  it('adds an identity with a generated key', async () => {
    api.getIdentities.mockResolvedValue(response({ identities: [] }));
    api.createIdentity.mockResolvedValue(identity());
    render(<IdentitiesView contacts={[]} />);
    await screen.findByText(/No extra identities/);
    await userEvent.click(screen.getByRole('button', { name: 'Add' }));
    const dialog = await screen.findByRole('dialog');
    await userEvent.type(within(dialog).getByLabelText('Name'), 'Second');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Add' }));
    await waitFor(() =>
      expect(api.createIdentity).toHaveBeenCalledWith('Second', undefined, false)
    );
  });

  it('listen only pauses adverts and keeps showing messages', async () => {
    render(<IdentitiesView contacts={[]} />);
    const toggle = await screen.findByRole('switch', { name: 'Listen only for Second' });
    api.getIdentities.mockResolvedValue(
      response({ identities: [identity({ listen_only: true })] })
    );
    api.getIdentityMessages.mockResolvedValue([message({ ack_state: 'listen_only' })]);
    await userEvent.click(toggle);
    expect(api.updateIdentity).toHaveBeenCalledWith(KEY, { listen_only: true });
    expect(await screen.findByText(/left for your other node/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Advertise to mesh' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Advertise nearby' })).toBeDisabled();
  });

  it('deletes only after confirmation', async () => {
    render(<IdentitiesView contacts={[]} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Delete' }));
    expect(api.deleteIdentity).not.toHaveBeenCalled();
    await userEvent.click(await screen.findByRole('button', { name: 'Delete identity' }));
    await waitFor(() => expect(api.deleteIdentity).toHaveBeenCalledWith(KEY));
  });
});

it('the unread badge totals every identity and survives a failed refresh', async () => {
  function Badge() {
    return <span data-testid="badge">{useIdentityUnreadCount()}</span>;
  }
  api.getIdentities.mockResolvedValue(
    response({ identities: [identity(), identity({ public_key: 'ef', unread_count: 2 })] })
  );
  render(<Badge />);
  await waitFor(() => expect(screen.getByTestId('badge')).toHaveTextContent('3'));
  api.getIdentities.mockRejectedValue(new Error('offline'));
  await act(async () => notifyIdentitiesChanged());
  expect(screen.getByTestId('badge')).toHaveTextContent('3');
});
