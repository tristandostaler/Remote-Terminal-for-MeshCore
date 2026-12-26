import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  type Dispatch,
  type MutableRefObject,
  type SetStateAction,
} from 'react';
import { api } from '../api';
import type { UseWebSocketOptions } from '../useWebSocket';
import type { MessageStatusPayload } from '../wsEvents';
import type { MessageSendStatusUpdate } from './useConversationMessages';
import { toast } from '../components/ui/sonner';
import { getStateKey } from '../utils/conversationState';
import { mergeContactIntoList } from '../utils/contactMerge';
import { getContactDisplayName } from '../utils/pubkey';
import { clearRawPackets, MAX_RAW_PACKETS, recordRawPacket } from '../stores/rawPacketStore';
import { emitStatusDotPulse } from '../utils/statusDotPulse';
import type {
  Channel,
  Contact,
  Conversation,
  DecryptSweepProgress,
  HealthStatus,
  Message,
  MessagePath,
  RawPacket,
} from '../types';

interface UseRealtimeAppStateArgs {
  prevHealthRef: MutableRefObject<HealthStatus | null>;
  setHealth: Dispatch<SetStateAction<HealthStatus | null>>;
  fetchConfig: () => void | Promise<void>;
  /** Refetch app settings (favorites, mutes, blocks...) after an outside change. */
  fetchAppSettings?: () => void | Promise<void>;
  reconcileOnReconnect: () => void;
  refreshUnreads: () => Promise<void>;
  setChannels: Dispatch<SetStateAction<Channel[]>>;
  fetchAllContacts: () => Promise<Contact[]>;
  setContacts: Dispatch<SetStateAction<Contact[]>>;
  blockedKeysRef: MutableRefObject<string[]>;
  blockedNamesRef: MutableRefObject<string[]>;
  channelsRef: MutableRefObject<Channel[]>;
  activeConversationRef: MutableRefObject<Conversation | null>;
  observeMessage: (msg: Message) => { added: boolean; activeConversation: boolean };
  recordMessageEvent: (args: {
    msg: Message;
    activeConversation: boolean;
    isNewMessage: boolean;
    hasMention?: boolean;
  }) => void;
  renameConversationState: (oldStateKey: string, newStateKey: string) => void;
  removeConversationState: (stateKey: string) => void;
  checkMention: (text: string) => boolean;
  pendingDeleteFallbackRef: MutableRefObject<boolean>;
  setActiveConversation: (conv: Conversation | null) => void;
  renameConversationMessages: (oldId: string, newId: string) => void;
  removeConversationMessages: (conversationId: string) => void;
  receiveMessageAck: (
    messageId: number,
    ackCount: number,
    paths?: MessagePath[],
    packetId?: number | null
  ) => void;
  receiveMessageStatus: (messageId: number, status: MessageSendStatusUpdate) => void;
  receiveMessageDeleted: (messageId: number) => void;
  receiveMessageReactions: (messageId: number, reactions: Record<string, number>) => void;
  notifyIncomingMessage?: (msg: Message) => void;
  /** Buffer cap override. Defaults to the store's own cap; tests use it to force eviction. */
  maxRawPackets?: number;
}

function isMessageBlocked(msg: Message, blockedKeys: string[], blockedNames: string[]): boolean {
  if (msg.outgoing) {
    return false;
  }

  if (blockedKeys.length > 0) {
    if (msg.type === 'PRIV' && blockedKeys.includes(msg.conversation_key.toLowerCase())) {
      return true;
    }
    if (
      msg.type === 'CHAN' &&
      msg.sender_key &&
      blockedKeys.includes(msg.sender_key.toLowerCase())
    ) {
      return true;
    }
  }

  return blockedNames.length > 0 && !!msg.sender_name && blockedNames.includes(msg.sender_name);
}

