"""State persistence for TUI."""

import json
import logging
from pathlib import Path
from typing import Any

from platformdirs import user_data_dir

logger = logging.getLogger(__name__)


class TUIStateManager:
    """Manage persistent state for TUI across sessions."""

    def __init__(self):
        """Initialize state manager."""
        # State file location (OS-specific)
        data_dir = Path(user_data_dir("tibber-explorer", appauthor=False))
        data_dir.mkdir(parents=True, exist_ok=True)
        self.state_file = data_dir / "tui_state.json"

        logger.info(f"State file: {self.state_file}")

    def load_state(self) -> dict[str, Any] | None:
        """Load state from file.

        Returns:
            State dictionary or None if file doesn't exist or is invalid
        """
        if not self.state_file.exists():
            logger.info("No state file found, starting fresh")
            return None

        try:
            with open(self.state_file, "r") as f:
                state = json.load(f)

            # Convert lists back to sets
            state["selected_homes"] = set(state.get("selected_homes", []))
            state["selected_devices"] = set(state.get("selected_devices", []))
            state["selected_metrics"] = set(state.get("selected_metrics", []))

            logger.info(
                f"Loaded state: "
                f"{len(state['selected_homes'])} homes, "
                f"{len(state['selected_devices'])} devices, "
                f"{len(state['selected_metrics'])} metrics"
            )

            return state

        except json.JSONDecodeError as e:
            # State file is corrupted - backup and start fresh
            logger.error(f"Corrupted state file: {e}")
            backup_path = self.state_file.with_suffix(".corrupt")
            try:
                self.state_file.rename(backup_path)
                logger.info(f"Backed up corrupted state to {backup_path}")
            except OSError as backup_err:
                logger.warning(f"Could not backup corrupted state: {backup_err}")
            return None

        except PermissionError as e:
            logger.error(f"Permission denied reading state file: {e}")
            return None

        except Exception as e:
            logger.warning(f"Failed to load state file: {e}")
            return None

    def save_state(self, state: dict[str, Any]) -> None:
        """Save state to file atomically.

        Uses write-to-temp-then-rename pattern for crash safety.

        Args:
            state: State dictionary with selections
        """
        try:
            # Convert sets to lists for JSON serialization
            serializable_state = {
                "selected_homes": list(state.get("selected_homes", set())),
                "selected_devices": list(state.get("selected_devices", set())),
                "selected_metrics": list(state.get("selected_metrics", set())),
                "version": 1,  # Schema version for future migrations
            }

            # Atomic write: write to temp file, then rename
            temp_file = self.state_file.with_suffix(".tmp")
            with open(temp_file, "w") as f:
                json.dump(serializable_state, f, indent=2)

            # Atomic rename (on POSIX systems)
            temp_file.replace(self.state_file)

            logger.info("State saved successfully")

        except PermissionError as e:
            logger.error(f"Permission denied writing state file: {e}")
        except OSError as e:
            logger.error(f"Failed to save state file: {e}")

    def clear_state(self) -> None:
        """Clear saved state by deleting the file."""
        try:
            if self.state_file.exists():
                self.state_file.unlink()
                logger.info("State file deleted")
        except Exception as e:
            logger.error(f"Failed to delete state file: {e}")
