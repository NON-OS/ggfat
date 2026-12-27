"""How a definition looks in each language: (kind, pattern whose first group is the name), by file suffix."""
from __future__ import annotations

import re

JAVASCRIPT = [("function", r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*(\w+)"),
              ("class", r"^\s*(?:export\s+)?(?:default\s+)?(?:abstract\s+)?class\s+(\w+)"),
              ("type", r"^\s*(?:export\s+)?(?:interface|type|enum)\s+(\w+)"),
              ("function", r"^\s*(?:export\s+)?(?:const|let|var)\s+(\w+)\s*(?::[^=]+)?=\s*(?:async\s*)?(?:\([^)]*\)|\w+)\s*(?::[^=]+)?=>")]
C_FAMILY = [("type", r"^\s*(?:typedef\s+)?(?:struct|class|enum|union)\s+(\w+)\s*(?::[^;]*)?\{?\s*$"),
            ("macro", r"^\s*#\s*define\s+(\w+)\("),
            ("function", r"^(?!\s*(?:return|else|if|for|while|switch)\b)[A-Za-z_][\w\s\*&:<>,~]*?[\s\*&:](\w+)\s*\([^;]*$")]
JVM_AND_CSHARP = [("type", r"^\s*(?:(?:public|private|protected|internal|static|final|abstract|sealed|open|data)\s+)*(?:class|interface|enum|record|object)\s+(\w+)"),
                  ("function", r"^\s*(?:(?:public|private|protected|internal|static|final|override|suspend|async|virtual)\s+)+(?:fun\s+|[\w<>\[\],.?]+\s+)(\w+)\s*\(")]
RULES = {
    ".rs": [("function", r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:const\s+)?(?:async\s+)?(?:unsafe\s+)?(?:extern\s+\"[^\"]*\"\s+)?fn\s+(\w+)"),
            ("type", r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:struct|enum|trait|union|type)\s+(\w+)"),
            ("macro", r"^\s*macro_rules!\s+(\w+)")],
    ".go": [("function", r"^func\s+(?:\([^)]*\)\s*)?(\w+)"), ("type", r"^type\s+(\w+)")],
    ".swift": [("function", r"^\s*(?:[a-z@]+\s+)*func\s+(\w+)"),
               ("type", r"^\s*(?:[a-z@]+\s+)*(?:class|struct|enum|protocol|actor|extension)\s+(\w+)")],
    ".rb": [("function", r"^\s*def\s+(?:self\.)?(\w+)"), ("type", r"^\s*(?:class|module)\s+(\w+)")],
    ".lean": [("theorem", r"^\s*(?:@\[[^\]]*\]\s*)?(?:private\s+)?(?:theorem|lemma)\s+([\w.]+)"),
              ("def", r"^\s*(?:@\[[^\]]*\]\s*)?(?:private\s+)?(?:def|abbrev|structure|inductive|instance)\s+([\w.]+)")],
    ".sh": [("function", r"^\s*(?:function\s+)?(\w+)\s*\(\)\s*\{")],
    **dict.fromkeys((".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx"), JAVASCRIPT),
    **dict.fromkeys((".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".m", ".mm"), C_FAMILY),
    **dict.fromkeys((".java", ".kt", ".cs"), JVM_AND_CSHARP),
}
RULES = {k: [(kind, re.compile(rx)) for kind, rx in v] for k, v in RULES.items()}
PYTHON_FALLBACK = [("function", re.compile(r"^\s*(?:async\s+)?def\s+(\w+)")), ("class", re.compile(r"^\s*class\s+(\w+)"))]
KNOWN = {".py", *RULES}
