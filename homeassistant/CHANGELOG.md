# Changelog

Only what changed in each Home Assistant version. The full project history is in the
[main changelog](https://github.com/tristandostaler/Remote-Terminal-for-MeshCore/blob/main/CHANGELOG.md).

## 1.53.0

- **Recover older messages for an identity.** In **Tools → Identities**, **Retry stored packets** looks through everything your radio heard earlier for messages sent to that identity, including from before you added its key. They appear in its inbox at the time they were heard, marked as recovered. Nothing is sent to the people who wrote.
- **Settings → Database → Retry Decryption With All Keys** now tries your extra identities too, except those that are turned off.
- Only packets still stored can be recovered, and only from people in your contacts.

## 1.52.1

- **Chats opens with the tools minimized.** On phones, the list opened from **Chats** (or by swiping from the left edge) now starts with the Tools section minimized, so your conversations come first. **Tools** still opens it with the tools showing.

## 1.52.0

- **Tools in the bottom bar.** On phones, **Tools** replaces **Search**. It opens the left panel with the list of tools showing: packet feed, statistics, bots, identities and the rest. Searching messages is in that list, as **Message Search**.
- **Chats** now always returns to your last conversation, including from a tool page.

## 1.51.2

- **Suggestion lists are readable on phones.** In the Home Assistant app on Android, the list of models in **Assistant → Settings** was see-through and appeared over other text. It now opens right under its field with a solid background, and shows every model even when one is already chosen. You can still type any other model name. The contact picker in bot settings is fixed the same way.

## 1.51.1

- **Chats goes back to your conversation.** On phones, pressing **Chats** in the bottom bar from Search, Assistant, Map or Settings now returns to the conversation you had open. Press it again to open the list of channels, contacts and tools.

## 1.51.0

- **New menu at the bottom on phones.** The menu button at the top, just under Home Assistant's own, is gone. A bar along the bottom now has **Chats**, **Search**, **Assistant**, **Map** and **Settings**. **Chats** opens the list of channels, contacts and tools, and shows how many messages are unread. The bar hides while you type. Swiping from the left edge still opens the list, and nothing changes on a computer.

## 1.50.0

- **Start a conversation from an extra identity.** In **Tools → Identities**, press **New message**, pick one of your contacts by name or public key, and write. Until now you could only answer people who had written to that identity first.
- The other person's app only accepts messages from its own contacts, so send that identity's advert first (or give them its public key). The page reminds you when someone has not written to that identity yet.

## 1.49.0

- **Reply from an extra identity.** In **Tools → Identities**, press **Reply** under a message. The answer goes out as that identity, not as your radio's own, and shows whether it was delivered. When no confirmation comes back it is sent again automatically, up to 4 times in all, or fewer if your message retry setting is lower.
- Replies need companion firmware **v1.16.0 or newer** and can be up to 155 bytes long (accents and emoji count for more than one). They are off while **Listen only** is on, and turning it on stops retries under way.

## 1.48.0

- **Listen only for extra identities.** If another node uses the same key, turn on **Listen only** in **Tools → Identities** while that node is on. Messages still arrive and are readable in RemoteTerm, but acknowledgements and adverts are paused, so only your other node answers. Turn it off when that node leaves, and RemoteTerm answers again.

## 1.47.0

- **Receive direct messages for more than one identity.** Open **Tools → Identities**, add an identity (a new key, or one you already have) and send its advert so people can add it. Messages sent to it appear there with an unread count, separate from your normal conversations, and are acknowledged so the sender sees them as delivered.
- Acknowledging and advertising need companion firmware **v1.16.0 or newer** on the radio. Replying from an extra identity is not available yet.
- Messages over about 155 characters to an extra identity (about 139 when they travel far) may never arrive, because the radio does not pass packets that long to the app.
- The private keys of extra identities are saved in RemoteTerm's database, so your Home Assistant backups contain them.

## 1.46.1

- **The tinyllm bot can point to your other bots.** `ask weather in Montreal` now replies `send: wx Montreal` instead of making up a forecast. The AI model decides: `ask how does weather work` still gets its own answer. It knows the bots you have turned on, your own included, in English and French. Small models sometimes miss; Qwen3 with **Thinking** on chooses best. To turn it off: Bots → tinyllm → Settings → **Let the model point to other bots**.

## 1.46.0

- **The tinyllm bot points to the bot that has the answer**, from a fixed list of topics. Replaced in 1.46.1, where the AI model chooses among the bots you have turned on.

## 1.45.0

- **Three more models for the tinyllm bot** (Bots → tinyllm → Settings): **LFM2.5 350M**, a newer and very light model; **Luth LFM2 700M**, trained further on French; and **Qwen3 0.6B**, the newer generation of the default model. Qwen3 can think step by step before it answers: turn on **Thinking**, under the model, if you accept slower answers. All three need less memory than the default Qwen2.5 0.5B.
- **Delete downloaded models you no longer use.** **Downloaded models**, at the end of the tinyllm bot's settings, lists every model on the disk with its size. The one the bot uses is kept; save another model first to delete it.

## 1.44.0

- **Install and update from GitHub.** Add `https://github.com/tristandostaler/Remote-Terminal-for-MeshCore` under **Settings → Apps → App store → ⋮ → Repositories** and Home Assistant offers every new version by itself; no more pulling the code by hand. If RemoteTerm is already installed from the local apps folder, the version from GitHub is a separate app: see "Moving from a local install" in the documentation to bring your data over.
- **Open RemoteTerm from the sidebar.** Turn on **Show in sidebar**. Home Assistant handles the sign-in, and only administrators see it. The direct Web UI port still works if you set one under **Network**.
- **The options have readable names and descriptions** on the Configuration tab.
- **32-bit systems (armhf, armv7, i386) are no longer listed.** The app could not be built on them any more.
