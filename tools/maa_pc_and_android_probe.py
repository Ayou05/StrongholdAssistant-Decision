#!/usr/bin/env python3
"""Local MAA Core probe for the macOS Android emulator; no game action unless --run.

Uses the published C ABI, not MAA source code. Results remain under out/maa-probe/.
"""

from __future__ import annotations

import argparse
import ctypes as C
import hashlib
import json
import re
import shutil
import signal
import subprocess
import time
from datetime import datetime
from pathlib import Path


def prepare_maa_resource(maa_root: Path, run_dir: Path) -> Path:
    """Keep task/config experiments in this probe's run directory."""
    source = maa_root / "resource"
    resource_home = run_dir / "maa-resource"
    target = resource_home / "resource"
    target.mkdir(parents=True)
    for entry in source.iterdir():
        local = target / entry.name
        if entry.name in ("tasks", "stronghold_protocol"):
            shutil.copytree(entry, local)
        else:
            local.symlink_to(entry, target_is_directory=entry.is_dir())
    return resource_home


def matching_resource_config(library: Path, relative_path: str, explicit: Path | None = None) -> Path | None:
    if explicit:
        return explicit
    # A source-built Core must use the matching files from that checkout.
    # Installed MAA resources can be older even when their task names match.
    for parent in library.resolve().parents:
        candidate = parent / relative_path
        if candidate.is_file():
            return candidate
    return None


def matching_task_config(library: Path, explicit: Path | None) -> Path | None:
    return matching_resource_config(library, "resource/tasks/StrongholdProtocol/StrongholdProtocol.json", explicit)


def validate_custom_task_config(config: dict) -> None:
    required = {
        "StrongholdProtocol@ShopCostBadgeLocate": 6,
        "StrongholdProtocol@Roi@ShopTierFrame": 5,
    }
    missing = [name for name, count in required.items()
               if len(config.get(name, {}).get("specialParams", [])) != count]
    if missing:
        raise ValueError("新 MAA 核心与商店识别配置不配套：" + "、".join(missing))


