""" An improved version of the one written during the lightning talk. Adding e.g. command palette support for opening files.
Mainly an example used to show how it can be further extended with header, footer and opening files through the command palette.
"""

import asyncio
from argparse import ArgumentParser
from functools import partial
from pathlib import Path
from typing import Iterable, cast
from textual import screen
import tree_sitter_haskell
from tree_sitter import Language
from textual.app import App, SystemCommand
from textual.widgets import TextArea, Log, Header, Footer
from textual.containers import Horizontal
from textual.command import Provider, Hit
from textual.binding import Binding

HASKELL_LANGUAGE = Language(tree_sitter_haskell.language())
HASKELL_HIGHLIGHTS = """
(comment) @comment
(string) @string
(char) @string.special.symbol
(integer) @number
(float) @number.float
(constructor) @constructor
(variable) @variable
(type) @type
[
  "where" "let" "in" "do" "of" "case" "if" "then" "else"
  "module" "import" "qualified" "as" "hiding"
  "data" "newtype" "type" "class" "instance" "deriving"
] @keyword
"""

class Commands(Provider):
    def read_files(self, query="!(.*)"):
        res = []
        folders = [self.app.folder]
        while folders:
            folder = folders.pop()
            for p in folder.iterdir():
                if p.name.startswith("."):
                    continue
                if p.is_dir():
                    folders.append(p)
                else:
                    res.append(p)
        return res

    async def search(self, query):
        matcher = self.matcher(query)
        for path in self.read_files():
            command = f"open {path}"
            score = matcher.match(command)
            if score > 0:
                yield Hit(
                    score,
                    matcher.highlight(command),
                    partial(self.app.edit_file, path),
                    help="Open file in editor",
                )


class Editor(App):
    TITLE = "QuickTidal"

    CSS = """
    Log {
        dock: bottom;
        height: 25%;
    }
    """

    # COMMANDS = {Commands}

    BINDINGS = [
        Binding("ctrl+s", "save_file", "save current file"),
        Binding("ctrl+q", "quit", description="quit"),
        Binding("ctrl+p", "command_palette", description="open command palette"),
        Binding("shift+enter", "send_to_ghci", "send selection to GHCi"),
    ]

    def __init__(self, file=None):
        super().__init__()
        self.folder = "."
        self.file = file
        self.ghci = None

    def compose(self):
        #yield Header()
        yield Horizontal(
            Log(id="log"),
            TextArea("", read_only=True, id="editor"),
        )
        #yield Footer()

    async def on_ready(self):
        if self.file is not None:
            self.call_after_refresh(self.edit_file, self.file)
        await self._start_ghci()

    async def _start_ghci(self):
        log = self.query_one("#log", Log)
        try:
            self.ghci = await asyncio.create_subprocess_exec(
                "ghci",
                "-ghci-script",
                "exampleBoot.hs",
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            log.write_line("GHCi started")
            self.run_worker(self._read_ghci_output())
        except FileNotFoundError:
            log.write_line("Error: ghci not found in PATH")

    async def _read_ghci_output(self):
        log = self.query_one("#log", Log)
        while self.ghci and self.ghci.stdout:
            line = await self.ghci.stdout.readline()
            if not line:
                break
            log.write_line(line.decode(errors="replace").rstrip())
        log.write_line("GHCi process ended")

    def _on_directory_tree_file_selected(self, event):
        self.edit_file(event.path)

    def edit_file(self, path):
        if not path.is_file():
            return

        self.file = path
        text_editor = cast(TextArea, self.query_one("#editor"))
        text_editor.register_language("haskell", HASKELL_LANGUAGE, HASKELL_HIGHLIGHTS)
        text_editor.text = self.file.read_text()
        text_editor.language = "haskell"
        text_editor.read_only = False
        text_editor.focus()

    async def action_quit(self):
        if self.ghci and self.ghci.returncode is None:
            self.ghci.terminate()
        await super().action_quit()

    async def action_send_to_ghci(self):
        if self.ghci is None or self.ghci.returncode is not None:
            return
        editor = cast(TextArea, self.query_one("#editor"))
        selected = editor.selected_text
        if not selected:
            return
        log = self.query_one("#log", Log)
        log.write_line(f">> {selected}")
        self.ghci.stdin.write((selected + "\n").encode())
        await self.ghci.stdin.drain()

    def action_save_file(self):
        if self.file is None:
            return
        editor = self.query_one("#editor")
        self.file.write_text(editor.text)


if __name__ == "__main__":
    parser = ArgumentParser("QuickTidal")
    parser.add_argument("file", type=Path, nargs="?", help="File to open")

    args = parser.parse_args()
    file: Path = args.file

    assert file.exists()

    app = Editor(file)
    app.run()