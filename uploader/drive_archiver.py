"""Google Drive archiver for AI News Shorts: archives MP4, QA sheet, and 5-slide carousel PNGs to 'AI 뉴스 쇼츠'."""

import argparse
import glob
import json
import os
from typing import List, Optional

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

DRIVE_SCOPES = ["https://www.googleapis.com/auth/drive.file"]

UPLOADER_DIR = os.path.dirname(os.path.abspath(__file__))
NEWS_SHORTS_DIR = os.path.dirname(UPLOADER_DIR)
REPO_ROOT = os.path.dirname(NEWS_SHORTS_DIR)

SHARED_CRED_DIR = os.path.join(REPO_ROOT, "physics_shorts", "uploader", "credentials")
DEFAULT_CLIENT_SECRET = os.path.join(SHARED_CRED_DIR, "client_secret.json")
DEFAULT_DRIVE_TOKEN = os.path.join(SHARED_CRED_DIR, "drive_token.json")
DEFAULT_DRIVE_FOLDER = "AI 뉴스 쇼츠"


def get_drive_service(
    client_secret: str = DEFAULT_CLIENT_SECRET,
    token_path: str = DEFAULT_DRIVE_TOKEN,
):
    os.makedirs(os.path.dirname(token_path), exist_ok=True)
    creds: Optional[Credentials] = None

    if os.path.isfile(token_path):
        creds = Credentials.from_authorized_user_file(token_path, DRIVE_SCOPES)

    if not creds or not creds.valid:
        refreshed = False
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
                refreshed = True
            except Exception as e:
                print(f"[Drive Auth] Refresh failed ({e}); launching browser OAuth re-auth...", flush=True)
        if not refreshed:
            if not os.path.isfile(client_secret):
                raise FileNotFoundError(f"Missing OAuth client_secret.json at {client_secret}")
            flow = InstalledAppFlow.from_client_secrets_file(client_secret, DRIVE_SCOPES)
            creds = flow.run_local_server(port=0)
        with open(token_path, "w", encoding="utf-8") as tf:
            tf.write(creds.to_json())

    return build("drive", "v3", credentials=creds)


def find_or_create_folder(drive, folder_name: str, parent_id: Optional[str] = None) -> str:
    safe_name = folder_name.replace("'", "\\'")
    q = f"mimeType='application/vnd.google-apps.folder' and name='{safe_name}' and trashed=false"
    if parent_id:
        q += f" and '{parent_id}' in parents"
    res = drive.files().list(q=q, spaces="drive", fields="files(id, name)").execute()
    files = res.get("files", [])
    if files:
        return files[0]["id"]

    meta = {"name": folder_name, "mimeType": "application/vnd.google-apps.folder"}
    if parent_id:
        meta["parents"] = [parent_id]
    created = drive.files().create(body=meta, fields="id").execute()
    return created["id"]


def upload_file_to_folder(drive, local_path: str, folder_id: str, mimetype: str) -> dict:
    filename = os.path.basename(local_path)
    meta = {"name": filename, "parents": [folder_id]}
    media = MediaFileUpload(local_path, mimetype=mimetype, resumable=True)
    created = drive.files().create(body=meta, media_body=media, fields="id, webViewLink").execute()
    return created


def cleanup_old_local_mp4s(ready_root: str, keep_latest: int = 7) -> List[str]:
    """Maintain a rolling local cache of the latest `keep_latest` episodes.

    Deletes local MP4s for older episodes (beyond the latest `keep_latest`) ONLY if
    already backed up to Google Drive (`upload_status.json` has `google_drive.file_id`).
    """
    deleted: List[str] = []
    if not os.path.isdir(ready_root) or keep_latest < 0:
        return deleted

    ep_entries = []
    for ep_name in os.listdir(ready_root):
        ep_path = os.path.join(ready_root, ep_name)
        if not os.path.isdir(ep_path):
            continue
        mp4_path = os.path.join(ep_path, f"{ep_name}.mp4")
        if os.path.isfile(mp4_path):
            ep_entries.append((os.path.getmtime(mp4_path), ep_name, ep_path, mp4_path))

    # Newest first; keep the latest `keep_latest` episodes locally
    ep_entries.sort(key=lambda item: item[0], reverse=True)
    for _, ep_name, ep_path, mp4_path in ep_entries[keep_latest:]:
        status_path = os.path.join(ep_path, "upload_status.json")
        if not os.path.isfile(status_path):
            continue
        try:
            with open(status_path, "r", encoding="utf-8") as sf:
                st = json.load(sf)
            if st.get("google_drive", {}).get("file_id"):
                for cand in [
                    mp4_path,
                    os.path.join(ep_path, f"{ep_name}_shorts.mp4"),
                    os.path.join(ep_path, f"{ep_name}_reels.mp4"),
                ]:
                    if os.path.isfile(cand):
                        os.remove(cand)
                        deleted.append(cand)
                st["google_drive"]["local_mp4_deleted"] = True
                with open(status_path, "w", encoding="utf-8") as sf:
                    json.dump(st, sf, indent=2, ensure_ascii=False)
        except Exception:
            continue

    return deleted


