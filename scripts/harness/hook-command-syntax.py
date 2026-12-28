import re
from typing import Any

ARITHMETIC_LITERAL = re.compile(r"[0-9 \t\n+\-*/%<>!=&|^~?:(),]+")
WORD_END = re.compile(r"[ \t\r\n;&|()<>]")
SINGLE_QUOTED = re.compile(r"'([^']*)'")
ESCAPED_QUOTED = re.compile(r"\$'((?:\\.|[^'\\])*)'", re.DOTALL)
DOUBLE_QUOTE = re.compile(r'\$?"')
PLAIN = re.compile(r"\\\r?\n|\\(.)|[^'\"\\]")
QUOTED_CHARACTER = re.compile(r"\\\r?\n|\\([$`\"\\])|[\s\S]")
HEREDOC_CHARACTER = re.compile(r"\\\r?\n|\\([$`\\])|[\s\S]")
BRACED_CHARACTER = re.compile(r"\\\r?\n|\\(.)|[\s\S]")
BACKTICKS = re.compile(r"`((?:\\.|[^`\\])*)`", re.DOTALL)
ANSI_C_SIMPLE = dict(zip("abefnrtvE\\'\"?", "\a\b\x1b\f\n\r\t\v\x1b\\'\"?", strict=True))
ANSI_C_ESCAPE = re.compile(
    r"\\(?:([abefnrtvE\\'\"?])|([0-7]{1,3})|x([0-9a-fA-F]{1,2})"
    r"|u([0-9a-fA-F]{1,4})|U([0-9a-fA-F]{1,8})|c([\s\S]))"
)


def decode_ansi_c(text: str) -> str:
    def replace(match: re.Match[str]) -> str:
        simple, octal, hex2, hex4, hex8, ctrl = match.groups()
        if simple is not None:
            return ANSI_C_SIMPLE[simple]
        if octal is not None:
            return chr(int(octal, 8) & 0xFF)
        if ctrl is not None:
            return chr(ord(ctrl.upper()) ^ 0x40)
        return chr(int(hex2 or hex4 or hex8, 16))

    return ANSI_C_ESCAPE.sub(replace, text).partition("\x00")[0]


def strip_continuations(text: str, start: int) -> str:
    end = start
    while text.startswith("\\\n", end) or text.startswith("\\\r\n", end):
        end += 3 if text[end + 1] == "\r" else 2
    return text[:start] + text[end:] if end > start else text


def collapse_operator(text: str, position: int) -> str:
    cursor = position
    while cursor < len(text) and text[cursor].isdigit():
        cursor += 1
        text = strip_continuations(text, cursor)
    if cursor < len(text) and (
        text[cursor] in "<>" or (cursor == position and text[cursor] in "(&|;")
    ):
        text = strip_continuations(text, cursor + 1)
        if text[cursor + 1 : cursor + 2] in "<>&|;":
            text = strip_continuations(text, cursor + 2)
    return text


def collapse_dollar(text: str, position: int) -> str:
    if text.startswith("$", position):
        text = strip_continuations(text, position + 1)
        if text.startswith("$(", position):
            text = strip_continuations(text, position + 2)
    return text


def operator_symbol(raw_symbol: str) -> tuple[str, str]:
    symbol = raw_symbol.lstrip("0123456789")
    fd_prefix = raw_symbol[: len(raw_symbol) - len(symbol)]
    if symbol in ("<<", "<<-", "<<<", "<", "<&") and fd_prefix.lstrip("0"):
        return symbol, raw_symbol
    return symbol, symbol


def check_braced_expansion(expression: str) -> None:
    if re.match(r"^[A-Za-z_]\w*:?=", expression):
        raise ValueError("cannot read override variable expansion")
    if expression.startswith("!"):
        raise ValueError("cannot read indirect expansion")
    if "[" in expression or re.match(r"!?(?:\w+|[@*?$!#-]):(?![-=+?])", expression):
        raise ValueError("cannot read array subscript or substring expansion")


def array_assignment(text: str) -> bool:
    if match := re.match(r"(?:[A-Za-z_]\w*)?\[", text):
        depth, end = 0, match.end() - 1
        while end < len(text):
            depth += (text[end] == "[") - (text[end] == "]")
            end += 1
            if depth == 0:
                return text[end : end + 2] == "+=" or text[end : end + 1] == "="
    return False


