"""Prompt templates for twocol-cc."""

from pathlib import Path

TEMPLATE_DIR = Path.home() / ".twocol-templates"

TEMPLATE_COMMANDS = {"/template": "Save/use prompt templates"}


def handle_template_command(arg: str, console, state: dict) -> str | bool:
    """Handle /template subcommands.

    Returns:
        str  — template text (for ``/template <name>``)
        True — command handled successfully
        False — unknown subcommand or error
    """
    parts = arg.strip().split(maxsplit=2)

    if not parts:
        console.print("[yellow]Usage: /template save|list|delete <name> [text][/yellow]")
        return False

    subcommand = parts[0].lower()

    # --- save -----------------------------------------------------------
    if subcommand == "save":
        if len(parts) < 3:
            console.print("[yellow]Usage: /template save <name> <text>[/yellow]")
            return False
        name = parts[1]
        text = parts[2]
        TEMPLATE_DIR.mkdir(parents=True, exist_ok=True)
        path = TEMPLATE_DIR / f"{name}.txt"
        path.write_text(text, encoding="utf-8")
        console.print(f"[green]Template '{name}' saved.[/green]")
        return True

    # --- list -----------------------------------------------------------
    if subcommand == "list":
        if not TEMPLATE_DIR.exists():
            console.print("[dim]No templates saved yet.[/dim]")
            return True
        files = sorted(TEMPLATE_DIR.glob("*.txt"))
        if not files:
            console.print("[dim]No templates saved yet.[/dim]")
            return True
        console.print("[bold]Saved templates:[/bold]")
        for f in files:
            console.print(f"  • {f.stem}")
        return True

    # --- delete ---------------------------------------------------------
    if subcommand == "delete":
        if len(parts) < 2:
            console.print("[yellow]Usage: /template delete <name>[/yellow]")
            return False
        name = parts[1]
        path = TEMPLATE_DIR / f"{name}.txt"
        if not path.exists():
            console.print(f"[red]Template '{name}' not found.[/red]")
            return False
        path.unlink()
        console.print(f"[green]Template '{name}' deleted.[/green]")
        return True

    # --- use (implicit: /template <name>) -------------------------------
    name = subcommand
    path = TEMPLATE_DIR / f"{name}.txt"
    if not path.exists():
        console.print(f"[red]Template '{name}' not found.[/red]")
        return False
    return path.read_text(encoding="utf-8")
