"""
==============================================================================
Módulo: Validadores de Senha PCI DSS 4.0 (Common Validators)
Caminho: apps/common/validators.py
==============================================================================
"""

from __future__ import annotations

from django.core.exceptions import ValidationError

PCI_MIN_PASSWORD_LENGTH = 12
PCI_SPECIAL_CHARS = "!@#$%^&*()-_=+[]{}|;:,.<>?/"


class PCIPasswordComplexityValidator:
    """
    Validador de complexidade de senha alinhado ao PCI DSS 4.0:
      - Mínimo de 12 caracteres
      - Ao menos 1 letra maiúscula (A-Z)
      - Ao menos 1 letra minúscula (a-z)
      - Ao menos 1 dígito numérico (0-9)
      - Ao menos 1 caractere especial (!@#$%^&*()-_=+[]{}|;:,.<>?/)
    """

    def __init__(self, min_length: int = PCI_MIN_PASSWORD_LENGTH):
        self.min_length = min_length

    def validate(self, password: str, user=None) -> None:
        errors: list[str] = []

        if len(password) < self.min_length:
            errors.append(
                f"A senha deve conter no mínimo {self.min_length} caracteres (PCI DSS 4.0)."
            )
        if not any(ch.isupper() for ch in password):
            errors.append("A senha deve conter pelo menos 1 letra maiúscula.")
        if not any(ch.islower() for ch in password):
            errors.append("A senha deve conter pelo menos 1 letra minúscula.")
        if not any(ch.isdigit() for ch in password):
            errors.append("A senha deve conter pelo menos 1 dígito numérico.")
        if not any(ch in PCI_SPECIAL_CHARS for ch in password):
            errors.append(
                "A senha deve conter pelo menos 1 caractere especial "
                f"({PCI_SPECIAL_CHARS})."
            )

        if errors:
            raise ValidationError(errors, code="password_pci_complexity")

    def get_help_text(self) -> str:
        return (
            f"Sua senha deve ter no mínimo {self.min_length} caracteres, incluindo "
            "letra maiúscula, minúscula, número e símbolo especial."
        )
