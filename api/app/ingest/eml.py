"""stdlib .eml parser. Attachments are returned raw: the caller ingests each as its own Document."""
from dataclasses import dataclass, field
from email import policy
from email.parser import BytesParser

from ..llm.base import DocInput


@dataclass
class ParsedEmail:
    doc: DocInput
    subject: str = ""
    attachments: list[tuple[str, bytes]] = field(default_factory=list)  # (filename, bytes)


def ingest_eml(data: bytes) -> ParsedEmail:
    msg = BytesParser(policy=policy.default).parsebytes(data)
    body = msg.get_body(preferencelist=("plain", "html"))
    text = body.get_content() if body else ""
    def h(name: str) -> str:  # folded headers keep their line-break whitespace: collapse it
        return " ".join(str(msg[name] or "").split())

    header = f"From: {h('from')}\nTo: {h('to')}\nSubject: {h('subject')}\nDate: {h('date')}\n"
    atts = [(a.get_filename() or "attachment", a.get_payload(decode=True) or b"")
            for a in msg.iter_attachments()]
    return ParsedEmail(doc=DocInput(text=f"{header}\n{text}"), subject=h("subject"),
                       attachments=atts)
