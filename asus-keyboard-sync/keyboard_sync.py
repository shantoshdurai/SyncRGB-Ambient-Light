"""Real-time ambient screen color sync for ASUS TUF F15 keyboard RGB.

Captures the dominant color of your screen in real time (DXCam on Windows,
Grim/MSS fallback) and directly drives the built-in ASUS TUF RGB keyboard
via ATKACPI—no web server or network streaming required.
"""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import subprocess
import sys
import time
from typing import Iterator, Optional, Tuple

import numpy as np

from tuf_keyboard import TufKeyboardController, TufKeyboardError, parse_hex_color

try:
    import dxcam
except Exception:
    dxcam = None

try:
    import mss
except Exception:
    mss = None


def boost_color(
    r: float,
    g: float,
    b: float,
    *,
    saturation: float = 1.6,
    dark_threshold: float = 12.0,
    brightness_gain: float = 2.2,
    gamma: float = 0.85,
    normalize: bool = False,
) -> Tuple[int, int, int]:
    """Boost color vibrancy while preserving screen intensity (unless normalize=True)."""
    max_val = max(r, g, b)
    if max_val < dark_threshold:
        return (0, 0, 0)

    # Normalize hue to 0..255 first so saturation boost works consistently
    inv = 255.0 / max_val
    nr = r * inv
    ng = g * inv
    nb = b * inv

    min_val = min(nr, ng, nb)
    sr = max(0.0, (nr - min_val) * saturation + min_val)
    sg = max(0.0, (ng - min_val) * saturation + min_val)
    sb = max(0.0, (nb - min_val) * saturation + min_val)

    # Re-clamp saturated hue to 255 max
    sat_max = max(sr, sg, sb, 1e-6)
    sr = sr * (255.0 / sat_max)
    sg = sg * (255.0 / sat_max)
    sb = sb * (255.0 / sat_max)

    if normalize:
        scale = 1.0
    else:
        # Preserve screen intensity with gentle gamma so dark scenes stay dim/off
        scale = min(1.0, ((max_val / 255.0) ** gamma) * brightness_gain)

    return (
        min(255, max(0, int(round(sr * scale)))),
        min(255, max(0, int(round(sg * scale)))),
        min(255, max(0, int(round(sb * scale)))),
    )


