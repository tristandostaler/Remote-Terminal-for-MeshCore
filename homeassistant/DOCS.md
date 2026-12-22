# RemoteTerm for MeshCore Advanced

## Getting started

1. On the **Configuration** tab, set the **Radio address** and **Radio port** of your WiFi (TCP) companion radio.
2. Start the app and turn on **Show in sidebar**.
3. Open **RemoteTerm** from the sidebar. Only Home Assistant administrators see it, because anyone who can open RemoteTerm can run Python bots.

Give RemoteTerm the radio to itself: a companion radio normally accepts one connection at a time. To use other MeshCore apps as well, turn on the **Virtual companion node** and connect them to Home Assistant's address on port 5000 (change or clear the port under **Network**). It has no password, so only use it on a network you trust.

You can also open the web UI without Home Assistant by setting a port for `8000/tcp` under **Network**. That port has no sign-in either.

To get radio, repeater and contact entities in Home Assistant, see the [Home Assistant integration guide](https://github.com/tristandostaler/Remote-Terminal-for-MeshCore/blob/main/README_HA.md).

## Updates

Home Assistant offers new versions on its own; it can take a few hours to notice one. To look right away, use **App store → ⋮ → Check for updates**. The app is built on your device, which takes several minutes on a Raspberry Pi.

## Where your data is stored

Messages, contacts, settings, bots and downloaded AI models are in the app's own config folder:

```
/addon_configs/67e74247_remoteterm/
```

Newer Home Assistant versions may show it as `/app_configs/...`. Updates and restarts keep it, and Home Assistant backups include it.

## Moving from a local install

RemoteTerm installed from the local apps folder (`/addons`) and RemoteTerm installed from GitHub are two separate apps, each with its own data and options. To move:

1. In the old app, open **Configuration → ⋮ → Edit in YAML** and copy the options.
2. **Stop** the old app and turn off **Start on boot**. Do not uninstall it yet.
3. Add the GitHub repository, install RemoteTerm from it, and paste the options. Do not start it yet.
4. In a terminal (the SSH app), copy the data:

   ```
   mkdir -p /addon_configs/67e74247_remoteterm
   cp -a /addon_configs/local_remoteterm/. /addon_configs/67e74247_remoteterm/
   ```

5. Start the new app and check that your messages and contacts are there.
6. Uninstall the old app and delete its folder from `/addons`.

If the new app was already started, stop it and empty its folder before copying, so its new database is not mixed with the old one.
