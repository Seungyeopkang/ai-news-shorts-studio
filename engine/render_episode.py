"""Universal V3.3 Golden News Shorts Renderer (1080x1920 30fps).

Supports all 7 modular V3.3 neo-editorial scenes (Route A Demo/Photo Hybrid + Route B UI Mockup):
  - media_hook      : Top full-bleed live video or Ken-Burns photo + 2 pop cards
  - gauge_bars      : Independent stacked gauge cards + red slam stamp + yellow footer
  - official_capture: Live typing bar + bold-bordered webpage/photo capture + 3 spec chips
  - media_insight   : Top full-bleed video/photo + insight card + yellow tip bar
  - chat_or_quote   : Top full-bleed video/photo + live-typing quote/prompt + green badge
  - before_after    : Stacked Old vs New high-contrast comparison cards
  - wrap_checklist  : Top full-bleed photo/video + 3 sequential checklist rows + yellow CTA

Usage:
    python render_episode.py --spec episode_spec.json --out-dir episodes/EP-001
"""

import argparse
import asyncio
import base64
import copy
import difflib
import hashlib
import html as html_lib
import json
import math
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright

try:
    import edge_tts
except ImportError:
    edge_tts = None

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
FPS = 30
ROOT_DIR = Path(__file__).resolve().parent.parent
VOICE_PRESET = json.loads((ROOT_DIR / "templates" / "voice_preset.json").read_text(encoding="utf-8"))
ENV_PATH = ROOT_DIR / ".env"


def load_api_key() -> str:
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key and ENV_PATH.exists():
        for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if "=" in line and line.split("=", 1)[0].strip() == "GEMINI_API_KEY":
                key = line.split("=", 1)[1].strip().strip('"').strip("'")
                break
            elif line.startswith("AIza"):
                key = line
                break
    return key