def extract_vibrant_rgb(
    frame: np.ndarray,
    *,
    is_bgr: bool,
    crop_ratio: float = 0.15,
    step: int = 40,
) -> Tuple[float, float, float]:
    """Extract the dominant vibrant hue (Material You style), ignoring black/white."""
    height, width = frame.shape[:2]
    crop_y = int(height * crop_ratio)
    crop_x = int(width * 0.05)
    y0, y1 = (crop_y, height - crop_y) if crop_y * 2 < height else (0, height)
    x0, x1 = (crop_x, width - crop_x) if crop_x * 2 < width else (0, width)

    region = frame[y0:y1:step, x0:x1:step, :3]
    px = region.reshape(-1, 3).astype(np.float32)
    if is_bgr:
        px = px[:, ::-1]

    r, g, b = px[:, 0], px[:, 1], px[:, 2]
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    chroma = mx - mn
    scene_v = float(np.mean(mx))

    # Ignore near-black, near-white, and neutral grey pixels
    mask = (chroma >= 12.0) & (mx >= 16.0)
    if np.count_nonzero(mask) < max(3, len(px) // 60):
        return float(np.mean(r)), float(np.mean(g)), float(np.mean(b))

    cr, cg, cb = r[mask], g[mask], b[mask]
    cc, cmx = chroma[mask], mx[mask]

    hue = np.zeros_like(cc)
    m_r = cmx == cr
    m_g = (~m_r) & (cmx == cg)
    m_b = (~m_r) & (~m_g)
    hue[m_r] = ((cg[m_r] - cb[m_r]) / cc[m_r]) % 6.0
    hue[m_g] = ((cb[m_g] - cr[m_g]) / cc[m_g]) + 2.0
    hue[m_b] = ((cr[m_b] - cg[m_b]) / cc[m_b]) + 4.0

    bins = 18  # 20-degree hue buckets
    bin_idx = np.clip((hue * (bins / 6.0)).astype(np.int32), 0, bins - 1)
    weights = cc * (0.4 + 0.6 * (cmx / 255.0))

    hist = np.bincount(bin_idx, weights=weights, minlength=bins)
    win = int(np.argmax(hist))

    diff = np.abs(bin_idx - win)
    near = (diff <= 1) | (diff >= bins - 1)
    w_near = weights[near]
    w_sum = float(np.sum(w_near))
    vr = float(np.sum(cr[near] * w_near) / w_sum)
    vg = float(np.sum(cg[near] * w_near) / w_sum)
    vb = float(np.sum(cb[near] * w_near) / w_sum)

    # Blend scene intensity with vibrant pixel brightness so dark scenes stay moody
    # while bright colors still hit full peak LED brightness
    vib_v = max(vr, vg, vb, 1.0)
    target_v = 0.25 * scene_v + 0.75 * vib_v
    scale = target_v / vib_v
    return vr * scale, vg * scale, vb * scale


def average_frame_rgb(
    frame: np.ndarray,
    *,
    is_bgr: bool,
    crop_ratio: float = 0.15,
    step: int = 50,
) -> Tuple[float, float, float]:
    """Compute the mean (R, G, B) of a frame while cropping top/bottom bars."""
    height = frame.shape[0]
    crop_margin = int(height * crop_ratio)
    if crop_margin * 2 < height:
        region = frame[crop_margin : height - crop_margin : step, ::step, :3]
    else:
        region = frame[::step, ::step, :3]

    avg = np.mean(region, axis=(0, 1))
    if is_bgr:
        return float(avg[2]), float(avg[1]), float(avg[0])
    return float(avg[0]), float(avg[1]), float(avg[2])


def _parse_ppm(raw_bytes: bytes) -> Optional[np.ndarray]:
    """Parse binary PPM (P6) output from Linux Wayland grim."""
    pos = 0
    length = len(raw_bytes)

    def next_token() -> bytes:
        nonlocal pos
        while pos < length and raw_bytes[pos : pos + 1] in (b" ", b"\t", b"\r", b"\n"):
            pos += 1
        if pos < length and raw_bytes[pos : pos + 1] == b"#":
            while pos < length and raw_bytes[pos : pos + 1] not in (b"\r", b"\n"):
                pos += 1
            return next_token()
        start = pos
        while pos < length and raw_bytes[pos : pos + 1] not in (b" ", b"\t", b"\r", b"\n"):
            pos += 1
        return raw_bytes[start:pos]

    if next_token() != b"P6":
        return None
    w = int(next_token())
    h = int(next_token())
    _ = next_token()
    if pos < length and raw_bytes[pos : pos + 1] in (b" ", b"\t", b"\r", b"\n"):
        pos += 1
    data = raw_bytes[pos : pos + w * h * 3]
    if len(data) < w * h * 3:
        return None
    return np.frombuffer(data, dtype=np.uint8).reshape((h, w, 3))


def frames_dxcam(monitor_idx: int, fps: int) -> Iterator[Tuple[Optional[np.ndarray], bool]]:
    """Yield (frame, is_bgr=True) tuples using Windows DXCam Desktop Duplication."""
    if dxcam is None:
        raise RuntimeError("dxcam is not installed.")
    import importlib.util

    kwargs = {"output_idx": monitor_idx, "output_color": "BGR"}
    if importlib.util.find_spec("cv2") is None:
        kwargs["processor_backend"] = "numpy"
    try:
        camera = dxcam.create(**kwargs)
    except TypeError:
        kwargs.pop("processor_backend", None)
        camera = dxcam.create(**kwargs)
    if camera is None:
        raise RuntimeError(f"DXCam could not open monitor index {monitor_idx}.")

    camera.start(target_fps=fps, video_mode=True)
    try:
        while True:
            try:
                frame = camera.get_latest_frame()
            except Exception:
                frame = None
            yield frame, True
    finally:
        try:
            camera.stop()
        except Exception:
            pass
        del camera


def frames_mss(monitor_idx: int) -> Iterator[Tuple[Optional[np.ndarray], bool]]:
    """Yield (frame, is_bgr=True) tuples using cross-platform MSS."""
    if mss is None:
        raise RuntimeError("mss is not installed.")

    # MSS monitor 0 is all monitors combined; 1 is primary monitor.
    mss_idx = monitor_idx + 1 if monitor_idx >= 0 else 1
    mss_factory = getattr(mss, "MSS", mss.mss)
    with mss_factory() as sct:
        if len(sct.monitors) <= 1:
            raise RuntimeError("No monitors detected by MSS.")
        if mss_idx >= len(sct.monitors):
            mss_idx = 1
        monitor = sct.monitors[mss_idx]
        while True:
            try:
                sct_img = sct.grab(monitor)
                yield np.asarray(sct_img), True
            except Exception:
                yield None, True


def frames_grim(output_name: Optional[str] = None) -> Iterator[Tuple[Optional[np.ndarray], bool]]:
    """Yield (frame, is_bgr=False) tuples using Linux Wayland grim."""
    cmd = ["grim", "-t", "ppm"]
    if output_name:
        cmd.extend(["-o", output_name])
    cmd.append("-")

    while True:
        try:
            res = subprocess.run(cmd, capture_output=True, timeout=1.0)
            if res.returncode == 0 and len(res.stdout) > 20:
                img = _parse_ppm(res.stdout)
                yield img, False
                continue
        except Exception:
            pass
        yield None, False


def list_monitors() -> list[dict]:
    """Return available displays as [{index, width, height, is_primary}, ...]."""
    if mss is not None:
        try:
            mss_factory = getattr(mss, "MSS", mss.mss)
            with mss_factory() as sct:
                return [
                    {
                        "index": i,
                        "width": int(m["width"]),
                        "height": int(m["height"]),
                        "is_primary": bool(m.get("is_primary", i == 0)),
                    }
                    for i, m in enumerate(sct.monitors[1:])
                ]
        except Exception:
            pass

    if sys.platform == "win32" and dxcam is not None:
        try:
            import re

            info = dxcam.output_info()
            monitors = []
            for match in re.finditer(
                r"Output\[(\d+)\]:\s*Res:\((\d+),\s*(\d+)\).*?Primary:(True|False)",
                info,
            ):
                monitors.append(
                    {
                        "index": int(match.group(1)),
                        "width": int(match.group(2)),
                        "height": int(match.group(3)),
                        "is_primary": match.group(4) == "True",
                    }
                )
            if monitors:
                return monitors
        except Exception:
            pass

    return []


def choose_monitor(requested: Optional[int]) -> int:
    """Use requested monitor, auto-select if only 1 exists, or prompt if >1."""
    if requested is not None:
        return requested

    monitors = list_monitors()
    if len(monitors) <= 1:
        return monitors[0]["index"] if monitors else 0

    default_idx = next((m["index"] for m in monitors if m["is_primary"]), monitors[0]["index"])
    if sys.stdin is None or not sys.stdin.isatty():
        return default_idx

    print("Monitors:")
    for m in monitors:
        tag = " (Primary)" if m["is_primary"] else ""
        print(f"  [{m['index']}] {m['width']}x{m['height']}{tag}")

    valid_indices = {m["index"] for m in monitors}
    while True:
        try:
            choice = input(f"Select [{default_idx}]: ").strip()
        except EOFError:
            return default_idx
        if not choice:
            return default_idx
        if choice.isdigit() and int(choice) in valid_indices:
            return int(choice)
        print(f"Please enter one of: {', '.join(str(i) for i in sorted(valid_indices))}")


def choose_mode(requested: Optional[str]) -> str:
    """Use requested mode or prompt interactively on startup (default: vibrant)."""
    if requested is not None:
        return requested
    if sys.stdin is None or not sys.stdin.isatty():
        return "vibrant"

    print("Mode:")
    print("  [1] Vibrant (Accent color)")
    print("  [2] Average (Full screen)")
    while True:
        try:
            choice = input("Select [1]: ").strip().lower()
        except EOFError:
            return "vibrant"
        if choice in ("", "1", "v", "vibrant"):
            return "vibrant"
        if choice in ("2", "a", "avg", "average"):
            return "average"
        print("Please enter 1 or 2.")


def _probe_dxcam(monitor_idx: int) -> bool:
    """Verify DXCam in a child process so native GPU/Python 3.13 crashes fall back to MSS."""
    code = (
        "import importlib.util, dxcam; "
        f"kw={{'output_idx':{int(monitor_idx)},'output_color':'BGR'}}; "
        "importlib.util.find_spec('cv2') is None and kw.setdefault('processor_backend','numpy'); "
        "c=dxcam.create(**kw); assert c is not None; "
        "c.start(target_fps=30, video_mode=True); c.get_latest_frame(); c.stop()"
    )
    try:
        run_kwargs: dict = {"capture_output": True, "timeout": 5}
        if sys.platform == "win32":
            run_kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        res = subprocess.run([sys.executable, "-c", code], **run_kwargs)
        return res.returncode == 0
    except Exception:
        return False


def open_capture_stream(
    backend: str, monitor_idx: int, fps: int
) -> Tuple[str, Iterator[Tuple[Optional[np.ndarray], bool]]]:
    """Select and initialize the best available screen capture stream."""
    if backend == "dxcam":
        return "DXCam", frames_dxcam(monitor_idx, fps)
    if backend == "mss":
        return "MSS", frames_mss(monitor_idx)
    if backend == "grim":
        return "Grim", frames_grim()

    # Auto selection
    if sys.platform == "win32" and dxcam is not None and _probe_dxcam(monitor_idx):
        try:
            gen = frames_dxcam(monitor_idx, fps)
            first = next(gen)

            def _with_first(item, rest):
                yield item
                yield from rest

            return "DXCam", _with_first(first, gen)
        except Exception:
            pass

    if sys.platform.startswith("linux") and os.environ.get("WAYLAND_DISPLAY") and shutil.which("grim"):
        return "Grim", frames_grim()

    if mss is not None:
        return "MSS", frames_mss(monitor_idx)

    raise RuntimeError("No screen capture backend available (install dxcam or mss).")


def _enable_windows_ansi() -> None:
    """Enable ANSI escape codes in Windows Console Host for color swatches."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        k32 = ctypes.windll.kernel32
        handle = k32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint32()
        if k32.GetConsoleMode(handle, ctypes.byref(mode)):
            k32.SetConsoleMode(handle, mode.value | 0x0004)  # ENABLE_VIRTUAL_TERMINAL_PROCESSING
    except Exception:
        pass


def _stop_other_instances() -> None:
    """Stop any previously running keyboard_sync.py processes on Windows."""
    if sys.platform != "win32":
        return
    ps_cmd = (
        "Get-CimInstance Win32_Process | "
        f"Where-Object {{ $_.ProcessId -ne {os.getpid()} -and $_.Name -match '^pythonw?\\.exe$' -and $_.CommandLine -like '*keyboard_sync.py*' }} | "
        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
    )
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_cmd],
            capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
            timeout=10,
        )
    except Exception:
        pass


def _spawn_background(monitor_idx: int, color_mode: str, args: argparse.Namespace) -> None:
    """Launch keyboard_sync.py detached in the background without a terminal window."""
    _stop_other_instances()

    child_args = [a for a in sys.argv[1:] if a != "--background"]
    if args.monitor is None:
        child_args.extend(["--monitor", str(monitor_idx)])
    if args.mode is None:
        child_args.extend(["--mode", color_mode])
    if not args.quiet:
        child_args.append("--quiet")

    py_dir = os.path.dirname(sys.executable)
    pyw_exe = os.path.join(py_dir, "pythonw.exe")
    exe = pyw_exe if sys.platform == "win32" and os.path.isfile(pyw_exe) else sys.executable
    cmd = [exe, os.path.abspath(__file__), *child_args]

    if sys.platform == "win32":
        flags = (
            subprocess.DETACHED_PROCESS
            | subprocess.CREATE_NEW_PROCESS_GROUP
            | subprocess.CREATE_NO_WINDOW
        )
        subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            creationflags=flags,
        )
    else:
        subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            start_new_session=True,
        )


def run_sync(args: argparse.Namespace) -> int:
    _enable_windows_ansi()

    running = True

    def _stop(_signum, _frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _stop)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _stop)

    try:
        kb = TufKeyboardController(save_to_bios=args.bios_apply)
    except TufKeyboardError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.background:
        print("SyncRGB Ambient Light")
    else:
        print("SyncRGB  (Ctrl+C to stop)")

    if args.brightness is not None:
        kb.set_brightness(args.brightness)
    elif kb.get_brightness() == 0:
        print("Backlight is OFF (press Fn+Up to turn on)")

    try:
        monitor_idx = choose_monitor(args.monitor)
        color_mode = choose_mode(args.mode)
    except KeyboardInterrupt:
        kb.close()
        print("\nCancelled.")
        return 130

    if args.background:
        kb.close()
        _spawn_background(monitor_idx, color_mode, args)
        return 0

    try:
        backend_name, stream = open_capture_stream(args.backend, monitor_idx, args.fps)
    except Exception as exc:
        print(f"Error starting screen capture: {exc}", file=sys.stderr)
        kb.close()
        return 1

    interval = 1.0 / max(1, args.fps)
    alpha = max(0.05, min(1.0, args.smoothing))

    smooth_r: Optional[float] = None
    smooth_g: Optional[float] = None
    smooth_b: Optional[float] = None
    last_sent: Optional[Tuple[int, int, int]] = None

    start_time = time.perf_counter()
    stat_window_start = start_time
    frames_in_window = 0
    writes_in_window = 0
    total_writes = 0
    measured_fps = 0.0
    measured_wps = 0.0

    try:
        for frame, is_bgr in stream:
            if not running:
                break

            t0 = time.perf_counter()
            if args.duration is not None and (t0 - start_time) >= args.duration:
                break

            if frame is None:
                time.sleep(0.1)
                continue

            if color_mode == "average":
                avg_r, avg_g, avg_b = average_frame_rgb(
                    frame,
                    is_bgr=is_bgr,
                    crop_ratio=args.crop,
                    step=args.step,
                )
            else:
                avg_r, avg_g, avg_b = extract_vibrant_rgb(
                    frame,
                    is_bgr=is_bgr,
                    crop_ratio=args.crop,
                    step=args.step,
                )
            target_r, target_g, target_b = boost_color(
                avg_r,
                avg_g,
                avg_b,
                saturation=args.saturation,
                dark_threshold=args.dark_threshold,
                brightness_gain=args.gain,
                gamma=args.gamma,
                normalize=args.normalize,
            )

            if smooth_r is None:
                smooth_r, smooth_g, smooth_b = float(target_r), float(target_g), float(target_b)
            else:
                smooth_r += alpha * (target_r - smooth_r)
                smooth_g += alpha * (target_g - smooth_g)
                smooth_b += alpha * (target_b - smooth_b)

            out_r = min(255, max(0, int(round(smooth_r))))
            out_g = min(255, max(0, int(round(smooth_g))))
            out_b = min(255, max(0, int(round(smooth_b))))

            should_send = last_sent is None
            if not should_send and last_sent is not None:
                diff = max(
                    abs(out_r - last_sent[0]),
                    abs(out_g - last_sent[1]),
                    abs(out_b - last_sent[2]),
                )
                hit_zero = (out_r, out_g, out_b) == (0, 0, 0) and last_sent != (0, 0, 0)
                should_send = diff >= args.threshold or hit_zero

            if should_send:
                if kb.set_color(out_r, out_g, out_b):
                    last_sent = (out_r, out_g, out_b)
                    writes_in_window += 1
                    total_writes += 1

            frames_in_window += 1
            now = time.perf_counter()
            window_elapsed = now - stat_window_start
            if window_elapsed >= 0.5:
                measured_fps = frames_in_window / window_elapsed
                measured_wps = writes_in_window / window_elapsed
                stat_window_start = now
                frames_in_window = 0
                writes_in_window = 0

            if not args.quiet and sys.stdout is not None:
                if args.no_ansi:
                    swatch = "   "
                else:
                    swatch = f"\033[48;2;{out_r};{out_g};{out_b}m    \033[0m"
                sys.stdout.write(
                    f"\r{swatch} #{out_r:02x}{out_g:02x}{out_b:02x}  {measured_fps:4.1f} fps   "
                )
                sys.stdout.flush()

            elapsed = time.perf_counter() - t0
            sleep_time = interval - elapsed
            if sleep_time > 0.001:
                time.sleep(sleep_time)
    finally:
        try:
            stream.close()
        except Exception:
            pass
        if args.exit_color:
            er, eg, eb = parse_hex_color(args.exit_color)
            kb.set_color(er, eg, eb)
        kb.close()
        if not args.quiet:
            print("\nStopped.")

    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Sync your ASUS TUF F15 keyboard RGB lighting to your screen in real time."
    )
    parser.add_argument(
        "--fps",
        type=int,
        default=25,
        help="Target capture/update rate in FPS (default: 25).",
    )
    parser.add_argument(
        "--monitor",
        type=int,
        default=None,
        help="Monitor index (0 = primary display). If omitted and multiple monitors exist, prompts you to choose.",
    )
    parser.add_argument(
        "--backend",
        choices=("auto", "dxcam", "mss", "grim"),
        default="auto",
        help="Screen capture backend (default: auto).",
    )
    parser.add_argument(
        "--smoothing",
        type=float,
        default=0.28,
        help="Color smoothing factor 0.05..1.0 (lower=smoother, 1.0=instant, default: 0.28).",
    )
    parser.add_argument(
        "--mode",
        choices=("vibrant", "average"),
        default=None,
        help="Color extraction mode: 'vibrant' or 'average'. If omitted, prompts on startup.",
    )
    parser.add_argument(
        "--saturation",
        type=float,
        default=1.6,
        help="Color saturation boost multiplier (default: 1.6).",
    )
    parser.add_argument(
        "--gain",
        type=float,
        default=2.2,
        help="Brightness multiplier for intensity-aware mode (default: 2.2).",
    )
    parser.add_argument(
        "--gamma",
        type=float,
        default=0.85,
        help="Intensity gamma curve; <1 boosts mid/peak brightness (default: 0.85).",
    )
    parser.add_argument(
        "--normalize",
        action="store_true",
        help="Force every non-black frame to 100%% LED brightness (legacy mode).",
    )
    parser.add_argument(
        "--threshold",
        type=int,
        default=2,
        help="Minimum RGB channel change before sending a keyboard update (default: 2).",
    )
    parser.add_argument(
        "--crop",
        type=float,
        default=0.15,
        help="Fraction to crop off top and bottom edges to ignore bars (default: 0.15).",
    )
    parser.add_argument(
        "--step",
        type=int,
        default=50,
        help="Pixel subsample stride for fast averaging (default: 50).",
    )
    parser.add_argument(
        "--dark-threshold",
        type=float,
        default=12.0,
        help="Max channel brightness below which keyboard fades to off (default: 12.0).",
    )
    parser.add_argument(
        "--brightness",
        type=int,
        choices=(0, 1, 2, 3),
        help="Set keyboard backlight brightness on startup (0=off .. 3=max).",
    )
    parser.add_argument(
        "--bios-apply",
        action="store_true",
        help="Use 0xB4 (save to BIOS) instead of 0xB3 (volatile RAM). Only use if 0xB3 does not visibly change your keyboard.",
    )
    parser.add_argument(
        "--exit-color",
        type=str,
        help="Optional hex color to set on exit (e.g. '#ffffff' or '#00c8ff').",
    )
    parser.add_argument(
        "--duration",
        type=float,
        help="Optional duration in seconds to run before exiting automatically.",
    )
    parser.add_argument(
        "--no-ansi",
        action="store_true",
        help="Disable ANSI color swatch in terminal output.",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Disable live status line updates.",
    )
    parser.add_argument(
        "--background",
        action="store_true",
        help="Prompt for options in the terminal, then detach and run silently in the background.",
    )
    return parser


if __name__ == "__main__":
    sys.exit(run_sync(build_parser().parse_args()))
