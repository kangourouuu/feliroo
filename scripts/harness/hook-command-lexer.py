from __future__ import annotations

import re
import runpy
from dataclasses import dataclass, field
from pathlib import Path

syntax = runpy.run_path(str(Path(__file__).with_name("hook-command-syntax.py")))
read_until, read_quoted = syntax["read_until"], syntax["read_quoted_character"]
read_delimiter, document_body = syntax["read_heredoc_delimiter"], syntax["document_body"]


@dataclass
class Token:
    text: str = ""
    operator: bool = False
    bare: bool = False
    scripts: list[list[Token]] = field(default_factory=list)
    unquoted_expansion: bool = False
    quoted_expansion: bool = False
    quoted: bool = False
    dynamic: bool = False
    glued: bool = False


BLANK = re.compile(r"(?:[ \t\r]|\\\r?\n)+(?:#[^\n]*)?|(?<![^\n;&|()])#[^\n]*")
OPERATOR = re.compile(
    r"\d*(?:&>>?!?|<<<|<<-?|<>|<&|>>!?|>[|!]|>&!?|[<>](?!\())|&&|\|\||\|&|;;&|;;|;&|[;&|()\n]"
)
WORD_END, SINGLE_QUOTED = syntax["WORD_END"], syntax["SINGLE_QUOTED"]
ESCAPED_QUOTED, DOUBLE_QUOTE = syntax["ESCAPED_QUOTED"], syntax["DOUBLE_QUOTE"]
PLAIN, BACKTICKS = syntax["PLAIN"], syntax["BACKTICKS"]
BARE_VAR = re.compile(r"\$(?:[A-Za-z_]\w*|[0-9@*#?$!-])")
ARRAY = re.compile(r"\w+\+?=")


