"""Keyboard-friendly Tk front end. Only the Tk thread touches widgets or dialogs."""
from pathlib import Path
import os
from queue import Empty, Queue
import subprocess
import tempfile
from threading import Thread
from time import monotonic
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import art, builder, core, media

BG, INK, SUB = '#101b26', '#f3f7fb', '#afc2cf'
NAV, CARD, LINE = '#0b151f', '#172633', '#2e4656'
ACCENT, SELECT, DIM = '#6ef4d1', '#113234', '#819baa'
ERROR, WHITE = '#ffc39b', '#ffffff'
W, H = 872, 602
FACE = 'Segoe UI' if core.WINDOWS else 'DejaVu Sans'
MONO = 'Consolas' if core.WINDOWS else 'DejaVu Sans Mono'
LANG = dict(zip(core.LANGUAGES, ('Automatic', 'English', 'Italian', 'German', 'French', 'Russian')))
FILTER = dict(zip(core.MODES, ('Sharp', 'Smooth', 'CRT', 'Nearest', 'Integer')))
PAGES = ('Play', 'Game files', 'Settings')


def path_label(value):
    if not value:
        return ''
    p = Path(value)
    for base, label in [(core.default_home(), 'MIB Recomp'), (Path.home(), '~')]:
        if p.is_relative_to(base):
            return label + os.sep + str(p.relative_to(base))
    return str(p)