export function useRealtimeAppState({
  prevHealthRef,
  setHealth,
  fetchConfig,
  fetchAppSettings,
  reconcileOnReconnect,
  refreshUnreads,
  setChannels,
  fetchAllContacts,
  setContacts,
  blockedKeysRef,
  blockedNamesRef,
  channelsRef,
  activeConversationRef,
  observeMessage,
  recordMessageEvent,
  renameConversationState,
  removeConversationState,
  checkMention,
  pendingDeleteFallbackRef,
  setActiveConversation,
  renameConversationMessages,
  removeConversationMessages,
  receiveMessageAck,
  receiveMessageStatus,
  receiveMessageDeleted,
  receiveMessageReactions,
  notifyIncomingMessage,
  maxRawPackets = MAX_RAW_PACKETS,
}: UseRealtimeAppStateArgs): UseWebSocketOptions {
  const mergeChannelIntoList = useCallback(
    (updated: Channel) => {
      setChannels((prev) => {
        const existingIndex = prev.findIndex((channel) => channel.key === updated.key);
        if (existingIndex === -1) {
          return [...prev, updated].sort((a, b) => a.name.localeCompare(b.name));
        }
        const next = [...prev];
        next[existingIndex] = updated;
        return next;
      });
    },
    [setChannels]
  );

  // The assistant changed something (mark all read, favorite, mute, settings,
  // a deleted message...) through endpoints that broadcast nothing. Refetch
  // what the UI shows. A turn often runs several such tools back to back, so
  // wait for a quiet moment and refetch once.
  const dataChangedTimerRef = useRef<number | null>(null);
  const refreshAfterExternalChange = useCallback(() => {
    if (dataChangedTimerRef.current !== null) {
      window.clearTimeout(dataChangedTimerRef.current);
    }
    dataChangedTimerRef.current = window.setTimeout(() => {
      dataChangedTimerRef.current = null;
      void refreshUnreads();
      reconcileOnReconnect();
      api.getChannels().then(setChannels).catch(console.error);
      fetchAllContacts()
        .then((data) => setContacts(data))
        .catch(console.error);
      void Promise.resolve(fetchAppSettings?.()).catch(console.error);
      void Promise.resolve(fetchConfig()).catch(console.error);
    }, 400);
  }, [
    fetchAllContacts,
    fetchAppSettings,
    fetchConfig,
    reconcileOnReconnect,
    refreshUnreads,
    setChannels,
    setContacts,
  ]);
  useEffect(
    () => () => {
      if (dataChangedTimerRef.current !== null) {
        window.clearTimeout(dataChangedTimerRef.current);
      }
    },
    []
  );

  return useMemo(
    () => ({
      onHealth: (data: HealthStatus) => {
        const prev = prevHealthRef.current;
        prevHealthRef.current = data;
        setHealth(data);
        const nextRadioState =
          data.radio_state ??
          (data.radio_initializing
            ? 'initializing'
            : data.radio_connected
              ? 'connected'
              : 'disconnected');
        const initializationCompleted =
          prev !== null &&
          prev.radio_connected &&
          prev.radio_initializing &&
          data.radio_connected &&
          !data.radio_initializing;

        if (prev !== null && prev.radio_connected !== data.radio_connected) {
          if (data.radio_connected) {
            toast.success('Radio connected', {
              description: data.connection_info
                ? `Connected via ${data.connection_info}`
                : undefined,
            });
            fetchConfig();
          } else {
            if (nextRadioState === 'paused') {
              toast.success('Radio connection paused');
            } else {
              toast.error('Radio disconnected', {
                description: 'Check radio connection and power',
              });
            }
          }
        }

        if (initializationCompleted) {
          fetchConfig();
        }
      },
      onDecryptProgress: (progress: DecryptSweepProgress) => {
        // The recovered messages already arrived as `message` events, which
        // bumped the unread counters locally. A finished sweep is the cheap
        // moment to reconcile those against the server's own count, which also
        // knows about conversations this client never had open.
        if (progress.status === 'complete' && progress.decrypted > 0) {
          refreshUnreads();
        }
      },
      onError: (error: { message: string; details?: string }) => {
        toast.error(error.message, {
          description: error.details,
        });
      },
      onSuccess: (success: { message: string; details?: string }) => {
        toast.success(success.message, {
          description: success.details,
        });
      },
      onReconnect: () => {
        clearRawPackets();
        reconcileOnReconnect();
        refreshUnreads();
        api.getChannels().then(setChannels).catch(console.error);
        fetchAllContacts()
          .then((data) => setContacts(data))
          .catch(console.error);
      },
      onMessage: (msg: Message) => {
        if (isMessageBlocked(msg, blockedKeysRef.current, blockedNamesRef.current)) {
          return;
        }

        const isMutedChannel =
          msg.type === 'CHAN' &&
          !!msg.conversation_key &&
          channelsRef.current.some((c) => c.key === msg.conversation_key && c.muted);

        const { added: isNewMessage, activeConversation: isForActiveConversation } =
          observeMessage(msg);

        if (!isMutedChannel) {
          recordMessageEvent({
            msg,
            activeConversation: isForActiveConversation,
            isNewMessage,
            hasMention: checkMention(msg.text),
          });
        }

        if (!msg.outgoing && isNewMessage && !isMutedChannel) {
          notifyIncomingMessage?.(msg);
        }
      },
      onContact: (contact: Contact) => {
        setContacts((prev) => mergeContactIntoList(prev, contact));
      },
      onContactResolved: (previousPublicKey: string, contact: Contact) => {
        setContacts((prev) =>
          mergeContactIntoList(
            prev.filter((candidate) => candidate.public_key !== previousPublicKey),
            contact
          )
        );
        renameConversationMessages(previousPublicKey, contact.public_key);
        renameConversationState(
          getStateKey('contact', previousPublicKey),
          getStateKey('contact', contact.public_key)
        );

        const active = activeConversationRef.current;
        if (active?.type === 'contact' && active.id === previousPublicKey) {
          setActiveConversation({
            type: 'contact',
            id: contact.public_key,
            name: getContactDisplayName(contact.name, contact.public_key, contact.last_advert),
          });
        }
      },
      onChannel: (channel: Channel) => {
        mergeChannelIntoList(channel);
      },
      onContactDeleted: (publicKey: string) => {
        setContacts((prev) => prev.filter((c) => c.public_key !== publicKey));
        removeConversationMessages(publicKey);
        removeConversationState(getStateKey('contact', publicKey));
        const active = activeConversationRef.current;
        if (active?.type === 'contact' && active.id === publicKey) {
          pendingDeleteFallbackRef.current = true;
          setActiveConversation(null);
        }
      },
      onChannelDeleted: (key: string) => {
        setChannels((prev) => prev.filter((c) => c.key !== key));
        removeConversationMessages(key);
        removeConversationState(getStateKey('channel', key));
        const active = activeConversationRef.current;
        if (active?.type === 'channel' && active.id === key) {
          pendingDeleteFallbackRef.current = true;
          setActiveConversation(null);
        }
      },
      onRawPacket: (packet: RawPacket) => {
        emitStatusDotPulse(packet.payload_type);
        recordRawPacket(packet, maxRawPackets);
      },
      onMessageAcked: (
        messageId: number,
        ackCount: number,
        paths?: MessagePath[],
        packetId?: number | null
      ) => {
        receiveMessageAck(messageId, ackCount, paths, packetId);
      },
      onMessageStatus: (payload: MessageStatusPayload) => {
        receiveMessageStatus(payload.message_id, {
          send_state: payload.send_state,
          send_attempts: payload.send_attempts,
          send_max_attempts: payload.send_max_attempts,
        });
      },
      onMessageDeleted: (messageId: number) => {
        receiveMessageDeleted(messageId);
      },
      onMessageReaction: (payload) => {
        receiveMessageReactions(payload.message_id, payload.reactions);
      },
      onIdentityMessage: (message) => {
        toast.info(
          `Message for another identity from ${message.sender_name || message.contact_key.slice(0, 12)}`,
          { description: message.text }
        );
      },
      onDataChanged: () => {
        refreshAfterExternalChange();
      },
    }),
    [
      refreshAfterExternalChange,
      activeConversationRef,
      blockedKeysRef,
      blockedNamesRef,
      checkMention,
      fetchAllContacts,
      fetchConfig,
      removeConversationState,
      renameConversationState,
      renameConversationMessages,
      maxRawPackets,
      mergeChannelIntoList,
      pendingDeleteFallbackRef,
      prevHealthRef,
      recordMessageEvent,
      receiveMessageAck,
      receiveMessageStatus,
      receiveMessageDeleted,
      receiveMessageReactions,
      observeMessage,
      refreshUnreads,
      reconcileOnReconnect,
      removeConversationMessages,
      setActiveConversation,
      setChannels,
      setContacts,
      setHealth,
      notifyIncomingMessage,
    ]
  );
}