def apply_maa_layout(resource_home: Path) -> None:
    """Adapt MAA 6.23.2's decision and battle labels to the current game layout."""
    task = resource_home / "resource/tasks/StrongholdProtocol/StrongholdProtocol.json"
    data = json.loads(task.read_text(encoding="utf-8"))
    title = data["StrongholdProtocol@BountyTitle"]
    if title["roi"] not in ([450, 100, 380, 110], [100, 0, 300, 100]):
        return  # A newer MAA build owns this region.
    title["roi"] = [100, 0, 300, 100]
    title["text"] = ["悬赏决策", "战术决策"]
    data["StrongholdProtocol@BountyMiddleCard"].pop("text", None)
    data["StrongholdProtocol@BountyConfirmBtn"].pop("fullMatch", None)  # OCR includes the checkbox glyph.
    hud = data["StrongholdProtocol@SimulationHud"]
    if hud["text"] == ["极速模拟"]:
        hud["text"] = ["极速模拟", "规程等级"]
    task.write_text(json.dumps(data, ensure_ascii=False, indent=4) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="MAA 卫戍协议模拟器连接与短测")
    parser.add_argument("--run", action="store_true", help="真的开始刷角标任务；不加时只连接")
    parser.add_argument("--address", default="emulator-5554")
    parser.add_argument("--adb", default=str(Path.home() / "Library/Android/sdk/platform-tools/adb"))
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--attempts", type=int, default=2)
    parser.add_argument("--capture-shops", action="store_true", help="每轮首次出现商店时留一张本机截图供离线标注")
    parser.add_argument("--record-video", action="store_true", help="本机保存整局画面，便于复查站位、漏怪与结算；不会进入源码包")
    parser.add_argument("--stop-after-first-buy", action="store_true", help="确认首轮买入后安全停止，用于短测识别和购买")
    parser.add_argument("--task-config", type=Path, help="仅本次试验使用的 StrongholdProtocol.json；不会修改已安装的 MAA")
    parser.add_argument("--core-library", type=Path, help="仅本次试验加载的 MaaCore 动态库；默认使用已安装版本")
    args = parser.parse_args()
    if args.runs < 1 or args.attempts < 0:
        parser.error("runs 必须大于零，attempts 必须不小于零（0 表示不限）")

    maa_root = Path.home() / "Library/Application Support/com.loong.maa"
    library = args.core_library or maa_root / "lib/libMaaCore.dylib"
    if not library.is_file() or not (maa_root / "resource").is_dir():
        print("MAA v6.23.2 核心或资源不存在，请先运行 maa install stable。")
        return 2
    if not Path(args.adb).is_file():
        print(f"ADB 不存在：{args.adb}")
        return 2
    task_config = matching_task_config(library, args.task_config)
    purchase_config = matching_resource_config(library, "resource/stronghold_protocol/regulation/purchase.json")
    if args.core_library and task_config is None:
        print("源码构建的 MAA 核心旁找不到配套任务配置；请用 --task-config 指定同一版本的 StrongholdProtocol.json。")
        return 2
    if task_config:
        config = json.loads(task_config.read_text(encoding="utf-8"))
        if "StrongholdProtocol@ShopCardsOcr" not in config:
            print("试验配置不是 StrongholdProtocol 任务文件。")
            return 2
        if args.core_library:
            try:
                validate_custom_task_config(config)
            except ValueError as exc:
                print(exc)
                return 2
    size_result = subprocess.run([args.adb, "-s", args.address, "shell", "wm", "size"],
                                 capture_output=True, text=True, timeout=15, check=False)
    sizes = re.findall(r"(?:Physical|Override) size:\s*(\d+)x(\d+)", size_result.stdout)
    if not sizes:
        print("无法读取模拟器分辨率，请检查 ADB 连接。")
        return 2
    width, height = map(int, sizes[-1])
    if max(width, height) * 9 != min(width, height) * 16 or min(width, height) < 720:
        print(f"当前模拟器分辨率为 {width}x{height}；MAA 需要至少 720p 的 16:9 画面。")
        print(f"可先运行：{args.adb} -s {args.address} shell wm size 1080x1920")
        return 2

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = Path(__file__).resolve().parents[1] / "out/maa-probe" / stamp
    run_dir.mkdir(parents=True)
    user_dir = run_dir / "maa-user"
    user_dir.mkdir()
    events = (run_dir / "events.jsonl").open("w", encoding="utf-8")
    state = {"errors": 0, "clears": 0, "settlements": 0, "all_badges_confirmed": False, "all_tasks_completed": False}
    # The badge task requests quick simulation. Record the requested mode;
    # actual game mode still needs confirmation from captured game evidence.
    state["requested_mode_id"] = "mode_single_funny" if args.run else None
    if args.run:
        battles = json.loads((Path(__file__).resolve().parents[1] / "data/garrison_routes.json").read_text(encoding="utf-8"))["battles"]
        state["expected_final_round"] = max(map(int, battles[state["requested_mode_id"]]))
    shop_log = user_dir / "debug/asst.log"
    log_offset = 0
    first_round_at = None
    saw_shop_card = False
    saw_valid_operator = False
    bought_operator = False
    confirmed_purchase = False
    log_fragment = ""
    captured_rounds: set[int] = set()
    saved_rounds: set[int] = set()
    recording: subprocess.Popen | None = None
    recording_pid: int | None = None
    recording_remote = f"/sdcard/stronghold-probe-{stamp}.mp4"
    video_started_at: str | None = None

    core = C.CDLL(str(library))
    if args.core_library:
        class DlInfo(C.Structure):
            _fields_ = [("fname", C.c_char_p), ("fbase", C.c_void_p),
                        ("sname", C.c_char_p), ("saddr", C.c_void_p)]

        info = DlInfo()
        dladdr = C.CDLL(None).dladdr
        dladdr.argtypes = [C.c_void_p, C.POINTER(DlInfo)]
        dladdr.restype = C.c_int
        if not dladdr(C.cast(core.AsstGetVersion, C.c_void_p), C.byref(info)) or not info.fname:
            raise RuntimeError("无法确认实际加载的 MAA 核心")
        loaded_library = Path(info.fname.decode()).resolve()
        if loaded_library != library.resolve():
            raise RuntimeError(f"实际加载了 {loaded_library}，并非指定的 {library.resolve()}；请把自编译核心目录放在 DYLD_LIBRARY_PATH 最前面")
    callback_type = C.CFUNCTYPE(None, C.c_int32, C.c_char_p, C.c_void_p)
    core.AsstGetVersion.restype = C.c_char_p
    core_version = core.AsstGetVersion().decode()
    core_sha256 = hashlib.sha256(library.read_bytes()).hexdigest()
    core.AsstSetUserDir.argtypes = [C.c_char_p]
    core.AsstSetUserDir.restype = C.c_uint8
    core.AsstLoadResource.argtypes = [C.c_char_p]
    core.AsstLoadResource.restype = C.c_uint8
    core.AsstCreateEx.argtypes = [callback_type, C.c_void_p]
    core.AsstCreateEx.restype = C.c_void_p
    core.AsstDestroy.argtypes = [C.c_void_p]
    core.AsstSetInstanceOption.argtypes = [C.c_void_p, C.c_int32, C.c_char_p]
    core.AsstSetInstanceOption.restype = C.c_uint8
    core.AsstAsyncConnect.argtypes = [C.c_void_p, C.c_char_p, C.c_char_p, C.c_char_p, C.c_uint8]
    core.AsstAsyncConnect.restype = C.c_int32
    core.AsstConnected.argtypes = [C.c_void_p]
    core.AsstConnected.restype = C.c_uint8
    core.AsstAppendTask.argtypes = [C.c_void_p, C.c_char_p, C.c_char_p]
    core.AsstAppendTask.restype = C.c_int32
    core.AsstStart.argtypes = [C.c_void_p]
    core.AsstStart.restype = C.c_uint8
    core.AsstRunning.argtypes = [C.c_void_p]
    core.AsstRunning.restype = C.c_uint8
    core.AsstStop.argtypes = [C.c_void_p]
    core.AsstStop.restype = C.c_uint8

    def on_message(message_id: int, raw: bytes | None, _custom: int) -> None:
        try:
            details = json.loads(raw.decode("utf-8") if raw else "{}")
            events.write(json.dumps({"at": datetime.now().isoformat(), "id": message_id, "details": details}, ensure_ascii=False) + "\n")
            events.flush()
            if message_id in (0, 1, 10000, 20000):
                state["errors"] += 1
            if message_id == 3:
                state["all_tasks_completed"] = True
            if message_id == 20003:
                what = details.get("what")
                if what == "StrongholdStrategiesCompleted":
                    state["all_badges_confirmed"] = True
                elif what == "StrongholdSettlement":
                    info = details.get("details", {})
                    state["settlements"] += 1
                    state["clears"] += bool(info.get("cleared"))
                    print(f"结算 {state['settlements']} 局：{info.get('strategy', '未知策略')}，通关 {state['clears']} 局", flush=True)
        except Exception:
            pass  # Exceptions must never cross the native callback boundary.

    callback = callback_type(on_message)
    handle = None
    started_at = datetime.now().isoformat()
    print(f"MAA 核心：{core_version}；报告：{run_dir}", flush=True)
    try:
        if not core.AsstSetUserDir(str(user_dir).encode()):
            raise RuntimeError("MAA 用户目录初始化失败")
        resource_home = prepare_maa_resource(maa_root, run_dir)
        if task_config:
            shutil.copy2(task_config, resource_home / "resource/tasks/StrongholdProtocol/StrongholdProtocol.json")
            state["task_config_source"] = str(task_config.resolve())
        if purchase_config:
            destination = resource_home / "resource/stronghold_protocol/regulation/purchase.json"
            shutil.copy2(purchase_config, destination)
            state["purchase_config_source"] = str(purchase_config.resolve())
            state["purchase_config_sha256"] = hashlib.sha256(destination.read_bytes()).hexdigest()
        apply_maa_layout(resource_home)
        task_bytes = (resource_home / "resource/tasks/StrongholdProtocol/StrongholdProtocol.json").read_bytes()
        state["task_config_sha256"] = hashlib.sha256(task_bytes).hexdigest()
        if not core.AsstLoadResource(str(resource_home).encode()):
            raise RuntimeError("MAA 资源加载失败")
        handle = core.AsstCreateEx(callback, None)
        if not handle:
            raise RuntimeError("MAA 实例创建失败")
        # Android Studio AVD 不提供默认 minitouch，走官方支持的 ADB 触控模式。
        if not core.AsstSetInstanceOption(handle, 2, b"adb"):
            raise RuntimeError("MAA 无法设置 ADB 触控")
        if not core.AsstAsyncConnect(handle, args.adb.encode(), args.address.encode(), b"General", 1):
            raise RuntimeError("ADB 连接请求失败")
        if not core.AsstConnected(handle):
            raise RuntimeError("MAA 没有连上模拟器")
        print("MAA 已连接 Android Studio 模拟器。", flush=True)
        if not args.run:
            print("连接检查完成，尚未操作游戏。", flush=True)
            return 0

        if args.record_video:
            # One remote shell execs screenrecord, so its printed PID is the
            # recorder's PID. Stop only this probe's process, not other captures.
            video_started_at = datetime.now().isoformat()
            recording = subprocess.Popen(
                [args.adb, "-s", args.address, "shell",
                 f"echo $$; exec screenrecord --bit-rate 2000000 --time-limit 0 {recording_remote}"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            )
            pid_line = recording.stdout.readline().strip() if recording.stdout else b""
            if not pid_line.isdigit():
                raise RuntimeError("模拟器录像未能启动")
            recording_pid = int(pid_line)
            print("已开始本机整局录像，结束后会自动取回。", flush=True)

        params = json.dumps({"mode": "badge", "theme": "Regulation", "target": 6,
                             "runs": args.runs, "attempts": args.attempts}).encode()
        if not core.AsstAppendTask(handle, b"StrongholdProtocol", params):
            raise RuntimeError("MAA 未接受卫戍任务")
        if not core.AsstStart(handle):
            raise RuntimeError("MAA 卫戍任务未能启动")
        print("短测已启动；按 Ctrl+C 可立即停止。", flush=True)
        while core.AsstRunning(handle):
            if shop_log.is_file() and (not bought_operator or args.capture_shops):
                with shop_log.open("rb") as log:
                    log.seek(log_offset)
                    chunk = log.read()
                    log_offset = log.tell()
                log_fragment += chunk.decode("utf-8", errors="replace")
                *lines, log_fragment = log_fragment.split("\n")
                for line in lines:
                    round_match = re.search(r"\bround (\d+) gold \d+\b", line)
                    if round_match:
                        round_no = int(round_match.group(1))
                        if round_no == 1 and first_round_at is None:
                            first_round_at = time.monotonic()
                        if args.capture_shops and round_no not in captured_rounds:
                            captured_rounds.add(round_no)
                            frame_dir = run_dir / "shop-frames"
                            frame_dir.mkdir(exist_ok=True)
                            try:
                                frame = subprocess.run([args.adb, "-s", args.address, "exec-out", "screencap", "-p"],
                                                       capture_output=True, timeout=8, check=False)
                                if frame.returncode == 0 and frame.stdout.startswith(b"\x89PNG"):
                                    (frame_dir / f"round-{round_no:02d}.png").write_bytes(frame.stdout)
                                    saved_rounds.add(round_no)
                            except (OSError, subprocess.TimeoutExpired):
                                pass  # Optional samples must not stop an active game test.
                    if "shop card x " in line:
                        saw_shop_card = True
                        if re.search(r"\boper 1\b", line):
                            saw_valid_operator = True
                    if "bought: " in line:
                        confirmed_purchase = True
                    if "bought: " in line or "deployed " in line:
                        bought_operator = True
            if confirmed_purchase and args.stop_after_first_buy:
                state["result"] = "first_purchase_confirmed"
                print("已确认首轮买入，短测停止。", flush=True)
                core.AsstStop(handle)
                break
            if first_round_at is not None and not bought_operator:
                elapsed = time.monotonic() - first_round_at
                # ADB screenshots and the game's upgrade dialog can each take seconds.
                # Give the preparation path time to finish before declaring an empty shop.
                if (elapsed >= 30 and not saw_shop_card) or (elapsed >= 45 and saw_shop_card and not saw_valid_operator) or elapsed >= 60:
                    state["result"] = "shop_recognition_failed"
                    state["shop_guard"] = ("首轮未识别商店卡" if not saw_shop_card
                                           else "首轮未识别任何有效干员卡" if not saw_valid_operator
                                           else "首轮没有确认买入干员")
                    print(f"已停止空场推进：{state['shop_guard']}。", flush=True)
                    core.AsstStop(handle)
                    break
            time.sleep(0.5)
        time.sleep(0.2)
        state["result"] = state.get("result") or (
            "all_badges_confirmed" if state["all_badges_confirmed"] and not state["errors"]
            else "all_badges_confirmed_with_warnings" if state["all_badges_confirmed"]
            else "run_target_reached_goal_unconfirmed" if state["all_tasks_completed"] and state["clears"] >= args.runs and not state["errors"]
            else "run_target_reached_with_warnings" if state["all_tasks_completed"] and state["clears"] >= args.runs
            else "needs_review"
        )
        print(f"本次结算 {state['settlements']} 局、通关 {state['clears']} 局；{state['result']}。", flush=True)
        return 2 if state["result"] in ("needs_review", "shop_recognition_failed") else 0
    except KeyboardInterrupt:
        print("已请求停止。", flush=True)
        return 130
    except Exception as exc:
        print(f"测试未完成：{exc}", flush=True)
        return 1
    finally:
        if handle:
            core.AsstStop(handle)
            core.AsstDestroy(handle)
        if recording_pid is not None and recording is not None:
            try:
                subprocess.run([args.adb, "-s", args.address, "shell", "kill", "-2", str(recording_pid)],
                               capture_output=True, timeout=10, check=False)
                recording.wait(timeout=15)
                video = run_dir / "gameplay.mp4"
                pulled = subprocess.run([args.adb, "-s", args.address, "pull", recording_remote, str(video)],
                                        capture_output=True, timeout=120, check=False)
                if pulled.returncode == 0 and video.is_file() and video.stat().st_size > 0:
                    state["video_file"] = video.name
                    state["video_bytes"] = video.stat().st_size
                    subprocess.run([args.adb, "-s", args.address, "shell", "rm", recording_remote],
                                   capture_output=True, timeout=10, check=False)
                else:
                    state["video_error"] = "整局录像未能从模拟器取回"
            except (OSError, subprocess.TimeoutExpired) as exc:
                state["video_error"] = str(exc)
                recording.terminate()
        events.close()
        state.update({"started_at": started_at, "ended_at": datetime.now().isoformat(), "address": args.address,
                      "ran_game_task": args.run, "maa_version": core_version,
                      "video_started_at": video_started_at,
                      "core_library": str(library.resolve()), "core_sha256": core_sha256, "runs": args.runs,
                      "attempts": args.attempts, "stop_after_first_buy": args.stop_after_first_buy,
                      "shop_frames": sorted(saved_rounds),
                      "result": state.get("result", "connect_only" if not args.run else "not_completed")})
        (run_dir / "summary.json").write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        if args.run and shop_log.is_file():
            try:
                from summarize_maa_probe import summarize
                summarize(run_dir)
            except (OSError, ValueError) as exc:
                state["ledger_error"] = str(exc)
        if state.get("video_file") and (run_dir / "round-ledger.json").is_file():
            try:
                from extract_probe_video_frames import extract
                state["video_review_frames"] = extract(run_dir)
            except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
                state["video_review_error"] = str(exc)
        (run_dir / "summary.json").write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"本机报告：{run_dir}", flush=True)


if __name__ == "__main__":
    signal.signal(signal.SIGINT, signal.default_int_handler)
    raise SystemExit(main())
