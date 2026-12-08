import json

import pytest

from nyx.api.v1 import Stage
from nyx.plugins.functions.notifications import operations as notifications
from stage_helpers import create_node

pytestmark = pytest.mark.with_plugins("NyxStdlib", "NyxNotificationFunctions")

SEND_EMAIL = "function:notifications.send_email"


@pytest.fixture
def smtp(mocker):
    """Mocked SMTP and SMTP_SSL classes, and the server their instances give."""
    plain = mocker.patch("smtplib.SMTP")
    secure = mocker.patch("smtplib.SMTP_SSL")
    plain.server = plain.return_value.__enter__.return_value
    secure.server = secure.return_value.__enter__.return_value
    return plain, secure


def send(**kwargs):
    arguments = {
        "host": "mail.test",
        "sender": "me@test",
        "to": ["you@test"],
        "subject": "Hello",
        "body": "Hi there",
    }
    arguments.update(kwargs)
    return notifications.send_email(**arguments)


def sent_message(server):
    server.send_message.assert_called_once()
    return server.send_message.call_args


def test_plugin_registers_the_send_email_node():
    stage = Stage()
    node = create_node(stage, SEND_EMAIL)

    assert node["host"] is not None
    assert node["return"] is not None


def test_message_has_headers_and_body(smtp):
    message_id = send(cc=["cc@test"], to=["a@test", "b@test"])

    call = sent_message(smtp[0].server)
    message = call.args[0]
    assert message["From"] == "me@test"
    assert message["To"] == "a@test, b@test"
    assert message["Cc"] == "cc@test"
    assert message["Subject"] == "Hello"
    assert message["Message-ID"] == message_id
    assert message.get_content().strip() == "Hi there"
    smtp[0].assert_called_once_with("mail.test", 587, timeout=30.0)


def test_bcc_is_a_recipient_but_not_in_the_headers(smtp):
    send(cc=["cc@test"], bcc=["secret@test"])

    call = sent_message(smtp[0].server)
    assert call.kwargs["to_addrs"] == ["you@test", "cc@test", "secret@test"]
    assert call.kwargs["from_addr"] == "me@test"
    assert call.args[0]["Bcc"] is None
    assert "secret@test" not in call.args[0].as_string()


def test_a_single_address_string_counts_as_a_list(smtp):
    send(to="one@test")

    assert sent_message(smtp[0].server).kwargs["to_addrs"] == ["one@test"]


def test_html_is_an_alternative_to_the_text(smtp):
    send(html="<b>Hi</b>")

    message = sent_message(smtp[0].server).args[0]
    assert message.get_body(("plain",)).get_content().strip() == "Hi there"
    assert "<b>Hi</b>" in message.get_body(("html",)).get_content()


def test_attachments_are_added_with_name_and_type(smtp, tmp_path):
    text_file = tmp_path / "notes.txt"
    text_file.write_text("notes")
    data_file = tmp_path / "blob.unknownext"
    data_file.write_bytes(b"\x00\x01")

    send(attachments=[str(text_file), str(data_file)])

    message = sent_message(smtp[0].server).args[0]
    parts = {part.get_filename(): part for part in message.iter_attachments()}
    assert parts["notes.txt"].get_content_type() == "text/plain"
    assert parts["blob.unknownext"].get_content_type() == "application/octet-stream"
    assert parts["blob.unknownext"].get_payload(decode=True) == b"\x00\x01"


def test_starttls_runs_before_login(smtp, monkeypatch):
    monkeypatch.setenv("NYX_TEST_SMTP_PASSWORD", "pw")
    send(username="user", password_env="NYX_TEST_SMTP_PASSWORD")

    server = smtp[0].server
    names = [call[0] for call in server.method_calls]
    assert names.index("starttls") < names.index("login")
    server.login.assert_called_once_with("user", "pw")
    smtp[1].assert_not_called()


def test_ssl_uses_the_ssl_client_without_starttls(smtp):
    send(security="ssl", port=465)

    smtp[0].assert_not_called()
    smtp[1].assert_called_once()
    assert smtp[1].call_args.args == ("mail.test", 465)
    smtp[1].server.starttls.assert_not_called()
    smtp[1].server.send_message.assert_called_once()


def test_none_security_neither_encrypts_nor_logs_in_without_a_user(smtp):
    send(security="none", port=25)

    server = smtp[0].server
    server.starttls.assert_not_called()
    server.login.assert_not_called()
    server.send_message.assert_called_once()


def test_unknown_security_raises_before_connecting(smtp):
    with pytest.raises(ValueError, match="security"):
        send(security="tls13")

    smtp[0].assert_not_called()
    smtp[1].assert_not_called()


def test_missing_password_variable_names_the_variable(smtp, monkeypatch):
    monkeypatch.delenv("NYX_TEST_SMTP_PASSWORD", raising=False)

    with pytest.raises(ValueError, match="NYX_TEST_SMTP_PASSWORD"):
        send(username="user", password_env="NYX_TEST_SMTP_PASSWORD")

    smtp[0].assert_not_called()


