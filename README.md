# SyncRGB Ambient Light

Pick what you want to sync:

| Folder | What it does |
|---|---|
| **[`asus-keyboard-sync/`](asus-keyboard-sync/)** | Syncs your **ASUS TUF** laptop's RGB keyboard to your screen |
| **[`phone-screen-sync/`](phone-screen-sync/)** | Streams your screen color to any **phone / tablet browser** |

---

## Video Tutorial

[![Watch Setup & Demo Video](https://img.youtube.com/vi/KMOI0EPB4qE/hqdefault.jpg)](https://youtu.be/KMOI0EPB4qE)

Watch on YouTube: https://youtu.be/KMOI0EPB4qE *(Credit to the community creator for making this setup tutorial!)*

---

## Quick Start (ASUS TUF Keyboard)

- **Windows:**
  1. Turn **OFF** **Settings → Personalization → Dynamic Lighting** and set **Armoury Crate → Static** *(Aura Sync OFF)*.
  2. Download ZIP → extract → open `asus-keyboard-sync/windows/` → double-click **`install_rgb.bat`**.
  3. Open **Command Prompt** anywhere and type **`rgb`**.
- **Linux:**
  ```bash
  git clone https://github.com/shantoshdurai/SyncRGB-Ambient-Light.git
  cd SyncRGB-Ambient-Light/asus-keyboard-sync/linux
  chmod +x install_rgb.sh && ./install_rgb.sh && rgb
  ```

> **Supported laptops:** ASUS TUF Gaming / Dash (`F15`, `F17`, `A15`, `A17`) on Windows 10/11 and Linux (`asus-nb-wmi`). Updates RAM only (safe for BIOS memory).

<details>
<summary>Options &amp; troubleshooting</summary>

- `rgb --mode vibrant` / `rgb --mode average` — Skip mode prompt
- `rgb --monitor 0` — Skip monitor prompt (`0` = primary, `1` = secondary)
- `rgb --exit-color "#00c8ff"` — Set a static color on exit
- `rgb --bios-apply` — Use `0xB4` if your TUF BIOS ignores `0xB3`
- **Keys not changing?** Turn off **Windows Dynamic Lighting** + **Armoury Crate Aura Sync**, and press **`Fn + Up`**.

</details>
