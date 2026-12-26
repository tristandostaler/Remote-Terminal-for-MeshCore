/**
 * Extra identities: direct messages to and from keys other than the radio's own.
 *
 * The server does the radio's work for these keys: it decrypts, acknowledges,
 * sends and retries. The composer here is separate from the one in conversations
 * on purpose, because that one always sends as the radio's own identity.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import { AlertTriangle, Copy, KeyRound, PenLine, Plus, Reply, Star, Trash2 } from 'lucide-react';

import { api } from '../api';
import {
  primeDecryptStatus,
  selectSweepForKey,
  useDecryptStatus,
} from '../stores/decryptProgressStore';
import { notifyIdentitiesChanged, subscribeIdentities } from '../stores/identityStore';
import type { Contact, IdentitiesResponse, Identity, IdentityMessage } from '../types';
import { CONTACT_TYPE_REPEATER, CONTACT_TYPE_ROOM, CONTACT_TYPE_SENSOR } from '../types';
import { cn } from '@/lib/utils';
import { getContactDisplayName } from '../utils/pubkey';
import { DecryptProgressPanel } from './DecryptProgressPanel';
import { formatDateTime } from './nodeStats/nodeStatsShared';
import { Button } from './ui/button';
import { Command, CommandEmpty, CommandInput, CommandItem, CommandList } from './ui/command';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from './ui/dialog';
import { Input } from './ui/input';
import { Label } from './ui/label';
import { toast } from './ui/sonner';
import { Switch } from './ui/switch';

const PAGE_SIZE = 100;

// Same limit as the server: what fits in one packet handed to the radio.
const MAX_TEXT_BYTES = 155;

const REPLY_INPUT_ID = 'identity-reply';
const MAX_RECIPIENTS_SHOWN = 50;
const NOT_PEOPLE = [CONTACT_TYPE_REPEATER, CONTACT_TYPE_ROOM, CONTACT_TYPE_SENSOR];

const ACK_LABELS: Partial<Record<IdentityMessage['ack_state'], string>> = {
  pending: 'Acknowledging…',
  sent: 'Acknowledged',
  failed: 'Not acknowledged: the sender may see it as undelivered',
  unsupported: 'Not acknowledged: radio firmware too old',
  recovered: 'Recovered from a stored packet, not acknowledged',
  listen_only: 'Listen only: left for your other node to acknowledge',
};

const SEND_LABELS: Partial<Record<IdentityMessage['ack_state'], string>> = {
  pending: 'Sending…',
  waiting: 'Sent, waiting for confirmation…',
  delivered: 'Delivered',
  undelivered: 'No confirmation: it may not have arrived',
  failed: 'Not sent',
  unsupported: 'Not sent: radio firmware too old',
};

const PROBLEM_STATES: IdentityMessage['ack_state'][] = ['failed', 'unsupported', 'undelivered'];

function errorText(err: unknown): string {
  return err instanceof Error ? err.message : 'Something went wrong';
}

/** Not simply the first: a recovered message has a new id but sits at its old time. */
function newestId(messages: IdentityMessage[]): number {
  return Math.max(...messages.map((message) => message.id));
}

