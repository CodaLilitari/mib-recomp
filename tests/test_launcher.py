"""Synthetic launcher fixtures. No retail files, compiler, downloads or visible UI."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from launcher import builder, core, media


class Launcher(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='mib launcher ')
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.home = self.base / 'private'
        self.game = self.base / 'disc & setup'
        self.game.mkdir()
        for folder in ('Art', 'Data', 'Audio', 'Movies', 'Shared DLLs'):
            (self.game / folder).mkdir()
        for path in ('Mib.exe', 'Shared DLLs/RWL21.dll', 'Shared DLLs/RWDL8D21.dll',
                     'MIB.bin', 'Art/a.cea', 'Audio/a.wav', 'Data/9000.bin', 'Movies/x.avi'):
            (self.game / path).write_bytes(path.encode())
        exe = media.digest(self.game / 'Mib.exe')
        self.digest = exe
        modules = {p.name.upper(): {'size': p.stat().st_size, 'sha256': media.digest(p)}
                   for p in (self.game / 'Shared DLLs').iterdir()}
        records = {exe: {'name': 'retail-en-1.00', 'default_asset_language': 'en',
                         'companion_dlls': modules}}
        mock = patch.object(media, 'KNOWN', records)
        mock.start()
        self.addCleanup(mock.stop)
        self.player = self.base / core.PLAYER
        self.player.write_bytes(b'not a real executable')
        self.player.chmod(0o700)

    def setup(self):
        with patch.object(core, 'validate_player'), patch.object(core, 'smoke'):
            return core.install(self.home, self.game, player=self.player)

    def test_folder_and_mixed_case_driver_directory(self):
        self.assertEqual(media.folder(self.game), 'en')
        (self.game / 'Shared DLLs/RWL21.dll').write_bytes(b'broken')
        with self.assertRaisesRegex(ValueError, 'RWL21'):
            media.folder(self.game)

    def test_unrecognized_inputs_stop_before_setup(self):
        (self.game / 'Mib.exe').write_bytes(b'wrong')
        with patch.object(builder, 'build') as make, self.assertRaisesRegex(ValueError, '1.00'):
            core.install(self.home, self.game)
        make.assert_not_called()

    def test_game_and_overlay_never_overlap(self):
        with self.assertRaises(ValueError):
            core.install(self.game / 'launcher', self.game)
        self.assertFalse((self.game / 'launcher').exists())
        with self.assertRaises(ValueError):
            core.install(self.base, self.game)

    def test_only_a_matching_recomp_can_be_registered(self):
        for path in (self.game / 'Mib.exe', self.player):
            with self.subTest(p=path), self.assertRaises(ValueError):
                core.validate_player(path, 'en')

    def test_options_argv_and_save_isolation(self):
        self.setup()
        p = core.profile(self.home, 'en')
        opts = core.Options(lang='de', scale=3, mode='crt', aspect='stretch', bars='blur',
                            fullscreen=True, gamepad=False, movies=False)
        cmd = core.command(self.home, p, opts)
        self.assertEqual(cmd[0], str(self.player))
        self.assertEqual(cmd[cmd.index('--game-dir') + 1], str(self.game))
        self.assertEqual(cmd[cmd.index('--save-dir') + 1], str(self.home / 'saves/en'))
        for flag in ['--fullscreen', '--no-gamepad', '--skip-movies', 'crt', '3', 'de', 'stretch']:
            self.assertIn(flag, cmd)
        self.assertNotIn('--demo', cmd)
        self.assertNotIn('--headless', cmd)
        self.assertFalse((self.game / 'SAVES').exists())

    def test_only_supported_switches_and_types(self):
        for kw in ({'scale': 0}, {'scale': True}, {'scale': 5}, {'lang': 'xx'},
                   {'mode': 'bad'}, {'movies': 0}, {'bars': 'x'}, {'aspect': '--demo'}):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                core.Options(**kw)

    def test_first_run_then_reopen_without_tools(self):
        self.setup()
        opts = core.Options(fullscreen=True, lang='fr')
        core.save_options(self.home, 'en', opts)
        self.assertEqual(core.load_options(self.home, 'en'), opts)
        self.assertEqual(core.load_options(self.home, 'it'), core.Options())
        with patch.object(builder, 'build') as make, patch.object(core, 'validate_player'):
            core.verify(self.home, 'en')
        make.assert_not_called()
        self.player.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            core.verify(self.home, 'en')

    def test_failure_keeps_previous_profile_and_saves(self):
        self.setup()
        folder = self.home / 'saves/en'
        folder.mkdir(parents=True, exist_ok=True)
        saved = folder / 'remember'
        saved.write_bytes(b'untouched')
        previous = core.profile(self.home, 'en')
        with patch.object(core, 'validate_player'), patch.object(
                core, 'smoke', side_effect=ValueError('failed menu')), self.assertRaises(ValueError):
            core.install(self.home, self.game, player=self.player)
        self.assertEqual(core.profile(self.home, 'en'), previous)
        self.assertEqual(saved.read_bytes(), b'untouched')

    def test_offline_cache_and_wrong_size(self):
        expected = b'tool'
        spec = dict(file='file.zip', url='https://example.invalid/test', size=len(expected),
                    sha256=hashlib.sha256(expected).hexdigest())
        with patch('urllib.request.urlopen') as request:
            with self.assertRaises(ValueError):
                builder.obtain(spec, self.base, False)
            path = self.base / spec['file']
            path.write_bytes(b'fake')
            with self.assertRaises(ValueError):
                builder.obtain(spec, self.base, True)
            path.write_bytes(expected)
            self.assertEqual(builder.obtain(spec, self.base, False), path)
            request.assert_not_called()

    def test_only_one_builder(self):
        with core.lock(self.home):
            with self.assertRaises(ValueError), core.lock(self.home):
                self.fail('second writer entered')
        with core.lock(self.home):
            pass

    def test_reject_unsafe_cue_and_malformed_disc(self):
        cue = self.base / 'wrong.cue'
        cue.write_text('FILE "../other.bin" BINARY\nTRACK 01 MODE1/2352\nINDEX 01 00:00:00')
        with self.assertRaises(ValueError):
            media.cue_image(cue)
        image = self.base / 'disc.iso'
        image.write_bytes(b'bad')
        with self.assertRaises(ValueError):
            media.inspect(image)

    def test_complete_menu_inputs_required(self):
        (self.game / 'Data/9000.bin').unlink()
        with self.assertRaisesRegex(ValueError, '9000'):
            media.folder(self.game)
        (self.game / 'Data/9000.bin').write_bytes(b'menu')
        (self.game / 'MIB.bin').write_bytes(b'')
        with self.assertRaisesRegex(ValueError, 'MIB.bin'):
            media.folder(self.game)

    def test_wrong_selection_and_unchanged_player(self):
        with patch.object(builder, 'build') as make, self.assertRaisesRegex(ValueError, 'English'):
            core.install(self.home, self.game, edition='it')
        self.assertFalse(self.home.exists())
        make.assert_not_called()
        self.setup()
        core.remember(self.home, 'en')
        self.assertEqual(core.last_edition(self.home), 'en')
        with patch.object(core, 'validate_player'), patch.object(core, 'run') as run:
            core.play(self.home, 'en', core.Options())
        self.assertEqual(run.call_args.args[0][0], str(self.player))
        self.assertTrue((self.home / 'saves/en/SAVES').is_dir())
        self.assertFalse((self.game / 'SAVES').exists())

    def test_moved_movie_root_and_misplaced_cache(self):
        movies = self.base / 'disc'
        movies.mkdir()
        (self.game / 'Movies').rename(movies / 'Movies')
        with patch.object(core, 'validate_player'), patch.object(core, 'smoke'):
            profile = core.install(self.home, self.game, self.player, movies / 'Movies')
        self.assertEqual(profile['cd'], str(movies))
        (movies / 'Movies/x.avi').unlink()
        with self.assertRaisesRegex(ValueError, 'AVI'):
            core.verify(self.home, 'en')
        with self.assertRaises(ValueError):
            core.install(self.home, self.game, cache=[self.base / 'tools', self.game / 'tools'])

    def test_source_and_profile_reject_links(self):
        try:
            alias = self.base / 'shortcut'
            alias.symlink_to(self.game, target_is_directory=True)
        except OSError:
            self.skipTest('cannot create test directory links')
        with self.assertRaises(ValueError):
            core.install(self.home, alias, self.player)
        self.home.mkdir()
        (self.home / 'saves').symlink_to(self.game, target_is_directory=True)
        with self.assertRaises(ValueError):
            core.make_saves(self.home / 'saves/en')
        self.assertFalse((self.game / 'en').exists())

    def test_split_offline_caches_and_bad_download(self):
        a, b = self.base / 'one', self.base / 'two'
        a.mkdir()
        b.mkdir()
        spec = dict(file='tools.zip', size=3, url='https://example.invalid/test',
                    sha256=hashlib.sha256(b'abc').hexdigest())
        with patch.object(builder, 'tools', return_value={'one': spec}):
            self.assertEqual(builder.missing([a, b]), 3)
            (b / spec['file']).write_bytes(b'abc')
            self.assertEqual(builder.missing([a, b]), 0)
        with patch('urllib.request.urlopen') as request:
            stream = request.return_value.__enter__.return_value
            stream.url = spec['url']
            stream.read.side_effect = [b'bad', b'']
            with self.assertRaisesRegex(ValueError, 'verification'):
                builder.obtain(spec, a, True)
            self.assertFalse(list(a.iterdir()))

    def test_invalid_profile_does_not_run(self):
        self.setup()
        path = core.profile_path(self.home, 'en')
        p = core.profile(self.home, 'en')
        p['game'] = '../game'
        path.write_text(json.dumps(p))
        with patch.object(core, 'run') as run, self.assertRaises(ValueError):
            core.play(self.home, 'en', core.Options())
        run.assert_not_called()

    def test_verified_import_and_rollback(self):
        table = {}
        for name in ('Mib.exe', 'Shared DLLs/RWL21.dll', 'Shared DLLs/RWDL8D21.dll', 'MIB.bin',
                     'Art/a.cea', 'Audio/a.wav', 'Data/9000.bin', 'Movies/x.avi'):
            path = self.game / name
            media.record(table, name, media.File(path.stat().st_size, path.read_bytes))
        groups = {}
        for group in ('base', 'art', 'audio', 'data', 'movies'):
            files = {k.split('/')[-1] if k.startswith('shared dlls/') else k: v
                     for k, v in table.items()}
            members = sorted((k, v) for k, v in files.items() if media.section(k) == group)
            hashes = ''.join(k + '\0' + hashlib.sha256(v.read()).hexdigest() + '\n' for k, v in members)
            groups[group] = dict(count=len(members), size=sum(v.size for k, v in members),
                                 sha256=hashlib.sha256(hashes.encode()).hexdigest())
        image = self.base / 'source.iso'
        with patch.dict(media.RECIPES['en'], groups=groups), patch.object(media, 'disc') as read, \
                patch.object(core, 'validate_player'), patch.object(core, 'smoke'):
            read.return_value.__enter__.return_value = table
            p = core.install(self.home, image, player=self.player)
            self.assertNotIn('.setup-', p['game'])
            self.assertEqual(media.folder(p['game']), 'en')
            self.assertEqual(p, core.verify(self.home, 'en'))
            (self.game / 'Art/a.cea').write_bytes(b'x' * len(b'Art/a.cea'))
            with self.assertRaisesRegex(ValueError, 'art files differ'):
                core.install(self.home, image, player=self.player)
            self.assertEqual(p, core.verify(self.home, 'en'))
            self.assertEqual(len(list((self.home / 'versions').iterdir())), 1)

    def test_duplicate_and_unsafe_disc_names(self):
        table = {}
        item = media.File(4, lambda: b'data')
        media.record(table, 'Data/9000.bin', item)
        media.record(table, 'Setup.exe', item)
        self.assertEqual(list(table), ['data/9000.bin'])
        for name in ('DATA/9000.BIN', 'Art/../outside.cea', 'Audio/NUL.wav', 'Art/c:/bad.cea'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                media.record(table, name, item)

    def test_joliet_and_raw_data_tracks(self):
        import io

        def number(value, size=4):
            return value.to_bytes(size, 'little') + value.to_bytes(size, 'big')

        def entry(sector, size, folder=False):
            name = b'\0' if folder else 'MiB.exe;1'.encode('utf-16-be')
            record = bytearray(33 + len(name) + (len(name) % 2 == 0))
            record[0] = len(record)
            record[2:10] = number(sector)
            record[10:18] = number(size)
            record[25] = 2 if folder else 0
            record[32] = len(name)
            record[33:33+len(name)] = name
            return record

        sectors = [bytearray(media.BLOCK) for _ in range(24)]
        sectors[16][:7] = b'\1CD001\1'
        desc = sectors[17]
        desc[:7] = b'\2CD001\1'
        desc[80:88] = number(len(sectors))
        desc[88:91] = b'%/E'
        desc[128:132] = number(media.BLOCK, 2)
        desc[156:190] = entry(19, media.BLOCK, True)
        data = bytes(range(256)) * 12
        row = entry(20, len(data))
        sectors[19][:len(row)] = row
        sectors[20][:] = data[:2048]
        sectors[21][:1024] = data[2048:]
        for skip in (0, 16, 24):
            with self.subTest(skip=skip):
                source = b''.join(bytes(skip) + b + bytes(304 - skip if skip else 0) for b in sectors)
                table = media.Joliet(io.BytesIO(source)).collect()
                self.assertEqual(list(table), ['mib.exe'])
                self.assertEqual(table['mib.exe'].read(), data)
        desc[84] = 7
        with self.assertRaisesRegex(ValueError, 'length'):
            media.Joliet(io.BytesIO(b''.join(sectors)))

    def test_failed_setup_cleans_only_its_temporary_work(self):
        self.setup()
        p = core.profile(self.home, 'en')
        before = (self.home / 'versions' / 'existing')
        before.mkdir()
        keep = before / 'keep'
        keep.write_bytes(b'kept')
        with patch.object(builder, 'build', side_effect=ValueError('failed')) as build:
            with self.assertRaisesRegex(ValueError, 'failed'):
                core.install(self.home, self.game)
            self.assertFalse(build.call_args.args[4])
        self.assertEqual(p, core.profile(self.home, 'en'))
        self.assertEqual(keep.read_bytes(), b'kept')
        self.assertEqual(list(before.parent.iterdir()), [before])

    def test_installed_player_promotion_and_hash_check(self):
        def make(game, ed, target, cache, online, log, progress):
            target.mkdir()
            exe = target / core.PLAYER
            exe.write_bytes(b'test')
            return exe

        with patch.object(builder, 'build', side_effect=make), patch.object(core, 'validate_player'), \
                patch.object(core, 'smoke') as boot:
            p = core.install(self.home, self.game)
            boot.assert_called_once()
            self.assertTrue(Path(p['player']).is_file())
            self.assertNotIn('.setup-', p['player'])
            self.assertEqual(p, core.verify(self.home, 'en'))
            Path(p['player']).write_bytes(b'different')
            with self.assertRaisesRegex(ValueError, 'changed'):
                core.verify(self.home, 'en')

    def test_package_inputs_are_game_free(self):
        names = set(builder.payload())
        self.assertTrue({'run_lift.py', 'tools/catalog.py', 'data/launcher.json',
                         'CMakeLists.txt', 'cmake/mingw.cmake', 'NOTICE'} <= names)
        for name in names:
            self.assertTrue((media.ROOT / name).is_file(), name)
            self.assertFalse(name.startswith(('game/', 'work/', 'src/recomp/')), name)
        pin = json.loads((media.ROOT / 'data/toolkit.json').read_bytes())
        self.assertTrue(media.RECIPE['packages']['pcrecomp']['url'].endswith('/' + pin['commit']))


if __name__ == '__main__':
    unittest.main()