def get_audio_duration(path: Path) -> float:
    proc = subprocess.run([FFMPEG, "-i", str(path)], stderr=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    for line in proc.stderr.splitlines():
        if "Duration:" in line:
            dur_str = line.split("Duration:")[1].split(",")[0].strip()
            h, m, s = dur_str.split(":")
            return int(h) * 3600 + int(m) * 60 + float(s)
    return 35.0


DEFAULT_ENDING_TEMPLATES = {
    "youtube_shorts": {
        "tts": "자세한 정리랑 사용법은 고정 댓글에 남겨둘게요. 매일 아침 1분 AI 브리핑, 구독해 두시면 놓치지 않아요.",
        "cta_banner": "📌 자세한 정리·사용법은 고정 댓글 확인 · 구독하고 매일 받아보세요",
        "subtitles": [
            "자세한 정리와 사용법은",
            "<em>고정 댓글</em>에 남겨둘게요",
            "<em>구독</em>하고 매일 받아보세요!",
        ],
    },
    "instagram_reels_warmup": {
        "tts": "자세한 정리랑 사용법은 본문 설명에 담아뒀어요. 매일 아침 1분 AI 소식, 팔로우해 두시면 놓치지 않아요.",
        "cta_banner": "📌 자세한 정리·사용법은 설명 참고 · 팔로우하고 매일 받아보세요",
        "subtitles": [
            "자세한 정리와 사용법은",
            "<em>본문 설명</em>에 담아뒀어요",
            "<em>팔로우</em>하고 매일 받아보세요!",
        ],
    },
    "instagram_reels_dm": {
        "tts": "자세한 정리랑 사용법 노션 링크가 필요하면, 댓글에 트렌드라고 남겨 주세요. 팔로우해 두시면 매일 아침 1분으로 정리해 드려요.",
        "cta_banner": "📩 댓글에 '트렌드' 남기면 노션 링크 DM 발송 · 팔로우 필수",
        "subtitles": [
            "정리 노션 링크 필요하면",
            "댓글에 <em>'트렌드'</em> 남겨 주세요",
            "<em>팔로우</em>하고 매일 받아보세요!",
        ],
    },
}


def load_ending_templates(practical_cta: bool = False) -> dict:
    cfg_path = ROOT_DIR / "orchestration" / "config.json"
    merged = copy.deepcopy(DEFAULT_ENDING_TEMPLATES)
    if cfg_path.exists():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            for k, v in cfg.get("ending_templates", {}).items():
                if isinstance(v, dict):
                    merged[k] = v
            if practical_cta:
                for k, v in cfg.get("ending_templates_practical", {}).items():
                    if isinstance(v, dict):
                        merged[k] = v
        except Exception:
            pass
    return merged


def synthesize_unified_voice(
    chapters: list[dict],
    work_dir: Path,
    out_wav: Path | None = None,
    force_style: str | None = None,
) -> Path:
    """Single unified Gemini 3.8 Flash TTS call (Orus 1.0x), with 429 backoff & Edge-TTS fallback."""
    out_wav = out_wav or (work_dir / "voice_all.wav")
    tts_sig = hashlib.sha256(
        json.dumps([ch.get("tts", "") for ch in chapters], ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:16]
    sig_file = work_dir / f"{out_wav.stem}.sig"
    if out_wav.exists() and sig_file.exists() and sig_file.read_text(encoding="utf-8").strip() == tts_sig:
        return out_wav

    api_key = load_api_key()
    if api_key:
        content_items = []
        for i, ch in enumerate(chapters):
            if force_style:
                style_key = force_style
            else:
                style_key = "hook_style" if i == 0 else ("ending_style" if i == len(chapters) - 1 else "body_style")
            content_items.append({
                "type": "text",
                "text": ch["tts"],
                "annotations": [{"type": "speech_metadata", "style": VOICE_PRESET[style_key]}],
            })
        payload = json.dumps({
            "model": VOICE_PRESET["provider"],
            "input": [{"type": "user_input", "content": content_items}],
            "response_format": {"type": "audio"},
            "generation_config": {"speech_config": [{"voice": VOICE_PRESET["voice"]}]},
        }).encode("utf-8")

        raw_wav = work_dir / f"{out_wav.stem}_raw.wav"
        for attempt in range(4):
            try:
                print(f"[TTS] Unified Gemini Orus call -> {out_wav.name} (attempt {attempt+1})...", flush=True)
                req = urllib.request.Request(
                    "https://generativelanguage.googleapis.com/v1beta/interactions",
                    data=payload,
                    headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=50) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                audio_b64 = None
                for step in data.get("steps", []):
                    if step.get("type") == "model_output":
                        for part in step.get("content", []):
                            if part.get("type") == "audio" and part.get("data"):
                                audio_b64 = part["data"]
                if not audio_b64:
                    raise RuntimeError("No audio data in Gemini response")
                raw_wav.write_bytes(base64.b64decode(audio_b64))
                subprocess.run(
                    [FFMPEG, "-y", "-i", str(raw_wav), "-af", VOICE_PRESET["ffmpeg_filter"], "-ar", "44100", "-ac", "1", str(out_wav)],
                    check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                )
                raw_wav.unlink(missing_ok=True)
                sig_file.write_text(tts_sig, encoding="utf-8")
                return out_wav
            except urllib.error.HTTPError as e:
                wait_s = 25 if e.code == 429 else 5
                print(f"[TTS] HTTP {e.code}, waiting {wait_s}s...", flush=True)
                time.sleep(wait_s)
            except Exception as e:
                print(f"[TTS] Error: {e}", flush=True)
                time.sleep(4)

    # Safe fallback to Edge-TTS if Gemini TTS is unavailable
    if edge_tts is None:
        raise RuntimeError("Both Gemini TTS and edge_tts failed")
    print(f"[TTS] Falling back to Edge-TTS InJoon studio EQ -> {out_wav.name}...", flush=True)
    full_text = " ".join(ch["tts"] for ch in chapters)
    raw_mp3 = work_dir / f"{out_wav.stem}_edge_raw.mp3"
    asyncio.run(edge_tts.Communicate(full_text, "ko-KR-InJoonNeural", rate="+10%", pitch="-5Hz").save(str(raw_mp3)))
    subprocess.run(
        [FFMPEG, "-y", "-i", str(raw_mp3), "-af", VOICE_PRESET["ffmpeg_filter"], "-ar", "44100", "-ac", "1", str(out_wav)],
        check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    raw_mp3.unlink(missing_ok=True)
    sig_file.write_text(tts_sig, encoding="utf-8")
    return out_wav


def concat_audio_wavs(wav_paths: list[Path], out_wav: Path) -> Path:
    cmd = [FFMPEG, "-y"]
    for wp in wav_paths:
        cmd.extend(["-i", str(wp)])
    n = len(wav_paths)
    inputs_tag = "".join(f"[{i}:a]" for i in range(n))
    cmd.extend([
        "-filter_complex", f"{inputs_tag}concat=n={n}:v=0:a=1[outa]",
        "-map", "[outa]", "-ar", "44100", "-ac", "1", str(out_wav),
    ])
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return out_wav


def synth_bgm_and_sfx(total_dur: float, scene_starts: list[float], pop_times: list[float], out_wav: Path, variant_idx: int = 0):
    sr = 44100
    n = int((total_dur + 0.5) * sr)
    t = np.linspace(0, n / sr, n, endpoint=False).astype(np.float32)
    buf = np.zeros(n, dtype=np.float32)

    # Rotate 4 distinct BGM chord/BPM presets across episodes (prevents YouTube/TikTok repetitious-audio flags)
    presets = [
        (112.0, [[220.0, 261.63, 329.63, 392.0], [174.61, 220.0, 261.63, 329.63], [196.0, 246.94, 293.66, 392.0], [164.81, 196.0, 246.94, 329.63]]),
        (106.0, [[261.63, 329.63, 392.0, 493.88], [220.0, 261.63, 329.63, 392.0], [174.61, 220.0, 261.63, 349.23], [196.0, 246.94, 293.66, 392.0]]),
        (116.0, [[196.0, 246.94, 293.66, 369.99], [164.81, 196.0, 246.94, 329.63], [261.63, 329.63, 392.0, 440.0], [293.66, 369.99, 440.0, 523.25]]),
        (108.0, [[293.66, 349.23, 440.0, 523.25], [220.0, 261.63, 329.63, 392.0], [233.08, 293.66, 349.23, 440.0], [261.63, 329.63, 392.0, 493.88]]),
    ]
    bpm, chords = presets[variant_idx % len(presets)]
    beat_len = 60.0 / bpm
    bar_len = beat_len * 4.0
    for bar in range(int(math.ceil(total_dur / bar_len)) + 1):
        freqs = chords[bar % len(chords)]
        i0 = int(bar * bar_len * sr)
        i1 = min(n, int((bar + 1) * bar_len * sr))
        if i0 >= n:
            break
        lt = t[i0:i1] - (bar * bar_len)
        pad = sum(np.sin(2 * np.pi * f * lt) * 0.25 for f in freqs)
        pulse = 0.72 + 0.28 * np.sin(2 * np.pi * (bpm / 60.0) * lt)
        env = np.minimum(1.0, lt / 0.16) * np.minimum(1.0, (bar_len - lt) / 0.16)
        buf[i0:i1] += (0.026 * pad * pulse * np.clip(env, 0, 1)).astype(np.float32)

    for b_idx in range(int(math.ceil(total_dur / beat_len))):
        idx0 = int(b_idx * beat_len * sr)
        d = int(0.055 * sr)
        if idx0 + d >= n:
            break
        lt = np.linspace(0, 0.055, d, endpoint=False)
        if b_idx % 2 == 0:
            ph = 2 * np.pi * np.cumsum(np.linspace(115.0, 48.0, d)) / sr
            buf[idx0:idx0 + d] += (0.044 * np.exp(-lt * 48.0) * np.sin(ph)).astype(np.float32)

    def add_whoosh(t0: float):
        idx0 = int(t0 * sr)
        d = int(0.14 * sr)
        if idx0 < 0 or idx0 + d >= n:
            return
        rng = np.random.default_rng(31 + idx0)
        soft = np.convolve(rng.standard_normal(d).astype(np.float32), np.ones(18, dtype=np.float32) / 18.0, mode="same")
        env = np.sin(np.pi * np.linspace(0, 1, d)) ** 2
        buf[idx0:idx0 + d] += (0.090 * env * soft).astype(np.float32)

    def add_pop(t0: float):
        idx0 = int(t0 * sr)
        d = int(0.065 * sr)
        if idx0 < 0 or idx0 + d >= n:
            return
        lt = np.linspace(0, 0.065, d, endpoint=False)
        ph = 2 * np.pi * np.cumsum(np.linspace(520.0, 920.0, d)) / sr
        env = np.sin(np.pi * lt / 0.065) ** 1.5
        buf[idx0:idx0 + d] += (0.105 * env * np.sin(ph)).astype(np.float32)

    for i, st in enumerate(scene_starts):
        if i > 0:
            add_whoosh(max(0.0, st - 0.04))
    for pt in pop_times:
        add_pop(pt)

    fade_n = int(0.4 * sr)
    buf[max(0, n - fade_n):] *= np.linspace(1.0, 0.0, min(fade_n, n), dtype=np.float32)
    pcm = (np.clip(buf, -0.95, 0.95) * 32767).astype(np.int16)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def extract_video_frames(vid_path: Path, target_w: int, target_h: int, max_sec: float, start_sec: float = 0.5) -> list[np.ndarray]:
    cap = cv2.VideoCapture(str(vid_path))
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_src = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
    needed = int(math.ceil(max_sec * FPS)) + 15
    frames = []
    for i in range(needed):
        t = start_sec + (i / FPS)
        fno = int(t * src_fps) % max(1, total_src)
        cap.set(cv2.CAP_PROP_POS_FRAMES, fno)
        ok, frame = cap.read()
        if not ok:
            if frames:
                frames.append(frames[-1])
            continue
        fh, fw = frame.shape[:2]
        tar = target_w / target_h
        if fw / fh > tar:
            nw = int(fh * tar)
            x0 = (fw - nw) // 2
            crop = frame[:, x0:x0 + nw]
        else:
            nh = int(fw / tar)
            y0 = (fh - nh) // 2
            crop = frame[y0:y0 + nh, :]
        frames.append(cv2.resize(crop, (target_w, target_h), interpolation=cv2.INTER_AREA))
    cap.release()
    return frames


def esc(s: str) -> str:
    return html_lib.escape(str(s or ""))


def render_hl(text: str, hl_word: str = "", hl_id: str = "") -> str:
    safe = esc(text).replace("\n", "<br/>")
    if hl_word and esc(hl_word) in safe:
        safe = safe.replace(esc(hl_word), f'<span class="hl-anim" id="{hl_id}">{esc(hl_word)}</span>', 1)
    return safe


def resolve_media_path(path_str: str) -> Path | None:
    if not path_str:
        return None
    p = Path(path_str)
    if p.exists():
        return p.resolve()
    p2 = ROOT_DIR / path_str
    if p2.exists():
        return p2.resolve()
    return None


def media_is_video(path_str: str) -> bool:
    p = resolve_media_path(path_str)
    return bool(p and p.suffix.lower() in (".mp4", ".webm", ".mov", ".mkv"))


def media_is_image(path_str: str) -> bool:
    p = resolve_media_path(path_str)
    return bool(p and p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))


def build_scene_html(idx: int, ch: dict) -> tuple[str, str]:
    sid = f"ch_{idx:02d}"
    stype = ch.get("scene_type", "media_insight")
    tag = esc(ch.get("chapter_tag", f"0{idx+1}"))
    title = ch.get("title", "")
    hl = ch.get("highlight_word", "")
    mpath = ch.get("media_path", "")
    resolved = resolve_media_path(mpath)
    has_vid = media_is_video(mpath)
    has_img = media_is_image(mpath)
    img_uri = resolved.as_uri() if (has_img and resolved) else ""

    def top_media_block(height_px: int = 960) -> str:
        if has_vid:
            return '<div class="vid-fade-top"></div><div class="vid-fade-bot"></div><div class="bottom-grid"></div>'
        if has_img:
            is_wide_banner = False
            if resolved:
                try:
                    with Image.open(resolved) as _im:
                        _iw, _ih = _im.size
                        if _ih > 0 and (_iw / _ih) >= 1.45:
                            is_wide_banner = True
                except Exception:
                    pass
            if is_wide_banner:
                return f"""
                <div class="bg-grid"></div>
                <div style="position:absolute; top:0; left:0; right:0; height:{height_px}px; overflow:hidden; z-index:8; background:#0F172A;">
                  <img src="{img_uri}" style="position:absolute; inset:0; width:100%; height:100%; object-fit:cover; filter:blur(28px) brightness(0.42); transform:scale(1.14);" />
                  <div style="position:relative; z-index:2; width:100%; height:100%; display:flex; align-items:center; justify-content:center; padding:88px 42px 110px; box-sizing:border-box;">
                    <img id="{sid}-img" src="{img_uri}" style="max-width:100%; max-height:100%; object-fit:contain; border-radius:24px; border:4px solid rgba(255,255,255,0.22); box-shadow:0 20px 50px rgba(0,0,0,0.55); transform-origin:center;" />
                  </div>
                </div>
                <div class="vid-fade-top"></div>
                <div class="vid-fade-bot" style="top:{height_px - 200}px;"></div>
                """
            return f"""
            <div class="bg-grid"></div>
            <div style="position:absolute; top:0; left:0; right:0; height:{height_px}px; overflow:hidden; z-index:8;">
              <img id="{sid}-img" src="{img_uri}" style="width:100%; height:100%; object-fit:cover; object-position:center 22%; transform-origin:center;" />
            </div>
            <div class="vid-fade-top"></div>
            <div class="vid-fade-bot" style="top:{height_px - 200}px;"></div>
            """
        return '<div class="bg-grid"></div>'

    if stype == "media_hook":
        card2_title = esc(ch.get("card2_title", "") or (ch.get("subtitles", [""])[0].replace("<em>", "").replace("</em>", ""))).replace("\n", "<br/>")
        card2_em = esc(ch.get("card2_emphasis", "") or ch.get("highlight_word", ""))
        badge = esc(ch.get("badge", "LIVE"))
        top_pos = "920px" if (has_vid or has_img) else "340px"
        inner = f"""
        {top_media_block(960)}
        <div style="position:absolute; top:{top_pos}; left:60px; right:60px; z-index:40; display:flex; flex-direction:column; gap:20px;">
          <div id="{sid}-p1" class="pop-card" style="padding:30px 36px;">
            <div class="ch-tag">{tag}</div>
            <div style="font-size:60px; font-weight:900; line-height:1.18;">{render_hl(title, hl, f"{sid}-hl")}</div>
          </div>
          <div id="{sid}-p2" class="pop-card-blue" style="padding:28px 36px; display:flex; align-items:center; justify-content:space-between; gap:16px;">
            <div style="font-size:46px; font-weight:900; line-height:1.22;">
              {card2_title}<br/><span style="color:#FDE047;">{card2_em}</span>
            </div>
            <div style="background:#FDE047; color:#0F172A; border:3px solid #0F172A; font-size:28px; font-weight:900; padding:12px 20px; border-radius:16px; white-space:nowrap;">{badge}</div>
          </div>
        </div>"""
        return sid, f'<div class="scene" id="{sid}">{inner}</div>'

    if stype == "gauge_bars":
        bars = ch.get("bars", [])[:3]
        rows_html = ""
        for bi, b in enumerate(bars):
            rows_html += f"""
            <div class="bar-row" id="{sid}-r{bi+1}">
              <div style="display:flex; justify-content:space-between; align-items:center; gap:12px;">
                <span style="font-size:34px; font-weight:900;">{esc(b.get("label", ""))}</span>
                <span style="font-size:34px; font-weight:900; color:#EF4444; white-space:nowrap;">{esc(b.get("value", ""))}</span>
              </div>
              <div class="gauge-track"><div class="gauge-fill" id="{sid}-g{bi+1}" data-pct="{int(b.get("pct", 70))}"></div></div>
            </div>"""
        stamp = esc(ch.get("stamp_text", ""))
        foot_l = esc(ch.get("footer_left", ""))
        foot_r = esc(ch.get("footer_right", ""))
        inner = f"""
        <div class="bg-grid"></div>
        <div style="position:absolute; top:195px; left:60px; right:60px; z-index:40; display:flex; flex-direction:column; gap:24px;">
          <div>
            <div class="ch-tag">{tag}</div>
            <div style="font-size:64px; font-weight:900; line-height:1.18;">{render_hl(title, hl, f"{sid}-hl")}</div>
          </div>
          {rows_html}
          <div id="{sid}-stamp" style="background:#EF4444; color:#FFFFFF; border:3.5px solid #0F172A; box-shadow:0 9px 0 #0F172A; border-radius:22px; padding:28px; text-align:center; font-size:40px; font-weight:900; transform:rotate(-1.2deg); margin-top:4px;">
            {stamp}
          </div>
          {f'<div id="{sid}-foot" class="pop-card-yellow" style="padding:24px 32px; display:flex; justify-content:space-between; align-items:center;"><span style="font-size:28px; font-weight:900;">{foot_l}</span><span style="font-size:30px; font-weight:900; color:#DC2626;">{foot_r}</span></div>' if foot_l else ''}
        </div>"""
        return sid, f'<div class="scene" id="{sid}">{inner}</div>'

    if stype == "official_capture":
        typed = esc(ch.get("typing_text", ""))
        btn_txt = esc(ch.get("button_text", "확인 →"))
        src_label = esc(ch.get("source_label", "공식 발표"))
        src_domain = esc(ch.get("source_domain", ""))
        specs = ch.get("specs", [])[:3]
        spec_classes = ["pop-card-yellow", "pop-card", "pop-card-blue"]
        specs_html = ""
        for si, sp in enumerate(specs):
            cls = spec_classes[si % 3]
            val_col = "color:#FDE047;" if cls == "pop-card-blue" else ""
            lbl_col = "color:#DBEAFE;" if cls == "pop-card-blue" else ("color:#64748B;" if cls == "pop-card" else "")
            specs_html += f"""
            <div id="{sid}-s{si+1}" class="{cls}" style="flex:1; padding:20px 12px; text-align:center;">
              <div style="font-size:22px; font-weight:800; {lbl_col}">{esc(sp.get("label", ""))}</div>
              <div style="font-size:34px; font-weight:900; margin-top:4px; {val_col}">{esc(sp.get("value", ""))}</div>
            </div>"""
        cap_img_uri = img_uri
        if not has_img and has_vid and resolved:
            try:
                _poster_p = resolved.parent / f"{resolved.stem}_capture_poster.jpg"
                if not _poster_p.exists():
                    _cap = cv2.VideoCapture(str(resolved))
                    _fc = int(_cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
                    if _fc > 4:
                        _cap.set(cv2.CAP_PROP_POS_FRAMES, max(1, _fc // 3))
                    _ok, _fr = _cap.read()
                    _cap.release()
                    if _ok and _fr is not None:
                        cv2.imwrite(str(_poster_p), _fr, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
                if _poster_p.exists():
                    cap_img_uri = _poster_p.as_uri()
            except Exception:
                pass
        img_block = (
            f'<img id="{sid}-img" src="{cap_img_uri}" style="width:100%; height:100%; object-fit:cover; object-position:center top; transform-origin:center;" />'
            if cap_img_uri
            else (
                f'<div style="width:100%; height:100%; background:linear-gradient(145deg, #0F172A 0%, #1E3A8A 62%, #1D4ED8 100%); '
                f'display:flex; flex-direction:column; justify-content:space-between; padding:34px 36px; color:#FFFFFF;">'
                f'<div style="display:flex; justify-content:space-between; align-items:center;">'
                f'<span style="background:#FACC15; color:#0F172A; font-size:21px; font-weight:900; padding:7px 16px; border-radius:999px;">OFFICIAL BRIEF</span>'
                f'<span style="font-size:22px; font-weight:800; color:#93C5FD;">{src_domain or "OFFICIAL"}</span>'
                f'</div>'
                f'<div style="font-size:48px; font-weight:900; line-height:1.25; color:#FFFFFF;">{esc(typed) or src_label}</div>'
                f'<div style="display:flex; gap:10px; flex-wrap:wrap;">'
                + "".join(
                    f'<span style="background:rgba(255,255,255,0.14); border:1px solid rgba(147,197,253,0.45); color:#E0F2FE; font-size:22px; font-weight:800; padding:8px 16px; border-radius:12px;">✓ {esc(sp.get("label",""))}: {esc(sp.get("value",""))}</span>'
                    for sp in specs
                )
                + f'</div></div>'
            )
        )
        inner = f"""
        <div class="bg-grid"></div>
        <div style="position:absolute; top:175px; left:60px; right:60px; z-index:40; display:flex; flex-direction:column; gap:22px;">
          <div>
            <div class="ch-tag" style="background:#2563EB;">{tag}</div>
            <div style="font-size:60px; font-weight:900; line-height:1.18;">{render_hl(title, hl, f"{sid}-hl")}</div>
          </div>
          {f'<div class="pop-card" style="padding:22px 26px; display:flex; align-items:center; justify-content:space-between; gap:14px;"><div style="font-size:30px; font-weight:900;"><span id="{sid}-typed" data-full="{typed}"></span><span style="color:#2563EB;">|</span></div><div style="background:#2563EB; color:#FFF; border:2.5px solid #0F172A; box-shadow:0 4px 0 #0F172A; font-size:24px; font-weight:900; padding:10px 20px; border-radius:14px; white-space:nowrap;">{btn_txt}</div></div>' if typed else ''}
          <div class="pop-card" style="padding:16px;">
            <div style="border-radius:16px; overflow:hidden; height:470px; border:2.5px solid #0F172A; background:#0F172A;">
              {img_block}
            </div>
            <div style="padding:14px 8px 4px 8px; display:flex; justify-content:space-between; align-items:center;">
              <span style="font-size:24px; font-weight:900;">{src_label}</span>
              <span style="font-size:22px; font-weight:800; color:#2563EB;">{src_domain}</span>
            </div>
          </div>
          <div style="display:flex; gap:14px;">{specs_html}</div>
        </div>"""
        return sid, f'<div class="scene" id="{sid}">{inner}</div>'

    if stype == "chat_or_quote":
        typed = esc(ch.get("typing_text", ""))
        badge = esc(ch.get("badge", "핵심 확인 ✓"))
        top_pos = "925px" if (has_vid or has_img) else "420px"
        inner = f"""
        {top_media_block(960)}
        <div style="position:absolute; top:{top_pos}; left:60px; right:60px; z-index:40; display:flex; flex-direction:column; gap:20px;">
          <div id="{sid}-p1" class="pop-card" style="padding:32px 36px;">
            <div class="ch-tag" style="background:#2563EB;">{tag}</div>
            <div style="font-size:48px; font-weight:900; line-height:1.22; margin-bottom:20px;">{render_hl(title, hl, f"{sid}-hl")}</div>
            <div style="background:#F1F5F9; border:2.5px solid #0F172A; border-radius:18px; padding:20px 24px; display:flex; align-items:center; justify-content:space-between; gap:14px;">
              <span style="font-size:29px; font-weight:900; color:#0F172A;"><span id="{sid}-typed" data-full="{typed}"></span><span style="color:#2563EB;">|</span></span>
              <span id="{sid}-p2" style="background:#10B981; color:#FFF; border:2px solid #0F172A; font-size:23px; font-weight:900; padding:8px 16px; border-radius:12px; white-space:nowrap;">{badge}</span>
            </div>
          </div>
        </div>"""
        return sid, f'<div class="scene" id="{sid}">{inner}</div>'

    if stype == "before_after":
        old_lbl = esc(ch.get("old_label", "기존"))
        old_txt = esc(ch.get("old_text", "")).replace("\n", "<br/>")
        new_lbl = esc(ch.get("new_label", "지금"))
        new_txt = esc(ch.get("new_text", "")).replace("\n", "<br/>")
        tip_l = esc(ch.get("tip_left", ""))
        tip_r = esc(ch.get("tip_right", ""))
        inner = f"""
        <div class="bg-grid"></div>
        <div style="position:absolute; top:210px; bottom:510px; left:60px; right:60px; z-index:40; display:flex; flex-direction:column; justify-content:center; gap:30px;">
          <div>
            <div class="ch-tag">{tag}</div>
            <div style="font-size:64px; font-weight:900; line-height:1.2;">{render_hl(title, hl, f"{sid}-hl")}</div>
          </div>
          <div id="{sid}-p1" class="pop-card" style="padding:44px 42px; background:#FFFFFF;">
            <div style="font-size:26px; font-weight:800; color:#64748B;">{old_lbl}</div>
            <div style="font-size:44px; font-weight:900; color:#334155; margin-top:12px; line-height:1.3;">{old_txt}</div>
          </div>
          <div style="text-align:center; font-size:52px; font-weight:900; color:#2563EB; line-height:1;">↓</div>
          <div id="{sid}-p2" class="pop-card-blue" style="padding:46px 42px;">
            <div style="font-size:26px; font-weight:800; color:#DBEAFE;">{new_lbl}</div>
            <div style="font-size:46px; font-weight:900; color:#FDE047; margin-top:12px; line-height:1.3;">{new_txt}</div>
          </div>
          {f'<div id="{sid}-p3" class="pop-card-yellow" style="padding:28px 34px; display:flex; justify-content:space-between; align-items:center; gap:14px;"><span style="font-size:28px; font-weight:900;">{tip_l}</span><span style="font-size:30px; font-weight:900; color:#1D4ED8; text-align:right;">{tip_r}</span></div>' if tip_l else ''}
        </div>"""
        return sid, f'<div class="scene" id="{sid}">{inner}</div>'

    if stype == "trend_chart":
        # Animated SVG mini line chart for stock/metric/benchmark movements!
        pts = ch.get("chart_points", [{"label": "사임", "y": 72}, {"label": "급락", "y": 28}, {"label": "지지", "y": 54}, {"label": "복귀", "y": 88}])
        chart_badge = esc(ch.get("badge", "급반등 ▲"))
        chart_sub = esc(ch.get("chart_subtitle", "발표 전후 흐름 (개념 추이)"))
        tip_l = esc(ch.get("tip_left", "핵심 변화"))
        tip_r = esc(ch.get("tip_right", ""))
        # Build SVG coordinates inside 820x360 viewBox with generous side margins & anti-overlap halos
        xs = [98 + int(i * (624 / max(1, len(pts) - 1))) for i in range(len(pts))]
        ys = [312 - int(max(12, min(92, p.get("y", 50))) * 2.45) for p in pts]
        poly = " ".join(f"{x},{y}" for x, y in zip(xs, ys))
        area = f"{xs[0]},330 " + poly + f" {xs[-1]},330"
        dots_svg = ""
        for idx_p, (x, y, pt) in enumerate(zip(xs, ys, pts)):
            col = "#10B981" if idx_p == len(pts) - 1 else ("#EF4444" if y > 210 else "#2563EB")
            steep_climb_right = (idx_p < len(pts) - 1) and ((y - ys[idx_p + 1]) > 42)
            lbl_x = x - 18 if steep_climb_right else x
            lbl_y = max(30, y - 26)
            val_y = min(322, y + 40)
            dots_svg += f'<circle cx="{x}" cy="{y}" r="13" fill="{col}" stroke="#0F172A" stroke-width="4" />'
            dots_svg += f'<text x="{lbl_x}" y="{lbl_y}" text-anchor="middle" font-size="24" font-weight="900" fill="#0F172A" paint-order="stroke" stroke="#FFFFFF" stroke-width="8" stroke-linejoin="round">{esc(pt.get("label", ""))}</text>'
            if pt.get("val"):
                dots_svg += f'<text x="{x}" y="{val_y}" text-anchor="middle" font-size="21" font-weight="800" fill="{col}" paint-order="stroke" stroke="#FFFFFF" stroke-width="6" stroke-linejoin="round">{esc(pt.get("val", ""))}</text>'
        inner = f"""
        <div class="bg-grid"></div>
        <div style="position:absolute; top:200px; bottom:510px; left:60px; right:60px; z-index:40; display:flex; flex-direction:column; justify-content:center; gap:26px;">
          <div>
            <div class="ch-tag" style="background:#2563EB;">{tag}</div>
            <div style="font-size:64px; font-weight:900; line-height:1.18;">{render_hl(title, hl, f"{sid}-hl")}</div>
          </div>
          <div id="{sid}-p1" class="pop-card" style="padding:32px 30px;">
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:18px;">
              <span style="font-size:26px; font-weight:900; color:#475569;">{chart_sub}</span>
              <span style="background:#10B981; color:#FFF; border:2.5px solid #0F172A; font-size:24px; font-weight:900; padding:8px 18px; border-radius:12px;">{chart_badge}</span>
            </div>
            <svg viewBox="0 0 820 360" style="width:100%; height:420px; display:block;">
              <defs>
                <linearGradient id="cg-{sid}" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stop-color="#2563EB" stop-opacity="0.28" />
                  <stop offset="100%" stop-color="#2563EB" stop-opacity="0.02" />
                </linearGradient>
              </defs>
              <line x1="40" y1="90" x2="780" y2="90" stroke="#CBD5E1" stroke-width="2" stroke-dasharray="8 8" />
              <line x1="40" y1="210" x2="780" y2="210" stroke="#CBD5E1" stroke-width="2" stroke-dasharray="8 8" />
              <line x1="40" y1="330" x2="780" y2="330" stroke="#0F172A" stroke-width="3" />
              <polygon points="{area}" fill="url(#cg-{sid})" />
              <polyline id="{sid}-line" points="{poly}" fill="none" stroke="#2563EB" stroke-width="9" stroke-linecap="round" stroke-linejoin="round" stroke-dasharray="1400" stroke-dashoffset="1400" />
              {dots_svg}
            </svg>
          </div>
          {f'<div id="{sid}-p2" class="pop-card-yellow" style="padding:26px 34px; display:flex; justify-content:space-between; align-items:center; gap:14px;"><span style="font-size:28px; font-weight:900;">{tip_l}</span><span style="font-size:30px; font-weight:900; color:#1D4ED8; text-align:right;">{tip_r}</span></div>' if tip_r else ''}
        </div>"""
        return sid, f'<div class="scene" id="{sid}">{inner}</div>'

    if stype == "wrap_checklist":
        items = ch.get("checklist", [])[:3]
        cta = esc(ch.get("cta_text", "📌 자세한 정리·사용법은 설명 참고 · 팔로우하고 매일 받아보세요"))
        notion_preview_file = ROOT_DIR / "branding" / "notion_preview.png"
        notion_thumb_html = ""
        if notion_preview_file.exists():
            nb64 = base64.b64encode(notion_preview_file.read_bytes()).decode("ascii")
            notion_thumb_html = f'<img src="data:image/png;base64,{nb64}" style="width:140px; height:140px; object-fit:cover; object-position:top; border-radius:14px; border:2.5px solid #0F172A; flex-shrink:0;" />'
        else:
            notion_thumb_html = (
                '<div style="width:136px; height:136px; border-radius:14px; border:2.5px solid #0F172A; background:#F8FAFC; overflow:hidden; flex-shrink:0; display:flex; flex-direction:column;">'
                '<div style="background:#0F172A; padding:6px 8px; font-size:12px; font-weight:900; color:#93C5FD; text-align:center;">NOTION</div>'
                '<div style="padding:10px 8px; display:flex; flex-direction:column; gap:6px; flex:1; justify-content:center;">'
                '<div style="font-size:15px; font-weight:900; color:#2563EB; text-align:center;">⚡ 사용법 허브</div>'
                '<div style="height:8px; background:#DBEAFE; border-radius:4px;"></div>'
                '<div style="height:8px; background:#E2E8F0; border-radius:4px; width:80%; margin:0 auto;"></div>'
                '<div style="height:8px; background:#FEF08A; border-radius:4px; width:65%; margin:0 auto;"></div>'
                '</div></div>'
            )

        rows = ""
        for ci, it in enumerate(items):
            rows += f"""
            <div id="{sid}-r{ci+1}" style="background:#F1F5FF; border:2px solid #BFDBFE; border-radius:14px; padding:15px 20px; display:flex; align-items:center; gap:14px;">
              <span style="background:#2563EB; color:#FFFFFF; font-size:21px; font-weight:900; padding:4px 11px; border-radius:8px; flex-shrink:0;">0{ci+1}</span>
              <span style="font-size:28px; font-weight:900; color:#0F172A; line-height:1.25;">{esc(it)}</span>
            </div>"""

        clean_tag = tag.replace(" · ", " ").strip()
        wrap_title_html = (
            render_hl(title, hl, f"{sid}-hl")
            if title
            else '오늘 핵심 요약 &amp;<br/><span style="color:#2563EB;">프로필 가이드</span>에서 확인'
        )
        inner = f"""
        <div class="bg-grid"></div>
        <div style="position:absolute; top:210px; bottom:510px; left:58px; right:58px; z-index:40; display:flex; flex-direction:column; justify-content:center; gap:24px;">
          <!-- Brand Header -->
          <div style="display:flex; justify-content:space-between; align-items:center;">
            <span style="background:#2563EB; color:#FFFFFF; border:3px solid #0F172A; box-shadow:0 4px 0 #0F172A; font-size:25px; font-weight:900; padding:10px 22px; border-radius:999px;">
              ⚡ AI 데일리 트렌드 · {clean_tag}
            </span>
            <span style="background:#0F172A; color:#FACC15; font-size:22px; font-weight:900; padding:9px 18px; border-radius:12px;">
              프로필 가이드 허브
            </span>
          </div>

          <!-- Bold Wrap Title (respects episode's actual Ch 06 title) -->
          <div style="font-size:52px; font-weight:900; line-height:1.18; color:#0F172A;">
            {wrap_title_html}
          </div>

          <!-- Main Hard-Shadow Summary Card -->
          <div class="pop-card" style="padding:26px 28px; display:flex; flex-direction:column; gap:14px;">
            {rows}
            <div style="margin-top:6px; padding-top:16px; border-top:2px dashed #CBD5E1; display:flex; align-items:center; gap:18px;">
              {notion_thumb_html}
              <div style="display:flex; flex-direction:column; gap:6px;">
                <span style="font-size:21px; font-weight:900; color:#2563EB;">📌 aidailytrend.vercel.app</span>
                <span style="font-size:26px; font-weight:900; color:#0F172A; line-height:1.3;">오늘 브리핑 원문·요약 &amp; AI 가이드<br/>프로필 링크에 정리해 뒀어요</span>
              </div>
            </div>
          </div>

          <!-- Yellow Pill CTA Banner -->
          <div id="{sid}-cta" class="pop-card-yellow" style="padding:24px 28px; text-align:center; font-size:30px; font-weight:900; border-radius:999px;">
            {cta}
          </div>
        </div>"""
        return sid, f'<div class="scene" id="{sid}">{inner}</div>'

    # Default: media_insight
    tip_l = esc(ch.get("tip_left", "핵심 포인트"))
    tip_r = esc(ch.get("tip_right", ""))
    top_pos = "925px" if (has_vid or has_img) else "360px"
    inner = f"""
    {top_media_block(960)}
    <div style="position:absolute; top:{top_pos}; left:60px; right:60px; z-index:40; display:flex; flex-direction:column; gap:20px;">
      <div id="{sid}-p1" class="pop-card" style="padding:32px 36px;">
        <div class="ch-tag">{tag}</div>
        <div style="font-size:50px; font-weight:900; line-height:1.22;">{render_hl(title, hl, f"{sid}-hl")}</div>
      </div>
      {f'<div id="{sid}-p2" class="pop-card-yellow" style="padding:22px 32px; display:flex; justify-content:space-between; align-items:center; gap:12px;"><span style="font-size:27px; font-weight:900;">{tip_l}</span><span style="font-size:29px; font-weight:900; color:#1D4ED8; text-align:right;">{tip_r}</span></div>' if tip_r else ''}
    </div>"""
    return sid, f'<div class="scene" id="{sid}">{inner}</div>'


def build_master_html(chapters: list[dict], tl: list[dict], sub_events: list[dict]) -> str:
    scenes_html = []
    for idx, ch in enumerate(chapters):
        _, sh = build_scene_html(idx, ch)
        scenes_html.append(sh)

    tl_json = json.dumps(tl, ensure_ascii=False)
    sub_json = json.dumps(sub_events, ensure_ascii=False)

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8" />
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard/dist/web/static/pretendard.css" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 1080px;
    height: 1920px;
    overflow: hidden;
    font-family: 'Pretendard', 'Malgun Gothic', -apple-system, sans-serif;
    background: transparent;
    color: #0F172A;
    letter-spacing: -0.03em;
    word-break: keep-all;
    overflow-wrap: break-word;
  }}
  .bg-grid {{
    position: absolute;
    inset: 0;
    background-color: #E8EFFA;
    background-image:
      radial-gradient(ellipse 980px 480px at 50% -20px, rgba(37, 99, 235, 0.18), transparent 72%),
      linear-gradient(to right, rgba(15, 23, 42, 0.115) 1.5px, transparent 1.5px),
      linear-gradient(to bottom, rgba(15, 23, 42, 0.115) 1.5px, transparent 1.5px);
    background-size: 100% 100%, 48px 48px, 48px 48px;
    z-index: 1;
  }}
  .bottom-grid {{
    position: absolute;
    top: 940px; left: 0; right: 0; bottom: 0;
    background-color: #E8EFFA;
    background-image:
      linear-gradient(to right, rgba(15, 23, 42, 0.115) 1.5px, transparent 1.5px),
      linear-gradient(to bottom, rgba(15, 23, 42, 0.115) 1.5px, transparent 1.5px);
    background-size: 48px 48px, 48px 48px;
    z-index: 5;
  }}
  .vid-fade-top {{
    position: absolute;
    top: 0; left: 0; right: 0;
    height: 210px;
    background: linear-gradient(to bottom, #E8EFFA 0%, rgba(232,239,250,0.82) 26%, rgba(232,239,250,0.30) 64%, transparent 100%);
    z-index: 12;
    pointer-events: none;
  }}
  .vid-fade-bot {{
    position: absolute;
    top: 760px; left: 0; right: 0;
    height: 200px;
    background: linear-gradient(to bottom, transparent 0%, rgba(232,239,250,0.55) 50%, #E8EFFA 100%);
    z-index: 12;
    pointer-events: none;
  }}
  .scene {{ position: absolute; inset: 0; display: none; }}
  .scene.active {{ display: block; }}

  .pop-card {{
    background: #FFFFFF;
    border: 3.5px solid #0F172A;
    border-radius: 26px;
    box-shadow: 0 10px 0 #0F172A;
  }}
  .pop-card-blue {{
    background: #2563EB;
    color: #FFFFFF;
    border: 3.5px solid #0F172A;
    border-radius: 26px;
    box-shadow: 0 10px 0 #0F172A;
  }}
  .pop-card-yellow {{
    background: #FEF08A;
    color: #0F172A;
    border: 3.5px solid #0F172A;
    border-radius: 24px;
    box-shadow: 0 8px 0 #0F172A;
  }}
  .ch-tag {{
    display: inline-block;
    background: #0F172A;
    color: #FFFFFF;
    font-size: 24px;
    font-weight: 900;
    padding: 8px 20px;
    border-radius: 12px;
    margin-bottom: 14px;
  }}
  .hl-anim {{
    background-image: linear-gradient(transparent 45%, #FDE047 45%, #FDE047 96%, transparent 96%);
    background-repeat: no-repeat;
    background-size: 0% 100%;
    padding: 0 6px;
  }}
  .bar-row {{
    background: #FFFFFF;
    border: 3.5px solid #0F172A;
    border-radius: 22px;
    padding: 30px 34px;
    box-shadow: 0 9px 0 #0F172A;
  }}
  .gauge-track {{
    width: 100%;
    height: 18px;
    background: #E2E8F0;
    border: 2px solid #0F172A;
    border-radius: 999px;
    overflow: hidden;
    margin-top: 14px;
  }}
  .gauge-fill {{
    height: 100%;
    width: 0%;
    background: #EF4444;
    border-radius: 999px;
  }}

  .sub-wrap {{
    position: absolute;
    left: 60px;
    right: 60px;
    bottom: 390px;
    display: flex;
    justify-content: center;
    z-index: 80;
  }}
  .sub-pill {{
    background: #0F172A;
    color: #FFFFFF;
    border: 3.5px solid #FFFFFF;
    font-size: 52px;
    font-weight: 900;
    line-height: 1.24;
    text-align: center;
    padding: 18px 34px;
    border-radius: 22px;
    box-shadow: 0 12px 28px rgba(15, 23, 42, 0.30);
    max-width: 100%;
  }}
  .sub-pill em {{ font-style: normal; color: #FDE047; }}
</style>
</head>
<body>
  {''.join(scenes_html)}
  <div class="sub-wrap"><div class="sub-pill" id="sub-pill"></div></div>

<script>
const TL = {tl_json};
const SUBS = {sub_json};

function clamp01(x) {{ return Math.max(0, Math.min(1, x)); }}
function easeOut(x) {{ x = clamp01(x); return 1 - Math.pow(1 - x, 3); }}
function popScale(x) {{
  x = clamp01(x);
  if (x <= 0) return 0.001;
  const c1 = 2.1, c3 = c1 + 1;
  return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2);
}}
function applyPop(id, lt, delay, dur=0.26) {{
  const el = document.getElementById(id);
  if (!el) return;
  const x = clamp01((lt - delay) / dur);
  el.style.opacity = clamp01((lt - delay) / 0.10);
  el.style.transform = `scale(${{(0.85 + 0.15 * popScale(x)).toFixed(4)}}) translateY(${{((1 - easeOut(x)) * 22).toFixed(1)}}px)`;
}}

window.setTime = function(t) {{
  let cur = TL[TL.length - 1];
  for (const ch of TL) {{
    if (t >= ch.start && t < ch.end) {{ cur = ch; break; }}
  }}
  const lt = Math.max(0, t - cur.start);
  const dur = Math.max(0.5, cur.end - cur.start);
  const sid = cur.id;

  for (const ch of TL) {{
    const el = document.getElementById(ch.id);
    if (ch.id === sid) el.classList.add('active');
    else el.classList.remove('active');
  }}

  // Rapid 52px subtitle pop
  let curSub = SUBS[SUBS.length - 1];
  for (const s of SUBS) {{
    if (t >= s.start && t < s.end) {{ curSub = s; break; }}
  }}
  const st = Math.max(0, t - curSub.start);
  const pill = document.getElementById('sub-pill');
  pill.innerHTML = curSub.html;
  pill.style.opacity = clamp01(st / 0.08);
  pill.style.transform = `scale(${{(0.88 + 0.12 * popScale(st / 0.18)).toFixed(4)}})`;

  // Universal micro-animations for any present elements in this scene
  const hl = document.getElementById(sid + '-hl');
  if (hl) hl.style.backgroundSize = (easeOut((lt - 0.25) / 0.45) * 100).toFixed(1) + '% 100%';

  const img = document.getElementById(sid + '-img');
  if (img) img.style.transform = `scale(${{(1.0 + 0.08 * clamp01(lt / dur)).toFixed(4)}})`;

  applyPop(sid + '-p1', lt, 0.04, 0.28);
  applyPop(sid + '-p2', lt, 1.45, 0.28);
  applyPop(sid + '-p3', lt, 2.35, 0.28);

  // Sequential rows & gauges
  for (let i = 1; i <= 3; i++) {{
    const d = 0.25 + (i - 1) * 0.95;
    applyPop(sid + '-r' + i, lt, d, 0.26);
    const g = document.getElementById(sid + '-g' + i);
    if (g) {{
      const pct = parseFloat(g.dataset.pct || '70');
      g.style.width = (easeOut((lt - (d + 0.10)) / 0.65) * pct).toFixed(1) + '%';
    }}
    applyPop(sid + '-s' + i, lt, 1.2 + (i - 1) * 0.45, 0.26);
  }}

  // Stamp slam
  const stamp = document.getElementById(sid + '-stamp');
  if (stamp) {{
    const sx = clamp01((lt - 2.90) / 0.24);
    stamp.style.opacity = clamp01((lt - 2.90) / 0.08);
    stamp.style.transform = `rotate(-1.2deg) scale(${{(1.42 - 0.42 * easeOut(sx)).toFixed(4)}})`;
  }}
  applyPop(sid + '-foot', lt, 3.25, 0.26);
  applyPop(sid + '-cta', lt, 3.20, 0.28);

  // Live typing text
  const typed = document.getElementById(sid + '-typed');
  if (typed) {{
    const full = typed.dataset.full || '';
    const n = Math.floor(clamp01((lt - 0.20) / 1.40) * full.length);
    typed.textContent = full.slice(0, n);
  }}

  // Animated SVG trend chart line draw
  const chartLine = document.getElementById(sid + '-line');
  if (chartLine) {{
    const lp = easeOut((lt - 0.20) / 1.60);
    chartLine.style.strokeDashoffset = (1400 * (1 - lp)).toFixed(1);
  }}

  return sid;
}};
</script>
</body>
</html>"""


def _extract_poster_uri(chapters: list[dict], work_dir: Path, ep_id: str) -> str:
    """Return a data:image/jpeg;base64 URI, preferring crisp images first, then video frame at ~2.5s."""
    work_dir.mkdir(parents=True, exist_ok=True)
    # Pass 1: prefer high-res static images/screenshots (much crisper than mid-motion video frames)
    for ch in chapters:
        mpath = ch.get("media_path", "")
        rp = resolve_media_path(mpath)
        if rp and media_is_image(mpath):
            mime = "image/png" if rp.suffix.lower() == ".png" else (
                "image/webp" if rp.suffix.lower() == ".webp" else "image/jpeg"
            )
            b64 = base64.b64encode(rp.read_bytes()).decode("ascii")
            return f"data:{mime};base64,{b64}"

    # Pass 2: fallback to video frame sampled around 2.5s (avoids blurry 0s fade-in)
    for ch in chapters:
        mpath = ch.get("media_path", "")
        rp = resolve_media_path(mpath)
        if rp and media_is_video(mpath):
            cap = cv2.VideoCapture(str(rp))
            fps_v = cap.get(cv2.CAP_PROP_FPS) or 30.0
            total_v = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
            target_f = min(max(0, int(2.5 * fps_v)), max(0, int(total_v * 0.35)))
            cap.set(cv2.CAP_PROP_POS_FRAMES, target_f)
            ok, frame = cap.read()
            if not ok:
                cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ok, frame = cap.read()
            cap.release()
            if ok and frame is not None:
                poster_jpg = work_dir / f"{ep_id}_cover_poster.jpg"
                cv2.imwrite(str(poster_jpg), frame, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
                b64 = base64.b64encode(poster_jpg.read_bytes()).decode("ascii")
                return f"data:image/jpeg;base64,{b64}"
    return ""


def _render_static_hl(text: str, hl_word: str = "") -> str:
    safe = esc(text).replace("\n", "<br/>")
    if hl_word and esc(hl_word) in safe:
        safe = safe.replace(esc(hl_word), f'<span class="hl-static">{esc(hl_word)}</span>', 1)
    return safe


def render_reels_cover(spec: dict, out_dir: Path) -> Path:
    """Render a 1080x1920 Instagram Reels cover PNG optimized for center 4:5 & 1:1 profile grid crops."""
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir = out_dir / "work"
    ep_id = spec.get("episode_id", "EP-001")
    chapters = spec.get("chapters", [])
    ch1 = chapters[0] if chapters else {}

    pill_tag = esc(spec.get("cover_pill_tag", "AI 데일리 트렌드"))
    title_raw = ch1.get("title", "") or spec.get("youtube_title", ep_id)
    hl_word = ch1.get("highlight_word", "")
    badge_text = esc(
        ch1.get("card2_emphasis")
        or ch1.get("card2_title")
        or ch1.get("badge")
        or "1분 핵심 요약"
    )
    sub_label = esc(ch1.get("card2_title", "") if ch1.get("card2_emphasis") else "1분 브리핑")

    poster_uri = _extract_poster_uri(chapters, work_dir, ep_id)
    if poster_uri:
        hero_html = f'<img src="{poster_uri}" style="width:100%; height:100%; object-fit:cover; object-position:center 25%; display:block;" />'
    else:
        hero_html = (
            f'<div style="width:100%; height:100%; background:linear-gradient(135deg, #0F172A 0%, #1E3A8A 100%); '
            f'display:flex; align-items:center; justify-content:center; padding:36px; text-align:center; '
            f'color:#FDE047; font-size:52px; font-weight:900; line-height:1.25;">{badge_text}</div>'
        )

    cover_html = f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8" />
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard/dist/web/static/pretendard.css" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 1080px;
    height: 1920px;
    overflow: hidden;
    font-family: 'Pretendard', 'Malgun Gothic', -apple-system, sans-serif;
    background-color: #E8EFFA;
    background-image:
      radial-gradient(ellipse 980px 520px at 50% 18%, rgba(37, 99, 235, 0.20), transparent 72%),
      radial-gradient(ellipse 840px 480px at 50% 85%, rgba(37, 99, 235, 0.12), transparent 72%),
      linear-gradient(to right, rgba(15, 23, 42, 0.115) 1.5px, transparent 1.5px),
      linear-gradient(to bottom, rgba(15, 23, 42, 0.115) 1.5px, transparent 1.5px);
    background-size: 100% 100%, 100% 100%, 48px 48px, 48px 48px;
    color: #0F172A;
    letter-spacing: -0.035em;
    word-break: keep-all;
    overflow-wrap: break-word;
    position: relative;
  }}
  .safe-zone {{
    position: absolute;
    top: 360px;
    bottom: 360px;
    left: 58px;
    right: 58px;
    display: flex;
    align-items: center;
    justify-content: center;
  }}
  .cover-card {{
    width: 100%;
    background: #FFFFFF;
    border: 4px solid #0F172A;
    border-radius: 30px;
    box-shadow: 0 12px 0 #0F172A;
    padding: 36px 38px 34px 38px;
    display: flex;
    flex-direction: column;
    gap: 24px;
  }}
  .pill-row {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
  }}
  .blue-pill {{
    display: inline-flex;
    align-items: center;
    gap: 10px;
    background: #2563EB;
    color: #FFFFFF;
    border: 3px solid #0F172A;
    box-shadow: 0 4px 0 #0F172A;
    font-size: 26px;
    font-weight: 900;
    padding: 10px 22px;
    border-radius: 999px;
    letter-spacing: -0.01em;
  }}
  .ep-chip {{
    font-size: 22px;
    font-weight: 900;
    color: #475569;
    background: #F1F5F9;
    border: 2.5px solid #0F172A;
    padding: 8px 18px;
    border-radius: 12px;
  }}
  .cover-title {{
    font-size: 62px;
    font-weight: 900;
    line-height: 1.18;
    color: #0F172A;
  }}
  .hl-static {{
    background-image: linear-gradient(transparent 46%, #FDE047 46%, #FDE047 96%, transparent 96%);
    padding: 0 6px;
  }}
  .hero-frame {{
    width: 100%;
    height: 440px;
    border-radius: 20px;
    border: 3px solid #0F172A;
    overflow: hidden;
    background: #0F172A;
  }}
  .punch-bar {{
    background: #FEF08A;
    border: 3px solid #0F172A;
    box-shadow: 0 6px 0 #0F172A;
    border-radius: 18px;
    padding: 20px 26px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
  }}
  .punch-main {{
    font-size: 36px;
    font-weight: 900;
    color: #0F172A;
    line-height: 1.2;
  }}
  .punch-tag {{
    background: #0F172A;
    color: #FDE047;
    font-size: 23px;
    font-weight: 900;
    padding: 10px 18px;
    border-radius: 12px;
    white-space: nowrap;
  }}
</style>
</head>
<body>
  <div class="safe-zone">
    <div class="cover-card">
      <div class="pill-row">
        <span class="blue-pill">⚡ {pill_tag}</span>
        <span class="ep-chip">1분 핵심 요약</span>
      </div>
      <div class="cover-title">{_render_static_hl(title_raw, hl_word)}</div>
      <div class="hero-frame">{hero_html}</div>
      <div class="punch-bar">
        <span class="punch-main">{badge_text}</span>
        <span class="punch-tag">{sub_label}</span>
      </div>
    </div>
  </div>
</body>
</html>"""

    out_png = out_dir / f"{ep_id}_reels_cover.png"
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1080, "height": 1920}, device_scale_factor=1)
        page.set_content(cover_html, wait_until="networkidle")
        page.screenshot(path=str(out_png), type="png")
        browser.close()

    print(f"[Cover] Saved Reels cover -> {out_png}", flush=True)
    return out_png


def _mix_voice_and_bgm(
    voice_wav: Path,
    total_dur: float,
    starts: list[float],
    pop_times: list[float],
    bgm_variant: int,
    bgm_wav: Path,
    mixed_wav: Path,
) -> Path:
    synth_bgm_and_sfx(total_dur, starts, pop_times, bgm_wav, variant_idx=bgm_variant)
    subprocess.run(
        [
            FFMPEG, "-y", "-i", str(voice_wav), "-i", str(bgm_wav),
            "-filter_complex", "[0:a]volume=1.14[v];[1:a]volume=0.74[b];[v][b]amix=inputs=2:duration=longest:dropout_transition=0,alimiter=limit=0.95",
            "-ar", "44100", "-ac", "2", str(mixed_wav),
        ],
        check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    return mixed_wav


def _capture_frames_range(
    page,
    start_f: int,
    end_f: int,
    frames_dir: Path,
    vid_map: dict,
    tl_by_id: dict,
    preview_map: dict,
    saved_previews: dict,
) -> None:
    frames_dir.mkdir(parents=True, exist_ok=True)
    for f_idx in range(start_f, end_f):
        t = f_idx / FPS
        sid = page.evaluate(f"window.setTime({t:.4f})")
        out_jpg = frames_dir / f"frame_{f_idx:05d}.jpg"

        if sid in vid_map:
            png_bytes = page.screenshot(omit_background=True, type="png")
            ov = cv2.imdecode(np.frombuffer(png_bytes, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
            if ov.ndim == 3 and ov.shape[2] == 4:
                v_frames, vh = vid_map[sid]
                local_idx = int((t - tl_by_id[sid]["start"]) * FPS)
                vf = v_frames[min(max(0, local_idx), len(v_frames) - 1)]
                canvas = np.full((1920, 1080, 3), (250, 239, 232), dtype=np.uint8)
                canvas[0:vh, 0:1080] = vf
                a = ov[:, :, 3:4].astype(np.float32) / 255.0
                comp = (ov[:, :, :3].astype(np.float32) * a + canvas.astype(np.float32) * (1.0 - a)).astype(np.uint8)
            else:
                comp = ov[:, :, :3]
            cv2.imwrite(str(out_jpg), comp, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
        else:
            page.screenshot(path=str(out_jpg), type="jpeg", quality=92)

        if f_idx in preview_map:
            saved_previews[preview_map[f_idx]] = out_jpg


def _link_or_copy_shared_frames(src_dir: Path, dst_dir: Path, count: int) -> None:
    dst_dir.mkdir(parents=True, exist_ok=True)
    for f_idx in range(count):
        fname = f"frame_{f_idx:05d}.jpg"
        src = src_dir / fname
        dst = dst_dir / fname
        if dst.exists():
            dst.unlink()
        try:
            os.link(src, dst)
        except OSError:
            shutil.copy2(src, dst)


def _encode_mp4(frames_dir: Path, mixed_wav: Path, out_mp4: Path) -> Path:
    subprocess.run(
        [
            FFMPEG, "-y", "-framerate", str(FPS),
            "-i", str(frames_dir / "frame_%05d.jpg"),
            "-i", str(mixed_wav),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "fast", "-crf", "18",
            "-c:a", "aac", "-b:a", "192k", "-shortest", str(out_mp4),
        ],
        check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    return out_mp4


def _estimate_spoken_syllables(text: str) -> float:
    """Estimate Korean spoken syllable weight (handles numbers, %, $, English words, and pauses)."""
    clean = re.sub(r"<[^>]+>", "", str(text or "")).strip()
    if not clean:
        return 2.0
    score = 0.0
    # Expand numbers/decimals/percents to realistic Korean spoken syllable counts
    for m in re.finditer(r"\d+(?:\.\d+)?%?", clean):
        tok = m.group(0)
        digits = sum(c.isdigit() for c in tok)
        score += digits * 1.65 + (1.3 if "." in tok else 0.0) + (3.0 if "%" in tok else 0.0)
    clean_no_num = re.sub(r"\d+(?:\.\d+)?%?", "", clean)
    # English words / acronyms (~1.3 syllables per 2.5 chars)
    for m in re.finditer(r"[A-Za-z]+", clean_no_num):
        score += max(1.6, len(m.group(0)) * 0.6)
    clean_ko = re.sub(r"[A-Za-z]+", "", clean_no_num)
    for ch in clean_ko:
        if "가" <= ch <= "힣":
            score += 1.0
        elif ch in ".!?":
            score += 2.8
        elif ch == ",":
            score += 1.6
        elif ch in "·~→↑↓$":
            score += 1.1
    return max(2.5, score)


def _detect_audio_silences(wav_path: Path, noise_db: str = "-32dB", min_dur: float = 0.14) -> list[tuple[float, float]]:
    """Return list of (midpoint_sec, gap_dur_sec) for natural speech pauses using ffmpeg silencedetect."""
    try:
        p = subprocess.run(
            [FFMPEG, "-i", str(wav_path), "-af", f"silencedetect=noise={noise_db}:d={min_dur}", "-f", "null", "-"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15,
        )
        gaps = []
        for s_str, e_str in re.findall(r"silence_start:\s*([\d.]+).*?silence_end:\s*([\d.]+)", p.stderr, re.S):
            st, en = float(s_str), float(e_str)
            gaps.append(((st + en) / 2.0, en - st))
        return gaps
    except Exception:
        return []


def _snap_to_nearest_silence(target_t: float, silences: list[tuple[float, float]], window: float = 1.15) -> float:
    """Snap an estimated boundary time to the strongest natural speech pause within ±window seconds."""
    candidates = [(mid, dur) for mid, dur in silences if abs(mid - target_t) <= window]
    if not candidates:
        return target_t
    # Prefer longer pauses that are close to target_t
    best_mid = max(candidates, key=lambda item: item[1] - abs(item[0] - target_t) * 0.18)[0]
    return best_mid


def _try_gemini_audio_align(chapters: list[dict], wav_path: Path, total_dur: float) -> tuple[list[dict], list[dict]] | None:
    """Optional Tier-0 exact forced alignment via Gemini 3.8 Flash audio understanding (fast fallback on error)."""
    api_key = load_api_key()
    if not api_key or not wav_path.exists():
        return None
    try:
        from google import genai
        from google.genai import types
    except Exception:
        return None

    prompt_data = [
        {
            "chapter": i + 1,
            "tts": ch.get("tts", ""),
            "subtitles": [re.sub(r"<[^>]+>", "", s) for s in (ch.get("subtitles") or [ch.get("tts", "")[:16]])],
        }
        for i, ch in enumerate(chapters)
    ]
    prompt = (
        f"Listen carefully to this Korean narration audio (total {total_dur:.2f}s) and return exact spoken start/end "
        f"timestamps in seconds for each chapter and each subtitle chunk.\n"
        f"Input:\n{json.dumps(prompt_data, ensure_ascii=False)}\n"
        f'Return ONLY JSON: {{"chapters":[{{"chapter":1,"start":0.0,"end":7.5,"subtitles":[{{"start":0.0,"end":1.8}}]}}]}}\n'
        f"Rules: strictly monotonic, chapter[0].start=0.0, chapter[-1].end={total_dur:.2f}, "
        f"exact same subtitle count per chapter, no overlaps."
    )
    try:
        client = genai.Client(api_key=api_key)
        resp = None
        last_err = None
        for model_name in ("gemini-3.8-flash", "gemini-3.8-flash", "gemini-3.8-flash-lite"):
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=[
                        types.Part.from_bytes(data=wav_path.read_bytes(), mime_type="audio/wav"),
                        prompt,
                    ],
                    config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0.0),
                )
                break
            except Exception as exc:
                last_err = exc
                time.sleep(3)
        if resp is None:
            raise last_err or RuntimeError("Gemini align failed")
        data = json.loads(resp.text)
        aligned_chs = data.get("chapters", [])
        if len(aligned_chs) != len(chapters):
            return None
        silences = _detect_audio_silences(wav_path)
        tl, sub_events = [], []
        prev_end = 0.0
        for idx, (ch, ac) in enumerate(zip(chapters, aligned_chs)):
            st = prev_end if idx > 0 else 0.0
            raw_en = total_dur if idx == len(chapters) - 1 else float(ac["end"])
            en = total_dur if idx == len(chapters) - 1 else _snap_to_nearest_silence(raw_en, silences, window=0.55)
            if en <= st + 0.5 or en > total_dur + 0.2:
                return None
            en = min(total_dur, en)
            tl.append({"id": f"ch_{idx:02d}", "start": st, "end": en})
            orig_subs = ch.get("subtitles") or [ch.get("tts", "")[:16]]
            a_subs = ac.get("subtitles") or []
            if len(a_subs) != len(orig_subs):
                return None
            ch_silences = [(m, d) for m, d in silences if st + 0.35 < m < en - 0.35]
            s_prev = st
            for si, (s_html, asub) in enumerate(zip(orig_subs, a_subs)):
                s_st = s_prev if si > 0 else st
                if si == len(orig_subs) - 1:
                    s_en = en
                else:
                    s_raw = min(en, max(s_st + 0.35, float(asub["end"])))
                    s_en = min(en - 0.3, max(s_st + 0.35, _snap_to_nearest_silence(s_raw, ch_silences, window=0.35)))
                sub_events.append({"start": s_st, "end": s_en, "html": s_html})
                s_prev = s_en
            prev_end = en
        print(f"[Sync] Gemini 3.8 Flash + silence-snapped alignment applied ({len(tl)} chapters, {len(sub_events)} subs)", flush=True)
        return tl, sub_events
    except Exception as e:
        print(f"[Sync] Gemini align unavailable ({type(e).__name__}), using syllable+silence sync", flush=True)
        return None


_WHISPER_MODEL = None


def _get_whisper_model():
    """Lazy-loaded local faster-whisper small (int8 CPU) model for 0.02s acoustic word alignment."""
    global _WHISPER_MODEL
    if _WHISPER_MODEL is None:
        from faster_whisper import WhisperModel
        _WHISPER_MODEL = WhisperModel("small", device="cpu", compute_type="int8")
    return _WHISPER_MODEL


def _load_wav_16k_f32(wav_path: Path) -> np.ndarray:
    """Decode any audio file to 16kHz mono float32 numpy array via FFmpeg (bypasses PyAV version quirks)."""
    p = subprocess.run(
        [FFMPEG, "-y", "-i", str(wav_path), "-ar", "16000", "-ac", "1", "-f", "f32le", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True,
    )
    return np.frombuffer(p.stdout, dtype=np.float32)


def _norm_align_chars(text: str) -> str:
    """Keep Korean Hangul, ASCII alphanumeric chars lowercased for robust character alignment."""
    clean = re.sub(r"<[^>]+>", "", str(text or ""))
    return "".join(ch.lower() for ch in clean if ("가" <= ch <= "힣") or ch.isalnum())


def _try_whisper_audio_align(chapters: list[dict], wav_path: Path, total_dur: float) -> tuple[list[dict], list[dict]] | None:
    """Tier-0 100% local deterministic acoustic word-level forced alignment via faster-whisper."""
    if not wav_path or not wav_path.exists():
        return None
    try:
        model = _get_whisper_model()
        audio = _load_wav_16k_f32(wav_path)
        segments, _ = model.transcribe(
            audio,
            language="ko",
            word_timestamps=True,
            beam_size=3,
            vad_filter=False,
            condition_on_previous_text=False,
        )

        # Build recognized character timeline: each normalized char -> (start_t, end_t)
        rec_chars: list[str] = []
        rec_times: list[tuple[float, float]] = []
        for seg in segments:
            for w in (seg.words or []):
                norm = _norm_align_chars(w.word)
                if not norm:
                    continue
                ws = max(0.0, float(w.start))
                we = min(total_dur, max(ws + 0.02, float(w.end)))
                step = (we - ws) / len(norm)
                for ci, ch_c in enumerate(norm):
                    rec_chars.append(ch_c)
                    rec_times.append((ws + ci * step, ws + (ci + 1) * step))

        if len(rec_chars) < 4:
            return None

        # Build target subtitle chunks normalized char spans
        target_chars: list[str] = []
        chunk_meta: list[tuple[int, str, int, int]] = []  # (ch_idx, s_html, c_start, c_end)
        for ch_idx, ch in enumerate(chapters):
            orig_subs = ch.get("subtitles") or [ch.get("tts", "")[:16]]
            for s_html in orig_subs:
                norm = _norm_align_chars(s_html)
                c0 = len(target_chars)
                target_chars.extend(list(norm))
                c1 = len(target_chars)
                chunk_meta.append((ch_idx, s_html, c0, c1))

        if len(target_chars) < 4 or len(rec_chars) < max(4, int(len(target_chars) * 0.65)):
            return None

        # Monotonic character alignment via SequenceMatcher -> map every target char idx to (start_t, end_t)
        sm = difflib.SequenceMatcher(None, "".join(target_chars), "".join(rec_chars), autojunk=False)
        mapped_start: list[float | None] = [None] * len(target_chars)
        mapped_end: list[float | None] = [None] * len(target_chars)
        for block in sm.get_matching_blocks():
            for k in range(block.size):
                ti = block.a + k
                ri = block.b + k
                mapped_start[ti] = rec_times[ri][0]
                mapped_end[ti] = rec_times[ri][1]

        # Fill any unmatched target chars (e.g. number-to-Korean spelling diffs like 299 vs 이백구십구) by linear interpolation
        known = [i for i, v in enumerate(mapped_start) if v is not None]
        if not known:
            return None
        for i in range(len(target_chars)):
            if mapped_start[i] is not None:
                continue
            prev_i = max((k for k in known if k < i), default=None)
            next_i = min((k for k in known if k > i), default=None)
            if prev_i is not None and next_i is not None:
                frac = (i - prev_i) / (next_i - prev_i)
                t_val = mapped_end[prev_i] + frac * (mapped_start[next_i] - mapped_end[prev_i])
                mapped_start[i] = t_val
                mapped_end[i] = t_val
            elif next_i is not None:
                frac = i / max(1, next_i)
                t_val = frac * mapped_start[next_i]
                mapped_start[i] = t_val
                mapped_end[i] = t_val
            else:
                frac = (i - prev_i) / max(1, len(target_chars) - prev_i)
                t_val = mapped_end[prev_i] + frac * (total_dur - mapped_end[prev_i])
                mapped_start[i] = t_val
                mapped_end[i] = t_val

        # Compute exact start/end for every subtitle chunk (snapped seamlessly at midpoints of natural pauses)
        raw_spans: list[tuple[int, str, float, float]] = []
        for ch_idx, s_html, c0, c1 in chunk_meta:
            if c1 > c0:
                s_t = float(mapped_start[c0])
                e_t = float(mapped_end[c1 - 1])
            else:
                s_t = raw_spans[-1][3] if raw_spans else 0.0
                e_t = min(total_dur, s_t + 0.4)
            raw_spans.append((ch_idx, s_html, s_t, max(s_t + 0.08, e_t)))

        # Stitch continuous boundaries: place transition slightly before next chunk's acoustic onset (mid-gap or -0.05s)
        sub_events: list[dict] = []
        ch_bounds: dict[int, list[float]] = {}
        for idx, (ch_idx, s_html, s_t, e_t) in enumerate(raw_spans):
            if idx == 0:
                st = 0.0
            else:
                st = sub_events[-1]["end"]

            if idx == len(raw_spans) - 1:
                en = total_dur
            else:
                next_st = raw_spans[idx + 1][2]
                if next_st > e_t:
                    # Place boundary right before next spoken word onset (keep current sub until natural gap midpoint)
                    en = e_t + (next_st - e_t) * 0.55
                else:
                    en = max(st + 0.15, (e_t + next_st) / 2.0)
                en = min(total_dur - 0.15, max(st + 0.15, en))

            sub_events.append({"start": round(st, 3), "end": round(en, 3), "html": s_html})
            if ch_idx not in ch_bounds:
                ch_bounds[ch_idx] = [st, en]
            else:
                ch_bounds[ch_idx][1] = en

        tl = []
        for ch_idx in range(len(chapters)):
            st, en = ch_bounds.get(ch_idx, [0.0, total_dur])
            tl.append({"id": f"ch_{ch_idx:02d}", "start": round(st, 3), "end": round(en, 3)})

        print(
            f"[Sync] Local faster-whisper acoustic word-level alignment applied "
            f"({len(tl)} chapters, {len(sub_events)} subs, {len(rec_chars)} matched chars)",
            flush=True,
        )
        return tl, sub_events
    except Exception as e:
        print(f"[Sync] faster-whisper unavailable ({type(e).__name__}: {e}), falling back", flush=True)
        return None


def _build_base_timeline(
    chapters: list[dict],
    total_voice_dur: float,
    voice_wav: Path | None = None,
) -> tuple[list[dict], list[dict], list[float], float]:
    # Tier 0: 100% Local faster-whisper acoustic word-level forced alignment (zero API error, 0.02s precision)
    if voice_wav and voice_wav.exists():
        w_aligned = _try_whisper_audio_align(chapters, voice_wav, total_voice_dur)
        if w_aligned:
            tl, sub_events = w_aligned
            pop_times = []
            for item in tl:
                pop_times.extend([item["start"] + 0.06, item["start"] + 1.45])
            return tl, sub_events, pop_times, total_voice_dur

    # Tier 1: Optional Gemini audio-to-text timestamp alignment (fallback if faster-whisper unavailable)
    if voice_wav and voice_wav.exists():
        g_aligned = _try_gemini_audio_align(chapters, voice_wav, total_voice_dur)
        if g_aligned:
            tl, sub_events = g_aligned
            pop_times = []
            for item in tl:
                pop_times.extend([item["start"] + 0.06, item["start"] + 1.45])
            return tl, sub_events, pop_times, total_voice_dur

    # Tier 1: Korean spoken-syllable weighting + FFmpeg natural silence-gap snapping (100% local & deterministic)
    silences = _detect_audio_silences(voice_wav) if (voice_wav and voice_wav.exists()) else []
    weights = [_estimate_spoken_syllables(ch.get("tts", "")) for ch in chapters]
    w_sum = sum(weights) or 1.0

    # Compute chapter boundaries snapped to real pauses
    boundaries = [0.0]
    acc = 0.0
    for idx, w in enumerate(weights[:-1]):
        acc += total_voice_dur * (w / w_sum)
        snapped = _snap_to_nearest_silence(acc, silences, window=1.25)
        # Keep monotonic with at least 1.8s per chapter
        min_b = boundaries[-1] + 1.8
        max_b = total_voice_dur - 1.8 * (len(weights) - 1 - idx)
        boundaries.append(max(min_b, min(max_b, snapped)))
    boundaries.append(total_voice_dur)

    tl = []
    sub_events = []
    pop_times = []
    for idx, ch in enumerate(chapters):
        sid = f"ch_{idx:02d}"
        st, en = boundaries[idx], boundaries[idx + 1]
        dur = max(0.5, en - st)
        tl.append({"id": sid, "start": st, "end": en})

        subs = ch.get("subtitles", [])
        if not subs:
            subs = [ch.get("tts", "")[:16]]
        s_weights = [_estimate_spoken_syllables(s) for s in subs]
        sw_sum = sum(s_weights) or 1.0
        ch_silences = [(m, d) for m, d in silences if st + 0.45 < m < en - 0.45]

        s_bounds = [st]
        s_acc = st
        for si, sw in enumerate(s_weights[:-1]):
            s_acc += dur * (sw / sw_sum)
            s_snap = _snap_to_nearest_silence(s_acc, ch_silences, window=0.95)
            s_min = s_bounds[-1] + 0.55
            s_max = en - 0.55 * (len(s_weights) - 1 - si)
            s_bounds.append(max(s_min, min(s_max, s_snap)))
        s_bounds.append(en)

        for si, s_html in enumerate(subs):
            sub_events.append({
                "start": s_bounds[si],
                "end": s_bounds[si + 1],
                "html": s_html,
            })
        pop_times.extend([st + 0.06, st + 1.45])

    print(f"[Sync] Local syllable+silence alignment applied ({len(silences)} pauses detected)", flush=True)
    return tl, sub_events, pop_times, total_voice_dur


def _save_qa_sheet(tl: list[dict], saved_previews: dict, out_dir: Path, ep_id: str) -> Path:
    order = [x["id"] for x in tl]
    thumbs = [Image.open(saved_previews[k]).resize((360, 640), Image.Resampling.LANCZOS) for k in order if k in saved_previews]
    cols = 3
    rows = max(1, int(math.ceil(len(thumbs) / cols)))
    pad, gap = 32, 24
    sheet = Image.new("RGB", (pad * 2 + 360 * cols + gap * (cols - 1), pad * 2 + 640 * rows + gap * (rows - 1)), (203, 213, 225))
    for i, im in enumerate(thumbs):
        r, c = divmod(i, cols)
        sheet.paste(im, (pad + c * (360 + gap), pad + r * (640 + gap)))
    qa_sheet = out_dir / f"{ep_id}_qa_sheet.png"
    sheet.save(qa_sheet, quality=94)
    return qa_sheet


def render_episode(spec: dict, out_dir: Path, dual_ending: bool = False, dm_mode: bool = False, practical_cta: bool = False) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir = out_dir / "work"
    work_dir.mkdir(parents=True, exist_ok=True)

    ep_id = spec.get("episode_id", "EP-001")
    chapters = spec["chapters"]
    bgm_variant = sum(ord(c) for c in ep_id) % 4

    # Always generate dedicated 1080x1920 Instagram Reels Cover PNG
    reels_cover_path = render_reels_cover(spec, out_dir)

    if not dual_ending:
        frames_dir = work_dir / "frames"
        frames_dir.mkdir(parents=True, exist_ok=True)

        # 1) Unified Orus 1.0x Voice
        voice_wav = synthesize_unified_voice(chapters, work_dir)
        total_voice_dur = get_audio_duration(voice_wav)

        tl, sub_events, pop_times, cur = _build_base_timeline(chapters, total_voice_dur, voice_wav)
        total_dur = cur + 0.35
        starts = [x["start"] for x in tl]
        print(f"[Render] {ep_id} | {total_dur:.2f}s | {len(tl)} chapters | {len(sub_events)} subs", flush=True)

        # 2) BGM + SFX mix
        mixed_wav = _mix_voice_and_bgm(
            voice_wav, total_dur, starts, pop_times, bgm_variant,
            work_dir / "bgm_sfx.wav", work_dir / "final_audio.wav",
        )

        # 3) Decode any live videos referenced by chapters
        vid_map = {}
        tl_by_id = {x["id"]: x for x in tl}
        for idx, ch in enumerate(chapters):
            sid = f"ch_{idx:02d}"
            mpath = ch.get("media_path", "")
            if media_is_video(mpath):
                rp = resolve_media_path(mpath)
                dur_s = tl_by_id[sid]["end"] - tl_by_id[sid]["start"] + 1.0
                vh = 780 if ch.get("scene_type") == "wrap_checklist" else 960
                vid_map[sid] = (extract_video_frames(rp, 1080, vh, dur_s), vh)

        # 4) Build HTML & render 30fps frames
        html_path = work_dir / f"{ep_id}.html"
        html_path.write_text(build_master_html(chapters, tl, sub_events), encoding="utf-8")

        total_frames = int(math.ceil(total_dur * FPS))
        preview_map = {}
        for x in tl:
            dur_x = x["end"] - x["start"]
            t_pick = x["start"] + min(dur_x * 0.72, max(1.8, dur_x - 0.8))
            preview_map[min(total_frames - 1, int(round(t_pick * FPS)))] = x["id"]
        saved_previews = {}

        print(f"[Render] Capturing {total_frames} frames @ 30fps...", flush=True)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1080, "height": 1920}, device_scale_factor=1)
            page.goto(html_path.resolve().as_uri(), wait_until="networkidle")
            _capture_frames_range(page, 0, total_frames, frames_dir, vid_map, tl_by_id, preview_map, saved_previews)
            browser.close()

        # 5) Encode final MP4 & QA sheet
        out_mp4 = _encode_mp4(frames_dir, mixed_wav, out_dir / f"{ep_id}.mp4")
        qa_sheet = _save_qa_sheet(tl, saved_previews, out_dir, ep_id)

        result = {
            "episode_id": ep_id,
            "mp4_path": str(out_mp4),
            "reels_cover_path": str(reels_cover_path),
            "qa_sheet_path": str(qa_sheet),
            "duration_sec": round(total_dur, 2),
            "chapters_count": len(tl),
        }
        print("[Render] DONE:", json.dumps(result, ensure_ascii=False), flush=True)
        return result

    # -----------------------------------------------------------------------
    # DUAL-ENDING MODE: Shared base (Ch 01..05) + platform-specific Ch 06 outro
    # -----------------------------------------------------------------------
    templates = load_ending_templates(practical_cta=practical_cta)
    yt_tpl = templates["youtube_shorts"]
    ig_key = "instagram_reels_dm" if dm_mode else "instagram_reels_warmup"
    ig_tpl = templates[ig_key]

    base_chapters = chapters[:-1] if len(chapters) > 1 else chapters

    # 1) Efficient TTS: 1 call for shared base (Ch 01..05) + 1 tiny call per Ch 06 ending
    voice_base = synthesize_unified_voice(base_chapters, work_dir, out_wav=work_dir / "voice_base.wav")
    voice_end_shorts = synthesize_unified_voice(
        [{"tts": yt_tpl["tts"]}], work_dir, out_wav=work_dir / "voice_end_shorts.wav", force_style="ending_style"
    )
    voice_end_reels = synthesize_unified_voice(
        [{"tts": ig_tpl["tts"]}], work_dir, out_wav=work_dir / f"voice_end_{ig_key}.wav", force_style="ending_style"
    )

    base_dur = get_audio_duration(voice_base)
    end_shorts_dur = get_audio_duration(voice_end_shorts)
    end_reels_dur = get_audio_duration(voice_end_reels)

    voice_shorts = concat_audio_wavs([voice_base, voice_end_shorts], work_dir / "voice_shorts.wav")
    voice_reels = concat_audio_wavs([voice_base, voice_end_reels], work_dir / "voice_reels.wav")

    tl_base, sub_events_base, pop_times_base, _ = _build_base_timeline(base_chapters, base_dur, voice_base)
    split_time = base_dur
    split_frame = int(round(split_time * FPS))
    last_idx = len(chapters) - 1
    last_ch = chapters[-1]

    def _build_variant_timeline(tpl: dict, end_dur: float, end_wav: Path):
        v_chapters = copy.deepcopy(chapters)
        v_chapters[-1]["cta_text"] = tpl["cta_banner"]
        v_tl = copy.deepcopy(tl_base)
        v_tl.append({
            "id": f"ch_{last_idx:02d}",
            "start": base_dur,
            "end": base_dur + end_dur,
            "stype": last_ch.get("scene_type", "wrap_checklist"),
            "has_vid": media_is_video(last_ch.get("media_path", "")),
        })
        v_subs = copy.deepcopy(sub_events_base)
        outro_subs = tpl.get("subtitles", [])
        if outro_subs:
            o_aligned = (
                _try_whisper_audio_align([{"tts": tpl.get("tts", ""), "subtitles": outro_subs}], end_wav, end_dur)
                if end_wav.exists()
                else None
            )
            if o_aligned:
                for os_ev in o_aligned[1]:
                    v_subs.append({
                        "start": round(base_dur + os_ev["start"], 3),
                        "end": round(base_dur + os_ev["end"], 3),
                        "html": os_ev["html"],
                    })
            else:
                o_silences = _detect_audio_silences(end_wav) if end_wav.exists() else []
                o_weights = [_estimate_spoken_syllables(s) for s in outro_subs]
                ow_sum = sum(o_weights) or 1.0
                o_bounds = [0.0]
                o_acc = 0.0
                for oi, ow in enumerate(o_weights[:-1]):
                    o_acc += end_dur * (ow / ow_sum)
                    o_snap = _snap_to_nearest_silence(o_acc, o_silences, window=0.55)
                    o_min = o_bounds[-1] + 0.5
                    o_max = end_dur - 0.5 * (len(o_weights) - 1 - oi)
                    o_bounds.append(max(o_min, min(o_max, o_snap)))
                o_bounds.append(end_dur)
                for oi, s_html in enumerate(outro_subs):
                    v_subs.append({
                        "start": base_dur + o_bounds[oi],
                        "end": base_dur + o_bounds[oi + 1],
                        "html": s_html,
                    })
        v_pops = list(pop_times_base) + [base_dur + 0.06, base_dur + 1.45]
        v_total_dur = base_dur + end_dur + 0.35
        return v_chapters, v_tl, v_subs, v_pops, v_total_dur

    ch_shorts, tl_shorts, subs_shorts, pops_shorts, dur_shorts = _build_variant_timeline(yt_tpl, end_shorts_dur, voice_end_shorts)
    ch_reels, tl_reels, subs_reels, pops_reels, dur_reels = _build_variant_timeline(ig_tpl, end_reels_dur, voice_end_reels)

    print(
        f"[Render Dual] {ep_id} | base={base_dur:.2f}s | shorts={dur_shorts:.2f}s | reels={dur_reels:.2f}s (dm={dm_mode})",
        flush=True,
    )

    # 2) Mix audio for both variants
    mixed_shorts = _mix_voice_and_bgm(
        voice_shorts, dur_shorts, [x["start"] for x in tl_shorts], pops_shorts, bgm_variant,
        work_dir / "bgm_sfx_shorts.wav", work_dir / "final_audio_shorts.wav",
    )
    mixed_reels = _mix_voice_and_bgm(
        voice_reels, dur_reels, [x["start"] for x in tl_reels], pops_reels, bgm_variant,
        work_dir / "bgm_sfx_reels.wav", work_dir / "final_audio_reels.wav",
    )

    # 3) Decode live videos once (last chapter decoded for max ending duration)
    vid_map = {}
    tl_shorts_by_id = {x["id"]: x for x in tl_shorts}
    tl_reels_by_id = {x["id"]: x for x in tl_reels}
    for idx, ch in enumerate(chapters):
        sid = f"ch_{idx:02d}"
        mpath = ch.get("media_path", "")
        if media_is_video(mpath):
            rp = resolve_media_path(mpath)
            dur_s = max(
                tl_shorts_by_id[sid]["end"] - tl_shorts_by_id[sid]["start"],
                tl_reels_by_id[sid]["end"] - tl_reels_by_id[sid]["start"],
            ) + 1.0
            vh = 780 if ch.get("scene_type") == "wrap_checklist" else 960
            vid_map[sid] = (extract_video_frames(rp, 1080, vh, dur_s), vh)

    # 4) Render shared base frames once + platform-specific final chapter tail frames
    html_shorts = work_dir / f"{ep_id}_shorts.html"
    html_reels = work_dir / f"{ep_id}_reels.html"
    html_shorts.write_text(build_master_html(ch_shorts, tl_shorts, subs_shorts), encoding="utf-8")
    html_reels.write_text(build_master_html(ch_reels, tl_reels, subs_reels), encoding="utf-8")

    total_frames_shorts = int(math.ceil(dur_shorts * FPS))
    total_frames_reels = int(math.ceil(dur_reels * FPS))

    preview_map = {}
    for x in tl_shorts:
        dur_x = x["end"] - x["start"]
        t_pick = x["start"] + min(dur_x * 0.72, max(1.8, dur_x - 0.8))
        preview_map[min(total_frames_shorts - 1, int(round(t_pick * FPS)))] = x["id"]
    saved_previews = {}

    frames_shared = work_dir / "frames_shared"
    frames_shorts = work_dir / "frames_shorts"
    frames_reels = work_dir / "frames_reels"

    print(
        f"[Render Dual] Capturing shared 0..{split_frame-1}, shorts tail {split_frame}..{total_frames_shorts-1}, "
        f"reels tail {split_frame}..{total_frames_reels-1}...",
        flush=True,
    )
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1080, "height": 1920}, device_scale_factor=1)

        # Shared chapters 01..05 + shorts tail of chapter 06
        page.goto(html_shorts.resolve().as_uri(), wait_until="networkidle")
        _capture_frames_range(page, 0, split_frame, frames_shared, vid_map, tl_shorts_by_id, preview_map, saved_previews)
        _link_or_copy_shared_frames(frames_shared, frames_shorts, split_frame)
        _capture_frames_range(page, split_frame, total_frames_shorts, frames_shorts, vid_map, tl_shorts_by_id, preview_map, saved_previews)

        # Reels tail of chapter 06
        page.goto(html_reels.resolve().as_uri(), wait_until="networkidle")
        _link_or_copy_shared_frames(frames_shared, frames_reels, split_frame)
        _capture_frames_range(page, split_frame, total_frames_reels, frames_reels, vid_map, tl_reels_by_id, {}, {})

        browser.close()

    # 5) Encode both MP4s + backwards-compatible <ep_id>.mp4 copy
    shorts_mp4 = _encode_mp4(frames_shorts, mixed_shorts, out_dir / f"{ep_id}_shorts.mp4")
    reels_mp4 = _encode_mp4(frames_reels, mixed_reels, out_dir / f"{ep_id}_reels.mp4")
    compat_mp4 = out_dir / f"{ep_id}.mp4"
    shutil.copy2(shorts_mp4, compat_mp4)

    qa_sheet = _save_qa_sheet(tl_shorts, saved_previews, out_dir, ep_id)

    result = {
        "episode_id": ep_id,
        "mp4_path": str(compat_mp4),
        "shorts_mp4_path": str(shorts_mp4),
        "reels_mp4_path": str(reels_mp4),
        "reels_cover_path": str(reels_cover_path),
        "qa_sheet_path": str(qa_sheet),
        "duration_sec": round(dur_shorts, 2),
        "reels_duration_sec": round(dur_reels, 2),
        "dual_ending": True,
        "dm_mode": dm_mode,
        "chapters_count": len(tl_shorts),
    }
    print("[Render] DONE:", json.dumps(result, ensure_ascii=False), flush=True)
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--dual-ending", action="store_true", help="Render both <ep_id>_shorts.mp4 and <ep_id>_reels.mp4 with platform-specific endings")
    ap.add_argument("--dm-mode", action="store_true", help="Use Instagram DM keyword CTA ending when --dual-ending is enabled")
    ap.add_argument("--practical-cta", action="store_true", help="Use practical tool/skill .md copy-paste ending CTA")
    args = ap.parse_args()
    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    render_episode(spec, Path(args.out_dir), dual_ending=args.dual_ending, dm_mode=args.dm_mode, practical_cta=args.practical_cta)


if __name__ == "__main__":
    main()