def open_directory(path):
    path = media.absolute(path)
    path.mkdir(parents=True, exist_ok=True)
    if core.WINDOWS:
        os.startfile(str(path))
    else:
        subprocess.Popen(['xdg-open', str(path)], env=builder.environment(),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Launcher:
    def __init__(self, root, args):
        self.root = root
        self.args = args
        self.home = core.private(args.home)
        self.cache = builder.caches(args.cache or self.home / 'downloads')
        self.events = Queue()
        self.busy = False
        self.page = None
        self.detected = {} if args.check_ui else core.suggestions()
        self.inputs = {name: tk.StringVar(root, str(getattr(args, name) or ''))
                       for name in ('source', 'player', 'movies')}
        self.options = {}
        self.profiles = {}
        self.problems = {}
        self.read_state()
        self.ed = (core.last_edition(self.home) or next(iter(self.profiles), None)
                   or next(iter(self.detected), 'en'))
        self.factor = min(2.0, max(1.0, root.winfo_fpixels('1i') / 96),
                          (root.winfo_screenwidth()-24)/W, (root.winfo_screenheight()-95)/H)
        root.title('MIB Recomp')
        root.configure(bg=BG)
        root.resizable(False, False)
        root.geometry(f'{self.px(W)}x{self.px(H)}')
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.icons = [tk.PhotoImage(master=root, data=art.icon(s), format='png') for s in (32, 48)]
        root.iconphoto(True, *self.icons)
        self.theme()
        self.header()
        self.view = self.put(tk.Frame(root, bg=BG), 0, 148, W, H - 148)
        root.bind('<Return>', self.enter)
        root.bind('<Escape>', self.escape)
        for i, page in enumerate(PAGES):
            root.bind(f'<Control-Key-{i+1}>', lambda e, p=page: self.go(p))
        self.go('Game files' if any(v.get() for v in self.inputs.values()) else 'Play')

    def px(self, n):
        return round(n*self.factor)

    def font(self, size, bold=False, face=FACE):
        return (face, -self.px(size), 'bold' if bold else 'normal')

    def put(self, obj, x, y, w, h):
        obj.place(x=self.px(x), y=self.px(y), width=self.px(x+w)-self.px(x),
                  height=self.px(y+h)-self.px(y))
        return obj

    def label(self, text, x, y, w, h=25, color=INK, size=15, bold=False,
              face=FACE, bg=BG, parent=None, anchor='w', **kw):
        return self.put(tk.Label(parent or self.view, text=text, font=self.font(size, bold, face),
                                  fg=color, bg=bg, anchor=anchor, padx=0, pady=0, bd=0,
                                  justify='left', **kw), x, y, w, h)

    def button(self, text, action, x, y, w, h=36, kind='normal', bold=False, size=14):
        bg, fg, hover = {
            'normal': (CARD, INK, '#243c4c'), 'primary': (ACCENT, '#04201e', '#a0ffe7'),
            'text': (BG, SUB, CARD), 'tab': (NAV, SUB, CARD), 'selected': (NAV, ACCENT, CARD),
            'footer': (NAV, INK, CARD)
        }[kind]
        b = tk.Button(self.view, text=text, command=action, font=self.font(size, bold),
                      bg=bg, fg=fg, activeforeground=fg, activebackground=hover,
                      highlightbackground=bg, highlightcolor=WHITE, highlightthickness=1, bd=0,
                      relief='flat', overrelief='flat', cursor='hand2', takefocus=True,
                      padx=0, pady=0, disabledforeground=DIM)
        b.bind('<Enter>', lambda e: b.configure(bg=hover))
        b.bind('<Leave>', lambda e: b.configure(bg=bg))
        return self.put(b, x, y, w, h)

    def line(self, x, y, width, color=LINE, thickness=1):
        return self.put(tk.Frame(self.view, bg=color), x, y, width, thickness)

    def theme(self):
        s = ttk.Style(self.root)
        s.theme_use('clam')
        s.configure('TCombobox', fieldbackground=CARD, foreground=INK, arrowcolor=ACCENT,
                    background=CARD, padding=self.px(6), bordercolor=LINE, lightcolor=LINE,
                    darkcolor=LINE, arrowsize=self.px(14), selectbackground=CARD, selectforeground=INK)
        s.map('TCombobox', fieldbackground=[('readonly', CARD)], foreground=[('readonly', INK)],
              bordercolor=[('focus', ACCENT)], background=[('active', SELECT)],
              selectbackground=[('readonly', CARD)], selectforeground=[('readonly', INK)])
        self.root.option_add('*TCombobox*Listbox.background', CARD)
        self.root.option_add('*TCombobox*Listbox.foreground', INK)
        self.root.option_add('*TCombobox*Listbox.selectBackground', ACCENT)
        self.root.option_add('*TCombobox*Listbox.selectForeground', NAV)
        self.root.option_add('*TCombobox*Listbox.font', self.font(15))
        s.configure('TProgressbar', background=ACCENT, troughcolor=LINE, borderwidth=0,
                    lightcolor=ACCENT, darkcolor=ACCENT)

    def header(self):
        c = self.put(tk.Canvas(self.root, highlightthickness=0, bg=NAV), 0, 0, W, 148)
        self.sky = tk.PhotoImage(master=c, data=art.horizon(self.px(W), self.px(148)), format='PPM')
        c.create_image(0, 0, anchor='nw', image=self.sky)

        def text(x, y, s, size, face, color, bold=False):
            return c.create_text(self.px(x), self.px(y), text=s, font=self.font(size, bold, face),
                                 fill=color, anchor='w')

        text(34, 30, 'M E N   I N   B L A C K     /     T H E   G A M E', 12, MONO, ACCENT, True)
        title = text(30, 81, 'MIB', 68, 'Segoe UI Black' if core.WINDOWS else FACE, WHITE, True)
        x = c.bbox(title)[2] / self.factor + 12
        text(x, 86, 'RECOMP', 43, FACE, '#cee1ec')
        # Instrument ticks around one star above the limb.
        x, y = 655, 48
        for radius, color in ((24, '#468897'), (16, '#37707f')):
            box = [self.px(t) for t in (x-radius, y-radius, x+radius, y+radius)]
            for start in (9, 99, 189, 279):
                c.create_arc(*box, start=start, extent=71, style='arc', outline=color)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            c.create_line(*[self.px(t) for t in (x+dx*20, y+dy*20, x+dx*31, y+dy*31)],
                          fill='#91e9df')
        for r, color in [(7, '#21606c'), (4, '#339b9d'), (2, '#eafffb')]:
            c.create_oval(*[self.px(t) for t in (x-r, y-r, x+r, y+r)], fill=color, outline='')
        text(700, 47, '40°43′ N   74°00′ W', 11, MONO, '#94dadb')

    def read_state(self):
        self.profiles.clear()
        self.problems.clear()
        for ed in core.EDITIONS:
            try:
                p = core.profile(self.home, ed)
                if p:
                    if Path(p['game']).is_dir() and Path(p['player']).is_file():
                        self.profiles[ed] = p
                    else:
                        self.problems[ed] = 'A folder or player moved. Choose Game files to reconnect it.'
            except (OSError, ValueError) as exc:
                self.problems[ed] = str(exc)
            try:
                self.options[ed] = core.load_options(self.home, ed)
                if not (self.home / 'settings' / (ed + '.json')).exists() and self.root.winfo_screenheight() < 1010:
                    self.options[ed] = core.Options(fullscreen=True)
            except (ValueError, OSError) as exc:
                self.options[ed] = core.Options()
                self.problems[ed] = str(exc)

    def enter(self, event):
        if self.busy or isinstance(event.widget, (ttk.Combobox, tk.Button, tk.Checkbutton)):
            if not self.busy and isinstance(event.widget, (tk.Button, tk.Checkbutton)):
                event.widget.invoke()
            return
        self.primary.invoke()

    def escape(self, event):
        if not self.busy and self.page != 'Play':
            self.go('Play', discard=True)

    def close(self):
        if self.busy:
            self.root.bell()
            return
        if self.page != 'Settings' or self.commit_settings():
            self.root.destroy()

    def go(self, page, *, discard=False, message='', error=False):
        if self.busy:
            return
        if not discard and self.page == 'Settings' and not self.commit_settings():
            return
        self.page = page
        self.status, self.failure = message, error
        for widget in self.view.winfo_children():
            widget.destroy()
        self.line(0, 0, W, NAV, 50)
        self.line(0, 49, W)
        for name, x, width in zip(PAGES, (22, 116, 244), (90, 124, 110)):
            self.button(name, lambda p=name: self.go(p), x, 0, width, 48,
                        'selected' if name == page else 'tab', True, 15)
            if name == page:
                self.line(x+12, 47, width-24, ACCENT, 3)
        self.button('Help', self.help, W-101, 6, 74, 36, 'tab')
        self.label('WINDOWS  x64' if core.WINDOWS else 'LINUX  x64', W-241, 7, 120, 36,
                   DIM, 12, face=MONO, bg=NAV, anchor='e')
        self.line(W-110, 15, 1, LINE, 20)
        self.line(0, 373, W, NAV, 81)
        self.line(0, 372, W)
        {'Play': self.play_page, 'Game files': self.files_page, 'Settings': self.settings_page}[page]()

    def footer(self, title, detail, action, callback):
        self.note = self.label(self.status or title, 34, 386, 555, 25,
                               ERROR if self.failure else INK, 15, True, bg=NAV)
        self.detail = self.label(detail, 34, 412, 555, 24, SUB, 13, bg=NAV)
        self.primary = self.button(action, callback, 614, 388, 224, 50, 'primary', True, 17)

    def choose(self, ed):
        if not self.busy:
            self.ed = ed
            try:
                core.remember(self.home, ed)
            except (OSError, ValueError) as exc:
                self.alert(exc)
            self.go('Play')

    def edition_card(self, ed, x):
        selected = ed == self.ed
        bg, border = (SELECT, ACCENT) if selected else (CARD, LINE)
        f = self.put(tk.Frame(self.view, bg=border, takefocus=1, cursor='hand2'), x, 111, 394, 86)
        inside = self.put(tk.Frame(f, bg=bg), 2, 2, 390, 82)
        widgets = [f, inside]
        for dx, dy, w, h, t, size, color, bold, face in [
                (20, 12, 209, 32, core.EDITIONS[ed], 21, INK, True, FACE),
                (20, 44, 205, 24, 'PC CD-ROM   /   1.00', 12, SUB, False, MONO)]:
            widgets.append(self.label(t, dx, dy, w, h, color, size, bold, face, bg, inside))
        state = ('Ready' if ed in self.profiles else 'Check files' if ed in self.problems
                 else 'Detected' if ed in self.detected else 'Set up')
        widgets.append(self.label(state, 233, 26, 116, 30, ACCENT if selected else SUB,
                                  14, True, bg=bg, parent=inside, anchor='e'))
        dot = self.put(tk.Canvas(inside, bd=0, highlightthickness=0, bg=bg), 355, 32, 18, 18)
        dot.create_oval(*[self.px(a) for a in (2, 2, 16, 16)], outline=ACCENT if selected else DIM)
        if selected:
            dot.create_oval(*[self.px(a) for a in (5, 5, 13, 13)], outline='', fill=ACCENT)
        widgets.append(dot)
        for child in widgets:
            child.bind('<Button-1>', lambda e: self.choose(ed))
        for event in ('<space>', '<Return>'):
            f.bind(event, lambda e: (self.choose(ed), 'break')[1])
        f.bind('<FocusIn>', lambda e: f.configure(bg=WHITE))
        f.bind('<FocusOut>', lambda e: f.configure(bg=border))
        f.bind('<Right>', lambda e: self.choose('it'))
        f.bind('<Left>', lambda e: self.choose('en'))

    def play_page(self):
        ed, opts = self.ed, self.options[self.ed]
        self.label('Select an edition', 34, 65, 350, 33, INK, 20, True)
        self.button('Open logs', lambda: self.open('logs'), 729, 65, 109, 32, 'text')
        self.edition_card('en', 34)
        self.edition_card('it', 444)
        active = self.profiles.get(ed)
        source = active['game'] if active else self.detected.get(ed)
        self.label('GAME FOLDER', 35, 219, 205, 23, DIM, 13, True, MONO)
        self.label('DISPLAY', 35, 263, 205, 23, DIM, 13, True, MONO)
        if source and Path(source) == self.detected.get(ed):
            value = f'OpenMIB   /   {core.EDITIONS[ed]}   /   game'
        else:
            value = path_label(source) or 'Choose a game folder or a disc image.'
        if len(value) > 61:
            value = value[:15] + '…' + value[-45:]
        self.label(value, 185, 216, 531, 30, INK, 14, face=MONO)
        self.button('Change', self.change_files, 732, 211, 106, 37)
        display = 'Fullscreen' if opts.fullscreen else f'{opts.scale*640} × {opts.scale*480}'
        self.label(f'{display}    /    {FILTER[opts.mode]}    /    {opts.aspect.capitalize()}',
                   185, 259, 520, 30)
        self.button('Edit', lambda: self.go('Settings'), 732, 255, 106, 37)
        self.line(34, 308, 804)
        if active:
            self.button('Open saves', lambda: self.open('saves'), 34, 321, 125, 36)
            self.button('Test player', lambda: self.begin(test=True), 171, 321, 122, 36)
            self.label('F11  Fullscreen      F12  Filter', 386, 324, 452, 30, SUB, 13,
                       face=MONO, anchor='e')
            self.footer(core.EDITIONS[ed] + ' is ready', 'Saves and settings stay separate for each edition.',
                        '▶   Play', self.begin)
        else:
            self.label('Your original files stay in place. The launcher uses its own save folder.',
                       34, 319, 804, 36, SUB, 14)
            if source:
                self.footer('Game folder found in OpenMIB', 'One-time setup builds and tests your own x64 player.',
                            'Set up and play', lambda: self.begin(source=source, auto_play=True))
            else:
                self.footer('First-time setup', 'Use your UK English or Italian PC copy of the game.',
                            'Choose files', lambda: self.go('Game files'))
        if ed in self.problems and not self.status:
            self.note.configure(text=self.problems[ed][:73], fg=ERROR)

    def change_files(self):
        # Offer the matching player when changing only the disc or the game path.
        # Imported files in the private version directory stay managed by setup.
        p = self.profiles.get(self.ed)
        if p and not Path(p['game']).is_relative_to(self.home):
            self.inputs['source'].set(p['game'])
            self.inputs['player'].set(p['player'])
            self.inputs['movies'].set(p['cd'] if p['cd'] != p['game'] else '')
        elif not p and self.ed in self.detected:
            self.inputs['source'].set(str(self.detected[self.ed]))
            self.inputs['player'].set('')
            self.inputs['movies'].set('')
        else:
            for field in self.inputs.values():
                field.set('')
        self.go('Game files')

    def browse(self, key, kind):
        if self.busy:
            return
        if kind == 'folder':
            path = filedialog.askdirectory(parent=self.root, mustexist=True,
                                           title='Select the folder containing MiB.exe' if key == 'source'
                                           else 'Select the Movies folder or its parent')
        elif kind == 'player':
            types = [('MIB Recomp x64', core.PLAYER), ('All files', '*')]
            path = filedialog.askopenfilename(parent=self.root, title='Choose your own x64 player',
                                              filetypes=types)
        else:
            path = filedialog.askopenfilename(parent=self.root, title='Select your PC disc image',
                                              filetypes=[('PC disc', '*.iso *.bin *.img *.cue *.zip'),
                                                         ('All files', '*')])
        if path:
            self.inputs[key].set(path)

    def field(self, key, y, width):
        e = tk.Entry(self.view, font=self.font(14), textvariable=self.inputs[key],
                     relief='flat', highlightthickness=1, highlightbackground=LINE,
                     highlightcolor=ACCENT, insertbackground=WHITE, bg=NAV, fg=INK,
                     selectbackground=ACCENT, selectforeground=NAV, bd=5)
        e.xview_moveto(1)
        return self.put(e, 34, y, width, 36)

    def files_page(self):
        self.label('Original game folder or disc image', 34, 64, 518, 29, INK, 17, True)
        if self.ed in self.detected:
            self.button('Use OpenMIB folder', lambda: self.inputs['source'].set(str(self.detected[self.ed])),
                        642, 60, 196, 34, 'text')
        self.field('source', 102, 550)
        for i, what in enumerate(('Folder', 'Image')):
            self.button(what, lambda k=what: self.browse('source', k.lower()),
                        594+i*127, 102, 117)
        self.label('Choose the folder with MiB.exe, or an ISO, IMG, BIN, CUE or ZIP. Setup detects the edition.',
                   34, 142, 804, 26, SUB, 14)
        self.line(34, 180, 804)
        self.label('Existing x64 player', 34, 192, 180, 26, INK, 15, True)
        self.label('Optional. Leave empty to build from your copy.', 206, 192, 610, 26, SUB, 14)
        self.field('player', 226, 677)
        self.button('Browse', lambda: self.browse('player', 'player'), 721, 226, 117)
        self.label('Movies folder', 34, 280, 147, 26, INK, 15, True)
        self.label('Optional. Use if the cutscenes are on a separate disc.', 174, 280, 641, 26, SUB, 14)
        self.field('movies', 314, 677)
        self.button('Browse', lambda: self.browse('movies', 'folder'), 721, 314, 117)
        self.footer('Set up a personal player', 'Use only a player you built and trust. Setup runs a menu test.',
                    'Set up', self.setup)

    def combo(self, key, text, labels, x, y):
        self.label(text, x, y, 240, 23, SUB, 14)
        value = getattr(self.options[self.ed], key)
        combo = ttk.Combobox(self.view, values=list(labels.values()), state='readonly',
                            font=self.font(15), takefocus=1)
        combo.current(list(labels.keys()).index(value))
        combo.bind('<MouseWheel>', lambda e: 'break')
        self.put(combo, x, y+27, 244, 37)
        self.variables[key] = lambda: list(labels.keys())[combo.current()]

    def settings_page(self):
        self.variables = {}
        self.label(core.EDITIONS[self.ed] + ' settings', 34, 67, 510, 33, INK, 20, True)
        self.button('Reset defaults', self.defaults, 693, 66, 145, 33, 'text')
        self.combo('mode', 'Scaling filter', FILTER, 34, 116)
        self.combo('scale', 'Window size', {n: f'{n}×    {640*n} × {480*n}' for n in range(1, 5)}, 314, 116)
        self.combo('aspect', 'Aspect ratio', {'4:3': 'Original 4:3', 'stretch': 'Stretch'}, 594, 116)
        self.combo('bars', 'Side bars in 4:3', {'black': 'Black', 'blur': 'Blurred'}, 34, 201)
        self.combo('lang', 'Text language', LANG, 314, 201)
        self.label('Audio and artwork follow', 594, 221, 248, 23, SUB, 14)
        self.label('your original edition.', 594, 242, 248, 23, SUB, 14)
        self.line(34, 290, 804)
        for x, key, text in [(34, 'fullscreen', 'Start fullscreen'), (314, 'movies', 'Play movies'),
                             (594, 'gamepad', 'Enable controller')]:
            var = tk.BooleanVar(self.root, getattr(self.options[self.ed], key))
            self.variables[key] = var.get
            check = tk.Checkbutton(self.view, text='  ' + text, anchor='w', variable=var,
                                   font=self.font(15), cursor='hand2', bg=BG, fg=INK, bd=0,
                                   activebackground=BG, activeforeground=ACCENT, selectcolor=NAV,
                                   highlightthickness=1, highlightcolor=ACCENT, highlightbackground=BG)
            self.put(check, x, 309, 244, 40)
        self.footer('Preferences for ' + core.EDITIONS[self.ed], 'Press Escape to go back without saving.',
                    'Save settings', lambda: self.go('Play', message='Settings saved'))

    def defaults(self):
        old = self.options[self.ed]
        self.options[self.ed] = core.Options()
        self.go('Settings', discard=True)
        self.options[self.ed] = old

    def commit_settings(self):
        try:
            opts = core.Options(**{k: getter() for k, getter in self.variables.items()})
            core.save_options(self.home, self.ed, opts)
            self.options[self.ed] = opts
            return True
        except (ValueError, OSError) as exc:
            self.alert(exc)
            return False

    def open(self, which):
        try:
            path = self.home / which
            if which == 'saves':
                path = path / self.ed / 'SAVES'
            open_directory(path)
        except (OSError, ValueError) as exc:
            self.alert(exc)

    def help(self):
        panel = tk.Toplevel(self.root, bg=BG)
        panel.title('MIB Recomp  /  Help and credits')
        panel.transient(self.root)
        panel.geometry(f'{self.px(660)}x{self.px(432)}')
        panel.bind('<Escape>', lambda _: panel.destroy())
        scroll = ttk.Scrollbar(panel)
        scroll.pack(side='right', fill='y')
        content = tk.Text(panel, bg=BG, fg=SUB, wrap='word', bd=0, highlightthickness=0,
                          font=self.font(15), padx=self.px(24), pady=self.px(14),
                          spacing3=self.px(4), yscrollcommand=scroll.set)
        content.pack(fill='both', expand=True)
        scroll.configure(command=content.yview)
        content.tag_configure('title', font=self.font(18, True), foreground=ACCENT, spacing1=self.px(9))
        for title, text in [
                ('Getting started', 'Select UK English or Italian 1.00. If an OpenMIB game folder is detected, '
                 'use Set up and play. Otherwise choose Game files. You can use your own folder, supported '
                 'disc image, or a matching player you built yourself. Keep a selected folder in place.'),
                ('First setup', 'Building can take a few minutes. Missing tools need your permission to download. '
                 'The launcher checks their sizes and SHA-256 hashes. Repeat play works offline. '
                 'The menu check uses temporary saves and muted audio.'),
                ('Keyboard', 'Ctrl+1, Ctrl+2 and Ctrl+3 switch pages. Tab moves focus. Enter activates an action. '
                 'In game, F11 or Alt+Enter toggles fullscreen and F12 changes the filter.'),
                ('Your files', f'Launcher data\n{self.home}\n\nBuild downloads\n{os.linesep.join(map(str, self.cache))}\n\n'
                 'Saves, settings and logs are private to this launcher. The player requires the original files '
                 'whenever you play. Do not share a built player, imported games or saves.'),
                ('Credits', 'Disc import and package metadata adapted from OpenMIB by Andrei Kiralv and Coda.'),
                *[(name, (media.ROOT / name).read_text(encoding='utf-8'))
                  for name in ('NOTICE', 'LICENSE', 'LICENSE-ADDENDUM.md', 'LICENSE-MIT')]]:
            content.insert('end', title + '\n', 'title')
            content.insert('end', text.strip() + '\n\n')
        content.configure(state='disabled')
        content.focus_set()

    def alert(self, exc):
        messagebox.showerror('MIB Recomp', str(exc) or type(exc).__name__, parent=self.root)

    def setup(self):
        paths = {k: v.get().strip().strip('"') or None for k, v in self.inputs.items()}
        if not paths['source']:
            self.alert('Choose a game folder or a disc image first.')
            return
        self.begin(**paths)

    def begin(self, source=None, player=None, movies=None, auto_play=False, test=False):
        if self.busy:
            return
        online = False
        if source and not player:
            try:
                total = builder.missing(self.cache)
                if total:
                    online = messagebox.askyesno(
                        'Download build tools?',
                        f'This setup needs up to {total / 1024**2:.1f} MiB of build tools. '
                        'The launcher verifies the downloads before use. Game files stay on your computer.'
                        f'\n\nCache folder\n{self.cache[0]}\n\nDownload the missing tools?',
                        parent=self.root)
                    if not online:
                        return
            except (ValueError, OSError) as exc:
                self.alert(exc)
                return
        ed, opts = self.ed, self.options[self.ed]
        self.busy = True
        self.started = monotonic()
        self.busy_page('Preparing setup' if source else 'Verifying player', ed, bool(source), test)

        def worker():
            def progress(text, fraction):
                self.events.put(('progress', (text, fraction)))
            selected = ed
            try:
                if source:
                    p = core.install(self.home, source, player, movies, self.cache, online, progress,
                                     edition=ed if auto_play else None)
                    selected = p['edition']
                core.remember(self.home, selected)
                if test or auto_play or not source:
                    if not test:
                        core.save_options(self.home, selected, opts)
                    progress('Testing the main menu and Options' if test else 'Opening the player', .96)
                    core.play(self.home, selected, opts, test=test)
                result = 'Menu test passed' if test else 'Setup complete' if source and not auto_play else ''
                self.events.put(('complete', (selected, result)))
            except Exception as exc:
                self.events.put(('error', (selected, str(exc) or type(exc).__name__)))

        Thread(target=worker, daemon=False).start()
        self.root.after(60, self.poll)

    def busy_page(self, title, ed, setup, test):
        for obj in self.view.winfo_children():
            obj.destroy()
        self.label('LOCAL SETUP' if setup else 'PLAYER TEST' if test else 'MIB RECOMP',
                   35, 81, 800, 32, ACCENT, 14, True, MONO)
        self.note = self.label(title, 34, 123, 696, 56, INK, 29, True)
        self.elapsed = self.label('00:00', 740, 123, 98, 56, SUB, 18, face=MONO, anchor='e')
        self.bar = self.put(ttk.Progressbar(self.view, maximum=1.0), 35, 210, 802, 7)
        self.detail = self.label(
            'Building a personal player can take several minutes. Keep this window open.' if setup else
            'Checking the main menu with temporary saves and muted audio.' if test else
            'The launcher will return when you quit the game.',
            35, 235, 804, 41, SUB, 15)
        self.line(34, 355, 804)
        self.label('Your original game files stay in place.' if setup else core.EDITIONS[ed] + '   /   1.00',
                   35, 374, 802, 32, SUB, 14)

    def poll(self):
        while True:
            try:
                kind, (value, data) = self.events.get_nowait()
            except Empty:
                minutes, seconds = divmod(int(monotonic() - self.started), 60)
                self.elapsed.configure(text=f'{minutes:02}:{seconds:02}')
                self.root.after(125, self.poll)
                return
            if kind == 'progress':
                self.note.configure(text=value)
                self.bar.configure(value=data)
                if value == 'Opening the player':
                    self.root.withdraw()
                continue
            self.busy = False
            self.root.deiconify()
            self.ed = value
            self.read_state()
            if kind == 'complete':
                if self.page == 'Game files':
                    for var in self.inputs.values():
                        var.set('')
                self.go('Play', message=data)
            else:
                self.go(self.page, message='Could not finish. Check the files and logs.', error=True)
                self.alert(data + '\n\nLogs\n' + str(self.home / 'logs'))
            return


def start(args):
    root = tk.Tk()
    root.withdraw()
    try:
        if args.check_ui:
            with tempfile.TemporaryDirectory(prefix='mib-ui-') as tmp:
                args.home = Path(tmp).resolve() / 'private'
                ui = Launcher(root, args)
                for page in PAGES:
                    ui.go(page, discard=True)
                    root.update_idletasks()
                    media.require(ui.primary.cget('text'), 'A launcher action is missing.')
                media.require(not args.home.exists(), 'UI check wrote profile data.')
            return
        Launcher(root, args)
        root.deiconify()
        root.mainloop()
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass
