"""Names for a task and its folder, from the words of the task: what it is about, not how it was asked."""

from __future__ import annotations

import re

import repo_fetch

# words that say what to do rather than what it is: left out of a project's folder name
_FILLER = frozenset(["a", "an", "the", "this", "that", "these", "those", "it", "its", "my", "your", "our", "their", "me", "us", "you", "i", "we", "to", "for", "of", "in", "on", "at", "by", "with", "without", "from", "into", "onto", "and", "or", "but", "so", "as", "is", "are", "be", "been", "was", "were", "do", "does", "make", "makes", "build", "builds", "create", "creates", "write", "writes", "implement", "implements", "add", "adds", "new", "simple", "small", "tiny", "quick", "basic", "little", "please", "just", "some", "can", "could", "would", "should", "will", "which", "who", "what", "how", "when", "where", "why", "using", "use", "uses", "via", "then", "also", "tests", "test", "unittest", "pytest", "code", "program", "script", "tool", "project", "app", "application", "file", "files", "function", "functions", "class", "one", "two", "three", "all", "every", "each", "converts", "convert", "converting", "turns", "turn", "takes", "take", "prints", "print", "reads", "read", "run", "runs", "review", "reviews", "analyze", "analyse", "check", "find", "fix", "look", "bug", "bugs", "good", "great", "best", "full", "complete", "whole", "real", "really", "professional", "senior", "expert", "engineer", "repo", "repository", "there", "here", "if", "any", "not", "no", "now", "need", "want", "give", "get", "has", "have", "must", "let", "called", "named", "carefully", "folder", "work"])
_ROLE = re.compile(r"^\s*(?:you are|you're|act as|imagine (?:you are|you're)|pretend (?:to be|you are)|your role is)\b[^.!?\n]*[.!?\n]+\s*", re.I)
_LINK = re.compile(r"https?://[^\s<>()\"'`]+")
_CALLED = re.compile(r"\b(?:called|named)\s+[\"'`]?([A-Za-z][\w-]{1,39})")
MAX_TITLE = 70


def _without_role(task: str) -> str:
    """The task without a first sentence like "You are a senior engineer."; that one says nothing about the work."""
    rest = _ROLE.sub("", task, count=1)
    return rest if rest.strip() else task


def _repository(task: str) -> tuple[str, str] | None:
    for link in _LINK.findall(task):
        if found := repo_fetch.locate(link.rstrip(".,;:!?")):
            return found[1], found[2]
    return None


def folder(task: str) -> str:
    """"Build a CLI that converts CSV to JSON, with tests" -> cli-csv-json. A task about a repository gets the repository's name."""
    if repository := _repository(task):
        words = [repository[1]]
    elif (m := _CALLED.search(task)) and m[1].lower() not in _FILLER:
        words = [m[1]]
    else:
        text = _LINK.sub(" ", _without_role(task)).lower()
        words = list(dict.fromkeys(w for w in re.findall(r"[a-z0-9]+", text) if w not in _FILLER and len(w) > 1))[:3]
    return re.sub(r"[^a-z0-9]+", "-", "-".join(words).lower())[:40].strip("-") or "project"


def title(task: str) -> str:
    """A title for the list of tasks, or "" when the task's first line is as good."""
    text = _without_role(task)
    if text == task and not _repository(task):
        return ""
    text = _LINK.sub(lambda m: "/".join(found[1:3]) if (found := repo_fetch.locate(m[0].rstrip(".,;:!?"))) else m[0], text)
    text = re.split(r"(?<=[.!?])\s|\n", text.strip(), maxsplit=1)[0].rstrip(".:")
    return text if len(text) <= MAX_TITLE else text[:MAX_TITLE].rsplit(" ", 1)[0] + " …"
