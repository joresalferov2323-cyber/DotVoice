# DotVoice

Local voice-triggered calls to your own Dot in the ChatGPT desktop app for Windows.

[Русский README](README.ru.md)

DotVoice listens for a user-defined Russian activation phrase and opens the configured Dot chat using Windows accessibility controls. It uses a compact local speech recognizer rather than a cloud transcription service.

## Features
- Configurable Dot, activation phrase and microphone.
- Continuous local recognition with limited tolerance for speech slips. Optional voice-sample mode is not speaker authentication.
- Quiet start on Windows sign-in, opt-in after one complete successful call.
- Microphone listener pauses during calls and resumes after they end.
- A connectivity check after activation and an actionable warning when ChatGPT is unreachable.
- Exact chat/button validation and bounded retry; uncertain calls are not blindly repeated.

## First use
1. Windows 11 x64, official ChatGPT desktop app, and a Dot with an available call button are required. The initial beta has been tested with the Russian desktop interface and Russian speech. Other languages and desktop variants are not yet certified.
2. Open the personal Dot chat in ChatGPT, then launch DotVoice.exe from the portable folder or install DotVoice with the setup program.
3. In the first-run wizard choose your Dot, enter an activation phrase and select your microphone. Start the listener and make one complete test call.
4. Only then enable Windows startup if desired. The tray icon offers settings, stop and exit.

Speech stays on the device until ChatGPT itself starts a call. No audio or conversation transcripts are stored by DotVoice, and no audio is uploaded by its recognizer. Numeric diagnostic logs are bounded. Optional enrollment retains derived features locally, not raw audio. Settings and logs live in %LOCALAPPDATA%\\DotVoice. The connectivity probe contacts chatgpt.com only after activation or a requested check. There are no analytics or account tokens in the app.

## Distribution
[Public beta downloads and SHA-256 checksums](https://github.com/joresalferov2323-cyber/DotVoice/releases/tag/v0.1.0-beta.1).

- Source archive: Python code, build scripts and documentation. No user profile, recordings, logs, credentials or runtime.
- Portable archive: extract the entire folder and run DotVoice.exe. The launcher needs its adjacent runtime and model directories; it is not a standalone one-file executable.
- Setup EXE: installs per user without administrator access. The app does not set auto-start until you enable it.
- Builds are unsigned until a real code-signing certificate becomes available. Do not disable your antivirus. SmartScreen may warn about new unsigned builds even after a clean scan.

## Build from source
Install Python 3.12 x64 from python.org, run Install-source.cmd, then run .venv\\Scripts\\pythonw.exe dot_voice_gui.py. No administrator access needed.
Model files come from official upstream URLs with pinned SHA-256 integrity checks. To run text-only tests: .venv\\Scripts\\python.exe -m unittest discover -s tests.
To rebuild the launcher use the Windows .NET Framework C# compiler with launcher.cs. To rebuild the installer stage the portable directory and run build_installer.py with WiX Toolset 3.14.1 (portable binaries).

## Limits
A microphone cannot reliably separate simultaneous loud speakers. Rare words, background noise and app updates can affect recognition. Do not use the phrase for sensitive authorization; other voices can activate text mode. VPN is not a requirement where ChatGPT works directly. This is an independent, unofficial project, not affiliated with OpenAI. A ChatGPT subscription or availability limits are unaffected.

## Third-party components
See THIRD_PARTY.md. Model and dependency licenses are separate from the application's source license.


## Project maintenance
[Contribute](CONTRIBUTING.md) | [Proposed roadmap](ROADMAP.md) | [Security and privacy](SECURITY.md)