class Lexer:
    def __init__(self, text: str) -> None:
        self.text = text
        self.position = 0
        self.heredocs: list[tuple[Token, bool, bool]] = []

    def take(self, pattern: re.Pattern[str]) -> re.Match[str] | None:
        match = pattern.match(self.text, self.position)
        self.position = match.end() if match else self.position
        return match

    def at_end(self) -> bool:
        return self.position >= len(self.text)

    def take_arithmetic(self) -> str:
        span = syntax["arithmetic_span"](self.text, self.position)
        if span is None:
            return ""
        matched, self.position = span
        return str(matched)

    def read_script(self, nested: bool = False) -> list[Token]:
        tokens: list[Token] = []
        depth, waiting, word_end = 1, len(self.heredocs), -1
        while not self.at_end():
            if self.take(BLANK):
                continue
            self.text = syntax["collapse_operator"](self.text, self.position)
            if self.text.startswith("((", self.position) and self.take_arithmetic():
                continue
            if match := self.take(OPERATOR):
                symbol, token_symbol = syntax["operator_symbol"](match[0].replace("!", ""))
                depth += {"(": 1, ")": -1}.get(symbol, 0)
                if nested and depth == 0:
                    if len(self.heredocs) > waiting:
                        raise ValueError("cannot find the end of a heredoc")
                    return tokens
                tokens.append(Token(token_symbol, operator=True, glued=match.start() == word_end))
                if symbol == "\n":
                    self.read_heredocs(waiting)
                elif symbol in ("<<", "<<-"):
                    tokens.append(self.read_delimiter(symbol == "<<-"))
            else:
                tokens.append(self.read_word())
                word_end = self.position
                if nested and tokens[-1].bare and tokens[-1].text == "case":
                    raise ValueError("cannot read a case inside $(...)")
        if nested or self.heredocs:
            raise ValueError("cannot find the end of a heredoc or of $(...)")
        return tokens

    def read_delimiter(self, strip_tabs: bool) -> Token:
        self.take(BLANK)
        word = Token()
        read_delimiter(self, word)
        word.bare = not word.quoted
        self.heredocs.append((word, not word.quoted, strip_tabs))
        return word

    def read_heredocs(self, start: int = 0) -> None:
        pending = self.heredocs[start:]
        if not pending:
            return
        for word, expands, strip_tabs in pending:
            lines: list[str] = []
            while True:
                if self.at_end():
                    raise ValueError(f"cannot find the end of heredoc {word.text}")
                end = self.text.find("\n", self.position)
                end = len(self.text) if end < 0 else end
                line, self.position = self.text[self.position : end], end + 1
                line = line.lstrip("\t") if strip_tabs else line
                if line == word.text:
                    break
                lines.append(line)
            text = "\n".join(lines)
            if expands:
                word.text = ""
                body = Lexer(text)
                while not body.at_end():
                    read_quoted(body, word, False)
            else:
                word.text = text
        self.position -= 1
        del self.heredocs[start:]

    def read_word(self) -> Token:
        word, start = Token(), self.position
        if self.text[start : start + 2] in ("<(", ">("):
            raise ValueError("cannot read process substitution")
        while not self.at_end() and not WORD_END.match(self.text, self.position):
            self.text = syntax["collapse_dollar"](self.text, self.position)
            if match := self.take(SINGLE_QUOTED):
                word.text += match[1]
                word.quoted = True
            elif match := self.take(ESCAPED_QUOTED):
                word.text += syntax["decode_ansi_c"](match[1])
                word.quoted = True
            elif self.take(DOUBLE_QUOTE):
                word.quoted = True
                read_until(self, '"', word)
            elif not self.read_expansion(word):
                if not (match := self.take(PLAIN)):
                    raise ValueError("No closing quotation")
                if match[0][0] == "\\" and match[1] is not None:
                    word.quoted = True
                elif match[0] == "{":
                    word.dynamic = True
                word.text += (match[1] or "") if match[0][0] == "\\" else match[0]
        word.bare = not word.quoted and not word.scripts
        raw = re.sub(r"\\\r?\n", "", self.text[start : self.position])
        if syntax["array_assignment"](raw):
            raise ValueError("cannot read indexed array assignment")
        if word.bare and ARRAY.fullmatch(word.text) and self.text.startswith("(", self.position):
            self.position += 1
            items = self.read_script(nested=True)
            if any(syntax["array_assignment"](item.text) for item in items):
                raise ValueError("cannot read indexed array assignment")
            for item in items:
                word.scripts += item.scripts
        return word

    def read_expansion(self, word: Token, quoted: bool = False, in_dquote: bool = False) -> bool:
        self.text = syntax["collapse_dollar"](self.text, self.position)
        if self.text.startswith("$((", self.position) and (matched := self.take_arithmetic()):
            word.text += matched
        elif match := self.take(BACKTICKS):
            pattern = r"\\([$`\"\\])" if in_dquote else r"\\([$`\\])"
            word.scripts.append(Lexer(re.sub(pattern, r"\1", match[1])).read_script())
            word.text += "`...`"
        elif self.text.startswith("$(", self.position):
            self.position += 2
            script = self.read_script(nested=True)
            word.scripts.append(script)
            doc, literal_doc = document_body(script)
            word.text += "$(...)" if doc is None else doc
            if doc is not None and literal_doc and quoted:
                return True
        elif self.text.startswith("${", self.position):
            start = len(word.text)
            self.position += 2
            word.text += "${"
            read_until(self, "}", word, in_dquote)
            word.text += "}"
            expression = word.text[start + 2 : -1]
            syntax["check_braced_expansion"](expression)
            word.unquoted_expansion = word.unquoted_expansion or expression == "@"
        elif self.text.startswith("$[", self.position) or self.text[self.position] == "`":
            raise ValueError("cannot read $[...] or an unclosed backtick")
        elif match := self.take(BARE_VAR):
            word.text += match[0]
            word.unquoted_expansion = word.unquoted_expansion or match[0] == "$@"
        else:
            return False
        word.dynamic = True
        word.quoted_expansion = word.quoted_expansion or quoted
        word.unquoted_expansion = word.unquoted_expansion or not quoted
        return True


def tokenize(command: str) -> list[Token]:
    return Lexer(command).read_script()