function AddIdentityDialog({
  open,
  onClose,
  onAdded,
}: {
  open: boolean;
  onClose: () => void;
  onAdded: (identity: Identity) => void;
}) {
  const [name, setName] = useState('');
  const [privateKey, setPrivateKey] = useState('');
  const [listenOnly, setListenOnly] = useState(false);
  const [saving, setSaving] = useState(false);

  const close = () => {
    setName('');
    setPrivateKey('');
    setListenOnly(false);
    onClose();
  };

  const save = async () => {
    setSaving(true);
    try {
      const identity = await api.createIdentity(name, privateKey.trim() || undefined, listenOnly);
      onAdded(identity);
      close();
    } catch (err) {
      toast.error('Could not add the identity', { description: errorText(err) });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={(next) => !next && close()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Add an identity</DialogTitle>
          <DialogDescription>
            Leave the key empty to create a new one. The private key is stored in this server's
            database.
          </DialogDescription>
        </DialogHeader>
        <form
          id="add-identity"
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            void save();
          }}
        >
          <div className="space-y-1.5">
            <Label htmlFor="identity-name">Name</Label>
            <Input
              id="identity-name"
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="Shown to others in its adverts"
              autoComplete="off"
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="identity-key">Existing private key (optional)</Label>
            <Input
              id="identity-key"
              type="password"
              value={privateKey}
              onChange={(event) => setPrivateKey(event.target.value)}
              placeholder="128 hexadecimal characters"
              autoComplete="off"
              className="font-mono"
            />
          </div>
          <div className="flex items-start justify-between gap-4">
            <div>
              <Label htmlFor="identity-listen-only">Listen only</Label>
              <p className="mt-1 text-xs text-muted-foreground">
                Turn this on while another node using the same key is switched on, or both would
                answer. You can change it at any time.
              </p>
            </div>
            <Switch
              id="identity-listen-only"
              checked={listenOnly}
              onCheckedChange={setListenOnly}
            />
          </div>
        </form>
        <DialogFooter>
          <Button variant="outline" onClick={close}>
            Cancel
          </Button>
          <Button type="submit" form="add-identity" disabled={saving || !name.trim()}>
            Add
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

interface ReplyTarget {
  contactKey: string;
  name: string;
  text: string;
}

/** Pick whom to write to: people this server has a full key for, favorites and recent first. */
function RecipientPicker({
  open,
  contacts,
  ownKeys,
  onClose,
  onPick,
}: {
  open: boolean;
  contacts: Contact[];
  ownKeys: string[];
  onClose: () => void;
  onPick: (target: ReplyTarget) => void;
}) {
  const [query, setQuery] = useState('');
  const close = () => {
    setQuery('');
    onClose();
  };

  const wanted = query.trim().toLowerCase();
  const matches = contacts
    .filter((c) => c.public_key.length === 64 && !NOT_PEOPLE.includes(c.type))
    .filter((c) => !ownKeys.includes(c.public_key.toLowerCase()))
    .map((contact) => ({
      contact,
      name: getContactDisplayName(contact.name, contact.public_key, contact.last_advert),
    }))
    .filter(
      ({ contact, name }) =>
        name.toLowerCase().includes(wanted) || contact.public_key.toLowerCase().startsWith(wanted)
    )
    .sort(
      (a, b) =>
        Number(b.contact.favorite) - Number(a.contact.favorite) ||
        (b.contact.last_seen ?? 0) - (a.contact.last_seen ?? 0)
    );

  return (
    <Dialog open={open} onOpenChange={(next) => !next && close()}>
      <DialogContent
        className="overflow-hidden p-0"
        // The dialog holds focus until it is gone, so the composer cannot take it itself.
        onCloseAutoFocus={(event) => {
          const input = document.getElementById(REPLY_INPUT_ID);
          if (!input) return;
          event.preventDefault();
          input.focus();
        }}
      >
        <DialogHeader className="px-4 pt-4">
          <DialogTitle>New message</DialogTitle>
          <DialogDescription>Choose who to write to.</DialogDescription>
        </DialogHeader>
        <Command shouldFilter={false}>
          <CommandInput
            value={query}
            onValueChange={setQuery}
            placeholder="Name or public key"
            aria-label="Search contacts"
          />
          <CommandList>
            <CommandEmpty>
              Nobody found. Add them first with Add Channel/Contact, or wait for their advert.
            </CommandEmpty>
            {matches.slice(0, MAX_RECIPIENTS_SHOWN).map(({ contact, name }) => (
              <CommandItem
                key={contact.public_key}
                value={contact.public_key}
                onSelect={() => {
                  onPick({ contactKey: contact.public_key.toLowerCase(), name, text: '' });
                  close();
                }}
              >
                <span className="min-w-0 truncate">{name}</span>
                {contact.favorite && (
                  <Star className="h-3 w-3 text-favorite" aria-label="Favorite" />
                )}
                <span className="ml-auto font-mono text-xs text-muted-foreground">
                  {contact.public_key.slice(0, 12)}
                </span>
              </CommandItem>
            ))}
          </CommandList>
          {matches.length > MAX_RECIPIENTS_SHOWN && (
            <p className="border-t border-border px-4 py-2 text-xs text-muted-foreground">
              Showing {MAX_RECIPIENTS_SHOWN} of {matches.length}. Type to narrow it down.
            </p>
          )}
        </Command>
      </DialogContent>
    </Dialog>
  );
}

function ReplyComposer({
  identity,
  target,
  neverWrote,
  onClose,
}: {
  identity: Identity;
  target: ReplyTarget;
  neverWrote: boolean;
  onClose: () => void;
}) {
  const [text, setText] = useState(target.text);
  const [sending, setSending] = useState(false);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const bytes = new TextEncoder().encode(text.trim()).length;
  const blocked = identity.listen_only || !identity.enabled;
  const canSend = bytes > 0 && bytes <= MAX_TEXT_BYTES && !sending && !blocked;

  // Reply is often pressed far down the list; focusing also scrolls here.
  useEffect(() => inputRef.current?.focus(), []);

  const send = async () => {
    if (!canSend) return;
    setSending(true);
    try {
      await api.sendIdentityMessage(identity.public_key, target.contactKey, text.trim());
      notifyIdentitiesChanged();
      onClose();
    } catch (err) {
      toast.error('Message not sent', { description: errorText(err) });
      setSending(false);
    }
  };

  return (
    <form
      className="space-y-2 rounded-lg border border-primary/50 p-4"
      onSubmit={(event) => {
        event.preventDefault();
        void send();
      }}
    >
      <Label htmlFor={REPLY_INPUT_ID}>
        To {target.name}, from {identity.name}
      </Label>
      <textarea
        id={REPLY_INPUT_ID}
        ref={inputRef}
        value={text}
        rows={3}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
            event.preventDefault();
            void send();
          }
        }}
        className="w-full resize-y rounded-md border border-input bg-background px-3 py-2 text-base focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring sm:text-sm"
      />
      {neverWrote && (
        <p className="text-xs text-muted-foreground">
          {target.name} has not written to {identity.name} here. Their app only accepts messages
          from its own contacts, so they need this identity's advert or public key first.
        </p>
      )}
      <div className="flex items-center justify-between gap-3">
        <span
          className={cn(
            'text-xs text-muted-foreground',
            bytes > MAX_TEXT_BYTES && 'text-destructive'
          )}
        >
          {blocked ? 'Paused for this identity' : `${bytes}/${MAX_TEXT_BYTES} bytes`}
        </span>
        <div className="flex gap-2">
          <Button type="button" size="sm" variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" size="sm" disabled={!canSend}>
            Send
          </Button>
        </div>
      </div>
    </form>
  );
}

