"""96-well coordinates; numeric positions count down A–H, then across columns."""
import re
from decimal import Decimal, InvalidOperation


def well96(value):
    if value is None or not str(value).strip() or 'PLEASE SELECT' in str(value).upper():
        return None
    text = str(value).strip().upper()
    match = re.fullmatch(r'([A-H])0*([1-9]|1[0-2])', text)
    if match:
        return match[1] + str(int(match[2]))
    try:
        number = Decimal(text)
    except InvalidOperation:
        number = None
    if number is not None and number.is_finite() and number == number.to_integral_value() and 1 <= number <= 96:
        index = int(number) - 1
        return chr(65 + index % 8) + str(1 + index // 8)
    raise ValueError(f'Invalid 96-well position {value!r}; use A1–H12 or a numeric position from 1 to 96 (1=A1, 2=B1, 9=A2).')
