# MIB Recomp Launcher

Use your own **UK English or Italian 1.00 PC copy** of *Men in Black: The Game*. The launcher manages the Windows and Linux x64 players. It includes no retail files, translated game code or compiled player.

## Play

1. On Windows, open **MIB Recomp Launcher.exe**. The Windows package includes Python and Tk. From a source checkout, run `python -B Play.pyw` with Python 3.11 or newer and Tk. On Linux, use `python3 -B Play.pyw`.
2. If the launcher detects an OpenMIB folder, choose the edition and **Set up and play**. It reads the original game files there. It uses its own player, preferences and saves. Keep the folder in place.
3. Otherwise, open **Game files**. Choose a folder containing `MiB.exe`, the two RenderWare DLLs, `MiB.bin`, Art, Audio and Data. The DLLs may also be under Program DLLs or Shared DLLs. Select **Image** instead if you have an original disc image. The launcher detects the edition. If cutscenes are stored separately, choose the Movies folder or its parent.
4. Leave **Existing x64 player** empty to build locally. To reuse a matching x64 build, select your own trusted `mib-recomp.exe` or `mib-recomp`. Keep it and its supporting libraries in place. Setup runs this program. The edition check does not establish who built a file.
5. Select **Set up**. Only the first build needs tools. The launcher asks before downloading anything. It checks the inputs, builds outside the checkout and tests the main menu and Options with muted audio and temporary saves. A failed setup leaves your last working profile selected.
6. Choose **Play**. Next time the launcher remembers your edition. It checks the player and game identity and runs offline. Use **Test player** to repeat the menu check without touching your saves.

The original game's windows and menus may use different languages. **Settings** controls text language, fullscreen, window size, scaling filter, aspect ratio, side bars, movies and controller support. The selected edition determines recorded audio and artwork. Press F11 or Alt+Enter in the game to toggle fullscreen and F12 to cycle the filter. In the launcher use Ctrl+1, Ctrl+2 and Ctrl+3 to switch pages. Escape discards changes on the Settings page.

## Setup inputs

- Supported disc images are Joliet ISO (2048-byte sectors), single-track raw BIN or IMG (2352-byte sectors), a matching single-track CUE, or a ZIP containing one image. Supply the full PC disc. The reader imports only the runtime files into a new private directory. It checks edition-specific file counts, byte lengths and grouped SHA-256 fingerprints. It never mounts the image or runs the retail installer.
- Keep about 2 GiB free on Windows for a folder build. Importing a disc or unpacking a ZIP needs additional space. The first Windows build can download about 187 MiB of pinned tools. It uses the system `tar.exe`. No separate compiler installation is needed. Existing players skip the tool downloads.
- On Linux, a local build needs a C compiler, CMake, Ninja, pkg-config, SDL2 and SDL2_ttf development packages, plus the Python packages in `requirements.txt`. Install FFmpeg development libraries for movies. The launcher can obtain the pinned PCRecomp source archive. Install `python3-tk` for the graphical interface.
- Use the ordinary x64 player. The separate Windows x86 native32 build uses the manual workflow in `docs/building.md`. The launcher depends on the x64 save overlay.

## Your files

The default Windows data folder is `%LOCALAPPDATA%\MIBRecomp`. Linux uses `$XDG_DATA_HOME/mib-recomp` or `~/.local/share/mib-recomp`. Use **Help** for the exact paths and project credits.

| Directory | Contents |
| --- | --- |
| `saves/en`, `saves/it` | Writable overlays. Back up the full directory, including SAVES and the game configuration. |
| `settings` | Separate display, movie and input preferences for each edition. |
| `profiles` | Active file locations and player hashes. |
| `versions` | Private builds and imported disc data. Older versions are kept when setup succeeds. |
| `downloads` | Verified build archives. Repeat play does not use them. |
| `logs` | Most recent setup, menu check and play logs per edition. Logs can contain local paths. |

If files moved, choose **Change** on the Play page. For an existing folder, keep the player field filled to reuse it. Clear that field to rebuild. If a player or library changed, verify its origin before running setup again. **Open logs** opens the log directory. Keep personal builds and imported data private.

## Offline setup and verification

In the source checkout, `data/launcher.json` lists the exact filenames, sizes and SHA-256 hashes of the required archives. Keep their filenames unchanged. Repeat `--cache` to search more directories. Setup from the command line is offline unless you explicitly supply `--download`. New downloads go to the first cache directory. The same arguments work with the Windows executable.

```sh
python3 -B Play.pyw --check
python3 -B Play.pyw --check-ui
python3 -B Play.pyw --setup --source "/path/to/game" --cache "/path/to/downloads"
python3 -B Play.pyw --setup --source "/path/to/game" --player "/path/to/mib-recomp"
python3 -B Play.pyw --verify en
python3 -B Play.pyw --smoke it
python3 -B Play.pyw --play en
```

Use `--home` to choose a separate private data directory outside any Git checkout and outside the game directory. `--check-ui` requires a graphical session. Both package checks work without a game. The menu test uses the host's scripted input to compare two 640 × 480 captures, checks the three modules' imports, and discards the test saves and frames.

## Build the Windows package

Use an isolated Windows x64 Python 3.13 environment with Tk and PyInstaller 6.22.3. Choose a new output directory outside the checkout. The packaging script creates an original orbit icon, bundles an explicit list of build inputs, checks the bundle contents and runs both package checks. The output includes the launcher, SHA-256 checksum, guide and notices.

```powershell
python -m pip install pyinstaller==6.22.3
python -B tools/package_launcher.py --output "$env:LOCALAPPDATA\MIB-Launcher-Package"
```

The disc reader and package metadata draw on [OpenMIB](https://github.com/CodaLilitari/OpenMIB). The two projects keep separate runtimes. See NOTICE for Vespera's work on the recompilation, the other contributors and the original game's credits.
