## [Unreleased]

* Feature: **Retry stored packets** for extra identities (Tools › Identities) recovers messages heard before the identity was added. Settings › Database › Retry Decryption With All Keys now includes the identities that are on.
* Change: On phones, the list opened from **Chats** or by swiping from the left edge starts with the Tools section minimized; the **Tools** tab opens it expanded.
* Change: On phones, **Tools** replaces Search in the bottom bar. It opens the left panel with the Tools section expanded, where Message Search is listed with the other tools. **Chats** now returns to the last conversation from tool pages too.
* Bug: Suggestion lists (the assistant's **Model** field, the contact picker in bot settings) were see-through and misplaced in the Home Assistant app on Android. They are now drawn by the page itself, under their field, and list every choice even when the field is filled in.
* Change: On phones, **Chats** in the bottom bar returns to the conversation that was open before switching to Search, Assistant, Map or Settings. A second press opens the channel, contact and tool list.
* Change: **Bottom navigation on phones.** Chats (the channel, contact and tool list, with the unread count), Search, Assistant, Map and Settings are in a bar along the bottom, replacing the menu and Settings buttons at the top, which sat right under Home Assistant's own menu button. The bar hides while typing; wider screens are unchanged.
* Feature: **Start a conversation from an extra identity** (Tools › Identities › New message). Pick any contact by name or public key; the message goes out as that identity.
* Feature: **Reply from an extra identity** (Tools › Identities › Reply). The message goes out as that identity, is retried until confirmed, and shows whether it was delivered. Needs companion firmware v1.16.0 or newer; paused while Listen only is on.
* Feature: **Listen only** for extra identities (Tools › Identities). Messages keep arriving and being decrypted, while acknowledgements and adverts are paused so another node with the same key is the only one answering.
* Feature: **Extra identities** (sidebar › Tools › Identities, `#identities`). Receive direct messages for more than one private key on one radio: add or import an identity, advertise it, and read what is sent to it in its own inbox, kept apart from the radio's own conversations, bots and integrations. Messages are acknowledged with companion firmware v1.16.0 or newer.
* Feature: The **tinyllm** bot can point to your other bots. When words of a question match bots that are on, the model gets them as tools and decides: `ask weather in Montreal` replies `send: wx Montreal` instead of a made-up forecast, while `ask how does weather work` gets the model's own answer. The list is discovered from the bots themselves; custom bots are included by their commands, and by `topics` in their `BOT_META`. Private bots are never suggested. On by default, under **Let the model point to other bots** in its settings
* Feature: The **tinyllm** bot offers three more models: Liquid AI's LFM2.5 350M (the newer LFM2 350M), Luth LFM2 700M (LFM2 700M trained further on French) and Qwen3 0.6B. Qwen3 can reason step by step before answering: the new **Thinking** setting (off by default) sets for how long, the reasoning is never sent, and the bot answers without it when it runs too long
* Feature: **Delete downloaded tinyllm models.** Models stayed on the disk after switching to another. **Downloaded models**, at the end of the tinyllm bot's settings, lists them with their sizes, unfinished downloads included, and deletes the ones no enabled bot uses
* Feature: **Install in Home Assistant straight from GitHub.** Add this repository's address in Home Assistant's app store and it offers every new version by itself, with no more pulling the code by hand. RemoteTerm also opens from the Home Assistant sidebar, for administrators only, and the app's options have readable names and descriptions. An install from the local apps folder is a separate app; `homeassistant/DOCS.md` explains how to bring its data over. 32-bit systems, which the app could no longer be built on, are not listed any more. Each version now also gets a GitHub release
* Bug: When the **assistant** changed something, such as marking everything read, favoriting or muting a conversation, or changing a setting, the page kept showing the old state until it was reloaded. Open pages now refresh unread counts, conversations, contacts and settings by themselves as soon as the assistant makes a change, including changes made by scheduled tasks
* Feature: **Assistant chat buttons.** **Stop** (the send button while the assistant works, or Esc) ends the answer being written; a tool already running, such as a radio send, finishes first. **Retry** appears when an answer failed (the provider was overloaded, the key was wrong) or was cut short, and tries again without sending your message twice. **Edit** on any of your messages replaces it and everything after it with a new answer; messages already sent on the mesh stay sent. **Regenerate** answers your last message again. Messages and answers have a **Copy** button, the chat can be **renamed** and **exported** as Markdown, a **scroll to latest** button appears when you scroll up, and scheduled tasks have an **Edit** button
* Feature: **Assistant answers are formatted properly.** Tables (with column alignment, scrolling sideways on a phone), checklists, nested lists, quotes, strikethrough, horizontal rules and all heading levels now display as such, bare web addresses become links, and code blocks show their language with a **Copy** button. An answer that is only JSON is shown pretty-printed, and so are JSON tool results in the expandable tool steps. Raw HTML in an answer is never rendered and images are shown as links rather than loaded, so an answer cannot make your browser fetch anything
* Change: **The assistant answers in fewer steps.** Asking about bots no longer sends it through messages and the raw API: **get_bot_stats** reports each bot's use over the last hour, day, week or month, and separates runs someone asked for (a command or a DM) from runs on every message, so a logger that sees every message no longer looks like the most used bot. It also shows replies, errors, distinct users and the commands used, and says when older runs have been pruned and the window is incomplete. **get_bot** shows one bot in full: settings with secrets hidden, scope, limits and its latest runs. The bot list now shows what triggers each bot and its runs in the last 24 hours. The assistant also knows this node's name and key from the start, finds the right API endpoint by area ("bots", "telemetry"), and is told to say which time window and filters its numbers cover
* Feature: **AI assistant** (sidebar › Tools › Assistant, `#assistant`), powered by Claude. Chat with an assistant that can use the whole system: summarise or search conversations ("summarise Public for the past 24 hours"), answer questions from stored messages and statistics, send channel messages and DMs, schedule work ("send 'net starts in 10 min' on #net at 19:50", "every morning at 8 post a summary of yesterday on #daily"), write and install bots, and reach any other part of the server through its REST API. Anything that sends or changes something waits for your approval in the chat by default (**Ask before acting**). The **Scheduled** tab lists one-shot and recurring tasks: a fixed message (no AI call when it fires) or a prompt the assistant runs unattended, each run saved as a conversation. Add a Claude API key under the assistant's **Settings** tab (stored on the server, never sent back to the browser) or set `ANTHROPIC_API_KEY`; usage is billed to that Claude Console account. **DeepSeek** is the other provider: pick it in the assistant's Settings and either **Sign in with DeepSeek** -- the same browser sign-in DeepSeek's own coding agent uses, so the assistant spends your DeepSeek account's balance and credits with no API key -- or add a DeepSeek API key (or set `DEEPSEEK_API_KEY`). When the browser runs on the server's own machine the sign-in finishes by itself; otherwise the DeepSeek tab ends on a `127.0.0.1` page that cannot load, and pasting that page's address into Settings finishes it. That sign-in is not a documented DeepSeek API and may stop working if DeepSeek changes it; the API key keeps working. **Google Gemini** works too, on Google's free tier: create a key in Google AI Studio (no credit card) and add it under the assistant's Settings, or set `GEMINI_API_KEY`. The free tier limits requests per minute and per day -- when it runs out the assistant says so -- and Google may use free-tier prompts and answers, here your mesh messages, to improve its products. Each provider keeps its own sign-in and model, and switching provider carries on existing chats
* Bug: The **ping** bot answered "Direct (no path)" to people several repeaters away, for two reasons. First, the radio's own decrypted copy of a message carries no path at all, and with channels kept in the radio's slots it is often stored before the raw packet, so bots fired on a copy with no route. Bots now re-read the stored message after their 2-second settle delay, by which time the raw packet's path has been merged in. Second, once two nodes have exchanged a message MeshCore sends on the learned direct route, and every repeater strips its own hop from such a packet, so it arrives with an empty path just like a neighbour's. Bots now get `msg.direct_routed` (from the packet's route type) and `msg.hops`. Ping answers "Direct (0 hops)" only for a real neighbour, "Direct-routed (hops not visible)" for a direct-routed message, and "Path unknown" when only the radio's copy was heard
* Feature: The **tinyllm** bot offers eleven more models. For a Pi: Liquid AI's LFM2 350M, 700M and 1.2B (built for fast CPU inference), IBM's Granite 3.1 1B-A400M (a mixture-of-experts model about as fast as a 0.5B one), Gemma 3 1B, SmolLM2 1.7B, TinyLlama 1.1B Chat and Qwen2.5 0.5B at Q8. For an x86 host with 4 GB or more free: Llama 3.2 3B, Qwen2.5 3B and Phi-4 mini, which are only offered when the server is x86. The larger models' default prompt now gives the answer length from **Max answer length (tokens)**, at 3 characters a token so the model aims a little under the cap and is not cut off mid-sentence (120 characters at the default 40 tokens), instead of a fixed 140 characters, and custom prompts can use the same `{max_chars}` placeholder
* Feature: **MCOtxt text compression**, MeshCore Open Advanced's codec, alongside MCMP. Pick **MCOtxt** under **Compress messages** in a conversation's features (chat header) to send it; messages that arrive as MCOtxt are decoded automatically whatever the setting, as `mct:` text or as a binary channel message. MCOtxt predicts each next letter from a small frozen table per language (English, Russian, French, German, Italian, Ukrainian and Belarusian, switchable mid-message), costing about 5.5 bits a character. Sent as text it saves roughly 15% on English and half on Russian, where MCMP saves well over half, so choose it to talk to people whose MCO Advanced uses MCOtxt rather than for size; it covers more languages and is small enough that some node firmware decodes it on the device itself. A message goes out plain when that is smaller, or when MCOtxt would change it (Windows line endings, accents typed as two characters). Its output is byte-for-byte identical to MCO Advanced's own encoder on several hundred test messages, and the chat shows an `mcotxt` badge with its ratio
* Bug: A region-scoped channel message could show **region: none** even though the packet inspector named its region. When the radio's own decrypted copy of a message on a channel kept in a radio slot was stored before the raw packet, the raw packet -- the only copy carrying the transport code -- was folded onto it as a repeat and its region dropped. The repeat now fills the transport code and region into the stored message when it has none. The same applies to direct messages
* Feature: **Re-tag Messages** button under Known Regions (Settings › Radio) re-checks stored channel messages against the saved region list on demand and refreshes the open conversation, so an existing message showing no region can be fixed without editing the list
* Change: The **tinyllm** bot's optional notes check (**Ask the model whether the notes fit**) was capped at about five seconds, and a slow model that overran it was stopped and had to reload. It now has its own setting, **Most seconds for the notes check** (default 8, 1 to 60), and runs on the same clock as the answer: never past the Finish-answering margin before the bot's Time limit, always leaving the answer at least 3 seconds. When there is not enough time left it is skipped and the notes are kept. Each check logs its verdict and how long it took
* Feature: Every bot now has its own **Time limit** (Settings tab, Limits; 1 to 120 seconds). A run was always stopped after a fixed 10 seconds, too short for a language model on a Pi. Bots keep 10 seconds; the **tinyllm** bot ships with 30, and an existing tinyllm bot still on the old 10 moves to 30 when it updates, while a limit you set yourself is kept. Library bots can declare their own default with `timeout_seconds` in `BOT_META`, and bot code reads the limit as `ctx.time_limit_seconds`
* Bug: The **tinyllm** bot could time out at 10 seconds even with a 6-second **Answer time limit**. That limit was only checked between words of the answer, so it never covered the model reading the question and notes first -- which llama.cpp cannot interrupt and which can take several seconds on a Pi -- and the bot assumed a fixed 10-second run. It now fits everything inside the bot's Time limit: reading has its own hard deadline, timed from the moment the question arrived, on the same clock as the Time limit. The fixed **Answer time limit** is replaced by **Finish answering this many seconds before the Time limit** (3 by default, at least 1.5): with 2 and a 30-second limit the answer has at most 28 seconds, whatever loading, looking up notes and reading the question already took. A model process that hangs is stopped inside that margin too, so the run always ends within its Time limit
* Feature: The **tinyllm** bot's notes get better with use. Questions that found no notes are counted and listed, most asked first, in `missed-questions.txt` in the notes folder -- the questions people actually ask that the notes cannot answer yet, which is exactly what to write next; admins can also DM `ask missed` for the top five and `ask missed clear` to start over. Small talk and Test-tab runs are not recorded
* Feature: `synonyms.txt` in the **tinyllm** notes folder groups words that mean the same thing, one group per line (`wardrive, wardriving`), so a question phrased differently from the notes still finds them. It is yours: created once with starter groups for radio terms, common spellings (tyre / tire, colour / color) and French words (ajouter / add, redémarrer / reboot), never overwritten, and picked up on the next question after you save it. A synonym can stand in for a word but never counts for more than the word itself
* Bug: Questions the **tinyllm** bot answered from its reference notes could take more than ten seconds on a Pi. The search itself takes about a millisecond; the time went into the model reading the notes, which filled whatever room the context had left -- up to about 2,400 characters, some 800 tokens read before the first word of the answer. The notes are now capped at about 700 characters by default (new **Most reference notes per question** setting, 200 to 3000), each note carries only its last two heading levels instead of its whole heading path, and the notes index is built in the background at startup instead of on the first question. A typical question now sends the model about a quarter of the text it did. Each answer logs the notes size, the search time and the model time, so the Test tab shows where the time goes
* Feature: New **calc** built-in bot, entirely offline: `calc <expression>` (or `math`) works out arithmetic -- + - * / and powers, parentheses, `15% of 80`, pi, and functions such as sqrt, sin, log and round -- and `convert <value> <unit> to <unit>` converts length, mass, volume, speed, pressure, area, energy, power, temperature and fuel economy. A tiny language model cannot do arithmetic reliably; this can. Expressions are parsed, never `eval`'d, and every intermediate result is bounded so `9**9**9` cannot hang the node
* Feature: More **tinyllm** reference notes for when there is no internet: RemoteTerm's own README, advanced setup and Home Assistant docs (converted by `scripts/build/update_tinyllm_docs.py`), Raspberry Pi and Linux troubleshooting (service, logs, IP address, Wi-Fi, USB radio, disk full, memory, under-voltage, SD cards, time without internet, backups), electronics and power math, unit conversions, reading the weather (barometer, clouds, storms, wind, Beaufort, wind chill, humidex, moon), every country's capital, currency and phone code plus Canadian and US capitals, food preservation, gardening, bicycle repair and sewing, mesh etiquette, and a French / English glossary with common MeshCore tasks and emergency phrases
* Change: The **tinyllm** notes search understands more: accents are folded (so "région" meets "region") and French questions work, more word forms meet ("tomatoes" and "tomato"), and filler words no longer count toward a match. A best-matching section too big for a small model's notes budget is now sent cut to fit instead of being skipped, and long paragraphs are split at sentences
* Feature: Bots can be marked **Private** in their editor. A private bot still answers its commands, but `help`, `bots` and the tinyllm bot's notes never list it -- for a bot you use yourself, such as a wardriving logger, that the rest of the mesh need not know about
* Feature: The **tinyllm** bot keeps a notes page about this node's own enabled bots -- what each does and its commands -- so "how do I get the weather?" names the right command. It is written from the bots actually enabled here, including your own and the keywords they declare, rewritten when they change, and leaves private bots out
* Feature: More **tinyllm** reference notes: antennas, connectors, repeater placement, coax loss, weatherproofing, lightning, solar and battery sizing, and transmit-power and duty-cycle rules; psychological first aid, crisis lines, and helping children and pets through a disaster; Morse code, Q-codes, signal reports, time zones and UTC, grid squares, decibels and antenna lengths; jump-starting a car, changing a tire, frozen and burst pipes, breakers, clogs and temporary window and roof fixes; nine common knots; and cooking staples (rice, beans, lentils, oats, pasta, bread without yeast, flatbread, cooking with less fuel, safe temperatures, measures and substitutions)
* Feature: The **tinyllm** bot's reference notes now include emergency notes for when the mesh still works but the internet does not: first aid (CPR, choking, bleeding and tourniquets, burns, shock, heart attack, stroke, allergic reactions, seizures, hypothermia, frostbite, heat stroke, dehydration, wounds, poisoning, snake bites), water and food (how much to store, where to find it at home, purifying it by boiling, bleach, tablets or sunlight, fridge and freezer food in an outage, emergency toilets), power and home safety (generators, carbon monoxide, gas leaks, shutting off utilities, heating, fire) and severe weather (earthquake, flood, tornado, lightning, hurricane, wildfire, heat), radio (emergency numbers, sending a useful emergency message on the mesh, Mayday, marine channel 16, 121.5 MHz, CB channel 9, FRS/GMRS/PMR446, ham calling frequencies, weather radio, SOS and ground-to-air signals, the phonetic alphabet, procedure words), and the outdoors (finding north, daylight left, distance, shelter, fire, water, signalling). They are general guidance from public sources, not medical training. The shipped notes are now refreshed from the release on every restart, so corrections always arrive; your own `.md` files in the folder are never touched
* Change: The **tinyllm** bot's Settings tab is grouped into sections (Model, Prompt, Answers, Memory & reference notes, Performance & memory use) in a sensible order, the custom system prompt is a multi-line box that lists the placeholders it accepts, and **Ask the model whether the notes fit** only appears while reference notes are on. On every bot's Settings tab, on/off switches now show their help text, which was previously never displayed. Bot authors get two new settings field types: `section` (a heading) and `textarea`
* Bug: When the **tinyllm** model took too long to answer -- a long prompt on a slow Pi, or the optional notes check -- it was stopped and the bot then refused every question for a minute as if the model had crashed. A timeout now just means the model reloads on the next question
* Change: With reference notes on, **tinyllm** DM history no longer gives up half its room when the search finds no notes, and the `tinyllm-docs` folder is created the first time the bot runs, rather than on its first answered question

* Feature: The Bots › Test tab has a **Clear** button for its transcript, so starting over no longer takes a page reload. Each test message is also labelled with where it was actually sent (#test, DM or room), not wherever the selector points now
* Bug: A **DM** in the Bots › Test tab did not remember the conversation. Test runs store no messages, and the tinyllm bot reads a DM's history from stored messages, so every test DM started from nothing. The Test tab now sends its earlier DM exchanges with each run and the bot uses those; **Clear** starts the conversation over. Bots can read them as `ctx.test_transcript`

* Feature: The **tinyllm** bot can now look things up. It searches a folder of markdown notes -- `tinyllm-docs` beside the database, in the add-on's config folder on Home Assistant -- and gives the best-matching sections to the model with each question. The folder starts with MeshCore basics, a regions quick guide (add and remove regions, allow or block flooding, set the home and default region, save), and MeshCore's own CLI command reference and FAQ (MIT-licensed, converted by `scripts/build/update_tinyllm_docs.py`), and you can add your own `.md` files to it; each heading starts a searchable section. The shipped files are refreshed from the release on every restart, so edits to them do not last; files you add are never touched. The search is plain keyword matching, so it needs no second model and no extra memory. A follow-up question searches with the previous question too. Turn it off with **Look up reference notes**. A section is only used when it matches enough of the question -- one shared word, like "power" in "what is the power of love?", is not enough -- and the notes can be about anything you document, not just MeshCore. The optional **Ask the model whether the notes fit** first asks the model a quick yes/no (forced to exactly "yes" or "no") and drops the notes on a "no", filtering matches that share words but not meaning; it costs one short extra model pass, is skipped when time is short, and suits the Qwen2.5 1.5B and Llama 3.2 1B models best
* Feature: New **Context size** setting for the **tinyllm** bot (512, 1024 or 2048 tokens): how much the model reads at once. The prompt, question, DM history and reference notes now share whatever room there is, instead of fixed limits, and a bigger context fits more of them at the cost of memory and, on a Pi, answer time. If a prompt still does not fit, the bot drops the history, then the notes, rather than not answering
* Feature: **tinyllm** prompts can use placeholders -- `{radio_name}` (this radio's name), `{sender}`, `{time}`, `{date}`. The Qwen and Llama models' default prompts now say who they are (named after your radio), that they are a bot on a MeshCore mesh, and to say so when they don't know rather than guess; the tiny SmolLM2 and Gemma models keep a single plain instruction, since more context makes them repeat it back

* Feature: In a DM the **tinyllm** bot now remembers the conversation, so follow-up questions work ("what is my name?" after "my name is Ada"). The last **DM memory** messages -- questions and answers, default 10, 0 turns it off -- go to the model with each new question. It is read back from the DM conversation itself -- the bot's earlier questions and answers, ignoring ordinary chat with that contact -- so it survives restarts and needs no storage of its own. A conversation starts over after an hour of silence or with `ask reset`. Channels and rooms are never remembered. If a long conversation no longer fits the model, the question is answered on its own instead of failing

* Feature: Each **tinyllm** model now has its own system prompt, sized to what it can follow, shown in the model's details. A new **System prompt** dropdown picks between **Match the selected model** (the default: switching models switches the prompt) and **Custom**, which shows a text box and keeps your prompt whatever model you choose. The old one-size prompt told the smallest models they were "a helpful assistant on a low-bandwidth mesh radio network", and a 135M model answered a plain "hello" by describing itself as exactly that, over four messages. The small models' prompts are now a single plain instruction. An existing tinyllm bot switches to its model's prompt; a prompt you had written stays in the Custom box and is used again once you pick **Custom**. Its other settings keep their current values -- delete the bot and add it again from the library to start from the new defaults
* Feature: **tinyllm** answers are now capped in code, whatever the model writes: **Max messages per answer** (default 1) cuts a longer answer back to whole sentences that fit. The default answer length drops from 64 to 40 tokens, which is also faster
* Change: Bots get `ctx.reply_budget()`, the number of bytes one reply message can carry

* Bug: The **tinyllm** bot could not start in Docker or the Home Assistant add-on: "Failed to load shared library ... libgomp.so.1: cannot open shared object file". llama.cpp is built with OpenMP, which needs the `libgomp1` system library at runtime; the slim image does not have it, and it only arrived with the compilers the install uses -- and removes again when the build is done. A container reinstalling from the build cache never had it at all. The image now ships `libgomp1` (well under 1 MB), and the add-on repairs an older image on its next start
* Change: While llama-cpp-python installs in the background, the **tinyllm** bot now says what is actually happening and for how long -- "installing llama-cpp-python (40 s so far, usually under a minute)" for the usual quick reinstall after an update, "compiling llama.cpp (12 min so far, up to an hour on a Pi)" only when it really is compiling -- in one message instead of two, and says so if the install stopped instead of claiming it is still running. It also answers the moment the install finishes rather than up to a minute later
* Change: The **tinyllm** bot no longer posts raw error text (file paths, library names) to channels. Everyone gets a short plain reason; the full error goes only to a bot admin (Bots > Engine > Admin users) asking in a DM. Bots can use the same check through `ctx.sender_is_admin`

* Feature: The Home Assistant add-on's Configuration tab can now set where the AI photo codec model, the tinyllm bot's models and the Python package cache (which holds the compiled llama.cpp) are kept: `MESHCORE_AEIC_MODEL_DIR`, `MESHCORE_LLM_MODEL_DIR` and `UV_CACHE_DIR`, under **Show unused optional configuration options**. They are empty by default, which keeps all three beside the database as before. An optional field cleared after being set now counts as unset instead of being passed to the app as an empty value

* Bug: Turning on the **tinyllm** bot could crash a Raspberry Pi. Compiling llama.cpp -- which `MESHCORE_ENABLE_LLM` does once, in the background -- ran one compiler per core, and each one takes up to ~700 MB (1.8 GB together), enough to take a 1-2 GB Pi down along with the radio server. The build now runs one job per ~800 MB of free memory, at the lowest CPU and disk priority, and warns when memory is short. Loading a model is guarded too: the bot checks free memory (and a container's memory limit) first and, if the model will not fit, answers "not enough free memory... pick a smaller model" instead of letting the out-of-memory killer stop the whole server. The model runs lighter as well (a 512-token context and small batches, about 20 MB less), and uses half the CPU cores by default so a Pi on a marginal power supply is not pinned at 100%. A question too long for the model (emoji count several times) now gets a "too long" reply instead of a generic failure. And on a Raspberry Pi 5 (or any ARM CPU with dot-product instructions) loading a model no longer keeps a second copy of it in memory: llama.cpp normally rearranges the weights into a faster layout at load time and holds that rearranged copy alongside the original, which roughly doubled what the smallest models cost on exactly the boards they are meant for. That is now off; a new **Faster ARM weight layout** setting turns it back on for quicker answers when there is memory to spare. Changing it, or the CPU threads, now reloads the model instead of waiting for the next restart. The model also runs in a process of its own now, which the system is told to stop first if memory runs out: that costs one answer ("the model was stopped by the system, most likely because memory ran out") instead of the whole server, and the next question reloads it. And it is unloaded after 5 minutes without questions (new setting **Unload the model after**; 0 unloads after every answer), so its memory is only in use while people are talking to the bot; a question after that reloads it and still gets its answer in the same reply
* Feature: The **tinyllm** bot's model list gains **SmolLM2 135M (Q4)**, the lightest option: a 105 MB download using about 180 MB of memory, for Pis with 1 GB or less

* Change: The **tinyllm** bot's default system prompt now asks the model to keep answers under 140 characters (it was 200), so a typical answer fits in a single mesh message instead of being split across two. Installs that still carry the old default prompt get the new one automatically; a prompt you edited yourself is left exactly as you wrote it. The bot now also answers to its own name: `tinyllm <question>` works alongside `ask`, `ai` and `llm`

* Change: Downloaded models and the Docker build cache now follow the database. When `MESHCORE_DATABASE_PATH` points somewhere other than `data/`, the AI photo codec model, the tinyllm models and the `.uv-cache` (which holds the compiled llama.cpp) default to that folder too, instead of staying in `data/` where a remapped volume would not persist them -- which meant re-downloading models and recompiling llama.cpp after every container update. `MESHCORE_AEIC_MODEL_DIR`, `MESHCORE_LLM_MODEL_DIR` and `UV_CACHE_DIR` still override. With the default database path nothing moves

* Feature: New built-in **tinyllm** bot: `ask <question>` (or `ai`, `llm` or `tinyllm <question>`) answers on #bot, #bots and in DMs with a tiny language model that runs inside the server itself -- no Ollama, no cloud API, no GPU. The model is picked from a dropdown in the bot's Settings (SmolLM2 135M/360M, Gemma 3 270M, Qwen2.5 0.5B/1.5B, Llama 3.2 1B, or any GGUF from Hugging Face), and every option shows its download size, the RAM it uses while loaded, and how fast and capable it is. The first question downloads and loads the model in the background (`ask` alone shows progress), answers are cut off in time to fit the 10-second bot limit, and one question is answered at a time. It ships disabled and needs the optional dependency: set `MESHCORE_ENABLE_LLM=true` in Docker, docker-compose or the Home Assistant add-on (llama.cpp is then compiled in the background after the server starts, so the radio never waits on it, and the bot says it is still installing until it is done), pre-bake it with `docker build --build-arg ENABLE_LLM=1`, or run `uv sync --extra llm`. Any bot `select` setting can now carry a per-option description, shown under the dropdown for the chosen option

* Bug: Sending an empty command from the repeater or room server console failed with "Failed to send command: ERR_CODE_UNSUPPORTED_CMD". The companion radio refuses a send request with no text bytes at all, so the empty line never left it. The empty command is now handed to the radio as a lone NUL character, which passes that check and which the radio forwards to the repeater as a genuinely empty command -- the empty line interactive commands such as `region load` wait for to finish

* Bug: The repeater and room server console stripped leading spaces from what you typed. A line of spaces was turned into an empty command, and the indentation that `region load` reads as nesting was cut off every indented line before it reached the repeater. The console now sends exactly what was typed, and the history keeps the whitespace visible

* Feature: The repeater and room server CLI console can now send an empty command. Some interactive firmware commands, such as region setup, keep reading input until they get an empty line, and the console used to refuse to send one (the Send button stayed greyed out and the API rejected an empty command), so there was no way to close that input loop. Pressing Enter on an empty console line now sends it, and it shows as "(empty)" in the console history

* Feature: Each setting in the repeater settings editor now has its own small "Read" icon button, next to the field, for reading just that one value instead of its whole group or the entire catalog. It reuses the same chunked-read path "Load All" and the per-group Read already use, so it costs one CLI round trip like any other read. The button only appears for settings the firmware can answer at all (a write-only field like the admin password has none), and shows a spinner while that one setting is in flight

* Feature: The repeater settings editor now covers every setting the firmware's `get`/`set` CLI exposes, not just the two dozen it started with. Radio gains **RX Boosted Gain** (`radio.rxgain`), the two front-end-module switches (`radio.fem.rxgain`, `radio.fem.txgain`), **Channel Activity Detection** and the separate hop limits for adverts and unscoped floods; Advanced gains the interference threshold, path hash mode, loop detection, the battery ADC multiplier and the LR2021 extra spreading factors; a new **Bridge** group holds the RS232 / ESP-NOW bridge settings; and a read-only **Device Info** group reads back the role, public key, bootloader version, power source, last boot reason and voltage at boot. As before, a field the firmware or the board does not have locks itself rather than offering an edit that cannot work -- and that now also covers the firmware's "Error: unsupported" answer, which a board without a front-end module or nRF52 power management gives for a key the build does know, and the "unknown config" answer a `set` gives for a key it has never heard of; both used to show as a plain firmware error. Ranges now match what the firmware actually accepts: the delay factors are 0 to 2 and the RX delay base 0 to 20 rather than 10,000, the flood advert interval runs to a week, the duty cycle starts at 1%, a name may not contain the characters the firmware refuses, and the radio tuple accepts the 2.4 GHz band LR2021 boards run on

* Bug: "Load All" and "Read All" on a repeater dashboard could come back as a bare "504 Gateway Time-out" page from nginx when RemoteTerm sits behind Home Assistant ingress or another reverse proxy. Every setting is a round trip over the air -- a second to settle the radio and up to ten seconds waiting for the reply -- and the whole catalog went out as one HTTP request that answered only once the last setting was in. With the catalog now near fifty settings, that request outlived the proxy's sixty-second limit, so the proxy gave up on it even though the server was still happily reading. The whole-catalog read now goes out five settings at a time, each request well under a minute even on a slow mesh, and each fills the editor as it lands instead of everything appearing at the end. A session that is not an admin gets no reply to anything, so the read stops after the first handful rather than sitting through the same silence for every chunk

* Bug: The **Duty Cycle Limit** field in the repeater settings editor showed nothing after a read, although the console answered `get dutycycle` with "100.0%" and the value was right there in the page's HTML. The firmware appends the percent sign for display, the editor puts that setting in a numeric input, and a browser renders a numeric input blank for anything that is not a bare number. A numeric setting answered with a unit attached is now reduced to the number before it reaches the form, so the field reads 100.0 and can be edited and written back; a reply that is not a number with a unit is still shown as-is rather than lost, and read-only facts such as the boot voltage keep their unit

* Bug: Two fields in the repeater settings editor never worked. Changing the **Admin Password** sent `set password ...`, and the firmware has no such setting -- it takes the new password as a bare `password` command -- so every attempt was answered "unknown config" and the password stayed as it was. It now sends the command the firmware expects, and the firmware's echo of the new password in its reply is redacted from the result and the console history the way the value itself already was. **Multi ACKs** sent `on`/`off`, and the firmware reads that key as a number, so `on` read as zero and switched the feature *off* whichever way it was set; it now sends `1`/`0`

* Feature: Undecrypted packets can now be re-tried against the keys you have, from the UI, without deleting and re-adding anything. Until now the only moment a stored packet was ever re-tried was the "try decrypting N stored packets" checkbox at the instant a room or contact was added -- off by default, easy to miss, and gone forever once the room existed. Settings → Database gains **Retry Decryption With All Keys**, which walks every packet that never decrypted and tries every channel key you have against each one; a room's info pane and a contact's info pane each gain a **Retry historical decrypt** of their own for a single conversation. The DM sweep no longer needs the node's private key in the browser -- the button sends only the contact's public key and the server uses the key the radio exported. All the keys are tried in one pass over the packets, so sweeping fifty rooms costs one scan rather than fifty, and sweeps now queue behind each other instead of running several full scans of the same table at once
* Feature: A running decrypt sweep now reports itself: a progress bar with "24,000 / 91,000 packets", how many messages it has recovered so far, and which conversation each one landed in ("#ops -- 12 messages"). It appears in Settings → Database and in the info pane of whatever is being swept, updates a few times a second rather than on every packet, and survives a page reload or a second browser tab, which pick up a sweep already in progress
* Feature: Messages recovered by a decrypt sweep are now findable instead of being silently filed into the past. They keep the time they were actually heard, so they sit in the conversation where they belong, and each is badged **Recovered** with the date it was decrypted. Because unread state is measured against when you last read a conversation, a message recovered from a three-week-old packet would otherwise land below that mark and never be shown -- so the conversation is now marked unread for it, the unread divider anchors at the oldest recovered message, and reading the conversation clears it as usual. Conversations do not jump around the sidebar while a sweep runs: recovering an old message does not change when you last heard from someone

* Bug: An emoji reaction sent from MeshCore Open Advanced could vanish on arrival -- the packet appears in the packet feed, and the conversation shows nothing at all. A reaction does not name the message it belongs to: it carries a four-character hash of that message's timestamp and first five characters, and each client matches that hash against its own copy. When the two copies disagree about either -- a timestamp the other end recorded differently, a body one side stored in another form -- nothing matches, and the reaction was then hidden on the grounds that it had already been applied somewhere, so the only trace of it was a line in the log. A reaction that matches nothing is now kept and shown as a plain "👍 reacted" bubble in the conversation instead: it cannot say which message it belonged to, but knowing that someone reacted beats showing nothing. It is not passed on to bots, MQTT or push notifications, which have no use for a raw reaction payload. The log also now says *why* a reaction matched nothing, listing what was hashed for the most recent messages it was compared against -- the timestamp, the sender and the first five characters -- so a mismatch that comes from the clock and one that comes from the text are told apart at a glance instead of both reading as "matched no recent message"

* Bug: The "Direct TX Delay Factor" field in the repeater settings editor said "not supported by this firmware" on every repeater, and could not be read or changed. The firmware calls that setting `direct.txdelay`, and the editor was asking for `direct.tx.delay`, which no firmware knows and which every firmware answers with the "unknown setting" reply the editor takes as its cue to lock the field. It now asks by the right name, so the field reads and writes like the two delay settings beside it

* Feature: A repeater's settings can now be changed from its dashboard, without typing a single CLI command. Logging in as admin adds a Settings Editor below the panes covering everything the firmware exposes: its name, position and owner note; the radio itself -- frequency, bandwidth, spreading factor, coding rate, transmit power, airtime factor, duty-cycle limit, repeat mode and maximum flood hops; both advert intervals; the admin and guest passwords and whether non-admins may read anything; the three telemetry modes; and the timing knobs under Advanced. Each group is read on demand rather than all at once, because every setting costs its own round trip over the air and reading the lot holds the radio for minutes; then it is edited as a form and written back in one go, behind a two-click confirm, one command per field you actually changed. What the repeater answered for each field is shown against it and mirrored into the console alongside anything typed there, so a write that was refused is visible instead of silent, and a field that did not take keeps its old value and stays marked as changed, so one more click retries exactly those. A setting this firmware does not have answers "??" rather than staying quiet, so that field says "not supported by this firmware" and locks itself instead of offering an edit that could never work -- one editor covers old and new firmware without guessing from a version string. A session that is not an admin gets no reply to anything at all, since the firmware routes no CLI text for a guest, and the pane now says so plainly rather than showing an empty form. Values are checked before anything reaches the air: a number out of range, a radio tuple missing a part, or a name with a line break in it -- which would be a second command smuggled onto the repeater -- is refused, and one bad field stops the whole batch instead of half-applying it. Passwords are masked, never read back into the form, and redacted everywhere the write is recorded. The read-only Radio Settings pane is gone with it: everything it showed -- the radio tuple, transmit power, airtime factor, duty cycle, repeat mode, flood hops and both advert intervals -- is now shown and edited in the one place, rather than in a display copy that could disagree with the form beside it, and the firmware version it also carried is already in Owner Info (which reads it in a way that works for a guest, unlike the command this pane used). "Load All" now finishes by reading the settings too, so it still leaves the whole repeater on screen, and each group opens itself once it has something to show. Where a value is shown in two places -- the name and position also live in Node Info, the owner note and guest password in Owner Info -- it is asked of the repeater once: the pane's answer fills the editor's field as well, and the settings read that follows skips it, five round trips fewer over the air. It works the other way too, so a name or owner note read or changed in the editor updates the pane beside it rather than leaving two different values on one screen. A read gives up early when nothing answers back: a guest session used to mean waiting out a ten-second timeout for every setting in the list, and now costs half a minute to establish that nobody is listening

* Bug: A picture sent from here arrived in other apps with "Node 68b8" where the sender's name belongs. A picture chunk carries two bytes of its sender's identity and nothing else, and the copy handed to an app connected to this node carries those two bytes flipped -- without that the app throws the picture away, because it uses this radio's identity as its own and every picture from here looks to it like its own echo coming back. Nothing in its contact list matched the flipped bytes, so it had nothing to print but the bytes. This node now also appears in that contact list under its own name, as the identity its pictures carry, so a photo arrives with the radio's name on it. That entry is this node wearing a mask rather than another node on the air, so a message addressed to it is refused instead of being transmitted to a key nobody holds

* Bug: Sending a picture to a channel could put a line reading `aeib:grp:` and sixteen characters of hex into everyone else's app, instead of the picture. That text is this server's own bookkeeping: a picture crosses the air as binary, so there is no message to keep, and the row that gives the photo its place in the conversation holds that marker instead. Two things then conspired. The radio hands back a copy of what it just transmitted, and while pictures decoded off the packet log had always been checked for "this is our own send, ignore it", pictures arriving by the other route were not -- so every photo sent from here also arrived here, as a second bubble for the same picture, and because it carries this node's own identity it was filed as one we had sent. That second bubble was an ordinary outgoing channel message as far as everything else was concerned, so it offered Copy text and a resend -- and a resend sends the *text*, which is the marker. It is now impossible from either end: the copy of our own picture coming back is ignored, and a picture's row is refused by the resend, by the automatic one-shot resend, and by the copy and retry buttons, which no longer appear on a picture. Deleting one, cancelling it and reacting to it still work

* Bug: A picture arriving on a channel put a line reading `aeib:grp:` and sixteen characters of hex on your phone, as the push notification for it. That text is this server's own bookkeeping -- a picture crosses the air as binary, so there is no message to keep, and the row that gives the picture its place in the conversation holds that marker instead; the web page it was written for shows you the photo. Only the connected-apps side ever knew to skip it, so everything else that reads a message as words passed it along verbatim: the notification on your phone, anything subscribed over MQTT, and every bot -- which for a bot that repeats what it hears is a route back onto the mesh. A photo now notifies as "📷 Photo" (and something this build cannot open as "📎 Media"), since knowing a picture arrived is the point of the notification, while MQTT and bots skip those rows entirely

* Bug: A picture sent from RemoteTerm never appeared in a connected app, and a picture sent from an app appeared in RemoteTerm with a string of hex where the sender's name goes. Both come from the same thing: an app using this server as its radio is told the radio's identity, so it believes the radio's public key is its own -- and a picture carries the first two bytes of its sender's key in every chunk. MeshCore Open Advanced throws away any picture chunk stamped with its own key, which is right on a real radio (the only way to hear your own is a repeater bouncing it back) and means that every picture this server handed an app was discarded before it was ever assembled. The copy handed to apps now carries a stand-in for those two bytes, so it arrives and is displayed; what goes on the air is unchanged, and other people's pictures are passed through untouched. Going the other way, a picture received on a channel is now attributed: one an app sent through this node is stored as something this node sent, exactly as a message from an app already was, and one from someone else is matched against the contact list and shown with their name. Before, it had no sender at all, and the conversation fell back to showing the channel's own key -- a shared secret, printed where the author should be

* Bug: An app connected to the virtual companion node could not send a picture, and could not send a compressed message either -- only plain text went out. Both travel as binary channel data rather than as text, and that command was passed straight to the radio with the app's own channel number in it. Apps address channels by a slot number that belongs to this server's table, which is not the radio's: the radio holds a handful of slots and re-uses them as it sends, so the picture was either refused outright -- "could not send" in the app and nothing anywhere else -- or encrypted for whatever channel happened to be sitting in that slot and transmitted perfectly, to nobody. The blob is now addressed to the right slot on the radio, exactly the way a channel message from an app already was, and goes out byte for byte as the app framed it. What an app sends this way now also appears in RemoteTerm: a compressed message becomes an ordinary message and a picture is stored and shown, instead of leaving no trace of whether it went at all. Compressed channel messages from other people's apps arrive as messages now too -- MCO Advanced sends them as binary by default, and every one of them used to be identified in a log line and dropped, so a channel where people had compression on looked quiet

* Bug: Pictures were invisible to apps connected to the virtual companion node -- both the ones this server sends and the ones it receives. An app using this server as its radio never hears what the radio transmits (it *is* the radio), and the picture frames the radio does hand over were not being passed on, so a photo sent from the web UI simply never arrived in the app, and one received from someone else showed up as a line of text reading `aeib:` and a number, which is this server's own private bookkeeping and means nothing to anyone else. Apps are now handed the picture itself in both directions -- including pictures decoded straight off the packet log, which is the only route on radios whose firmware never hands binary channel data to a companion at all -- addressed to the channel slot that app knows it by, and the same picture arriving by two routes is only shown once. Note that a picture sent as a *direct message* still goes out in RemoteTerm's own text form, which MeshCore Open Advanced cannot read: it has no direct-message picture transport at all, so there is nothing on the other end to read it with. On channels both ends now speak the same format

* Bug: A message sent from a connected app was reported as sent, went out on the air, was repeated and came back to this node -- and reached nobody. An app sets the radio's flood scope immediately before each message it sends, and the virtual node passed that straight through to the radio. Flood scope sticks: it stays in force until something changes it, and RemoteTerm only overrides and restores it around a send when that channel has been given an explicit scope of its own. So the app's scope shaped the message, stayed on the radio afterwards, and shaped RemoteTerm's own sends too -- the packet transmitted and was repeated exactly as it should be, scoped away from the people it was addressed to, which looks identical to a message that worked. Setting the flood scope and the path hash mode are now acknowledged and dropped rather than applied: a message from an app goes out under this server's scope, the same as one typed in the browser, and per-channel scopes stay where they are set, in Settings → Channels. Channel slot assignments are also kept for good now instead of being worked out afresh at each start: apps address a channel by slot number and cache it, and re-deriving them re-sorted the table whenever a channel had been added or removed, so an app's cached slot came back pointing at a different channel -- again transmitting normally, encrypted for a channel nobody in that conversation was listening to. The activity trace in Settings → Virtual Node now records what each send resolved to (which channel a slot meant, which contact a key prefix meant), because from the app's side a message delivered to the wrong place and one delivered correctly look the same

* Bug: A connected app could not send channel messages while "allow connected apps to change radio settings" was off -- which is the default. An app scopes each channel message by setting the radio's flood scope immediately before sending it, exactly as RemoteTerm's own channel send does, and that command was classed as radio configuration and refused; the app gave up on the send without ever transmitting, and reported only that it could not send. Setting the flood scope and the path hash mode are per-send parameters, not configuration, and now always go through. Adding a contact from a shared card moved to contact management for the same reason -- it is not configuring the radio. The switch now covers what it says on the label: the node's name, where it says it is, how it transmits, its PIN, telemetry modes, custom variables, its default flood scope, and signing. Read-only mode still refuses all of it

* Bug: An app connected to the virtual companion node could not send on the public channel. Apps address a channel by slot number and treat slot 0 as the public channel without ever reading it back, exactly as the firmware lays it out -- but the node handed out slots in key order, so slot 0 went to whichever channel sorted first, which on a default install is the `#remoteterm` channel. A message sent on Public therefore went to the wrong channel, or to a slot the node had nothing in and refused outright. The public channel now always holds slot 0, including after an app clears that slot, and the channel it displaces keeps a slot of its own. A direct message is now also answered with the radio's own send confirmation rather than one rebuilt from the pending-ACK table: it carries the delivery code and timeout the firmware actually chose, so an app moves the message from "sending" to "delivered" when the acknowledgement comes back instead of waiting on a code that never matches. Settings → Virtual Node now also lists the channel slot map and traces the last sixty commands -- what each connected app asked for, what it was answered with, and why when that was an error, filterable to failures. An app that will not send says only that, and the app is the one piece of this you cannot see into: whether it even sent the command, and what came back, used to exist nowhere but the server log

* Feature: Other MeshCore apps can now use the radio through RemoteTerm. A companion radio talks to one host, and RemoteTerm is that host -- so the phone app, meshcore-cli or Home Assistant had to be unplugged from it to be used at all. With `MESHCORE_VIRTUAL_NODE_ENABLED=true` RemoteTerm opens a TCP server speaking the companion protocol on port 5000, the port a WiFi companion listens on, and any of those apps connects to the server as if it were the radio; several can be connected at once, the way MeshMonitor's virtual node does it for Meshtastic. Most of what an app asks never reaches the radio: identity, the contact list (the whole server-side list, not the few hundred the radio can hold), channels, the clock, battery and every incoming message are answered from what RemoteTerm already knows, and read-only device queries are cached for thirty seconds so three apps polling cost one round trip. Sends, repeater logins, telemetry requests and radio settings are forwarded under the same lock RemoteTerm uses for its own commands, so an app can never interleave with a sync or a send in progress. A message sent from an app is stored, shown, ACK-tracked and retried exactly like one typed in the browser, and a contact or channel added in an app appears in RemoteTerm too. Rebooting, factory reset and private-key import are refused, private-key export follows the existing `MESHCORE_ENABLE_LOCAL_PRIVATE_KEY_EXPORT` switch, and `MESHCORE_VIRTUAL_NODE_READ_ONLY=true` turns connected apps into viewers. Like a real WiFi companion the port has no authentication of its own, so it stays off unless asked for; Settings → About shows whether it is listening, how many apps are connected and how much was answered locally versus forwarded. An app that reconnects picks up where it left off: the protocol names the app but not the device, so each app is remembered by that name plus the address it connects from, and on its next connection it is handed the incoming messages it missed, oldest first, up to `MESHCORE_VIRTUAL_NODE_REPLAY_LIMIT` (1000; the newest win when more were missed, and a first-time app starts at the present rather than being flooded with history). The Home Assistant add-on exposes the node's port under Network and gains options for enabling it, read-only mode and the replay limit. Changing the radio's own settings from an app -- name, frequency, TX power, flood scope and the like -- is off by default and refused until switched on, because a phone that can reach the port should not be able to retune the radio the whole server depends on; the switch lives in a new Settings → Virtual Node page, which also lists every app connected right now (with a Disconnect button) and every app the node remembers, with how far into the history each has caught up and a Forget button that makes its next connection start at the present

* Feature: Bots now work in room servers. A room post travels as a direct message from the room's own contact, so a bot saw one as a DM and answered the person who wrote it -- privately, off to one side, while the room that asked the question never saw the reply, and when the poster was only known by a key prefix the reply went nowhere at all. A room is now its own kind of conversation: `msg.is_room` says so, `msg.room_key` / `msg.room_name` say which one, and `ctx.reply` posts the answer back into the room where everyone logged in sees it. Bot code gains `ctx.send_room("Ops Board", text)` and `ctx.send_room_image(...)` for posting into any room by name or key, and the Test tab can simulate a room post alongside a DM and a channel message. Because the answer is now public, rooms get their own list on a bot's Settings tab -- all rooms, only the ones you pick, or all except the ones you pick, exactly like the channel list, so a bot can answer in the ops room and stay out of the noisy one. Rooms are opt-in: a new bot, and every bot you already have, starts with that list empty and answers in no room until you name one, because a room answer is public to everyone logged in rather than a DM to one person. A node that upgraded while an earlier build handed bots every room -- inherited from "Respond to direct messages" -- is taken back off "All rooms" here, since that build's upgrade step never runs twice; a bot you had deliberately pointed at every room needs its rooms picked again, and one pointed at a named list is untouched. A bot that already opted out of channels or DMs in code (`if not msg.is_dm: ...`) still opts out here, since a room is neither. Our own posts coming back around are ignored: a room relays every message to every member, including us, and reacting to that is how two bots end up answering each other forever

## [4.0.1] - 2026-08-26

* Change: The About panel credits both authors and shows the version this fork actually released. It said "Made with love and open source by Jack Kingsman" and offered one coffee link; it now credits Jack and Tristan and offers both. The version under the title said v3.17.1, which was upstream's last release -- it reads installed package metadata, so it followed pyproject.toml, and nothing here had ever bumped that because the script that does it only ever ran upstream. It now says 4.0.0, matching the changelog. The "unknown" beside it is separate and still there: the Dockerfile defaults the commit hash to that word and the Home Assistant build passes no real one

* Change: The project is now called RemoteTerm for MeshCore Advanced, and every link in it points at this fork rather than the repository it was forked from. The links that were wrong were the ones people actually follow: Report a Bug and Changelog in the About panel, the Home Assistant and HTTPS help links in settings, the room-server issue link, the clone command in the README, and the Documentation line in the systemd unit -- all of which led to a repository that has none of the features described. The prebuilt-frontend installer and the AUR PKGBUILD now fetch release assets and source tarballs from this fork too, so an install gets the code it was asked for. Nothing was renamed that anything depends on: the add-on slug, the AUR package name, the systemd unit, the Python package and every MESHCORE_ variable are unchanged, so an upgrade is an upgrade rather than a second installation. The original author's copyright and credit stay where they are, and the README now says what this is a fork of

## [4.0.0] - 2026-08-26

* Bug: On a phone there was no way to read a tooltip. What a message's timestamp, its 2/3 attempt counter or its compression badge actually mean lives in a native tooltip, which a mouse shows on hover and a touch screen shows never -- and the long press that comes closest was already taken: inside a message bubble it opens the retry-and-delete dialog, so reaching for an explanation offered to re-send the message instead. Tapping any of them now shows the explanation, and a long press shows it too rather than the dialog. This covers every tooltip in the app rather than the message list alone, since they all hang off the same attribute. Anything that already answers a press keeps it -- a button, a link, the hop badge that opens the route -- because pressing those shows the detail they describe, and right-clicking a message on a desktop still opens the actions dialog

* Change: `MESHCORE_ENABLE_AEIC=false` now switches off *rebuilding* AI photos rather than the whole codec, so a server set that way can still send them. The two halves never cost the same thing: rebuilding a photo someone sends you needs 893 MB of model and about 1.4 GB of memory every time, which is what anyone turning this off is turning off, while sending needs 65 MB and touches none of it. Photos that arrive are still kept and shown as a box, so switching it back on decodes them. The settings panel now says exactly that, instead of reporting the codec as switched off and telling you to install a dependency that is already installed. A fresh install with it set to false still gets nothing at all: the codec's dependencies are only installed when it is on, and what false cannot do is remove what turning it on once already put there

* Feature: Sending AI (AEIC) photos no longer waits on a 958 MB download. The model has two halves and only one of them is needed to send: 65 MB, which costs no memory worth worrying about, against 893 MB and about 1.4 GB per picture for rebuilding what other people send. The sending half is now fetched on its own as soon as the codec is switched on -- so a server can send AI photos without anyone choosing to download the rest, and a small Pi that cannot rebuild a picture at all can still send them. Rebuilding stays an explicit choice, offered as "download the rest" once sending works. A server that had no internet when it started tries again the first time you send, rather than waiting for a restart, and the progress bar now measures whichever half is being fetched instead of showing a finished 65 MB download as 3% of the whole bundle. An explicit MESHCORE_ENABLE_AEIC=false still downloads nothing at all

* Bug: Receiving an AI (AEIC) picture could kill the whole server -- not the picture, the process, radio link included, with nothing in the log to say why. Reconstruction is by far the largest thing this app ever allocates, and when a host does not have the room the kernel's out-of-memory killer picks the biggest process on it, which was RemoteTerm itself. Reconstruction now happens in a short-lived worker process, so a host that cannot fit one loses the worker and gets told the picture needs more memory than the machine has -- and the picture is kept either way, so it can be opened later or from somewhere roomier. Two things follow for free: the memory is fully returned to the system after every picture instead of being held for the life of the server, and a server that only sends pictures never loads the big model at all

* Change: An AI (AEIC) picture now reconstructs in about 1.4 GB of memory instead of about 2 GB, which is the difference between working and being killed on a small Pi or VPS. The model's 832 MB of weights are now read straight from disk rather than copied into memory first, so the system can reclaim them under pressure instead of running out; measured end to end against hard memory limits on a real picture, reconstruction that was killed outright at 1.75 GB now completes at 1.4 GB and produces a byte-identical image. Below about 900 MB free the codec now says so plainly -- naming what it needs and what the machine has -- rather than attempting it. That figure is read from the container's own limit where there is one, since inside a container the free memory of the host says nothing about what this app may use. Sending is unaffected and stays available on hosts too small to receive: encoding never touches the large half of the model

* Bug: On a phone, the Conversation features panel ran off the top and bottom of the screen with no way to scroll it: the heading and its close button sat above the top edge, the last setting was cut off below the bottom one, and tapping outside the panel was the only way out. Dialogs are centred on the screen, so anything taller than it overflows in both directions at once -- and nothing capped their height. Every dialog now fits the screen it opens on and scrolls what does not fit; in the features panel only the list of settings scrolls, so the heading and the close button stay where they are however many features are on. Dialogs that already managed their own scrolling are unchanged

* Bug: A picture sent to a channel from MCO Advanced could fail to appear at all, even though the radio heard it. Binary channel data reaches the app only when the firmware hands it over on request, and some firmware never does -- the packet arrived, was logged in the packet feed, and went nowhere. Channel pictures are now decoded straight off the received-packet log, the same way channel text always has been: it works on any firmware whose radio can hear the packet, needs no channel loaded on the radio, and cannot decode wrongly -- every packet's authentication code is checked first, so a wrong key produces nothing rather than a wrong picture. The layout of what is inside was taken from the radio firmware's own source, and the change was proven against a real captured packet: a photo sent from MCO Advanced to #bots that had never appeared, which decodes to exactly what the sender's app reported. Echoes of this node's own pictures, re-flooded by repeaters, are recognised and not shown a second time. The firmware hand-over still works as a fallback where the packet log is unavailable, and a picture arriving by both routes still appears once

* Bug: One picture arriving through the radio's message queue silently killed message fetching. The frame carrying it is one the message-fetch machinery does not recognise, so the fetch that pulled it waited forever for an answer that had already arrived -- and while that fetch hung, no new one could start, so every message the radio announced afterwards sat in its queue unfetched. The picture frame now releases the fetch that pulled it and fetching continues to the next message; queue drains no longer stop early at a picture, and the periodic audit no longer counts one as a message the app missed

* Bug: Sending the same photo to a channel again never showed it a second time. A received channel picture is stored under a name derived from the picture itself, so one photo is only ever stored and decoded once — but that name was also what identified the message, and the app treats two channel messages with the same text as the same message. So every resend of a photo landed on the first one's row and vanished: no bubble, nothing pushed to the conversation, and no way to tell it apart from the picture never arriving. Resending is the first thing anyone does when a picture does not turn up, which made the obvious way to check the one way guaranteed to fail. Each send now gets its own bubble, while the picture behind them is still stored and decoded once. A copy re-flooded by a repeater is still recognised as the same picture and does not add a second bubble

* Feature: Pictures and voice notes now fetch as ordinary messages, which means they work on nodes whose firmware cannot send raw data packets at all. The standard formats move their fragments with `CMD_SEND_RAW_DATA`, and firmware without it could not move a single byte in either direction — tapping a received picture answered "this node's firmware cannot send raw data packets" and there was nothing the person tapping it could do. Asking for the fragments now uses the same messages everything else travels on, so it works everywhere, at the cost of roughly 2.5x the airtime: one picture fragment is two messages, so a 20-fragment picture is forty of them and takes minutes rather than seconds. It is the default because a node that *can* send raw data loses only airtime this way, while a node that cannot gets a picture it could otherwise never open — and there is no way to tell which kind the far end is before asking. Turn it off per contact under Conversation features to spend raw packets and get a plain error where they are unsupported. Someone using another MeshCore app sees a run of short `rmt1:` lines in the conversation instead of a picture, which is the honest signal that their app cannot join in — it does not stop *them* asking for your picture, because a request that arrives as raw packets is always answered with raw packets

* Bug: A picture that only partly arrived reported itself as simply "Unavailable", and the app gave up waiting after 30 seconds no matter how large the transfer was — so a picture whose fragments were still coming in was written off as broken, and the fragments already received were hidden rather than counted. The app now waits for as long as parts keep arriving and only stops when they genuinely stop, and an incomplete picture says how much of it is missing and offers to ask for the rest. Retrying asks the sender only for the parts that never came, so it costs a fraction of a fresh transfer instead of starting over. Voice notes report and retry the same way

* Feature: Node stats page — clicking a repeater's clock drift now opens a page of its own for that node, with its own time range from the last hour out to everything stored. It carries the full drift history as a line with the spread of readings shaded around it, the moments the clock was *set* rather than drifting (a reboot, a manual sync, a GPS fix landing) with the time between readings noted so you can judge how precisely each one is dated, a breakdown of readings by how many hops they arrived over — which shows how much of the offset is really mesh airtime rather than the clock — and the spread of that node's own readings. Reachable from the drift section's History link, a View node stats row in the contact pane, or by clicking any repeater in the Statistics drift tables, and linkable directly. The page is built to hold more than drift: other per-node statistics will appear on it as they are added

* Bug: A clock that keeps being reset was reported as holding steady. The trend was fitted across the resets, which averages the sawtooth away — one repeater losing ten minutes a day between reboots read as barely moving, and the advice that followed said one resync would fix it. The trend is now measured over the stretch since the clock was last set, and says so when it is; where resets have happened they lead the summary, because a clock that will not hold its time is a different repair from one that was set wrong once. This corrects the figure in the contact pane as well, not only on the new page
* Bug: Opening a picture or voice message from a contact more than three hops away failed with "raw media transfer is limited to 3 routed hops". That was never a mesh rule — ordinary messages already travel those routes, and asking the sender for fragments is a single small packet on the same path. The real limits are the packet header's 6-bit hop field and MeshCore's 64-byte path, so up to 63 hops with single-byte path hashes (32 or 21 with the wider ones), matching what the phone apps accept. The refusal also names the hop count it rejected now, so a nonsense learned path shows up instead of hiding behind a generic limit

* Feature: Repeater clock drift — every advertisement carries the sender's own clock inside its signed payload, so the app now reads it and reports how far off each node is, with no login, no request, and nothing needed from the far end. A repeater's info pane shows its current offset, whether that offset is holding steady or still moving, and a 30-day history; Statistics gains a Repeater Clock Drift section with the spread across the mesh, the worst offenders, the clocks that are still walking away, and any node whose clock was never set — click a name to open its history. The distinction between a clock set wrong once and a clock that keeps drifting is the point: the first needs one resync, the second needs the node looked at. Existing stored adverts are replayed on upgrade, so the charts start with history rather than empty, and nothing is ever discarded afterwards — readings older than 90 days are condensed to one per day instead of deleted, so a node's whole history stays available without the table growing without bound. Because every figure is measured against this server's clock, a large offset shared by half the mesh is called out as evidence that this server is the outlier rather than the mesh. Sender time is still kept well away from contact freshness and route selection, so a node with a bad clock cannot affect how messages are routed
* Bug: Voice messages sent from here, copied elsewhere and sent back still refused to play, with "voice session ID describes a different recording". The VE3 envelope carries the length as a whole number of seconds, rounded up, while a send stores the exact length of the recording — so a 3.5 second clip was stored as 3457 ms and read back off its own envelope as 4000 ms, and the check meant to catch two genuinely different recordings on one id rejected nearly every re-sent one instead. Lengths are now compared at the resolution the envelope actually carries. Recordings a whole second or more apart are still correctly refused

* Change: Pictures and voice messages now stay readable for as long as the message that carries them. They used to be cached for 24 hours with only the newest 128 kept, so an older image or voice message still sat in the conversation while the picture or audio behind it had been swept — your own copies showed a broken image, and everyone else's silently failed to load because this node no longer had the fragments to send. Media is now released only once no message references it any more, so deleting the message still reclaims the space. Media nothing references (an interrupted transfer, say) is still capped and expired as before, and that cap no longer counts the kept media, so it cannot squeeze out your history. Note this does not cover AI (AEIC) images, which keep their own cache

* Bug: Opening a picture or voice message that had been re-sent, pasted, or sent to yourself failed with "image session ID conflicts with existing metadata" or "voice session ID belongs to another message", and kept failing forever. A session id names the *content*, and several messages can legitimately carry the same one, but the app bound it to the first message and treated every other as a collision. Any message carrying the envelope now shares the stored fragments; only an envelope describing genuinely different content is still refused
* Bug: When asking the sender for image fragments failed, the app answered a bare 500 and the toast read "Internal Server Error" with no clue what went wrong. The reason — an unknown sender, no usable route, or a node whose firmware cannot send raw data — now reaches the toast, as it already did for voice messages. Firmware with no `CMD_SEND_RAW_DATA` is named explicitly, along with its version, because retrying cannot help: the standard image format and voice messages both need that command to move a single fragment
* Bug: Failures while opening an image were reported as "raw voice send failed", because images and voice messages share one raw-data sender. The shared parts now say "raw media", and the hop and route errors with them

* Bug: Hold-to-record was unreliable on phones. Pressing the microphone swapped it for a *different* button elsewhere in the compose bar, and because a pointer capture ends the moment its element leaves the page, the finger-lift that should stop the recording was never delivered — so a take either ran to the full ten seconds or was thrown away. There is now one microphone button that stays put while recording, so the press, the slide-up-to-cancel and the release all land where they should
* Bug: The microphone looked dead for the first half-second of every press, and did nothing at all the very first time. Opening the mic is an async request that prompts for permission on first use, and nothing was shown until it completed — so the natural reaction was to let go, which cancelled it. The compose bar now says "Starting microphone..." the instant you press, and only shows the timer and level meter once audio is really being captured
* Bug: A press too short to capture anything was discarded in silence, which is indistinguishable from a broken button. It now says so
* Bug: The ten-second recording cap was never cancelled when you released early, so it fired later and cut a *subsequent* recording short
* Bug: A long press on the microphone could raise the phone's text-selection menu and fight the gesture

* Feature: Message detail line — every message now carries a small line underneath it showing when it was sent or received, how it travelled (hop count, region), and for your own messages how the send went: sent, delivered (with the echo count on channels), still retrying, out of attempts, or cancelled. Compressed messages show the codec and how much it saved (`53% mcmp2`), for received messages as well as sent ones, with the real on-air byte counts in the tooltip. The percentage is measured the same way MCO Advanced measures it, so both apps quote the same number for the same message. The old inline clock and `✓` markers moved into this line rather than being duplicated. Every symbol and number in the line has a hover tooltip spelling out what it means — what `(d/2/3)` counted, what the `3` on `✓✓3` counted, which setting the `2/3` limit comes from — so nothing in it has to be memorised. Delivery follows the familiar one-tick/two-tick convention (sent / delivered), and because that only reads if you know both marks exist, each tooltip names its own tick count. Note a single `✓` previously meant delivered; it now means sent-and-waiting. The wording follows the conversation: a channel message is confirmed by repeater echoes, a direct one by an acknowledgement from the recipient
* Feature: Per-message actions — the `⋯` button on the detail line (or a right-click on the message) opens copy, retry, cancel and delete. Retry resends a direct message byte-identically under its original timestamp, so the recipient sees a retry rather than a duplicate, and restarts its attempt budget; cancel stops the attempts not yet made; delete removes the message from the conversation and cancels any pending sends first. All three are local to this node — the mesh has no unsend, and anything already on air cannot be recalled
* Feature: Configurable direct-message send attempts — Settings › Radio has a new "Direct Message Send Attempts" field (1–10, default 3, which is what the app did before). A message being retried now shows its progress live as `2/3`. Each retry still waits out the radio's own ACK window first, so a higher number costs airtime only on messages that go unacknowledged. Channel messages are unaffected: they have no ACK to wait for and keep the one-shot echo resend
* Change: The compose bar's emoji, photo and voice buttons are now behind a single `+`, so the message field gets that space back — tap `+` to reveal all three, and it closes again once you have picked one. Hold-to-record and slide-to-cancel work exactly as before. Conversations without attachments (where only emoji applies) keep the emoji button in the bar rather than hiding one button behind another
* Feature: Statistics over any period — Settings › Statistics now has a window selector (1h / 24h / 7d / 30d / 90d / 1y / All) that drives every time-bounded panel at once: packet activity, path hash width, region scope, busiest channels, the activity table, and the noise floor. Chart buckets scale with the window, so a year reads as a shape rather than 8,760 hourly points. Noise-floor samples are now stored in the database instead of a 24h in-memory buffer, so the chart survives a restart and reaches back a year; wide windows show the mean with a min/max band behind it
* Feature: Repeat mesh packets from the companion — Settings › Radio now carries the same "act as a repeater" switch the phone apps have. When the radio's firmware reports repeat support, a "Repeat Mesh Packets" checkbox appears under Radio Parameters and relays traffic for other nodes while the radio still works as your companion. Firmware only relays on the shared off-grid frequencies, so the switch is checked against the frequencies the radio itself reports as allowed (433/869/918 MHz when it doesn't report any) and warns before a save the radio would reject. The flag rides along on the radio-parameters command, so a frequency or preset change never silently turns repeating off
* Feature: Bots workspace — a new top-level view (sidebar › Tools › Bots) merging meshcore-bot's functionality: the full meshcore-bot library as 40 built-in bots (weather, solar, mesh info & tracing, sports, fun, emergency alerts, admin tools…) seeded as editable Python scripts in the database, with per-bot settings panels, scope/limits, an in-app code editor, a sandboxed test console, and per-bot run history
* Feature: One bot, many triggers — keyword commands, cron schedules (5-field crontab + @presets, day-of-week 0=Monday), mesh events (new contact), and token-gated inbound webhooks (`POST /api/hooks/{slug}`); new `ctx` API supports cross-channel sends, DMs, persistent state, HTTP, geocoding, and i18n
* Feature: Scheduler tab — standalone cron messages to any channel with mesh-stat placeholders and optional region scoping
* Feature: Feeds tab — RSS/JSON-API subscriptions posting new items to channels, with format templates, previews, and an SSRF guard
* Feature: Bots dashboard, live engine log view (WebSocket), and Engine settings (command prefix, mentions, rate limits, language auto-detection with 10 ported locales, banned users, profanity filter, global admin list)
* Feature: Discord and Telegram one-way channel bridges as fanout integrations
* Feature: Multibyte Rollout panel in Settings › Statistics — node-level multibyte path adoption (contacts and repeaters by direct-route hop width), complementing the packet-level Path Hash Width chart
* Note: meshcore-bot's channelpause and reload commands are intentionally not ported — the workspace's per-bot enable toggles, the disable-all kill switch, and hot reload on save supersede them
* Change: The `help` bot names every trigger a command answers to. The command list spells the aliases out behind each command — `ping (test)`, `solar (hfcond/bands/aurora/kp)` — instead of printing one keyword per bot, and `help <command>` lists them all instead of stopping at the first six, so operator-added keywords and the words merged bots absorbed are discoverable from the mesh. The few bots that answer to a vocabulary rather than to alias names show a couple of examples and count the rest (`hello (hi/hey/+28)`) instead of spending 250 characters of airtime on one entry; `help <command>` still spells those out in full. The "Say 'help <command>' for details" pointer now leads the list in its first part instead of trailing it as a separate message, one transmission fewer
* Bug: The "Extra keywords" box on a bot's Triggers tab did nothing on any built-in bot. Keywords added there only reach a bot whose code declares a bare `@bot.on_keyword()` handler, and none of the 35 built-in command bots had one — the word saved, showed as a chip, and never fired. All of them carry one now, so you can teach `wx` to answer `forecast` or `dice` to answer `d20` without editing code. A word the bot's code already declares is refused with a message instead of being saved as a chip that could answer for the wrong command
* Change: The `mailbox` bot answers to the `mbx` keyword instead of watching every message for its own prefix, so it now shows up in the `help` command list like every other command. Its "The mailbox command prefix" setting is gone — the trigger word is declared in the bot's code, the same as every other built-in — and what still runs on every message is only the passive name → public-key learning that lets `mbx to <name>` address a node this companion has heard
* Change: Built-in bots no longer hand-roll message splitting — mailbox, help, ping, channels, sports, neighbors, repeater, trace, gwx, dice and wx now send long replies through `ctx.reply_split`, so answers that used to be cut off at ~180 characters go out whole as numbered `(i/n)` parts (and pack more per part on MCMP conversations)
* Change: Overlapping built-in bots merged, 52 down to 40 — `test` joined `ping` (one liveness check that also reports hops, region and clock offset), `cmd` joined `help`, `roll` joined `dice`, `worldcup`/`worldcup-live` joined `sports`, `hfcond`/`aurora` joined `solar` (they were fetching the same HamQSL document twice), and `joke`, `dadjoke`, `catfact`, `funfact`, `fortunes` and `magic8` became one `fun` bot with a per-source on/off setting. Merged-away bots are retired on the next startup: an enabled one switches its survivor on so the command keeps answering, and one you had edited or configured is kept — disabled and renamed `(retired) …` — instead of being deleted
* Change: Bots start scoped to `#bot` / `#bots` plus DMs instead of every channel — enabling a built-in no longer makes the node answer commands on Public and on every other channel it carries. The two hashtag keys are derived from their names, identical on every node, so the default works before you join the channels and starts answering the moment you do; widen or narrow it per bot under Bots › Settings › "Where it runs", where a scoped channel this node has not joined is now labelled as such. Existing bots that were still at the old "all channels" default **and still disabled** are retargeted on upgrade (migration 071); anything you enabled or scoped by hand is left exactly as it is
* Change: Every built-in bot now describes itself twice — the one-line summary the bots list always showed, plus a few lines of detail (what it answers to, what it needs configured, what it costs) shown together at the top of the bot's Settings tab, so you can tell what a bot does without reading its code. Custom bots get the same treatment by declaring `long_description` in their `BOT_META`
* Change: Settings › "MQTT & Automation" is now "Integrations"; legacy fanout Python bots migrate automatically into the Bots workspace (migration 064) and keep their exact behavior via the legacy `def bot(**kwargs)` wrapper

## [3.17.1] - 2026-07-26

* Feature: Auto-retry with flood for no-response-heard repeater login
* Misc: Optimize frontend data handling for improved performance
* Misc: Doc drift, test improvements, and library updates

## [3.17.0] - 2026-07-21

* Feature: Add toggleable UI tweak for hop width display inline on channel messages
* Feature: Launch packet analyzer from visualizer feed
* Feature: Add customizable date binning on map view
* Feature: Add repeater telemetry export as CSV
* Misc: Tidy up Github issue templates

## [3.16.2] - 2026-07-10

* Feature: Zero hop repeater region discover

## [3.16.1] - 2026-07-10

* Feature: Try using direct admin-binary fetch for repeater owner
* Feature: Add packet search to raw feed
* Feature: Add repeater region display
* Bug: Misc bugs around dm region scope + scope display, and flood-scope leak
* Misc: Add clearer error on missing privkey export for community MQTT
* Misc: Fix flaky test

## [3.16.0] - 2026-07-08

* Feature: Add incoming message region to bot kwargs
* Feature: Allow bots to send region scoped messages
* Feature: Show total neighbor count from repeater even if we don't successfully fetch all of them
* Feature: Add duty cycle setting display to repeaters
* Feature: Allow for empty-override regions
* Feature: Use request-scoped subscriptions for console commands (should make repeater comms much more reliable!)
* Bug: Clear out stale HA states
* Bug: Fix floating point gnarliness on recharts
* Bug: Be more forgiving around hashtag channel names
* Bug: More aggressive packet validity checking
* Bug: Defer chart render until node info drawer is done flying in
* Bug: Fix issue in gif rendering with mentions
* Misc: Suppress notification on expected JWT renewal community MQTT reconnect
* Misc: Add issue template

## [3.15.2] - 2026-06-23

* Bugfix: filter out geo from non-geo sensors, and publish gps for device tracking

## [3.15.1] - 2026-06-20

* Feature: Per-message + analyzer region tag support
* Feature: Sortable neighbor list in repeater pane
* Feature: Option to disable autoscroll on packet feed
* Feature: Bot globals
* Feature: Add draft support for Open gifs + reactions
* Bugfix: Use correct last-heard time for repeater recency
* Bugfix: Configurable VAPID subject for iOS web push
* Misc: Library updates, logging, test

## [3.15.0] - 2026-06-11

* Feature: Enhanced repeater telemetry with scrubbing and better extents
* Feature: Outbound message opt-in for Apprise
* Feature: Reverse-link button on trace pane
* Feature: Add recently traced contacts as own category in repeater pane
* Feature: More compact trace pane display
* Bugfix: Scavenge ACK codes for standalone acks, resolving issues with DM ack detection
* Bugfix: Proper timestamps for community MQTT
* Bugfix: Clearer packet history legend in packet view
* Misc: Add pubkey suffix to repeater neighbors
* Misc: Dependency bumps & test fixes

## [3.14.1] - 2026-06-01

* Feature: Enhance online documentation
* Feature: Chain nav to browser history state
* Feature: Add packet_hash to bot kwargs
* Bug: Fix amp/ma units for HA integration of LPP sensors
* Bug: Don't display blocked contacts on the map
* Bug: Don't trim trailing space from repeater console commands
* Bug: Make the trace pane not unusable with a bunch of hops or a bunch of recents
* Misc: Dependency bumps + test updates

## [3.14.0] - 2026-05-13

* Feature: Support active/intervalized contact telemetry gathering + HA forwarding
* Feature: Stable packet analyzer chart coloring
* Feature: Add packet scope to inscpection
* Feature: Support websocket path config for community mqtt
* Bugfix: Drop token renewal time to 1hr for more sensitive services
* Bugfix: Don't forward unparseable packets to communitya ggregators
* Bugfix: Persist login status for rooms
* Bugfix: Fix gap in repeater/contact/sensor non-ingest logic
* Misc: Revise hop-length buckets to reflect path bit width
* Misc: Remove autocomplete from textarea
* Misc: Test & Dependency updates

## [3.13.0] - 2026-04-30

* Feature: Error counts included in repeater telemetry
* Feature: RX error rate + percentage surfaced and tracked for repeaters
* Feature: Dynamic as-you-type text replacement for Cyrillic byte optimization
* Feature: Permit hourly checks for direct/routed repeaters
* Feature: Allow newlines in input
* Feature: Packet-send radio time added to packet analyzer
* Feature: Enable forced plaintext for Apprise
* Bugfix: Less annoying MQTT failure notifications with backoff
* Bugfis: Don't obscure input; use dvh everywhere
* Bugfix: Clearer save button for advert interval
* Misc: Library updates
* Misc: Rewrite 5xx to 4xx to avoid issues with proxies that don't react well to 503/504

## [3.12.3] - 2026-04-24

* Feature: Customizable Apprise strings
* Feature: Choose contact addition type
* Featuer: Make bulk-delete sortable by last-heard
* Misc: Bypass error on fail-to-unload-contact when it's not there
* Misc: Docs & test updates

## [3.12.2] - 2026-04-21

* Feature: Auto-disambiguate colliding LPP sensor names
* Feature: Radio config import/export
* Bugfix: Don't push stale firmware version/model on community MQTT
* Misc: Expose env vars in debug blob
* Misc: Longer linger for web push error
* Misc: Docs, test, & CI/CD improvements

## [3.12.1] - 2026-04-19

* Feature: Auto-evict/circular-buffer contact load mode (solves potential T-Beam issues)
* Feature: Channel mute
* Misc: HA Documentation improvements
* Misc: Bump deps & update tests
* Misc: Improve warnings around web push in untrusted contexts

## [3.12.0] - 2026-04-17

* Feature: Web Push -- get your mesh notifications on a locked phone or when your browser is closed!
* Feature: Add link to node from map display
* Feature: Map layers
* Feature: Better contact/channel selection for fanout
* Feature: Add glittering status dot option
* Feature: Add airtime math and average packets/min for repeater info displays
* Feature: Offer multiple timing intervals for repeater telemetry aurofetch
* Feature: Add ability to follow OS light/dark mode
* Bugfix: Clear 100% of messages from radio in fallback mode; don't stop at 100
* Bugfix: Don't stop DM retry just because the radio did not provide a radio ack on the wire
* Bugfix: Don't strip outgoing colons on DMs or room servers
* Bugfix: Patch statusbar overlap on PWA
* Bugfix: Patch default map upload URL
* Bugfix: Show learned path in routing override
* Bugfix: Centralize on "only means RF heard" for first_seen/last_seen
* Misc: Reduce frequency of time set failure chirping
* Misc: QoL improvements for Home Assistant integration
* Misc: Overhaul settings styling
* Misc: Documentation + tests updates

## [3.11.3] - 2026-04-12

* Bugfix: Add icons and screenshots for webmanifest
* Bugfix: Use incoming DMs, not just outgoing, for recency ranking for preferential radio contact load

## [3.11.2] - 2026-04-12

* Feature: Unread DMs are always at the top of the DM list no matter what
* Bugfix: Webmanifest needs withCredentials

## [3.11.1] - 2026-04-12

* Feature: Home Assistant MQTT fanout
* Feature: Add dummy service worker to enable PWA
* Bugfix: DB connection plurality issues
* Misc: Migration improvements
* Misc: Search keys from beginning

## [3.11.0] - 2026-04-10

* Feature: Radio health and contact data accessible on fanout bus
* Feature: Local node radio stats (voltage etc.) on WS health bus
* Feature: Battery indicator optional in status bar (configured in Local Settings)
* Bugfix: Fix same-second same-message collision in room servers
* Bugfix: Don't consume DM resend attempt if the radio was just busy
* Bugfix: Assume that a same-second same-message same-first-byte-key DM is more likely an echo than them sending the same message
* Bugfix: Multi-retry for flood scope restoration
* Misc: Testing & documentation improvements

## [3.10.0] - 2026-04-10

* Feature: Add Arch AUR package
* Feature: 72hr packet density view in statistics
* Feature: Add warnings for event loop selection for MQTT on Windows startup
* Bugfix: Bump Apprise to 1.9.9 to fix Matrix bug
* Misc: More memory-conscious on recent contact fetch
* Misc: Fix statistics pane e2e test

## [3.9.0] - 2026-04-06

* Feature: Add hop counts to hop-width selection options
* Feature: Show cached repeater telemetry inline in settings
* Feature: Retain recent traces and make them click-to-re-run
* Feature: Autofocus channel/DM textbox on desktop
* Feature: Favorites on the radio are now imported as favorites
* Bugfix: Be clearer on issue identification for missing HTTPS context in channel finder
* Bugfix: Don't use sender timestamp for message sequence display
* Bugfix: Function on subdomains happily
* Misc: Be gentler, room s/cracker/finder/
* Misc: Test and frontend correctness & test fixes
* Misc: Don't repeat clock sync failure logs
* Misc: Make warning in readme clearer about taking over the radio
* Misc: Improve readme phrasings
* Misc: Better y-axis selection for battery read-out
* Misc: Provide clearer warning on docker setup without docker installed
* Misc: Default visualizer stale pruning to on/5 minutes
* Misc: Migrate favorites to better storage pattern
* Misc: Provide dumper script for API + WS interfaces for prep for HA integration

## [3.8.0] - 2026-04-03

* Feature: Per-channel hop width override
* Feature: Intervalized repeater telemetry collection
* Feature: Auto-resend option for byte-perfect resends on no repeater echo
* Feature: Attach RSSI/SNR to received packets
* Feature: Add motion packet display to map
* Feature: Map dark mode
* Bugfix: Make DB indices more useful around capitalization
* Misc: Bump required Python to 3.11
* Misc: Performance, documentation, and test improvements
* Misc: More yields during long radio operations
* Misc: Dead code & crufty test removal
* Misc: Remove all but stub frontend favorites migration for very very old versions

## [3.7.1] - 2026-04-02

* Feature: Redact Apprise URLs to prevent sensitive information disclosure

## [3.7.0] - 2026-04-02

* Feature: Repeater battery tracking
* Feature: Repeater info pane just like contacts
* Feature: Make repeaters blockable
* Feature: Add new-node advert blocking
* Feature: Add bulk deletion interface
* Feature: Bulk room add on alt+click of new channel button
* Feature: More info in debug endpoint
* Bugfix: Be more conservative around radio load limits and don't exceed radio-reported capacity
* Misc: Default auto-DM decrypt to true
* Misc: Reorganize some settings panes
* Misc: Enable FK pragma
* Misc: Various performance and correctness fixes
* Misc: Correct TCP default port

## [3.6.7] - 2026-03-31

* Misc: Remove armv7 (for now)

## [3.6.6] - 2026-03-31

* Misc: Please I'm begging for the build scripts to be working now

## [3.6.5] - 2026-03-31

* Bugfix: Maybe fix problem with publish script

## [3.6.4] - 2026-03-31

* Feature: Clarify New Channel/Contact button
* Bugfix: Rename "Best RSSI" to "Strongest Neighbor"
* Bugfix: Improve layout of Trace pane
* Misc: Docker setup improvements

## [3.6.3] - 2026-03-30

* Feature: Add multi-byte trace
* Feature: Show node name on discovered node if we know it
* Feature: Add docker installation script
* Feature: Add historical noise floor to stats
* Feature: Add trace tool
* Bugfix: 100x performance on statistics endpoint with indices and better queries
* Misc: Performance and correctness improvements for backend-of-the-frontend
* Misc: Reorganize scripts

## [3.6.2] - 2026-03-29

* Feature: Be more flexible about timing and volume of full contact offload
* Feature: Improve room server and repeater ops to be much more clearer about auth status
* Feature: Show last error status on integrations
* Feature: Push multi-platform docker builds
* Bugfix: Fix advert interval time unit display
* Bugfix: Don't cast RSSI/SNR to string for community MQTT
* Bugfix: Map uploader follows redirect
* Misc: Thin out unnecessary cruft in unreads endpoint
* Misc: Fall back gracefully if linked to an unknown contact

## [3.6.1] - 2026-03-26

* Feature: MeshCore Map integration
* Feature: Add warning screen about bots
* Feature: Favicon reflects unread message state
* Feature: Show hop map in larger modal
* Feature: Add prebuilt frontend install script
* Feature: Add clean service installer script
* Feature: Swipe in to show menu
* Bugfix: Invalid backend API path serves error, not fallback index
* Bugfix: Fix some spacing/page height issues
* Misc: Misc. bugfixes and performance and test improvements

## [3.6.0] - 2026-03-22

* Feature: Add incoming-packet analytics
* Feature: BYOPacket for analysis
* Feature: Add room activity to stats view
* Bugfix: Handle Heltec v3 serial noise
* Misc: Swap repeaters and room servers for better ordering

## [3.5.0] - 2026-03-19

* Feature: Add room server alpha support
* Feature: Add option to force-reset node clock when it's too far ahead
* Feature: DMs auto-retry before resorting to flood
* Feature: Add impulse zero-hop advert
* Feature: Utilize PATH packets to correctly source a contact's route
* Feature: Metrics view on raw packet pane
* Feature: Metric, Imperial, and Smoots are now selectable for distance display
* Feature: Allow favorites to be sorted
* Feature: Add multi-ack support
* Feature: Password-remember checkbox on repeaters + room servers
* Bugfix: Serialize radio disconnect in a lock
* Bugfix: Fix contact bar layout issues
* Bugfix: Fix sidebar ordering for contacts by advert recency
* Bugfix: Fix version reporting in community MQTT
* Bugfix: Fix Apprise duplicate names
* Bugfix: Be better about identity resolution in the stats pane
* Misc: Docs, test, and performance enhancements
* Misc: Don't prompt "Are you sure" when leaving an unedited integration
* Misc: Log node time on startup
* Misc: Improve community MQTT error bubble-up
* Misc: Unread DMs always have a red unread counter
* Misc: Improve information in the debug view to show DB status

## [3.4.1] - 2026-03-16

* Bugfix: Improve handling of version information on prebuilt bundles
* Bugfix: Improve frontend usability on disconnected radio
* Misc: Docs and readme updates
* Misc: Overhaul DM ingest and frontend state handling

## [3.4.0] - 2026-03-16

* Feature: Add radio model and stats display
* Feature: Add prebuilt frontends, then deleted that and moved to prebuilt release artifacts
* Bugfix: Misc. frontend performance and correctness fixes
* Bugfix: Fix same-second same-content DM send collition
* Bugfix: Discard clearly-wrong GPS data
* Bugfix: Prevent repeater clock skew drift on page nav
* Misc: Use repeater's advertised location if we haven't loaded one from repeater admin
* Misc: Don't permit invalid fanout configs to be saved ever`

## [3.3.0] - 2026-03-13

* Feature: Use dashed lines to show collapsed ambiguous router results
* Feature: Jump to unread
* Feature: Local channel management to prevent need to reload channel every time
* Feature: Debug endpoint
* Feature: Force-singleton channel management
* Feature: Local node discovery
* Feature: Node routing discovery
* Bugfix: Don't tell users to us npm ci
* Bugfix: Fallback polling dm message persistence
* Bugfix: All native-JS inputs are now modals
* Bugfix: Same-second send collision resolution
* Bugfix: Proper browser updates on resend
* Bugfix: Don't use last-heard when we actually want last-advert for path discovery for nodes
* Bugfix: Don't treat prefix-matching DM echoes as acks like we do for channel messages
* Misc: Visualizer data layer overhaul for future map work
* Misc: Parallelize docker tests

## [3.2.0] - 2026-03-12

* Feature: Improve ambiguous-sender DM handling and visibility
* Feature: Allow for toggling of node GPS broadcast
* Feature: Add path width to bot and move example to full kwargs
* Feature: Improve node map color contrast
* Bugfix: More accurate tracking of contact data
* Bugfix: Misc. frontend performance and bugfixes
* Misc: Clearer warnings on user-key linkage
* Misc: Documentation improvements

## [3.1.1] - 2026-03-11

* Feature: Add basic auth
* Feature: SQS fanout
* Feature: Enrich contact info pane
* Feature: Search operators for node and channel
* Feature: Pause radio connection attempts from Radio settings
* Feature: New themes! What a great use of time!
* Feature: Github workflows runs for validation
* Bugfix: More consistent log format with times
* Bugfix: Patch meshcore_py bluetooth eager reconnection out during pauses

## [3.1.0] - 2026-03-11

* Feature: Add basic auth
* Feature: SQS fanout
* Feature: Enrich contact info pane
* Feature: Search operators for node and channel
* Feature: Pause radio connection attempts from Radio settings
* Feature: New themes! What a great use of time!
* Feature: Github workflows runs for validation
* Bugfix: More consistent log format with times
* Bugfix: Patch meshcore_py bluetooth eager reconnection out during pauses

## [3.0.0] - 2026-03-10

* Feature: Custom regions per-channel
* Feature: Add custom contact pathing
* Feature: Corrupt packets are more clear that they're corrupt
* Feature: Better, faster patterns around background fetching with explicit opt-in for recurring sync if the app detects you need it
* Feature: More consistent icons
* Feature: Add per-channel local notifications
* Feature: New themes
* Feature: Massive codebase refactor and overhaul
* Bugfix: Fix packet parsing for trace packets
* Bugfix: Refetch channels on reconnect
* Bugfix: Load All on repeater pane on mobile doesn't extend into lower text
* Bugfix: Timestamps in logs
* Bugfix: Correct wrong clock sync command
* Misc: Improve bot error bubble up
* Misc: Update to non-lib-included meshcore-decoder version
* Misc: Revise refactors to be more LLM friendly
* Misc: Fix script executability
* Misc: Better logging format with timestamp
* Misc: Repeater advert buttons separate flood and one-hop
* Misc: Preserve repeater pane on navigation away
* Misc: Clearer iconography and coloring for status bar buttons
* Misc: Search bar to top bar

## [2.7.9] - 2026-03-08

* Bugfix: Don't obscure new integration dropdown on session boundary

## [2.7.8] - 2026-03-08

* Bugfix: Improve frontend asset resolution and fixup the build/push script

## [2.7.1] - 2026-03-08

* Bugfix: Fix historical DM packet length passing
* Misc: Follow better inclusion patterns for the patched meshcore-decoder and just publish the dang package
* Misc: Patch a bewildering browser quirk that cause large raw packet lists to extend past the bottom of the page

## [2.7.0] - 2026-03-08

* Feature: Multibyte path support
* Feature: Add multibyte statistics to statistics pane
* Feature: Add path bittage to contact info pane
* Feature: Put tools in a collapsible

## [2.6.1] - 2026-03-08

* Misc: Fix busted docker builds; we don't have a 2.6.0 build sorry

## [2.6.0] - 2026-03-08

* Feature: A11y improvements
* Feature: New themes
* Feature: Backfill channel sender identity when available
* Feature: Modular fanout bus, including Webhooks, more customizable community MQTT, and Apprise
* Bugfix: Unreads now respect blocklist
* Bugfix: Unreads can't accumulate on an open thread
* Bugfix: Channel name in broadcasts
* Bugfix: Add missing httpx dependency
* Bugfix: Improvements to radio startup frontend-blocking time and radio status reporting
* Misc: Improved button signage for app movement
* Misc: Test, performance, and documentation improvements

## [2.5.0] - 2026-03-05

* Feature: Far better accessibility across the app (with far to go)
* Feature: Add community MQTT stats reporting, and improve over a few commits
* Feature: Color schemes and misc. settings reorg
* Feature: Add why-active to filtered nodes
* Feature: Add channel and contact info box
* Feature: Add contact blocking
* Feature: Add potential repeater path map display
* Feature: Add flood scoping/regions
* Feature: Global message search
* Feature: Fully safe bot disable
* Feature: Add default #remoteterm channel (lol sorry I had to)
* Feature: Custom recency pruning in visualizer
* Bugfix: Be more cautious around null byte stripping
* Bugfix: Clear channel-add interface on not-add-another
* Bugfix: Add status/name/MQTT LWT
* Bugfix: Channel deletion propagates over WS
* Bugfix: Show map location for all nodes on link, not 7-day-limited
* Bugfix: Hide private key channel keys by default
* Misc: Logline to show if cleanup loop on non-sync'd meshcore radio links fixes anything
* Misc: Doc, changelog, and test improvements
* Misc: Add, and remove, package lock (sorry Windows users)
* Misc: Don't show mark all as read if not necessary
* Misc: Fix stale closures and misc. frontend perf/correctness improvements
* Misc: Add Windows startup notes
* Misc: E2E expansion + improvement
* Misc: Move around visualizer settings

## [2.4.0] - 2026-03-02

* Feature: Add community MQTT reporting (e.g. LetsMesh.net)
* Misc: Build scripts and library attribution
* Misc: Add sign of life to E2E tests

## [2.3.0] - 2026-03-01

* Feature: Click path description to reset to flood
* Feature: Add MQTT publishing
* Feature: Visualizer remembers settings
* Bugfix: Fix prefetch usage
* Bugfix: Fixed an issue where busy channels can result in double-display of incoming messages
* Misc: Drop py3.12 requirement
* Misc: Performance, documentation, test, and file structure optimizations
* Misc: Add arrows between route nodes on contact info
* Misc: Show repeater path/type in title bar

## [2.2.0] - 2026-02-28

* Feature: Track advert paths and use to disambiguate repeater identity in visualizer
* Feature: Contact info pane
* Feature: Overhaul repeater interface
* Bugfix: Misc. frontend rendering + perf improvements
* Bugfix: Better behavior around radio locking and autofetch/polling
* Bugfix: Clear channel name field on new-channel modal tab change
* Bugfix: Repeater inforbox can scroll
* Bugfix: Better handling of historical DM encrypts
* Bugfix: Handle errors if returned in prefetch phase
* Misc: Radio event response failure is logged/surfaced better
* Misc: Improve test coverage and remove dead code
* Misc: Documentation and errata improvements
* Misc: Database storage optimization

## [2.1.0] - 2026-02-23

* Feature: Add ability to remember last-used channel on load
* Feature: Add `docker compose` support (thanks @suymur !)
* Feature: Better-aligned favicon (lol)
* Bugfix: Disable autocomplete on message field
* Bugfix: Legacy hash restoration on page load
* Bugfix: Align resend buttons in pathing modal
* Bugfix: Update README.md (briefly), then docker-compose.yaml, to reflect correct docker image host
* Bugfix: Correct settings pane scroll lock on zoom (thanks @yellowcooln !)
* Bugfix: Improved repeater comms on busy meshes
* Bugfix: Drain before autofetch from radio
* Bugfix: Fix, or document exceptions to, sub-second resolution message failure
* Bugfix: Improved handling of radio connection, disconnection, and connection-aliveness-status
* Bugfix: Force server-side keystore update when radio key changes
* Bugfix: Reduce WS churn for incoming message handling
* Bugfix: Fix content type signalling for irrelevant endpoints
* Bugfix: Handle stuck post-connect failure state
* Misc: Documentation & version parsing improvements
* Misc: Hide char counter on mobile for short messages
* Misc: Typo fixes in docs and settings
* Misc: Add dynamic webmanifest for hosts that can support it
* Misc: Improve DB size via dropping unnecessary uniqs, indices, vacuum, and offering ability to drop historical matches packets
* Misc: Drop weird rounded bounding box for settings
* Misc: Move resend buttons to pathing modal
* Misc: Improved comments around database ownership on *nix systems
* Misc: Move to SSoT for message dedupe on frontend
* Misc: Move DM ack clearing to standard poll, and increase hold time between polling
* Misc: Holistic testing overhaul

## [2.0.1] - 2026-02-16

* Bugfix: Fix missing trigger condition on statistics pane expansion on mobile

## [2.0.0] - 2026-02-16

* Feature: Frontend UX + log overhaul
* Bugfix: Use contact object from DB for broadcast rather than handrolling
* Bugfix: Fix out of order path WS messages overwriting each other
* Bugfix: Make broadcast timestamp match fallback logic used in storage code
* Bugfix: Fix repeater command timestamp selection logic
* Bugfix: Use actual pubkey matching for path update, and don't action serial path update events (use RX packet)
* Bugfix: Add missing radio operation locks in a few spots
* Bugfix: Fix dedupe for frontend raw packet delivery (mesh visualizer much more active now!)
* Bugfix: Less aggressive dedupe for advert packets (we don't care about the payload, we care about the path, duh)
* Bugfix: `ctx.reply_split` sized channel parts against a flat byte budget that ignored the `"<name>: "` prefix the firmware prepends, so every part overran the frame and had its tail silently dropped — an over-long MCMP part decodes short rather than erroring. It now uses the same per-target budget as image sends and the compose counter (a full frame on DMs, minus the radio name and separator on channels)
* Misc: Visualizer layout refinement & option labels

## [1.10.0] - 2026-02-16

* Feature: Collapsible sidebar sections with per-section unread badge (thanks @rgregg !)
* Feature: 3D mesh visualizer
* Feature: Statistics pane
* Feature: Support incoming/outgoing indication for bot invocations
* Feature: Quick byte-perfect message resend if you got unlucky with repeats (thanks @rgregg -- we had a parallel implementation but I appreciate your work!)
* Bugfix: Fix top padding out outgoing message
* Bugfix: Frontend performance, appearance, and Lighthouse improvements (prefetches, form labelling, contrast, channel/roomlist changes)
* Bugfix: Multiple-sent messages had path appearing delays until rerender
* Bugfix: Fix ack/message race condition that caused dropped ack displays until rerender
* Misc: Dedupe contacts/rooms by key and not name to prevent name collisions creating unreachable conversations
* Misc: s/stopped/idle/ for room finder

## [1.9.3] - 2026-02-12

* Feature: Upgrade the room finder to support two-word rooms

## [1.9.2] - 2026-02-12

* Feature: Options dialog sucks less
* Bugfix: Move tests to isolated memory DB
* Bugfix: Mention case sensitivity
* Bugfix: Stale header retention on settings page view
* Bugfix: Non-isolated path writing
* Bugfix: Nullable contact fields are now passed as real nulls
* Bugfix: Look at all fields on message reconcile, not just text
* Bugfix: Make mark-all-as-read atomic
* Misc: Purge unused WS handlers from back when we did chans and contacts over WS, not API
* Misc: Massive test and AGENTS.md overhauls and additions

## [1.9.1] - 2026-02-10

* Feature: Contacts and channels use keys, not names
* Bugfix: Fix falsy casting of 0 in lat lon and timing data
* Bugfix: Show message length in bytes, not chars
* Bugfix: Fix phantom unread badges on focused convos
* Misc: Bot invocation to async
* Misc: Use full key, not prefix, where we can

## [1.9.0] - 2026-02-10

* Feature: Favorited contacts are preferentially loaded onto the radio
* Feature: Add recent-message caching for fast switching
* Feature: Add echo paths modal when echo-heard checkbox is clicked
* Feature: Add experimental byte-perfect double-send for bad RF environments to try to punch the message out
Frontend: Better styling on echo + message path display
* Bugfix: Prevent frontend static file serving path traversal vuln
* Bugfix: Safer prefix-claiming for DMs we don't have the key for
* Bugfix: Prevent injection from mentions with special characters
* Bugfix: Fix repeaters comms showing in wrong channel when repeater operations are in flight and the channel is changed quickly
* Bugfix: App can boot and test without a frontend dir
* Misc: Improve and consistent-ify (?) backend radio operation lock management
* Misc: Frontend performance and safety enhancements
* Misc: Move builds to non-bundled; usage requires building the Frontend
* Misc: Update tests and agent docs

## [1.8.0] - 2026-02-07

* Feature: Single hop ping
* Feature: PWA viewport fixes(thanks @rgregg)
Feature (?): No frontend distribution; build it yourself ;P
* Bugfix: Fix channel message send race condition (concurrent sends could corrupt shared radio slot)
* Bugfix: Fix TOCTOU race in radio reconnect (duplicate connections under contention)
* Bugfix: Better guarding around reconnection
* Bugfix: Duplicate websocket connection fixes
* Bugfix: Settings tab error cleanliness on tab swap
* Bugfix: Fix path traversal vuln
UI: Swap visualizer legend ordering (yay prettier)
* Misc: Perf and locking improvements
* Misc: Always flood advertisements
* Misc: Better packet dupe handling
* Misc: Dead code cleanup, test improvements

## [1.7.1] - 2026-02-03

* Feature: Clickable hyperlinks
* Bugfix: More consistent public key normalization
* Bugfix: Use more reliable cursor paging
* Bugfix: Fix null timestamp dedupe failure
* Bugfix: More consistent prefix-based message claiming on key receipt
* Misc: Bot can respond to its own messages
* Misc: Additional tests
* Misc: Remove unneeded message dedupe logic
* Misc: Resync settings after radio settings mutation

## [1.7.0] - 2026-01-27

* Feature: Multi-bot functionality
* Bugfix: Adjust bot code editor display and add line numbers
* Bugfix: Fix clock filtering and contact lookup behavior bugs
* Bugfix: Fix repeater message duplication issue
* Bugfix: Correct outbound message timestamp assignment (affecting outgoing messages seen as incoming)
UI: Move advertise button to identity tab
* Misc: Clarify fallback functionality for missing private key export in logs

## [1.6.0] - 2026-01-26

* Feature: Visualizer: extract public key from AnonReq, add heuristic repeater disambiguation, add reset button, draggable nodes
* Feature: Customizable advertising interval
* Feature: In-app bot setup
* Bugfix: Force contact onto radio before DM send
* Misc: Remove unused code

## [1.5.0] - 2026-01-19

* Feature: Network visualizer

## [1.4.1] - 2026-01-19

* Feature: Add option to attempt historical DM decrypt on new-contact advertisement (disabled by default)
* Feature: Server-side preference management for favorites, read status, etc.
UI: More compact hop labelling
* Bugfix: Misc. race conditions and websocket handling
* Bugfix: Reduce fetching cadence by loading all contact data at start to prevent fetches on advertise-driven update

## [1.4.0] - 2026-01-18

UI: Improve button layout for room searcher
UI: Improve favicon coloring
UI: Improve status bar button layout on small screen
* Feature: Show multi-path hop display with distance estimates
* Feature: Search rooms and contacts by key, not just name
* Bugfix: Historical DM decryption now works as expected
* Bugfix: Don't double-set active conversation after addition; wait for backend room name normalization

## [1.3.1] - 2026-01-17

UI: Rework restart handling
* Feature: Add `dutycyle_start` command to logged-in repeater session to start five min duty cycle tracking
Bug: Improve error message rendering from server-side errors
UI: Remove octothorpe from channel listing

## [1.3.0] - 2026-01-17

* Feature: Rework database schema to drop unnecessary columns and dedupe payloads at the DB level
* Feature: Massive frontend settings overhaul. It ain't gorgeous but it's easier to navigate.
* Feature: Drop repeater login wait time; vestigial from debugging a different issue

## [1.2.1] - 2026-01-17

Update: Update meshcore-hashtag-cracker to include sender-identification correctness check

## [1.2.0] - 2026-01-16

* Feature: Add favorites

## [1.1.0] - 2026-01-14

* Bugfix: Use actual pathing data from advertisements, not just always flood (oops)
* Bugfix: Autosync radio clock periodically to prevent drift (would show up most commonly as issues with repeater comms)

## [1.0.3] - 2026-01-13

* Bugfix: Add missing test management packages
* Improvement: Drop unnecessary repeater timeouts, and retain timeout for login only -- repeater ops are faster AND more reliable!

## [1.0.2] - 2026-01-13

* Improvement: Add delays between router ops to prevent traffic collisions

## [1.0.1] - 2026-01-13

* Bugixes: Cleaner DB shutdown, radio reconnect contention, packet dedupe garbage removal

## [1.0.0] - 2026-01-13

* Initial full release!