def test_login_without_password_variable_name_raises(smtp):
    with pytest.raises(ValueError, match="password_env"):
        send(username="user")

    smtp[0].assert_not_called()


def test_no_recipient_raises_before_connecting(smtp):
    with pytest.raises(ValueError, match="recipient"):
        send(to=[], cc=None, bcc=[""])

    smtp[0].assert_not_called()


def test_missing_attachment_raises_before_connecting(smtp, tmp_path):
    with pytest.raises(FileNotFoundError, match="missing.txt"):
        send(attachments=[str(tmp_path / "missing.txt")])

    smtp[0].assert_not_called()


def test_password_is_not_stored_in_the_stage(smtp, monkeypatch):
    monkeypatch.setenv("NYX_TEST_SMTP_PASSWORD", "super-secret-password")
    stage = Stage()
    node = create_node(stage, SEND_EMAIL)
    for name, value in {
        "host": "mail.test",
        "sender": "me@test",
        "to": ["you@test"],
        "subject": "Hello",
        "body": "Hi",
        "username": "user",
        "password_env": "NYX_TEST_SMTP_PASSWORD",
    }.items():
        node[name].push_value(value, evaluate=False)

    node.execute()

    smtp[0].server.login.assert_called_once_with("user", "super-secret-password")
    assert "super-secret-password" not in json.dumps(node.serialize())
    assert node["return"].pull_value().startswith("<")


@pytest.fixture
def run(mocker):
    """Mocked `subprocess.run` that succeeds."""
    return mocker.patch(
        "subprocess.run", return_value=mocker.Mock(returncode=0, stderr="")
    )


def set_platform(monkeypatch, platform):
    monkeypatch.setattr(notifications.sys, "platform", platform)


TRICKY_TEXT = "He said \"hi\" \\ and 'bye' $(rm -rf /) `x`"


def test_macos_passes_the_text_as_arguments(run, monkeypatch):
    set_platform(monkeypatch, "darwin")

    assert notifications.send_desktop_notification(TRICKY_TEXT, "body") is True

    command = run.call_args.args[0]
    assert command[0] == "osascript"
    assert command[-2:] == [TRICKY_TEXT, "body"]
    assert TRICKY_TEXT not in " ".join(command[1:-2])


def test_linux_uses_notify_send(run, monkeypatch, mocker):
    set_platform(monkeypatch, "linux")
    mocker.patch("shutil.which", return_value="/usr/bin/notify-send")

    notifications.send_desktop_notification("Title", "body")

    assert run.call_args.args[0] == ["notify-send", "--", "Title", "body"]


def test_linux_without_notify_send_raises_without_running(run, monkeypatch, mocker):
    set_platform(monkeypatch, "linux")
    mocker.patch("shutil.which", return_value=None)

    with pytest.raises(RuntimeError, match="notify-send"):
        notifications.send_desktop_notification("Title")

    run.assert_not_called()


def test_windows_passes_the_text_in_the_environment(run, monkeypatch):
    set_platform(monkeypatch, "win32")

    notifications.send_desktop_notification(TRICKY_TEXT, "body")

    command = run.call_args.args[0]
    environment = run.call_args.kwargs["env"]
    assert command[0] == "powershell"
    assert environment["NYX_NOTIFY_TITLE"] == TRICKY_TEXT
    assert environment["NYX_NOTIFY_MESSAGE"] == "body"
    assert TRICKY_TEXT not in " ".join(command)


def test_windows_shows_the_title_when_there_is_no_message(run, monkeypatch):
    set_platform(monkeypatch, "win32")

    notifications.send_desktop_notification("Only title")

    assert run.call_args.kwargs["env"]["NYX_NOTIFY_MESSAGE"] == "Only title"


def test_unsupported_platform_raises_without_running(run, monkeypatch):
    set_platform(monkeypatch, "plan9")

    with pytest.raises(RuntimeError, match="not supported"):
        notifications.send_desktop_notification("Title")

    run.assert_not_called()


def test_notification_without_title_raises_without_running(run, monkeypatch):
    set_platform(monkeypatch, "darwin")

    with pytest.raises(ValueError, match="title"):
        notifications.send_desktop_notification("")

    run.assert_not_called()


def test_failing_notifier_raises_with_its_message(mocker, monkeypatch):
    set_platform(monkeypatch, "darwin")
    mocker.patch(
        "subprocess.run",
        return_value=mocker.Mock(returncode=1, stderr="not allowed\nsecond line"),
    )

    with pytest.raises(RuntimeError, match="not allowed") as error:
        notifications.send_desktop_notification("Title")

    assert "second line" not in str(error.value)


def test_notification_node_is_registered():
    node = create_node(Stage(), "function:notifications.send_desktop_notification")

    assert node["title"] is not None
    assert node["return"] is not None
