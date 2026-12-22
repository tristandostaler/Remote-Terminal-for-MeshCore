# Changelog

Only what changed in each Home Assistant version. The full project history is in the
[main changelog](https://github.com/tristandostaler/Remote-Terminal-for-MeshCore/blob/main/CHANGELOG.md).

## 1.44.0

- **Install and update from GitHub.** Add `https://github.com/tristandostaler/Remote-Terminal-for-MeshCore` under **Settings → Apps → App store → ⋮ → Repositories** and Home Assistant offers every new version by itself; no more pulling the code by hand. If RemoteTerm is already installed from the local apps folder, the version from GitHub is a separate app: see "Moving from a local install" in the documentation to bring your data over.
- **Open RemoteTerm from the sidebar.** Turn on **Show in sidebar**. Home Assistant handles the sign-in, and only administrators see it. The direct Web UI port still works if you set one under **Network**.
- **The options have readable names and descriptions** on the Configuration tab.
- **32-bit systems (armhf, armv7, i386) are no longer listed.** The app could not be built on them any more.
