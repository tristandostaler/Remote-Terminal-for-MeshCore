/**
 * Change signal for extra identities (DMs received for a key other than the
 * radio's). They never enter App's message state, so the inbox page and the
 * sidebar badge listen here and refetch.
 */
import { useEffect, useState } from 'react';

import { api } from '../api';

const listeners = new Set<() => void>();

export function notifyIdentitiesChanged(): void {
  listeners.forEach((listener) => listener());
}

export function subscribeIdentities(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Unread messages across all extra identities. */
export function useIdentityUnreadCount(): number {
  const [count, setCount] = useState(0);
  useEffect(() => {
    let current = true;
    const refresh = async () => {
      try {
        const { identities } = await api.getIdentities();
        if (current) setCount(identities.reduce((total, i) => total + i.unread_count, 0));
      } catch {
        // Only a badge: keep the last count and catch up on the next change.
      }
    };
    void refresh();
    const unsubscribe = subscribeIdentities(() => void refresh());
    return () => {
      current = false;
      unsubscribe();
    };
  }, []);
  return count;
}
