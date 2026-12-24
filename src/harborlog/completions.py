"""Shell completion scripts generated from the argument parser.

The parser is the single source of truth for commands, actions, flags,
and choices, so the scripts are derived from it by introspection
instead of being maintained by hand: a new leaf command appears in
every shell's completions the moment it is added to a ``cli_*``
module, and a renamed flag cannot linger in a stale script.

Generation needs no database, so ``harborlog completions bash`` works
before ``init`` and never creates or migrates anything.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field

SHELLS = ("bash", "zsh", "fish")


@dataclass(frozen=True)
class Option:
    """One flag on a command node."""

    flags: tuple[str, ...]
    takes_value: bool
    choices: tuple[str, ...]
    help_text: str


@dataclass
class Node:
    """One parser node: a command, an action, or the root."""

    path: tuple[str, ...]
    help_text: str = ""
    children: dict[str, Node] = field(default_factory=dict)
    options: list[Option] = field(default_factory=list)
    positional_choices: tuple[str, ...] = ()


def _choices(action: argparse.Action) -> tuple[str, ...]:
    if action.choices is None:
        return ()
    return tuple(str(choice) for choice in action.choices)


def _walk(parser: argparse.ArgumentParser, path: tuple[str, ...], help_text: str) -> Node:
    node = Node(path=path, help_text=help_text)
    positional: list[str] = []
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            child_help = {choice.dest: (choice.help or "") for choice in action._choices_actions}
            for name, sub in action.choices.items():
                node.children[name] = _walk(sub, (*path, name), child_help.get(name, ""))
        elif action.option_strings:
            node.options.append(
                Option(
                    flags=tuple(action.option_strings),
                    takes_value=action.nargs != 0,
                    choices=_choices(action),
                    help_text=action.help or "",
                )
            )
        else:
            positional.extend(_choices(action))
    node.positional_choices = tuple(positional)
    return node


def _flatten(node: Node) -> list[Node]:
    nodes = [node]
    for child in node.children.values():
        nodes.extend(_flatten(child))
    return nodes


def _table(nodes: list[Node]) -> str:
    """One pipe-separated row per node, shared by the bash/zsh scripts.

    Fields: path (empty for the root), child names, flags, flags that
    take a value, ``flag=choice,choice`` pairs, positional choices.
    Command and flag names never contain spaces or pipes, so the
    encoding needs no escaping.
    """
    rows = []
    for node in nodes:
        flags = [flag for option in node.options for flag in option.flags]
        value_flags = [
            flag for option in node.options if option.takes_value for flag in option.flags
        ]
        flag_choices = [
            f"{flag}={','.join(option.choices)}"
            for option in node.options
            if option.choices
            for flag in option.flags
        ]
        rows.append(
            "|".join(
                [
                    " ".join(node.path),
                    " ".join(node.children),
                    " ".join(flags),
                    " ".join(value_flags),
                    " ".join(flag_choices),
                    " ".join(node.positional_choices),
                ]
            )
        )
    return "\n".join(rows)


_BASH = """\
# Bash completion for harborlog, generated from its argument parser.
# Install: harborlog completions bash > ~/.local/share/bash-completion/completions/harborlog
_harborlog() {
    local cur prev path children flags value_flags flag_choices choices
    local word row i skip_next=0
    cur="${COMP_WORDS[COMP_CWORD]}"
    prev=""
    if (( COMP_CWORD > 0 )); then
        prev="${COMP_WORDS[COMP_CWORD-1]}"
    fi
    local -a table=(
__TABLE__
    )
    # Resolve the command path from the words already typed, skipping
    # flags and the values of flags that take one.
    path=""
    for (( i=1; i<COMP_CWORD; i++ )); do
        word="${COMP_WORDS[i]}"
        if (( skip_next )); then
            skip_next=0
            continue
        fi
        for row in "${table[@]}"; do
            if [[ "${row%%|*}" == "$path" ]]; then
                children="$(printf '%s' "$row" | cut -d'|' -f2)"
                value_flags="$(printf '%s' "$row" | cut -d'|' -f4)"
                break
            fi
        done
        case " $value_flags " in
            *" $word "*) skip_next=1; continue ;;
        esac
        case " $children " in
            *" $word "*)
                if [[ -n "$path" ]]; then path="$path $word"; else path="$word"; fi
                ;;
        esac
    done
    children=""; flags=""; value_flags=""; flag_choices=""; choices=""
    for row in "${table[@]}"; do
        if [[ "${row%%|*}" == "$path" ]]; then
            children="$(printf '%s' "$row" | cut -d'|' -f2)"
            flags="$(printf '%s' "$row" | cut -d'|' -f3)"
            value_flags="$(printf '%s' "$row" | cut -d'|' -f4)"
            flag_choices="$(printf '%s' "$row" | cut -d'|' -f5)"
            choices="$(printf '%s' "$row" | cut -d'|' -f6)"
            break
        fi
    done
    # A flag that takes a value completes its choices, or files.
    case " $value_flags " in
        *" $prev "*)
            local pair
            for pair in $flag_choices; do
                if [[ "${pair%%=*}" == "$prev" ]]; then
                    local values="${pair#*=}"
                    COMPREPLY=( $(compgen -W "${values//,/ }" -- "$cur") )
                    return
                fi
            done
            COMPREPLY=( $(compgen -f -- "$cur") )
            return
            ;;
    esac
    if [[ "$cur" == -* ]]; then
        COMPREPLY=( $(compgen -W "$flags" -- "$cur") )
    else
        COMPREPLY=( $(compgen -W "$children $choices" -- "$cur") )
    fi
}
complete -F _harborlog harborlog
"""

_ZSH = """\
#compdef harborlog
# Zsh completion for harborlog, generated from its argument parser.
# Install: harborlog completions zsh > "${fpath[1]}/_harborlog"
_harborlog() {
    local -a table candidates
    local path="" word row children flags value_flags flag_choices choices
    local i skip_next=0
    table=(
__TABLE__
    )
    # Resolve the command path from the words already typed, skipping
    # flags and the values of flags that take one.
    for (( i=2; i<CURRENT; i++ )); do
        word="${words[i]}"
        if (( skip_next )); then
            skip_next=0
            continue
        fi
        children=""; value_flags=""
        for row in "${table[@]}"; do
            if [[ "${row%%|*}" == "$path" ]]; then
                children="${${(s:|:)row}[2]}"
                value_flags="${${(s:|:)row}[4]}"
                break
            fi
        done
        case " $value_flags " in
            *" $word "*) skip_next=1; continue ;;
        esac
        case " $children " in
            *" $word "*)
                if [[ -n "$path" ]]; then path="$path $word"; else path="$word"; fi
                ;;
        esac
    done
    children=""; flags=""; value_flags=""; flag_choices=""; choices=""
    for row in "${table[@]}"; do
        if [[ "${row%%|*}" == "$path" ]]; then
            children="${${(s:|:)row}[2]}"
            flags="${${(s:|:)row}[3]}"
            value_flags="${${(s:|:)row}[4]}"
            flag_choices="${${(s:|:)row}[5]}"
            choices="${${(s:|:)row}[6]}"
            break
        fi
    done
    # A flag that takes a value completes its choices, or files.
    case " $value_flags " in
        *" ${words[CURRENT-1]} "*)
            local pair
            for pair in ${(s: :)flag_choices}; do
                if [[ "${pair%%=*}" == "${words[CURRENT-1]}" ]]; then
                    candidates=(${(s:,:)pair#*=})
                    compadd -- "${candidates[@]}"
                    return
                fi
            done
            _files
            return
            ;;
    esac
    if [[ "${words[CURRENT]}" == -* ]]; then
        candidates=(${(s: :)flags})
    else
        candidates=(${(s: :)children} ${(s: :)choices})
    fi
    compadd -- "${candidates[@]}"
}
_harborlog "$@"
"""


def _quoted_rows(table: str) -> str:
    return "\n".join(f"        '{row}'" for row in table.splitlines())


def _fish_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("'", "\\'").replace("\n", " ")


def _fish(nodes: list[Node]) -> str:
    lines = [
        "# Fish completion for harborlog, generated from its argument parser.",
        "# Install: harborlog completions fish > ~/.config/fish/completions/harborlog.fish",
        "complete -c harborlog -f",
    ]
    for node in nodes:
        if not node.path:
            condition = "__fish_use_subcommand"
        elif len(node.path) == 1:
            condition = f"__fish_seen_subcommand_from {node.path[0]}"
        else:
            condition = (
                f"__fish_seen_subcommand_from {node.path[0]}"
                f"; and __fish_seen_subcommand_from {node.path[1]}"
            )
        for child in node.children.values():
            description = _fish_escape(child.help_text)
            lines.append(
                f"complete -c harborlog -n '{condition}' -a {child.path[-1]} -d '{description}'"
            )
        for choice in node.positional_choices:
            lines.append(f"complete -c harborlog -n '{condition}' -a {choice}")
        for option in node.options:
            for flag in option.flags:
                kind = "-l" if flag.startswith("--") else "-s"
                line = f"complete -c harborlog -n '{condition}' {kind} {flag.lstrip('-')}"
                if option.takes_value:
                    line += " -r"
                if option.choices:
                    line += f" -f -a '{' '.join(option.choices)}'"
                if option.help_text:
                    line += f" -d '{_fish_escape(option.help_text)}'"
                lines.append(line)
    return "\n".join(lines) + "\n"


def generate(parser: argparse.ArgumentParser, shell: str) -> str:
    """Return the completion script for ``shell`` derived from ``parser``."""
    nodes = _flatten(_walk(parser, (), ""))
    if shell == "fish":
        return _fish(nodes)
    table = _quoted_rows(_table(nodes))
    if shell == "bash":
        return _BASH.replace("__TABLE__", table)
    if shell == "zsh":
        return _ZSH.replace("__TABLE__", table)
    raise ValueError(f"unknown shell: {shell}")
