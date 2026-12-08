"""Functions sending notifications."""

import mimetypes
import os
import pathlib
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import make_msgid

_SECURITY_MODES = ("starttls", "ssl", "none")


def _as_list(value: str | list[str] | None) -> list[str]:
    """Get a list of strings from a value that may be a single string or empty.

    Args:
        value: Value to convert.

    Returns:
        list[str]: the items, no empty ones.
    """
    if not value:
        return []
    items = [value] if isinstance(value, str) else value
    return [str(item) for item in items if item]


def send_email(
    host: str,
    sender: str,
    to: list[str],
    subject: str,
    body: str = "",
    html: str = "",
    cc: list[str] | None = None,
    bcc: list[str] | None = None,
    attachments: list[str] | None = None,
    port: int = 587,
    security: str = "starttls",
    username: str = "",
    password_env: str = "",
    timeout: float = 30.0,
) -> str:
    """Send an email through an SMTP server. Get the id of the message.

    Args:
        host: Address of the SMTP server.
        sender: Address the email is sent from.
        to: Addresses to send the email to.
        subject: Subject of the email.
        body: Plain text body.
        html: HTML body, shown by mail clients instead of the plain text body.
        cc: Addresses that get a copy, listed in the email.
        bcc: Addresses that get a copy, not listed in the email.
        attachments: Paths of files to attach.
        port: Port of the SMTP server, 587 for starttls, 465 for ssl.
        security: How the connection is secured: "starttls", "ssl" or "none".
        username: User to log in with, no login if empty.
        password_env: Name of the environment variable holding the password. The
            password itself is never typed in or stored in the stage.
        timeout: Seconds to wait for the server.
    """
    to_list, cc_list, bcc_list = _as_list(to), _as_list(cc), _as_list(bcc)
    recipients = to_list + cc_list + bcc_list
    if not recipients:
        raise ValueError("There is no recipient to send the email to")
    if security not in _SECURITY_MODES:
        raise ValueError(
            f"Unknown security {security!r}, use one of {', '.join(_SECURITY_MODES)}"
        )
    attachment_paths = [pathlib.Path(path) for path in _as_list(attachments)]
    for path in attachment_paths:
        if not path.is_file():
            raise FileNotFoundError(f"Attachment not found: {path}")

    password = ""
    if username:
        if not password_env:
            raise ValueError("The password_env of the login is empty")
        password = os.environ.get(password_env, "")
        if not password:
            raise ValueError(f"Environment variable {password_env} is not set")

    message = EmailMessage()
    message["From"] = sender
    message["To"] = ", ".join(to_list)
    if cc_list:
        message["Cc"] = ", ".join(cc_list)
    message["Subject"] = subject
    message_id = make_msgid()
    message["Message-ID"] = message_id
    message.set_content(body)
    if html:
        message.add_alternative(html, subtype="html")
    for path in attachment_paths:
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        main_type, _, sub_type = content_type.partition("/")
        message.add_attachment(
            path.read_bytes(), maintype=main_type, subtype=sub_type, filename=path.name
        )

    context = ssl.create_default_context()
    if security == "ssl":
        client = smtplib.SMTP_SSL(host, port, timeout=timeout, context=context)
    else:
        client = smtplib.SMTP(host, port, timeout=timeout)
    with client as server:
        if security == "starttls":
            server.starttls(context=context)
        if username:
            server.login(username, password)
        server.send_message(message, from_addr=sender, to_addrs=recipients)
    return message_id
