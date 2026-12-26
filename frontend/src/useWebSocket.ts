import { useEffect, useRef, useCallback } from 'react';
import type {
  BotLogEntry,
  Channel,
  DecryptSweepProgress,
  HealthStatus,
  IdentityMessage,
  Contact,
  Message,
  MessagePath,
  RawPacket,
} from './types';
import { recordBotLog } from './stores/botLogStore';
import { recordDecryptProgress } from './stores/decryptProgressStore';
import { notifyIdentitiesChanged } from './stores/identityStore';
import { parseWsEvent } from './wsEvents';
import type {
  DataChangedPayload,
  IdentityMessagePayload,
  MessageDeletedPayload,
  MessageReactionPayload,
  MessageStatusPayload,
} from './wsEvents';

interface ErrorEvent {
  message: string;
  details?: string;
}

interface SuccessEvent {
  message: string;
  details?: string;
}

export interface UseWebSocketOptions {
  onHealth?: (health: HealthStatus) => void;
  onMessage?: (message: Message) => void;
  onContact?: (contact: Contact) => void;
  onContactResolved?: (previousPublicKey: string, contact: Contact) => void;
  onContactDeleted?: (publicKey: string) => void;
  onChannel?: (channel: Channel) => void;
  onChannelDeleted?: (key: string) => void;
  onRawPacket?: (packet: RawPacket) => void;
  onMessageAcked?: (
    messageId: number,
    ackCount: number,
    paths?: MessagePath[],
    packetId?: number | null
  ) => void;
  onMessageStatus?: (payload: MessageStatusPayload) => void;
  onMessageDeleted?: (messageId: number) => void;
  onMessageReaction?: (payload: MessageReactionPayload) => void;
  onDecryptProgress?: (progress: DecryptSweepProgress) => void;
  /** Server state changed in a way no specific event describes: refetch. */
  onDataChanged?: (payload: DataChangedPayload) => void;
  /** A DM for an extra identity arrived. */
  onIdentityMessage?: (message: IdentityMessage) => void;
  onError?: (error: ErrorEvent) => void;
  onSuccess?: (success: SuccessEvent) => void;
  onReconnect?: () => void;
}

