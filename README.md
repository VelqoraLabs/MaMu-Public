# MaMu Public — Windows local music player
Free source edition, version 0.22.4. Play music files you already own or are authorized to use, create and import playlists, shuffle only the selected list, repeat one or all tracks, organize your local library and copy playlists to a device.

## Start on Windows 10/11
1. Download the repository ZIP from **Code → Download ZIP** and extract it.
2. Install Python 3.10+ from python.org. Open a terminal in the extracted folder and run `python -m pip install -r requirements.txt`.
3. Double-click `Start.bat`.

MP3 and common Windows audio formats use the Windows audio engine. For additional formats, install FFmpeg separately and make it available on PATH.

## Scope
This local-only source edition does not include streaming-service audio extraction, music files, social accounts, or automatic updater connections. Import CSV, M3U, M3U8, or compatible exported playlist metadata and match existing local audio.
The local data folder is `%LOCALAPPDATA%\MaMuPublic`, separate from private development editions. No telemetry or account is needed. Windows shortcuts and folder scanning are opt-in.

## License and builds
Original MaMu code is MIT-licensed; third-party dependencies have separate licenses. See THIRD_PARTY_NOTICES.md. The source release is not a digitally signed installer. Windows CI verifies the build. Bundled public release binaries require further dependency-license review before redistribution.
