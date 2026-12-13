# ASUS TUF Keyboard Sync

Syncs your **ASUS TUF** laptop's RGB keyboard to your screen in real time.

## Windows
1. **Settings → Personalization → Dynamic Lighting → OFF**
2. **Armoury Crate → Lighting → Static** *(turn off Aura Sync)*
3. Open **`windows/`** → double-click **`install_rgb.bat`**
4. Open **Command Prompt** anywhere and type **`rgb`** *(or double-click **`windows/start_keyboard_sync.bat`** to run silently in the background, and **`windows/stop_keyboard_sync.bat`** to stop it)*
- **Update:** double-click **`windows/update_rgb.bat`** · **Uninstall:** double-click **`windows/uninstall_rgb.bat`**

## Linux
```bash
cd linux
chmod +x *.sh && ./install_rgb.sh
rgb
```
- **Update:** `./linux/update_rgb.sh` · **Uninstall:** `./linux/uninstall_rgb.sh`

---

- Pick monitor (if 2+) and mode (**1 = Vibrant**, **2 = Average**).
- **`Fn + Up / Down`** adjusts brightness · **`Ctrl + C`** stops.