function IdentityPanel({
  identity,
  keyExportEnabled,
  contacts,
  ownKeys,
  onDeleted,
}: {
  identity: Identity;
  keyExportEnabled: boolean;
  contacts: Contact[];
  /** Every identity on this radio: they cannot hear each other. */
  ownKeys: string[];
  onDeleted: () => void;
}) {
  const key = identity.public_key;
  const [messages, setMessages] = useState<IdentityMessage[] | null>(null);
  const [hasOlder, setHasOlder] = useState(false);
  const [busy, setBusy] = useState(false);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [reply, setReply] = useState<ReplyTarget | null>(null);
  const [picking, setPicking] = useState(false);
  const sweepStatus = useDecryptStatus();
  const sweep = selectSweepForKey(sweepStatus, key, 'identity');
  // How many to refetch, so an update does not fold away older pages.
  const shownRef = useRef(PAGE_SIZE);

  useEffect(() => {
    let current = true;
    const load = async () => {
      try {
        const limit = Math.min(shownRef.current, 500);
        const next = await api.getIdentityMessages(key, { limit });
        if (!current) return;
        setMessages(next);
        setHasOlder(next.length === limit);
        if (next.some((message) => !message.read)) {
          await api.markIdentityRead(key, newestId(next));
          notifyIdentitiesChanged();
        }
      } catch (err) {
        if (current) toast.error('Could not load messages', { description: errorText(err) });
      }
    };
    void load();
    const unsubscribe = subscribeIdentities(() => void load());
    return () => {
      current = false;
      unsubscribe();
    };
  }, [key]);

  // A sweep may already be running, started before this page was opened.
  useEffect(() => {
    let current = true;
    api.getDecryptStatus().then(
      (status) => current && primeDecryptStatus(status),
      (err) => console.error('Failed to fetch decrypt sweep status:', err)
    );
    return () => {
      current = false;
    };
  }, []);

  const run = async (action: () => Promise<unknown>, failure: string, success?: string) => {
    setBusy(true);
    try {
      await action();
      if (success) toast.success(success);
      notifyIdentitiesChanged();
    } catch (err) {
      toast.error(failure, { description: errorText(err) });
    } finally {
      setBusy(false);
    }
  };

  const loadOlder = () =>
    run(async () => {
      const last = messages?.[messages.length - 1];
      if (!last) return;
      const older = await api.getIdentityMessages(key, { limit: PAGE_SIZE, beforeId: last.id });
      shownRef.current += older.length;
      setMessages((prev) => [...(prev ?? []), ...older]);
      setHasOlder(older.length === PAGE_SIZE);
      if (older.some((message) => !message.read)) {
        await api.markIdentityRead(key, newestId(older));
      }
    }, 'Could not load older messages');

  const retryStored = () =>
    run(async () => {
      const result = await api.decryptHistoricalPackets({
        key_type: 'identity',
        identity_public_key: key,
      });
      if (result.started) {
        toast.success('Retrying stored packets', { description: result.message });
      } else {
        toast.info('Nothing to retry', { description: result.message });
      }
    }, 'Could not retry stored packets');

  const copy = async (text: string, what: string) => {
    try {
      await navigator.clipboard.writeText(text);
      toast.success(`${what} copied`);
    } catch {
      toast.error('Could not copy to the clipboard');
    }
  };

  const byKey = new Map(contacts.map((c) => [c.public_key.toLowerCase(), c]));
  const contactName = (message: IdentityMessage) => {
    const contact = byKey.get(message.contact_key);
    return contact
      ? getContactDisplayName(contact.name, contact.public_key, contact.last_advert)
      : message.sender_name || message.contact_key.slice(0, 12);
  };

  return (
    <div className="space-y-4">
      <section className="space-y-3 rounded-lg border border-border p-4">
        <div className="flex items-center justify-between gap-3">
          <h3 className="min-w-0 truncate font-semibold">{identity.name}</h3>
          <label className="flex shrink-0 items-center gap-2 text-sm">
            Receive
            <Switch
              checked={identity.enabled}
              disabled={busy}
              onCheckedChange={(enabled) =>
                void run(() => api.updateIdentity(key, { enabled }), 'Could not save')
              }
              aria-label={`Receive messages for ${identity.name}`}
            />
          </label>
        </div>
        <div className="flex items-start justify-between gap-4 rounded-md bg-muted/50 px-3 py-2">
          <div>
            <p className="text-sm font-medium">Listen only</p>
            <p className="text-xs text-muted-foreground">
              {identity.listen_only
                ? 'Messages still arrive here. Acknowledgements, adverts and sending are paused, so your other node with this key answers.'
                : 'Turn on when another node with this key is in range, so only that one answers.'}
            </p>
          </div>
          <Switch
            checked={identity.listen_only}
            disabled={busy || !identity.enabled}
            onCheckedChange={(listen_only) =>
              void run(() => api.updateIdentity(key, { listen_only }), 'Could not save')
            }
            aria-label={`Listen only for ${identity.name}`}
          />
        </div>
        <button
          type="button"
          onClick={() => void copy(key, 'Public key')}
          className="flex max-w-full items-start gap-2 text-left font-mono text-xs text-muted-foreground hover:text-foreground"
          title="Copy the public key"
        >
          <span className="break-all">{key}</span>
          <Copy className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        </button>
        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            disabled={!identity.enabled || identity.listen_only}
            onClick={() => setPicking(true)}
          >
            <PenLine className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
            New message
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={busy || !identity.enabled || identity.listen_only}
            onClick={() =>
              void run(
                () => api.advertiseIdentity(key, true),
                'Advert not sent',
                'Advert sent to the whole mesh'
              )
            }
          >
            Advertise to mesh
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={busy || !identity.enabled || identity.listen_only}
            onClick={() =>
              void run(
                () => api.advertiseIdentity(key, false),
                'Advert not sent',
                'Advert sent to nearby nodes'
              )
            }
          >
            Advertise nearby
          </Button>
          {keyExportEnabled && (
            <Button
              size="sm"
              variant="outline"
              onClick={() =>
                void api.getIdentityPrivateKey(key).then(
                  (result) => copy(result.private_key, 'Private key'),
                  (err) => toast.error('Could not read the key', { description: errorText(err) })
                )
              }
            >
              Copy private key
            </Button>
          )}
          <Button
            size="sm"
            variant="outline"
            disabled={busy || sweepStatus.active !== null}
            title="Look for messages to this identity among packets heard earlier"
            onClick={() => void retryStored()}
          >
            <KeyRound className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
            {sweepStatus.active !== null ? 'Decrypt sweep running…' : 'Retry stored packets'}
          </Button>
          <Button size="sm" variant="outline" onClick={() => setConfirmingDelete(true)}>
            <Trash2 className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
            Delete
          </Button>
        </div>
        {sweep && <DecryptProgressPanel progress={sweep} compact forKey={key} />}
        <p className="text-xs text-muted-foreground">
          {identity.last_advert_at
            ? `Last advert ${formatDateTime(identity.last_advert_at)}. `
            : 'Never advertised. '}
          People need this identity as a contact, from an advert or its public key, before they can
          write to it, and this server needs to have heard their advert to read what they send.
        </p>
      </section>

      {reply && (
        <ReplyComposer
          key={`${reply.contactKey}:${reply.text}`}
          identity={identity}
          target={reply}
          neverWrote={
            messages !== null &&
            !hasOlder &&
            !messages.some((m) => !m.outgoing && m.contact_key === reply.contactKey)
          }
          onClose={() => setReply(null)}
        />
      )}

      <section aria-label={`Messages for ${identity.name}`}>
        {messages === null ? (
          <p className="py-8 text-center text-muted-foreground">Loading…</p>
        ) : messages.length === 0 ? (
          <p className="py-8 text-center text-muted-foreground">No messages yet.</p>
        ) : (
          <ul className="space-y-2">
            {messages.map((message) => (
              <li
                key={message.id}
                className={cn(
                  'rounded-lg border border-border px-4 py-3',
                  message.outgoing && 'ml-8 bg-muted/50'
                )}
              >
                <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                  <span className="font-semibold">
                    {message.outgoing ? `To ${contactName(message)}` : contactName(message)}
                  </span>
                  <span className="text-xs text-muted-foreground">
                    {formatDateTime(message.received_at)}
                  </span>
                </div>
                <p className="mt-1 whitespace-pre-wrap break-words text-sm">{message.text}</p>
                <div className="mt-1 flex items-center justify-between gap-3">
                  <p
                    className={cn(
                      'text-xs text-muted-foreground',
                      PROBLEM_STATES.includes(message.ack_state) && 'text-warning'
                    )}
                  >
                    {(message.outgoing ? SEND_LABELS : ACK_LABELS)[message.ack_state]}
                  </p>
                  {(!message.outgoing || PROBLEM_STATES.includes(message.ack_state)) && (
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={!identity.enabled || identity.listen_only}
                      onClick={() =>
                        setReply({
                          contactKey: message.contact_key,
                          name: contactName(message),
                          text: message.outgoing ? message.text : '',
                        })
                      }
                    >
                      <Reply className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                      {message.outgoing ? 'Try again' : 'Reply'}
                    </Button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
        {hasOlder && (
          <div className="mt-3 text-center">
            <Button size="sm" variant="outline" disabled={busy} onClick={() => void loadOlder()}>
              Load older
            </Button>
          </div>
        )}
      </section>

      <RecipientPicker
        open={picking}
        contacts={contacts}
        ownKeys={ownKeys}
        onClose={() => setPicking(false)}
        onPick={setReply}
      />

      <Dialog open={confirmingDelete} onOpenChange={setConfirmingDelete}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete {identity.name}?</DialogTitle>
            <DialogDescription>
              This deletes its private key and its {identity.message_count} message
              {identity.message_count === 1 ? '' : 's'}. Without a copy of the key, nobody can
              receive for this identity again.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setConfirmingDelete(false)}>
              Cancel
            </Button>
            <Button
              variant="destructive"
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  await api.deleteIdentity(key);
                  setConfirmingDelete(false);
                  onDeleted();
                }, 'Could not delete the identity')
              }
            >
              Delete identity
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

export function IdentitiesView({ contacts }: { contacts: Contact[] }) {
  const [data, setData] = useState<IdentitiesResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);

  const refresh = useCallback(async () => {
    try {
      setData(await api.getIdentities());
      setError(null);
    } catch (err) {
      setError(errorText(err));
    }
  }, []);

  useEffect(() => {
    void refresh();
    return subscribeIdentities(() => void refresh());
  }, [refresh]);

  const identities = data?.identities ?? [];
  const selected = identities.find((i) => i.public_key === selectedKey) ?? identities[0];

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex shrink-0 items-start justify-between gap-3 border-b border-border px-4 py-3">
        <div>
          <h2 className="text-base font-semibold">Identities</h2>
          <p className="mt-1 text-sm text-muted-foreground">
            Send and receive direct messages for more than one identity on this radio.
          </p>
        </div>
        <Button size="sm" onClick={() => setAdding(true)}>
          <Plus className="mr-1 h-4 w-4" aria-hidden="true" />
          Add
        </Button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto w-full max-w-[800px] space-y-4 p-4">
          {data?.raw_packet_unsupported && identities.length > 0 && (
            <div
              role="alert"
              className="flex gap-2 rounded-md border border-warning/50 bg-warning/10 p-3 text-sm"
            >
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning" aria-hidden="true" />
              <p>
                This radio's firmware can receive for extra identities but not acknowledge, send or
                advertise. Senders will see their messages as undelivered. Update it to companion
                firmware v1.16.0 or newer.
              </p>
            </div>
          )}
          {error && !data ? (
            <p className="py-8 text-center text-muted-foreground">{error}</p>
          ) : !data ? (
            <p className="py-8 text-center text-muted-foreground">Loading…</p>
          ) : !selected ? (
            <p className="py-8 text-center text-muted-foreground">
              No extra identities. The radio's own identity keeps working as usual in your
              conversations.
            </p>
          ) : (
            <>
              {identities.length > 1 && (
                <div className="flex flex-wrap gap-2" role="group" aria-label="Identity">
                  {identities.map((identity) => (
                    <Button
                      key={identity.public_key}
                      size="sm"
                      variant={identity === selected ? 'default' : 'outline'}
                      aria-pressed={identity === selected}
                      onClick={() => setSelectedKey(identity.public_key)}
                    >
                      {identity.name}
                      {identity.unread_count > 0 && ` (${identity.unread_count})`}
                    </Button>
                  ))}
                </div>
              )}
              <IdentityPanel
                key={selected.public_key}
                identity={selected}
                keyExportEnabled={data.key_export_enabled}
                contacts={contacts}
                ownKeys={identities.map((i) => i.public_key)}
                onDeleted={() => setSelectedKey(null)}
              />
            </>
          )}
        </div>
      </div>

      <AddIdentityDialog
        open={adding}
        onClose={() => setAdding(false)}
        onAdded={(identity) => {
          setSelectedKey(identity.public_key);
          notifyIdentitiesChanged();
        }}
      />
    </div>
  );
}
