"""Tests for CLI formatting utilities."""

from unittest.mock import patch

from tibber_explorer.cli_formatting import OutputFormatter, console, formatter


class TestOutputFormatter:
    """Test the OutputFormatter class."""

    def test_success_message_has_green_checkmark(self):
        """Test that success messages include green ✓ prefix."""
        output_formatter = OutputFormatter()
        with patch.object(console, "print") as mock_print:
            output_formatter.success("Operation completed")
            mock_print.assert_called_once()
            call_args = str(mock_print.call_args)
            assert "✓" in call_args
            assert "green" in call_args.lower()

    def test_success_message_with_details(self):
        """Test success messages with optional details."""
        output_formatter = OutputFormatter()
        with patch.object(console, "print") as mock_print:
            output_formatter.success("Task done", details="Extra info")
            assert mock_print.call_count == 2

    def test_error_message_has_red_cross(self):
        """Test that error messages include red ✗ prefix."""
        output_formatter = OutputFormatter()
        with patch.object(console, "print") as mock_print:
            output_formatter.error("Something failed")
            mock_print.assert_called_once()
            call_args = str(mock_print.call_args)
            assert "✗" in call_args
            assert "red" in call_args.lower()

    def test_error_message_with_hint(self):
        """Test error messages with optional hint."""
        output_formatter = OutputFormatter()
        with patch.object(console, "print") as mock_print:
            output_formatter.error("Task failed", hint="Try running with --verbose")
            assert mock_print.call_count == 2

    def test_warning_message_has_yellow_symbol(self):
        """Test that warning messages include yellow ⚠ prefix."""
        output_formatter = OutputFormatter()
        with patch.object(console, "print") as mock_print:
            output_formatter.warning("This is a warning")
            mock_print.assert_called_once()
            call_args = str(mock_print.call_args)
            assert "⚠" in call_args
            assert "yellow" in call_args.lower()

    def test_warning_message_with_action(self):
        """Test warning messages with optional action."""
        output_formatter = OutputFormatter()
        with patch.object(console, "print") as mock_print:
            output_formatter.warning("Token expired", action="Run 'auth login' to re-authenticate")
            assert mock_print.call_count == 2

    def test_info_message(self):
        """Test info messages."""
        output_formatter = OutputFormatter()
        with patch.object(console, "print") as mock_print:
            output_formatter.info("Informational message")
            mock_print.assert_called_once()
            call_args = str(mock_print.call_args)
            assert "ℹ" in call_args or "dim" in call_args.lower()

    def test_file_info_shows_absolute_path(self, tmp_path):
        """Test that file_info shows absolute path."""
        output_formatter = OutputFormatter()
        test_file = tmp_path / "test.csv"
        test_file.write_text("test data")

        with patch.object(console, "print") as mock_print:
            output_formatter.file_info(test_file)
            call_args = str(mock_print.call_args)
            # Should contain absolute path
            assert str(test_file.resolve()) in call_args

    def test_file_info_with_size(self, tmp_path):
        """Test file_info displays file size."""
        output_formatter = OutputFormatter()
        test_file = tmp_path / "test.csv"
        test_file.write_text("test data")

        with patch.object(console, "print") as mock_print:
            output_formatter.file_info(test_file, size=1024)
            call_args = str(mock_print.call_args)
            # Should contain size information
            assert "1024" in call_args or "1.0" in call_args or "KB" in call_args.upper()

    def test_file_info_with_records(self, tmp_path):
        """Test file_info displays record count."""
        output_formatter = OutputFormatter()
        test_file = tmp_path / "test.csv"
        test_file.write_text("test data")

        with patch.object(console, "print") as mock_print:
            output_formatter.file_info(test_file, records=150)
            call_args = str(mock_print.call_args)
            # Should contain record count
            assert "150" in call_args

    def test_format_id_truncates_long_ids(self):
        """Test format_id truncates long IDs by default."""
        output_formatter = OutputFormatter()
        long_id = "aHl1bmRhaSB2ZWhpY2xlOjQ5Zjk2MjU" + "x" * 50

        result = output_formatter.format_id(long_id, truncate=True)

        assert len(result) < len(long_id)
        assert "…" in result or "..." in result

    def test_format_id_no_truncate_shows_full_id(self):
        """Test format_id with truncate=False shows full ID."""
        output_formatter = OutputFormatter()
        long_id = "aHl1bmRhaSB2ZWhpY2xlOjQ5Zjk2MjU" + "x" * 50

        result = output_formatter.format_id(long_id, truncate=False)

        assert result == long_id or long_id in result

    def test_format_id_with_short_id(self):
        """Test format_id with short ID doesn't truncate."""
        output_formatter = OutputFormatter()
        short_id = "abc123"

        result = output_formatter.format_id(short_id, truncate=True)

        # Short IDs shouldn't be truncated even with truncate=True
        assert short_id in result


class TestGlobalFormatter:
    """Test the global formatter instance."""

    def test_global_formatter_exists(self):
        """Test that a global formatter instance is available."""
        assert formatter is not None
        assert isinstance(formatter, OutputFormatter)

    def test_global_formatter_is_reusable(self):
        """Test that the global formatter can be imported and used."""
        from tibber_explorer.cli_formatting import formatter as imported_formatter

        with patch.object(console, "print") as mock_print:
            imported_formatter.success("Test")
            mock_print.assert_called_once()
