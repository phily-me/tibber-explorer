"""Entry point for running tibber_explorer as a module."""

import sys


def main() -> None:
    """Main entry point."""
    print("Tibber Explorer v0.1.0")
    print("Error: Configuration not loaded. Please set up OAuth credentials first.")
    print("See README.md for setup instructions.")
    sys.exit(1)


if __name__ == "__main__":
    main()
