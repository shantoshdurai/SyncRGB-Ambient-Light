# ASUS TUF Keyboard Sync

Syncs your **ASUS TUF** laptop's RGB keyboard to your screen in real time.

## Windows
1. **Settings → Personalization → Dynamic Lighting → OFF**
2. **Armoury Crate → Lighting → Static** *(turn off Aura Sync)*
3. Open **`windows/`** → double-click **`install_rgb.bat`**
4. Open **Command Prompt** anywhere and type **`rgb`** *(or double-click **`windows/start_keyboard_sync.bat`** to run silently in the background, and **`windows/stop_keyboard_sync.bat`** to stop it)*

## Linux
```bash
cd linux
chmod +x install_rgb.sh && ./install_rgb.sh
rgb
```

- Pick monitor (if 2+) and mode (**1 = Vibrant**, **2 = Average**).
- **`Fn + Up / Down`** adjusts brightness · **`Ctrl + C`** stops.
- To update to the latest version: double-click **`windows/update_rgb.bat`**.
- To uninstall & remove the folder: double-click **`windows/uninstall_rgb.bat`**.
