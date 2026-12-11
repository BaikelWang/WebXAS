"""Check the effective FEFF8 optical potential against the associated input deck."""
import math
import re

from .projects import ProjectError


FLOAT = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[EeDd][-+]?\d+)?"

# FEFF8L sthead() writes the exchange family label next to Gam_ch.
# The label does not encode the optional broadened-plasmon variant.
EXCHANGE_FAMILIES = {
    "h-l exch": 0,
    "d-h exch": 1,
    "gd state": 2,
    "dh - hl": 3,
    "dh + hl": 4,
    "val=s+d": 5,
    "sigmd(r)": 6,
    "sigmd=c": 7,
}


def _number(token):
    value = float(token.lower().replace("d", "e"))
    if not math.isfinite(value):
        raise ValueError("nonfinite potential shift")
    return value


def feff8_optical_potential(path_text, input_text):
    """Read numerical output provenance without replacing any FEFF parameters."""
    header = path_text.splitlines()[:20]
    if not re.search(r"\bfeff\s*8", header[0] if header else "", re.IGNORECASE):
        return None
    exchange_line = next((line for line in header if re.search(r"\bGam_ch\s*=", line)), None)
    if not exchange_line:
        return None

    def header_value(name):
        match = re.search(rf"\b{name}\s*=\s*({FLOAT})", exchange_line, re.IGNORECASE)
        # FEFF8 omits the real or imaginary shift from this header when zero.
        return _number(match[1]) if match else 0.0

    actual = {"Vr_eV":header_value("Vr"),"Vi_eV":header_value("Vi")}
    header_model = re.search(rf"\bGam_ch\s*=\s*{FLOAT}\s+(.*)", exchange_line)
    family = None
    if header_model:
        label = re.split(r"\s+(?:Vi|Vr)\s*=", header_model[1], maxsplit=1, flags=re.IGNORECASE)[0]
        family = EXCHANGE_FAMILIES.get(" ".join(label.lower().split()))

    provenance = {"effective_exchange_family": family} if family is not None else {}
    if input_text is None:
        return {"effective":actual,"verification":"path_header_only",**provenance}
    cards = [line.split() for line in input_text.splitlines() if line.strip()]
    exchanges = [card for card in cards if card[0].upper() in {"EXCH","EXCHANGE"}]
    if len(exchanges)>1 or any(card[0].upper() in {"CORR","CORRECTIONS"} for card in cards):
        return {"effective":actual,"verification":"multiple_or_composite_cards",**provenance}
    if not exchanges:
        return {"effective":actual,"verification":"path_header_only_no_exchange_card",**provenance}
    args = exchanges[0][1:4]
    try:
        expected = {"Vr_eV": _number(args[1]) if len(args)>1 else 0.0,
                    "Vi_eV": _number(args[2]) if len(args)>2 else 0.0}
    except ValueError as exc:
        raise ProjectError("feff_exchange_syntax", "FEFF8 的 EXCHANGE 位移参数需要是有限数值。") from exc
    for key in expected:
        if not math.isclose(expected[key],actual[key],rel_tol=5e-4,abs_tol=5e-6):
            raise ProjectError(
                "feff_exchange_mismatch",
                f"FEFF8 路径头中的 {key}={actual[key]:g} 与输入声明的 {expected[key]:g} eV 不一致。请核对 EXCHANGE 卡和实际生成记录。",
            )
    if family is not None and args and re.fullmatch(r"\+?[0-9]+", args[0]):
        declared_index = int(args[0])
        if declared_index % 10 != family:
            raise ProjectError(
                "feff_exchange_model_mismatch",
                f"FEFF8 路径头的交换势族为 {family}，与 EXCHANGE {declared_index} 不一致。请核对输入和生成路径。",
            )
        provenance.update(declared_exchange_index=declared_index, exchange_family_verified=True)
    return {"declared":expected,"effective":actual,"verification":"input_output_match",**provenance}
