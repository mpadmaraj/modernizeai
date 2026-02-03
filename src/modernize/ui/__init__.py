"""UI module for terminal interface."""

from modernize.ui.console import (
    console,
    print_banner,
    print_error,
    print_info,
    print_success,
    print_warning,
)
from modernize.ui.tui import ModernizationTUI

__all__ = [
    "console",
    "print_banner",
    "print_error",
    "print_success",
    "print_warning",
    "print_info",
    "ModernizationTUI",
]