export function useWebSocket(options: UseWebSocketOptions) {
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimeoutRef = useRef<number | null>(null);
  const shouldReconnectRef = useRef(true);
  const hasConnectedRef = useRef(false);

  // Store options in ref to avoid stale closures in WebSocket handlers.
  // The onmessage callback captures this ref, and we keep the ref updated
  // with the latest handlers. This way, even though the WebSocket connection
  // is only created once, it always calls the current handlers.
  const optionsRef = useRef<UseWebSocketOptions>(options);

  // Keep the ref updated with latest options
  useEffect(() => {
    optionsRef.current = options;
  }, [options]);

  // Connect function - uses ref for handlers to avoid stale closures
  // No dependencies needed since we access handlers through ref
  const connect = useCallback(() => {
    // Determine WebSocket URL based on current location
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    // Resolve relative to the page so sub-path reverse proxies work
    const base = new URL('./api/ws', window.location.href);
    const wsUrl = `${protocol}//${base.host}${base.pathname}`;

    const ws = new WebSocket(wsUrl);

    ws.onopen = () => {
      // Connection established (or re-established after disconnect)
      if (reconnectTimeoutRef.current) {
        clearTimeout(reconnectTimeoutRef.current);
        reconnectTimeoutRef.current = null;
      }
      if (hasConnectedRef.current) {
        optionsRef.current.onReconnect?.();
        notifyIdentitiesChanged();
      }
      hasConnectedRef.current = true;
    };

    ws.onclose = () => {
      // Connection lost — will auto-reconnect after delay
      wsRef.current = null;

      if (!shouldReconnectRef.current) {
        return;
      }

      // Reconnect after 3 seconds
      if (reconnectTimeoutRef.current) {
        clearTimeout(reconnectTimeoutRef.current);
      }
      reconnectTimeoutRef.current = window.setTimeout(() => {
        // Reconnect attempt after disconnect
        connect();
      }, 3000);
    };

    ws.onerror = (error) => {
      console.error('WebSocket error:', error);
    };

    ws.onmessage = (event) => {
      try {
        const msg = parseWsEvent(event.data);
        // Access handlers through ref to always use current versions
        const handlers = optionsRef.current;

        switch (msg.type) {
          case 'health':
            handlers.onHealth?.(msg.data as HealthStatus);
            break;
          case 'message':
            handlers.onMessage?.(msg.data as Message);
            break;
          case 'contact':
            handlers.onContact?.(msg.data as Contact);
            break;
          case 'contact_resolved': {
            const resolved = msg.data as {
              previous_public_key: string;
              contact: Contact;
            };
            handlers.onContactResolved?.(resolved.previous_public_key, resolved.contact);
            break;
          }
          case 'channel':
            handlers.onChannel?.(msg.data as Channel);
            break;
          case 'contact_deleted':
            handlers.onContactDeleted?.((msg.data as { public_key: string }).public_key);
            break;
          case 'channel_deleted':
            handlers.onChannelDeleted?.((msg.data as { key: string }).key);
            break;
          case 'raw_packet':
            handlers.onRawPacket?.(msg.data as RawPacket);
            break;
          case 'bot_log':
            // Routed straight to the module-level store (like raw packets):
            // only the Bots view's Logs tab subscribes.
            recordBotLog(msg.data as BotLogEntry);
            break;
          case 'decrypt_progress': {
            // Ticks several times a second during a sweep, so the panels read
            // it from the store rather than App state. The handler is for the
            // one thing the app itself cares about: a finished sweep.
            const progress = msg.data as DecryptSweepProgress;
            recordDecryptProgress(progress);
            // Recovered identity messages have no event of their own.
            if (
              (progress.status === 'complete' || progress.status === 'failed') &&
              progress.targets.some((t) => t.kind === 'identity' && t.decrypted > 0)
            ) {
              notifyIdentitiesChanged();
            }
            handlers.onDecryptProgress?.(progress);
            break;
          }
          case 'data_changed':
            handlers.onDataChanged?.(msg.data as DataChangedPayload);
            break;
          case 'identity_message': {
            const payload = msg.data as IdentityMessagePayload;
            notifyIdentitiesChanged();
            if (payload.is_new) handlers.onIdentityMessage?.(payload.message);
            break;
          }
          case 'message_acked': {
            const ackData = msg.data as {
              message_id: number;
              ack_count: number;
              paths?: MessagePath[];
              packet_id?: number | null;
            };
            handlers.onMessageAcked?.(
              ackData.message_id,
              ackData.ack_count,
              ackData.paths,
              ackData.packet_id
            );
            break;
          }
          case 'message_status':
            handlers.onMessageStatus?.(msg.data as MessageStatusPayload);
            break;
          case 'message_deleted':
            handlers.onMessageDeleted?.((msg.data as MessageDeletedPayload).message_id);
            break;
          case 'message_reaction':
            handlers.onMessageReaction?.(msg.data as MessageReactionPayload);
            break;
          case 'error':
            handlers.onError?.(msg.data as ErrorEvent);
            break;
          case 'success':
            handlers.onSuccess?.(msg.data as SuccessEvent);
            break;
          case 'pong':
            // Heartbeat response, ignore
            break;
          case 'unknown':
            console.warn('Unknown WebSocket message type:', msg.rawType);
        }
      } catch (e) {
        console.error('Failed to parse WebSocket message:', e);
      }
    };

    wsRef.current = ws;
  }, []); // No dependencies - handlers accessed through ref

  useEffect(() => {
    shouldReconnectRef.current = true;
    connect();

    // Ping every 30 seconds to keep connection alive
    const pingInterval = setInterval(() => {
      if (wsRef.current?.readyState === WebSocket.OPEN) {
        wsRef.current.send('ping');
      }
    }, 30000);

    return () => {
      shouldReconnectRef.current = false;
      clearInterval(pingInterval);
      if (reconnectTimeoutRef.current) {
        clearTimeout(reconnectTimeoutRef.current);
        reconnectTimeoutRef.current = null;
      }
      if (wsRef.current) {
        wsRef.current.close();
      }
    };
  }, [connect]);
}
