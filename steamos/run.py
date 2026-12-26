#!/usr/bin/env python3
"""coh install | start [--effects] [--cap N] [--vsync] [--window] [--size WxH] | status | remove"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def main():
    parser = argparse.ArgumentParser(prog='coh', description='City of Heroes on SteamOS, first test package.')
    commands = parser.add_subparsers(dest='command', metavar='command')
    commands.add_parser('install', help='download and set up, or go on where a setup stopped')
    start = commands.add_parser('start', help='play; the result is shown and saved afterwards')
    start.add_argument('--effects', action='store_true', help='water, shadows, bloom and the rest, as the game has them')
    start.add_argument('--cap', type=int, default=0, metavar='FPS', help='highest frame rate; 0 is no limit (default)')
    start.add_argument('--vsync', action='store_true', help='let the game wait for the screen')
    start.add_argument('--window', action='store_true', help='in a window, not full screen')
    start.add_argument('--size', metavar='WxH', help='for example 1280x800')
    start.add_argument('--hold', action='store_true', help='keep the window open until Enter is pressed')
    start.add_argument('--limit', type=int, metavar='SECONDS', help=argparse.SUPPRESS)
    commands.add_parser('status', help='what is set up, and which heroes are saved')
    remove = commands.add_parser('remove', help='delete everything, the saved heroes too')
    remove.add_argument('--yes', action='store_true', help='do not ask')
    options = parser.parse_args()
    if options.command is None:
        parser.print_help()
        return 0

    from coh.common import Problem, say
    code = 0
    try:
        if options.command == 'install':
            from coh.setup import install
            install()
        elif options.command == 'start':
            from coh.session import play
            size = None
            if options.size:
                width, _, height = options.size.lower().partition('x')
                if not (width.isdigit() and height.isdigit()):
                    raise Problem('A size looks like 1280x800.')
                size = (int(width), int(height))
            code = play(effects=options.effects, fps_cap=max(0, options.cap), vsync=options.vsync,
                        windowed=options.window, screen=size, limit=options.limit)
        elif options.command == 'status':
            from coh.status import show
            show()
        elif options.command == 'remove':
            if not options.yes:
                answer = input('This deletes the game, the downloads and every saved hero. Type yes to go on: ')
                if answer.strip().lower() != 'yes':
                    say('Nothing was deleted.')
                    return 0
            from coh.setup import remove
            remove()
    except Problem as error:
        say()
        say('Stopped: ' + str(error))
        code = 1
    except KeyboardInterrupt:
        say()
        say('Stopped.')
        code = 130
    if getattr(options, 'hold', False):
        try:
            input('Press Enter to close this window.')
        except (EOFError, OSError, KeyboardInterrupt):
            pass
    return code


if __name__ == '__main__':
    sys.exit(main())
