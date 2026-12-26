import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { IdentitiesView } from '../components/IdentitiesView';
import { clearDecryptProgress, recordDecryptProgress } from '../stores/decryptProgressStore';
import { notifyIdentitiesChanged, useIdentityUnreadCount } from '../stores/identityStore';
import type { Contact, IdentitiesResponse, Identity, IdentityMessage } from '../types';

const api = vi.hoisted(() => ({
  getIdentities: vi.fn(),
  getIdentityMessages: vi.fn(),
  markIdentityRead: vi.fn(),
  createIdentity: vi.fn(),
  deleteIdentity: vi.fn(),
  advertiseIdentity: vi.fn(),
  updateIdentity: vi.fn(),
  sendIdentityMessage: vi.fn(),
  getDecryptStatus: vi.fn(),
  decryptHistoricalPackets: vi.fn(),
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
    outgoing: false,
    ack_state: 'sent',
    read: true,
    ...overrides,
  };
}

function contact(overrides: Partial<Contact>): Contact {
  return {
    public_key: 'cd'.repeat(32),
    name: 'Ann',
    type: 1,
    favorite: false,
    last_seen: 100,
    last_advert: 100,
    ...overrides,
  } as Contact;
}

beforeEach(() => {
  // jsdom has no layout; the contact picker scrolls its selection into view.
  Element.prototype.scrollIntoView = vi.fn();
  Object.values(api).forEach((fn) => fn.mockReset().mockResolvedValue({}));
  api.getIdentities.mockResolvedValue(response());
  api.getIdentityMessages.mockResolvedValue([message()]);
  api.getDecryptStatus.mockResolvedValue({ active: null, last: null, queued: 0 });
  clearDecryptProgress();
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

  it('retries stored packets for this identity and shows the result', async () => {
    api.decryptHistoricalPackets.mockResolvedValue({
      started: true,
      total_packets: 5,
      message: '',
    });
    render(<IdentitiesView contacts={[]} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Retry stored packets' }));
    expect(api.decryptHistoricalPackets).toHaveBeenCalledWith({
      key_type: 'identity',
      identity_public_key: KEY,
    });
    const progress = {
      job_id: 'j',
      kind: 'identity' as const,
      label: 'Second',
      status: 'running' as const,
      total: 5,
      processed: 1,
      decrypted: 0,
      target_count: 1,
      targets: [{ kind: 'identity' as const, key: KEY, name: 'Second', decrypted: 0 }],
      started_at: 1,
      finished_at: null,
      queued: 0,
    };
    act(() => recordDecryptProgress(progress));
    expect(screen.getByRole('button', { name: /sweep running/ })).toBeDisabled();
    act(() =>
      recordDecryptProgress({
        ...progress,
        status: 'complete',
        decrypted: 2,
        targets: [{ ...progress.targets[0], decrypted: 2 }],
      })
    );
    expect(screen.getByText('Recovered 2 messages here')).toBeInTheDocument();
  });

  it('marks a recovered message read although it is not listed first', async () => {
    api.getIdentityMessages.mockResolvedValueOnce([
      message(),
      message({ id: 9, text: 'old', received_at: 1000, ack_state: 'recovered', read: false }),
    ]);
    render(<IdentitiesView contacts={[]} />);
    await waitFor(() => expect(api.markIdentityRead).toHaveBeenCalledWith(KEY, 9));
    api.getIdentityMessages.mockResolvedValue([message({ ack_state: 'recovered' })]);
    act(() => notifyIdentitiesChanged());
    expect(await screen.findByText(/Recovered from a stored packet/)).toBeInTheDocument();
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

  it('replies to the sender as this identity and closes the composer', async () => {
    render(<IdentitiesView contacts={[]} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Reply' }));
    const box = screen.getByLabelText('To Ann, from Second');
    expect(box).toHaveFocus();
    expect(screen.getByRole('button', { name: 'Send' })).toBeDisabled();
    await userEvent.type(box, 'on my way{Enter}');
    expect(api.sendIdentityMessage).toHaveBeenCalledWith(KEY, 'cd'.repeat(32), 'on my way');
    await waitFor(() => expect(box).not.toBeInTheDocument());
  });

  it('counts bytes, refuses long text and keeps the draft when sending fails', async () => {
    render(<IdentitiesView contacts={[]} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Reply' }));
    const box = screen.getByLabelText('To Ann, from Second');
    await userEvent.click(box);
    await userEvent.paste('é'.repeat(78));
    expect(screen.getByText('156/155 bytes')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Send' })).toBeDisabled();
    await userEvent.type(box, '{Backspace}');
    api.sendIdentityMessage.mockRejectedValue(new Error('Radio not connected'));
    await userEvent.click(screen.getByRole('button', { name: 'Send' }));
    expect(box).toHaveValue('é'.repeat(77));
    await waitFor(() => expect(screen.getByRole('button', { name: 'Send' })).toBeEnabled());
  });

  it('shows sent messages and offers to try an unconfirmed one again', async () => {
    api.getIdentityMessages.mockResolvedValue([
      message({ id: 9, outgoing: true, text: 'lost', ack_state: 'undelivered' }),
      message({ id: 8, outgoing: true, text: 'fine', ack_state: 'delivered' }),
    ]);
    render(<IdentitiesView contacts={[]} />);
    expect(await screen.findByText('Delivered')).toBeInTheDocument();
    expect(screen.getAllByText('To Ann')).toHaveLength(2);
    expect(screen.queryByRole('button', { name: 'Reply' })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(screen.getByLabelText('To Ann, from Second')).toHaveValue('lost');
  });

  it('cannot reply while listen only', async () => {
    api.getIdentities.mockResolvedValue(
      response({ identities: [identity({ listen_only: true })] })
    );
    render(<IdentitiesView contacts={[]} />);
    expect(await screen.findByRole('button', { name: 'Reply' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'New message' })).toBeDisabled();
  });

  it('starts a conversation with a contact picked by name', async () => {
    const people = [
      contact({}),
      contact({ public_key: '11'.repeat(32), name: 'Bob', last_seen: 5 }),
      contact({ public_key: '22'.repeat(32), name: 'Zoe', favorite: true, last_seen: 1 }),
      contact({ public_key: '33'.repeat(32), name: 'Hill repeater', type: 2 }),
      contact({ public_key: '44'.repeat(32), name: 'Room', type: 3 }),
      contact({ public_key: '55'.repeat(6), name: 'Prefix only' }),
      contact({ public_key: KEY, name: 'Second' }),
    ];
    render(<IdentitiesView contacts={people} />);
    await screen.findByText('hello there');
    await userEvent.click(screen.getByRole('button', { name: 'New message' }));
    const names = screen.getAllByRole('option').map((o) => o.textContent);
    expect(names).toEqual(['Zoe222222222222', 'Anncdcdcdcdcdcd', 'Bob111111111111']);

    await userEvent.type(screen.getByLabelText('Search contacts'), 'bo');
    await userEvent.click(screen.getByRole('option', { name: /Bob/ }));
    const box = await screen.findByLabelText('To Bob, from Second');
    await waitFor(() => expect(box).toHaveFocus());
    expect(screen.getByText(/Bob has not written to Second/)).toBeInTheDocument();
    await userEvent.type(box, 'hello{Enter}');
    expect(api.sendIdentityMessage).toHaveBeenCalledWith(KEY, '11'.repeat(32), 'hello');
  });

  it('does not warn about someone who already wrote', async () => {
    render(<IdentitiesView contacts={[contact({})]} />);
    await screen.findByText('hello there');
    await userEvent.click(screen.getByRole('button', { name: 'New message' }));
    await userEvent.type(screen.getByLabelText('Search contacts'), 'CDCD{Enter}');
    expect(await screen.findByLabelText('To Ann, from Second')).toBeInTheDocument();
    expect(screen.queryByText(/has not written/)).not.toBeInTheDocument();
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
