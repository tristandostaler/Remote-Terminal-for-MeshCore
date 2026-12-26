/**
 * Extra identities: direct messages received for keys other than the radio's own.
 *
 * Receive-only for now. The server decrypts, stores and acknowledges; replies
 * would have to be built and retried by the server too, and must never go out as
 * the radio's own identity, so there is deliberately no composer here.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import { AlertTriangle, Copy, Plus, Trash2 } from 'lucide-react';

import { api } from '../api';
import { notifyIdentitiesChanged, subscribeIdentities } from '../stores/identityStore';
import type { Contact, IdentitiesResponse, Identity, IdentityMessage } from '../types';
import { cn } from '@/lib/utils';
import { getContactDisplayName } from '../utils/pubkey';
import { formatDateTime } from './nodeStats/nodeStatsShared';
import { Button } from './ui/button';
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

const ACK_LABELS: Record<IdentityMessage['ack_state'], string> = {
  pending: 'Acknowledging…',
  sent: 'Acknowledged',
  failed: 'Not acknowledged: the sender may see it as undelivered',
  unsupported: 'Not acknowledged: radio firmware too old',
  listen_only: 'Listen only: left for your other node to acknowledge',
};

function errorText(err: unknown): string {
  return err instanceof Error ? err.message : 'Something went wrong';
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

function IdentityPanel({
  identity,
  keyExportEnabled,
  contacts,
  onDeleted,
}: {
  identity: Identity;
  keyExportEnabled: boolean;
  contacts: Contact[];
  onDeleted: () => void;
}) {
  const key = identity.public_key;
  const [messages, setMessages] = useState<IdentityMessage[] | null>(null);
  const [hasOlder, setHasOlder] = useState(false);
  const [busy, setBusy] = useState(false);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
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
          await api.markIdentityRead(key, next[0].id);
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
    }, 'Could not load older messages');

  const copy = async (text: string, what: string) => {
    try {
      await navigator.clipboard.writeText(text);
      toast.success(`${what} copied`);
    } catch {
      toast.error('Could not copy to the clipboard');
    }
  };

  const byKey = new Map(contacts.map((c) => [c.public_key.toLowerCase(), c]));
  const senderName = (message: IdentityMessage) => {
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
                ? 'Messages still arrive here. Acknowledgements and adverts are paused, so your other node with this key answers.'
                : 'Turn on when another node with this key is in range, so only that one acknowledges and advertises.'}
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
          <Button size="sm" variant="outline" onClick={() => setConfirmingDelete(true)}>
            <Trash2 className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
            Delete
          </Button>
        </div>
        <p className="text-xs text-muted-foreground">
          {identity.last_advert_at
            ? `Last advert ${formatDateTime(identity.last_advert_at)}. `
            : 'Never advertised. '}
          People need this identity as a contact, from an advert or its public key, before they can
          write to it, and this server needs to have heard their advert to read what they send.
        </p>
      </section>

      <section aria-label={`Messages for ${identity.name}`}>
        {messages === null ? (
          <p className="py-8 text-center text-muted-foreground">Loading…</p>
        ) : messages.length === 0 ? (
          <p className="py-8 text-center text-muted-foreground">No messages yet.</p>
        ) : (
          <ul className="space-y-2">
            {messages.map((message) => (
              <li key={message.id} className="rounded-lg border border-border px-4 py-3">
                <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                  <span className="font-semibold">{senderName(message)}</span>
                  <span className="text-xs text-muted-foreground">
                    {formatDateTime(message.received_at)}
                  </span>
                </div>
                <p className="mt-1 whitespace-pre-wrap break-words text-sm">{message.text}</p>
                <p
                  className={cn(
                    'mt-1 text-xs text-muted-foreground',
                    (message.ack_state === 'failed' || message.ack_state === 'unsupported') &&
                      'text-warning'
                  )}
                >
                  {ACK_LABELS[message.ack_state]}
                </p>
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
            Receive direct messages for more than one identity on this radio. Replying from them is
            not available yet.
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
                This radio's firmware can receive for extra identities but not acknowledge or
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
