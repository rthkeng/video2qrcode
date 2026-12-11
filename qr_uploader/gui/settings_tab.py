"""Settings tab: credentials, Frame.io folder tree, local service options."""
from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

class SettingsTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=12)
        self.app = app
        self.meta: dict[str, dict] = {}
        self._loaded: set[str] = set()
        self._build_credentials()
        self._build_tree()
        self._build_service()
        self.load_from_config()

    # -- construction ------------------------------------------------------
    def _build_credentials(self) -> None:
        frame = ttk.LabelFrame(self, text='Adobe / Frame.io login', padding=10)
        frame.pack(fill='x')
        self.client_id_var = tk.StringVar()
        self.client_secret_var = tk.StringVar()
        ttk.Label(frame, text='Client ID').grid(row=0, column=0, sticky='w', pady=3)
        ttk.Entry(frame, textvariable=self.client_id_var, width=52).grid(
            row=0, column=1, sticky='we', padx=8)
        ttk.Label(frame, text='Client secret').grid(row=1, column=0, sticky='w', pady=3)
        ttk.Entry(frame, textvariable=self.client_secret_var, width=52,
                  show='*').grid(row=1, column=1, sticky='we', padx=8)
        self.login_button = ttk.Button(frame, text='Log in with Frame.io',
                                       command=self._login_clicked)
        self.login_button.grid(row=0, column=2, rowspan=2, padx=8)
        self.login_status = tk.StringVar(value='Not logged in')
        ttk.Label(frame, textvariable=self.login_status).grid(
            row=2, column=1, sticky='w', padx=8, pady=(4, 0))
        frame.columnconfigure(1, weight=1)

    def _build_tree(self) -> None:
        frame = ttk.LabelFrame(self, text='Frame.io destination folder', padding=10)
        frame.pack(fill='both', expand=True, pady=8)

        self.mode_var = tk.StringVar(value='auto')
        mode_row = ttk.Frame(frame)
        mode_row.pack(fill='x', pady=(0, 6))
        ttk.Radiobutton(
            mode_row, text='Automatic — create/reuse a folder named after the watch folder',
            variable=self.mode_var, value='auto', command=self._mode_changed,
        ).pack(anchor='w')
        ttk.Radiobutton(
            mode_row, text='Selected folder', variable=self.mode_var, value='manual',
            command=self._mode_changed,
        ).pack(anchor='w')

        body = ttk.Frame(frame)
        body.pack(fill='both', expand=True)

        self.tree = ttk.Treeview(body, show='tree', height=9)
        scroll = ttk.Scrollbar(body, orient='vertical', command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side='left', fill='both', expand=True)
        scroll.pack(side='right', fill='y')
        self.tree.bind('<<TreeviewOpen>>', self._on_open)
        self.tree.bind('<<TreeviewSelect>>', self._on_select)

        side = ttk.Frame(body)
        side.pack(side='left', fill='y', padx=(10, 0))
        ttk.Button(side, text='Refresh', command=self.refresh_tree).pack(fill='x', pady=2)
        ttk.Button(side, text='Use selected folder',
                   command=self._use_selected).pack(fill='x', pady=2)
        ttk.Label(side, text='or folder ID').pack(anchor='w', pady=(12, 2))
        self.folder_id_var = tk.StringVar()
        ttk.Entry(side, textvariable=self.folder_id_var, width=38).pack(fill='x')
        ttk.Button(side, text='Use this ID', command=self._use_folder_id).pack(fill='x', pady=4)

        self.selection_var = tk.StringVar(value='No folder selected')
        ttk.Label(frame, textvariable=self.selection_var).pack(anchor='w', pady=(6, 0))

    def _build_service(self) -> None:
        frame = ttk.LabelFrame(self, text='Service settings', padding=10)
        frame.pack(fill='x')
        self.watch_var = tk.StringVar()
        ttk.Label(frame, text='Watch folder').grid(row=0, column=0, sticky='w', pady=3)
        ttk.Entry(frame, textvariable=self.watch_var, width=60).grid(
            row=0, column=1, sticky='we', padx=8)
        ttk.Button(frame, text='Browse…', command=self._browse_watch).grid(row=0, column=2)

        self.expiry_var = tk.StringVar()
        self.monitor_var = tk.StringVar()
        self.message_var = tk.StringVar()
        self.background_var = tk.StringVar()
        ttk.Label(frame, text='Share link expiry (days, 0 = no expiry)').grid(
            row=1, column=0, sticky='w', pady=3)
        ttk.Spinbox(frame, from_=0, to=365, textvariable=self.expiry_var, width=8).grid(
            row=1, column=1, sticky='w', padx=8)
        ttk.Label(frame, text='Customer display monitor (0 = primary, 1 = second)').grid(
            row=2, column=0, sticky='w', pady=3)
        ttk.Spinbox(frame, from_=0, to=8, textvariable=self.monitor_var, width=8).grid(
            row=2, column=1, sticky='w', padx=8)
        ttk.Label(frame, text='Display message').grid(row=3, column=0, sticky='w', pady=3)
        ttk.Entry(frame, textvariable=self.message_var, width=60).grid(
            row=3, column=1, sticky='we', padx=8)
        ttk.Label(frame, text='Customer background (JPG/PNG)').grid(
            row=4, column=0, sticky='w', pady=3)
        ttk.Entry(frame, textvariable=self.background_var, width=60).grid(
            row=4, column=1, sticky='we', padx=8)
        bg_buttons = ttk.Frame(frame)
        bg_buttons.grid(row=4, column=2, padx=8, sticky='w')
        ttk.Button(bg_buttons, text='Browse…', command=self._browse_background).pack(side='left')
        ttk.Button(bg_buttons, text='Clear', command=lambda: self.background_var.set('')).pack(
            side='left', padx=4)
        ttk.Button(frame, text='Save settings', command=self._save_settings).grid(
            row=1, column=2, rowspan=3, padx=8)
        frame.columnconfigure(1, weight=1)

    # -- config <-> widgets ------------------------------------------------
    def load_from_config(self) -> None:
        cfg = self.app.cfg
        self.client_id_var.set(cfg.client_id)
        self.client_secret_var.set(cfg.client_secret)
        self.watch_var.set(str(cfg.watch_folder))
        self.expiry_var.set(str(cfg.share_expiration_days))
        self.monitor_var.set(str(cfg.display_monitor))
        self.message_var.set(cfg.display_message)
        self.background_var.set(cfg.background_image)
        self.folder_id_var.set(cfg.folder_id)
        self.mode_var.set(cfg.destination_mode)
        self._update_destination_label()

    def _browse_background(self) -> None:
        chosen = filedialog.askopenfilename(
            title='Customer display background',
            filetypes=[('Images', '*.jpg *.jpeg *.png'), ('All files', '*.*')],
        )
        if chosen:
            self.background_var.set(chosen)

    def _browse_watch(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self.watch_var.get() or None)
        if chosen:
            self.watch_var.set(chosen)

    def _save_settings(self) -> None:
        cfg = self.app.cfg
        watch = self.watch_var.get().strip()
        if not watch:
            messagebox.showwarning('Settings', 'Choose a watch folder.')
            return
        try:
            expiry = max(0, int(self.expiry_var.get()))
            monitor = max(0, int(self.monitor_var.get()))
        except ValueError:
            messagebox.showwarning('Settings', 'Expiry and monitor must be whole numbers.')
            return
        cfg.data['paths']['watch'] = watch
        cfg.data['upload']['share_expiration_days'] = expiry
        cfg.data['display']['monitor'] = monitor
        cfg.data['display']['message'] = self.message_var.get().strip()
        background = self.background_var.get().strip()
        if background:
            path = cfg.resolve(background)
            if path.suffix.lower() not in ('.jpg', '.jpeg', '.png') or not path.exists():
                messagebox.showwarning(
                    'Settings', 'Background must be an existing JPG or PNG file.')
                return
        cfg.data['display']['background_image'] = background
        cfg.destination_mode = self.mode_var.get()
        cfg.ensure_runtime_dirs()
        cfg.save()
        self.app.apply_settings()
        messagebox.showinfo('Settings', 'Settings saved.')

    # -- tree --------------------------------------------------------------
    def set_logged_in(self, name: str) -> None:
        self.login_status.set(f'Logged in as {name}' if name else 'Logged in')
        self.refresh_tree()

    def set_login_status(self, text: str) -> None:
        self.login_status.set(text)

    def refresh_tree(self) -> None:
        for node in self.tree.get_children(''):
            self.tree.delete(node)
        self.meta.clear()
        self._loaded.clear()
        if not self.app.client.authenticated:
            self.tree.insert('', 'end', iid='logged-out', text='Log in to load folders')
            return
        account = self.tree.insert('', 'end', iid='account', open=True,
                                   text=self.app.account_label())
        self.meta['account'] = {'kind': 'account', 'name': 'account'}
        self._load_children('account')

    def _on_open(self, _event=None) -> None:
        node = self.tree.focus()
        if not node:
            return
        children = self.tree.get_children(node)
        if len(children) == 1 and children[0] == f'dummy:{node}':
            self.tree.delete(children[0])
            self._load_children(node)
        elif not children and node in self._loaded:
            return
        elif not children and node not in self._loaded:
            self._load_children(node)

    def _load_children(self, node: str) -> None:
        info = self.meta.get(node, {})
        kind = info.get('kind')
        self._loaded.add(node)
        if kind == 'account':
            self.app.bridge.submit(
                lambda: self.app.client.workspaces(),
                on_ok=lambda rows: self._insert_workspaces(node, rows),
                on_err=lambda err: self._insert_error(node, err),
            )
        elif kind == 'workspace':
            workspace_id = info['id']
            self.app.bridge.submit(
                lambda: self.app.client.projects(workspace_id),
                on_ok=lambda rows: self._insert_projects(node, rows),
                on_err=lambda err: self._insert_error(node, err),
            )
        elif kind in ('project', 'folder'):
            folder_id = info.get('root_folder_id') or info['id']
            self.app.bridge.submit(
                lambda: self.app.client.child_folders(folder_id),
                on_ok=lambda rows: self._insert_folders(node, rows),
                on_err=lambda err: self._insert_error(node, err),
            )

    def _insert_workspaces(self, parent: str, rows: list[dict]) -> None:
        if not rows:
            self.tree.insert(parent, 'end', text='No workspaces')
            return
        for row in rows:
            iid = f"workspace:{row.get('id')}"
            self.meta[iid] = {'kind': 'workspace', 'id': row.get('id'),
                              'name': row.get('name') or 'Untitled'}
            self.tree.insert(parent, 'end', iid=iid, text=self.meta[iid]['name'], open=False)
            self.tree.insert(iid, 'end', iid=f'dummy:{iid}', text='Loading…')

    def _insert_projects(self, parent: str, rows: list[dict]) -> None:
        if not rows:
            self.tree.insert(parent, 'end', text='No projects')
            return
        for row in rows:
            root = row.get('root_folder_id')
            iid = f"project:{row.get('id')}"
            self.meta[iid] = {
                'kind': 'project', 'id': row.get('id'), 'root_folder_id': root,
                'name': row.get('name') or 'Untitled',
            }
            self.tree.insert(parent, 'end', iid=iid,
                             text=f"{self.meta[iid]['name']} (project root)")
            if root:
                self.tree.insert(iid, 'end', iid=f'dummy:{iid}', text='Loading…')

    def _insert_folders(self, parent: str, rows: list[dict]) -> None:
        if not rows:
            self.tree.insert(parent, 'end', text='No subfolders')
            return
        for row in rows:
            iid = f"folder:{row.get('id')}"
            self.meta[iid] = {'kind': 'folder', 'id': row.get('id'),
                              'name': row.get('name') or 'Untitled'}
            self.tree.insert(parent, 'end', iid=iid, text=self.meta[iid]['name'])
            self.tree.insert(iid, 'end', iid=f'dummy:{iid}', text='Loading…')

    def _insert_error(self, parent: str, message: str) -> None:
        self.tree.insert(parent, 'end', text=f'Could not load: {message[:80]}')

    def _on_select(self, _event=None) -> None:
        node = self.tree.focus()
        info = self.meta.get(node)
        if not info or info.get('kind') not in ('project', 'folder'):
            return
        self.selection_var.set(f"{info.get('name')} — {info.get('id')}")

    def _use_selected(self) -> None:
        node = self.tree.focus()
        info = self.meta.get(node)
        if not info or info.get('kind') not in ('project', 'folder'):
            messagebox.showwarning('Destination', 'Select a project or folder in the tree.')
            return
        if info['kind'] == 'project':
            folder_id = info.get('root_folder_id') or ''
            name = info.get('name') or ''
        else:
            folder_id = info.get('id') or ''
            name = info.get('name') or ''
        if not folder_id:
            messagebox.showwarning('Destination', 'That project has no root folder.')
            return
        self._set_destination(folder_id, name)

    def _use_folder_id(self) -> None:
        folder_id = self.folder_id_var.get().strip()
        if not folder_id:
            messagebox.showwarning('Destination', 'Enter a folder ID.')
            return
        self._set_destination(folder_id, '(manual folder)')

    def _mode_changed(self) -> None:
        self.app.cfg.destination_mode = self.mode_var.get()
        self.app.cfg.save()
        self._update_destination_label()
        self.app.refresh_context()

    def _update_destination_label(self) -> None:
        cfg = self.app.cfg
        if cfg.destination_mode == 'auto':
            self.selection_var.set(
                f'Automatic — folder "{cfg.auto_folder_name}" is chosen when the service starts')
        elif cfg.folder_id:
            self.selection_var.set(f'{cfg.folder_name or "(folder)"} — {cfg.folder_id}')
        else:
            self.selection_var.set('No folder selected')

    def _set_destination(self, folder_id: str, name: str) -> None:
        cfg = self.app.cfg
        cfg.destination_mode = 'manual'
        cfg.folder_id = folder_id
        cfg.folder_name = name
        cfg.project_id = ''
        cfg.save()
        self.mode_var.set('manual')
        self.folder_id_var.set(folder_id)
        self.selection_var.set(f'{name} — {folder_id}')
        self.app.destination_changed()
        messagebox.showinfo('Destination', f'Uploads will go to: {name}')

    # -- login -------------------------------------------------------------
    def _login_clicked(self) -> None:
        self.app.begin_login(self.client_id_var.get().strip(),
                             self.client_secret_var.get().strip())