def archive_episode_to_drive(
    ep_dir: str,
    root_folder_name: str = DEFAULT_DRIVE_FOLDER,
    keep_latest: int = 7,
    extra_mp4_to_delete: Optional[str] = None,
    dry_run: bool = False,
) -> dict:
    ep_dir = os.path.abspath(ep_dir)
    ep_id = os.path.basename(os.path.normpath(ep_dir))
    mp4_path = os.path.join(ep_dir, f"{ep_id}.mp4")
    shorts_mp4_path = os.path.join(ep_dir, f"{ep_id}_shorts.mp4")
    reels_mp4_path = os.path.join(ep_dir, f"{ep_id}_reels.mp4")
    if not os.path.isfile(mp4_path):
        if os.path.isfile(shorts_mp4_path):
            mp4_path = shorts_mp4_path
        elif os.path.isfile(reels_mp4_path):
            mp4_path = reels_mp4_path
        else:
            raise FileNotFoundError(f"Episode MP4 not found: {mp4_path}")

    reels_cover_path = os.path.join(ep_dir, f"{ep_id}_reels_cover.png")
    qa_sheet_path = os.path.join(ep_dir, f"{ep_id}_qa_sheet.png")
    carousel_dir = os.path.join(ep_dir, "carousel")
    carousel_pngs = sorted(glob.glob(os.path.join(carousel_dir, "*.png"))) if os.path.isdir(carousel_dir) else []

    extra_video_paths = [
        p for p in [shorts_mp4_path, reels_mp4_path]
        if os.path.isfile(p) and os.path.abspath(p) != os.path.abspath(mp4_path)
    ]

    if dry_run:
        print(
            f"[DRY-RUN] Would upload {os.path.basename(mp4_path)}"
            f"{''.join(' + ' + os.path.basename(p) for p in extra_video_paths)}"
            f"{' + reels cover' if os.path.isfile(reels_cover_path) else ''}"
            f"{' + QA sheet' if os.path.isfile(qa_sheet_path) else ''}"
            f" + {len(carousel_pngs)} carousel PNG(s) (+ upload_pack/spec) to Google Drive folder "
            f"'{root_folder_name}/{ep_id}/' and keep latest {keep_latest} episodes locally."
        )
        return {
            "dry_run": True,
            "ep_id": ep_id,
            "folder": f"{root_folder_name}/{ep_id}",
            "extra_videos": [os.path.basename(p) for p in extra_video_paths],
            "has_reels_cover": os.path.isfile(reels_cover_path),
            "carousel_count": len(carousel_pngs),
        }

    drive = get_drive_service()
    root_id = find_or_create_folder(drive, root_folder_name)
    ep_folder_id = find_or_create_folder(drive, ep_id, parent_id=root_id)

    uploaded_links = {}

    mp4_res = upload_file_to_folder(drive, mp4_path, ep_folder_id, "video/mp4")
    first_file_id = mp4_res["id"]
    uploaded_links[os.path.basename(mp4_path)] = mp4_res.get("webViewLink")
    print(f"Uploaded {os.path.basename(mp4_path)} to Drive -> {mp4_res.get('webViewLink')}")

    for vpath in extra_video_paths:
        vres = upload_file_to_folder(drive, vpath, ep_folder_id, "video/mp4")
        uploaded_links[os.path.basename(vpath)] = vres.get("webViewLink")
        print(f"Uploaded {os.path.basename(vpath)} to Drive -> {vres.get('webViewLink')}")

    if os.path.isfile(reels_cover_path):
        cov_res = upload_file_to_folder(drive, reels_cover_path, ep_folder_id, "image/png")
        uploaded_links[os.path.basename(reels_cover_path)] = cov_res.get("webViewLink")
        print(f"Uploaded {os.path.basename(reels_cover_path)} to Drive")

    if os.path.isfile(qa_sheet_path):
        qa_res = upload_file_to_folder(drive, qa_sheet_path, ep_folder_id, "image/png")
        uploaded_links[os.path.basename(qa_sheet_path)] = qa_res.get("webViewLink")
        print(f"Uploaded {os.path.basename(qa_sheet_path)} to Drive")

    for extra_name, mime in [
        ("upload_pack.txt", "text/plain"),
        ("episode_spec.json", "application/json"),
    ]:
        p = os.path.join(ep_dir, extra_name)
        if os.path.isfile(p):
            res = upload_file_to_folder(drive, p, ep_folder_id, mime)
            uploaded_links[extra_name] = res.get("webViewLink")

    if carousel_pngs:
        carousel_folder_id = find_or_create_folder(drive, "carousel", parent_id=ep_folder_id)
        for png_path in carousel_pngs:
            res = upload_file_to_folder(drive, png_path, carousel_folder_id, "image/png")
            uploaded_links[f"carousel/{os.path.basename(png_path)}"] = res.get("webViewLink")
        print(f"Uploaded {len(carousel_pngs)} carousel PNG(s) to Drive -> {root_folder_name}/{ep_id}/carousel/")

    status_path = os.path.join(ep_dir, "upload_status.json")
    status = {}
    if os.path.isfile(status_path):
        with open(status_path, "r", encoding="utf-8") as sf:
            status = json.load(sf)

    status["google_drive"] = {
        "folder": f"{root_folder_name}/{ep_id}",
        "file_id": first_file_id,
        "files": uploaded_links,
        "local_mp4_deleted": False,
        "rolling_cache_keep_latest": keep_latest,
    }

    # Immediately remove duplicate scratch MP4s (e.g. episodes/<ep_id>/<ep_id>.mp4)
    if extra_mp4_to_delete:
        for extra_p in extra_mp4_to_delete.split(";"):
            extra_p = extra_p.strip()
            if extra_p and os.path.isfile(extra_p) and os.path.abspath(extra_p) != mp4_path:
                os.remove(extra_p)

    if keep_latest == 0 and first_file_id:
        os.remove(mp4_path)
        status["google_drive"]["local_mp4_deleted"] = True

    with open(status_path, "w", encoding="utf-8") as sf:
        json.dump(status, sf, indent=2, ensure_ascii=False)

    ready_root = os.path.dirname(ep_dir)
    purged = cleanup_old_local_mp4s(ready_root, keep_latest=keep_latest) if keep_latest > 0 else []
    if purged:
        print(f"Rolling cache cleanup: removed {len(purged)} old local MP4(s) (keeping latest {keep_latest})")
    else:
        print(f"Kept local rolling cache (latest {keep_latest} episodes): {os.path.basename(mp4_path)}")

    return status["google_drive"]


def main():
    parser = argparse.ArgumentParser(
        description="Archive AI News Shorts episode (MP4 + QA sheet + carousel PNGs) to Google Drive"
    )
    parser.add_argument("episode_dir", help="Path to ready_to_upload/<NEWS-xxx>")
    parser.add_argument(
        "--folder",
        default=DEFAULT_DRIVE_FOLDER,
        help="Root folder name in Google Drive (default: 'AI 뉴스 쇼츠')",
    )
    parser.add_argument(
        "--keep-latest",
        type=int,
        default=7,
        help="Number of latest episodes to keep locally in ready_to_upload (default: 7; 0 = delete immediately)",
    )
    parser.add_argument(
        "--extra-mp4",
        default=None,
        help="Optional duplicate scratch MP4 path(s) separated by ';' to remove immediately after upload",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Test without authenticating, uploading, or deleting",
    )
    args = parser.parse_args()

    archive_episode_to_drive(
        args.episode_dir,
        root_folder_name=args.folder,
        keep_latest=args.keep_latest,
        extra_mp4_to_delete=args.extra_mp4,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    main()
