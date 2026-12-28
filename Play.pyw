"""Run with python -B Play.pyw or double-click the packaged Windows launcher."""
import argparse
import os
from pathlib import Path
import sys

sys.dont_write_bytecode = True
from launcher import builder, core  # noqa: E402


def arguments(argv):
    parser = argparse.ArgumentParser(description='MIB Recomp launcher for Windows and Linux x64')
    parser.add_argument('--home', type=Path, default=core.default_home(), help='Private profile directory')
    parser.add_argument('--cache', type=Path, action='append',
                        help='Tool cache, repeatable. New downloads go into the first directory.')
    parser.add_argument('--source', type=Path, help='Game folder or PC disc image')
    parser.add_argument('--player', type=Path, help='Your own matching x64 player')
    parser.add_argument('--movies', type=Path, help='Optional disc or Movies directory')
    parser.add_argument('--download', action='store_true', help='Allow missing tools during --setup')
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument('--setup', action='store_true', help='Prepare and check the specified --source')
    actions.add_argument('--verify', choices=core.EDITIONS, help='Check installed edition and player files')
    actions.add_argument('--smoke', choices=core.EDITIONS, help='Run a muted, temporary menu test')
    actions.add_argument('--play', choices=core.EDITIONS, help='Play with saved settings')
    actions.add_argument('--check', action='store_true', help='Check the launcher package without a game')
    actions.add_argument('--check-ui', action='store_true', help='Test the launcher UI without a game')
    args = parser.parse_args(argv)
    if args.setup and not args.source:
        parser.error('--setup requires --source')
    if args.download and not args.setup:
        parser.error('--download is only for --setup')
    if (args.source or args.movies or args.player) and (
            args.verify or args.smoke or args.play or args.check or args.check_ui):
        parser.error('Use file arguments with --setup or the graphical launcher.')
    return args


def tell(text):
    if sys.stdout is not None:
        print(text, flush=True)


def main(argv=None):
    args = arguments(argv)
    gui = not any((args.setup, args.check, args.check_ui, args.verify, args.play, args.smoke))
    try:
        if os.name == 'nt':
            import ctypes
            if getattr(sys, 'frozen', False):
                # Never pass the temporary Python DLL search directory to a child.
                ctypes.windll.kernel32.SetDllDirectoryW(None)
            if gui or args.check_ui:
                ctypes.windll.user32.SetProcessDPIAware()
        builder.check_payload()
        if args.check:
            tell('Launcher package verified.')
            return 0
        if args.setup:
            p = core.install(args.home, args.source, args.player, args.movies, args.cache,
                             args.download, lambda msg, n: tell(f'{n:4.0%}  {msg}'))
            core.remember(args.home, p['edition'])
            tell('Ready: ' + core.EDITIONS[p['edition']])
        elif args.verify:
            core.verify(args.home, args.verify)
            tell('Player and game identity verified.')
        elif args.play or args.smoke:
            ed = args.play or args.smoke
            core.play(args.home, ed, core.load_options(args.home, ed), test=bool(args.smoke))
            tell('Menu test passed.' if args.smoke else 'Player closed.')
        else:
            from launcher.ui import start
            start(args)
            if args.check_ui:
                tell('Launcher UI verified.')
    except Exception as exc:
        if sys.stderr is not None:
            print(str(exc), file=sys.stderr, flush=True)
        if gui:
            if os.name == 'nt':
                import ctypes
                ctypes.windll.user32.MessageBoxW(None, str(exc), 'MIB Recomp', 0x10)
            elif isinstance(exc, ImportError):
                tell('Install python3-tk for the graphical launcher.')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