def arithmetic_span(text: str, position: int) -> tuple[str, int] | None:
    prefix = next((mark for mark in ("$((", "((") if text.startswith(mark, position)), "")
    if not prefix:
        return None
    start, index, depth = position, position + len(prefix), 2
    while index < len(text) and depth:
        depth += (text[index] == "(") - (text[index] == ")")
        index += 1
    if depth:
        raise ValueError("cannot read variable expansion")
    expression = text[start + len(prefix) : index - 2]
    if not ARITHMETIC_LITERAL.fullmatch(expression):
        raise ValueError(f"cannot read variable expansion in {text[start:index]}")
    return text[start:index], index


def document_body(script: list[Any]) -> tuple[str | None, bool]:
    items = [token for token in script if not token.operator or token.text != "\n"]
    is_cat = len(items) == 3 and not items[0].operator and items[0].text == "cat"
    if is_cat and items[1].operator and items[1].text in ("<<", "<<-") and not items[2].operator:
        return str(items[2].text).rstrip("\n"), bool(items[2].quoted)
    return None, False


def read_until(lexer: Any, closer: str, word: Any, in_dquote: bool = True) -> None:
    pattern = BRACED_CHARACTER if closer == "}" else QUOTED_CHARACTER
    while not lexer.text.startswith(closer, lexer.position):
        if lexer.at_end():
            raise ValueError("No closing quotation")
        if closer == "}" and lexer.text[lexer.position] == "'":
            next_sq = lexer.text.find("'", lexer.position + 1)
            if not in_dquote or (
                next_sq >= 0 and any(ch in lexer.text[lexer.position + 1 : next_sq] for ch in '}"')
            ):
                raise ValueError("No closing quotation")
        if closer == "}" and lexer.take(DOUBLE_QUOTE):
            read_until(lexer, '"', word, True)
        else:
            read_quoted_character(lexer, word, in_dquote, pattern)
    lexer.position += 1


def read_quoted_character(
    lexer: Any, word: Any, in_dquote: bool = True, pattern: re.Pattern[str] | None = None
) -> None:
    char_re = pattern or (QUOTED_CHARACTER if in_dquote else HEREDOC_CHARACTER)
    if lexer.read_expansion(word, quoted=True, in_dquote=in_dquote):
        return
    if match := lexer.take(char_re):
        word.text += (match[1] or "") if match[0] in ("\\\n", "\\\r\n") or match[1] else match[0]


def read_heredoc_delimiter(lexer: Any, word: Any) -> None:
    while not lexer.at_end() and not WORD_END.match(lexer.text, lexer.position):
        lexer.text = collapse_dollar(lexer.text, lexer.position)
        if match := lexer.take(SINGLE_QUOTED):
            word.text += match[1]
            word.quoted = True
        elif match := lexer.take(ESCAPED_QUOTED):
            if "\\" in match[1]:
                raise ValueError("cannot read heredoc delimiter")
            word.text += match[1]
            word.quoted = True
        elif lexer.take(DOUBLE_QUOTE):
            word.quoted = True
            while not lexer.text.startswith('"', lexer.position):
                if lexer.at_end():
                    raise ValueError("No closing quotation")
                if match := lexer.take(QUOTED_CHARACTER):
                    drop = match[0] in ("\\\n", "\\\r\n") or match[1]
                    word.text += (match[1] or "") if drop else match[0]
            lexer.position += 1
        elif lexer.text.startswith("$(", lexer.position):
            start, index, depth = lexer.position, lexer.position + 2, 1
            while index < len(lexer.text) and depth:
                if lexer.text[index] in ("'", '"', "\\", "`"):
                    raise ValueError("cannot read heredoc delimiter")
                depth += (lexer.text[index] == "(") - (lexer.text[index] == ")")
                index += 1
            if depth:
                raise ValueError("cannot read heredoc delimiter")
            word.text += lexer.text[start:index]
            lexer.position = index
        elif match := lexer.take(BACKTICKS):
            if any(ch in match[1] for ch in ("'", '"', "\\")):
                raise ValueError("cannot read heredoc delimiter")
            word.text += match[0]
        elif lexer.text.startswith("${", lexer.position):
            end = lexer.text.find("}", lexer.position + 2)
            body = lexer.text[lexer.position + 2 : end]
            if end < 0 or any(ch in body for ch in ("'", '"', "\\", "{")):
                raise ValueError("cannot read heredoc delimiter")
            word.text += lexer.text[lexer.position : end + 1]
            lexer.position = end + 1
        else:
            if not (match := lexer.take(PLAIN)):
                raise ValueError("No closing quotation")
            if match[0][0] == "\\" and match[1] is not None:
                word.quoted = True
            word.text += (match[1] or "") if match[0][0] == "\\" else match[0]
