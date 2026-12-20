# Setup and audio

Use Python 3.10–3.12 when available. The renderer also works with Apple's Command Line Tools Python 3.9 on the original Apple Silicon setup. Blender must have Cycles and the host must support OpenGL 4.1. Detect Blender on PATH or in /Applications/Blender.app, or point BLENDER at its executable. The compositor runs in the host Python environment. Blender uses its own Python for the physical scene.

Use an existing environment if compatible. Otherwise, create one in the workspace. Set S to the absolute scripts directory first. Install the optional tools only for inputs that need them.

```sh
python3 -m venv work/flap-env
P="$PWD/work/flap-env/bin/python"
"$P" -m pip install -r "$S/requirements.txt"
"$P" -m pip install faster-whisper yt-dlp
export PATH="$(dirname "$P"):$PATH"
```

On this Mac, if the default Python is too new for binary wheels, use /usr/bin/python3 for the environment and the standalone yt-dlp on PATH. FFmpeg can come from PATH, FFMPEG or imageio-ffmpeg. Local transcription uses faster-whisper on CPU and downloads model weights on first use. Use `transcribe --language en` for known English vocals or specify the appropriate language code. Use `--model small` for difficult passages if practical. A path to an existing compatible model works offline.

## Get the exact recording

Use the supplied version. Parse seconds, M:SS, or H:MM:SS with an optional decimal fraction. Quote the URL, especially when it contains an ampersand. Timestamps refer to the original video. The command ignores playlist and other URL parameters. Never feed metadata to a shell.

Use the clip extractor for authorized downloads on accessible links. A local source file can replace the URL and uses the same source-relative timestamps. Do not work around protected playback, use browser cookies, or substitute another performance. If extraction is unavailable, use permitted direct playback capture when authorized and available in the host.

1. Open the supplied video in an isolated tab. Verify title and performance. Check normal speed, playback position, commercials and other computer audio before recording. Use the computer's documented loopback audio tool, never the microphone. Leave system volume and mute unchanged. Keep the recording short.
2. Pause at the requested start or a known earlier point. Start recording, start normal playback, capture a small tail and stop. Use the recording tool's local audio file. Check the recording against the displayed playhead and audible markers. Measure the actual lead-in including any startup latency. Preserve intentional silence. Retry if there are interruptions, advertisements, skips or other audio. For long passages, use an authorized source file or align overlapping takes by their shared audio.
3. Supply the measured offset, in seconds from the beginning of the recorded file to the first desired sample. For an already-cut file the offset is zero. This path never contacts YouTube.

```sh
"$P" "$S/splitflap.py" --job "$J" prepare "$URL" "$START" "$END" --capture "$TAKE" --offset "$LEAD"
```

If no permitted source is available, ask for the file or excerpt. Keep the specified time range. Do not promise support for every YouTube link.

## Review the words

Listen with the available audio tools. Short overlapping sections help distinguish pickups from sustained notes. Start with the timing of the recording, even when captions or the ASR transcript disagree. An initial automatic timestamp of zero can include instrumental lead-in. Check every line, especially low-confidence words. Separate punctuation from transcription errors. Remove non-lyric annotations. Never add lyrics beyond the excerpt. If a vocal is already audible at the first frame, set its cue to zero. Manually creating words.json skips the transcription dependency.
