"""CLI formatting utilities for consistent output."""

from pathlib import Path

from rich.console import Console

# Shared console instance
console = Console()


class OutputFormatter:
    """Format CLI output with consistent styling and icons."""

    def success(self, message: str, details: str | None = None) -> None:
        """Display a success message with green ✓.

        Args:
            message: The success message
            details: Optional additional details to display
        """
        console.print(f"[green]✓ {message}[/green]")
        if details:
            console.print(f"[dim]{details}[/dim]")

    def error(self, message: str, hint: str | None = None) -> None:
        """Display an error message with red ✗.

        Args:
            message: The error message
            hint: Optional hint for resolving the error
        """
        console.print(f"[red]✗ {message}[/red]")
        if hint:
            console.print(f"[yellow]Hint: {hint}[/yellow]")

    def warning(self, message: str, action: str | None = None) -> None:
        """Display a warning message with yellow ⚠.

        Args:
            message: The warning message
            action: Optional action the user should take
        """
        console.print(f"[yellow]⚠ {message}[/yellow]")
        if action:
            console.print(f"[yellow]{action}[/yellow]")

    def info(self, message: str) -> None:
        """Display an informational message.

        Args:
            message: The info message
        """
        console.print(f"[dim]ℹ {message}[/dim]")

    def file_info(
        self,
        path: Path | str,
        size: int | None = None,
        records: int | None = None,
    ) -> None:
        """Display file information with absolute path and metadata.

        Args:
            path: File path (will be resolved to absolute)
            size: Optional file size in bytes
            records: Optional number of records in file
        """
        file_path = Path(path).resolve()

        parts = [f"File: [cyan]{file_path}[/cyan]"]

        if size is not None:
            # Format size in human-readable format
            if size < 1024:
                size_str = f"{size} B"
            elif size < 1024 * 1024:
                size_str = f"{size / 1024:.1f} KB"
            else:
                size_str = f"{size / (1024 * 1024):.1f} MB"
            parts.append(f"Size: [green]{size_str}[/green]")

        if records is not None:
            parts.append(f"Records: [green]{records:,}[/green]")

        console.print("  ".join(parts))

    def format_id(self, id_str: str, truncate: bool = True) -> str:
        """Format an ID for display, optionally truncating long IDs.

        Args:
            id_str: The ID string to format
            truncate: Whether to truncate long IDs (default: True)

        Returns:
            Formatted ID string
        """
        # Don't truncate short IDs
        if len(id_str) <= 16:
            return id_str

        if truncate:
            # Truncate to first 16 chars + ellipsis
            return f"{id_str[:16]}…"
        else:
            return id_str


# Global formatter instance for easy import and use
formatter = OutputFormatter()
