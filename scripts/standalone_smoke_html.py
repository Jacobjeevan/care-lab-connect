"""Inspect the form that an installed Django console sends to a browser."""

from html.parser import HTMLParser


class LoginPage(HTMLParser):
    def __init__(self, document):
        super().__init__()
        self.actions: list[str] = []
        self.fields: dict[str, str] = {}
        self.styles: list[str] = []
        self.scripts: list[str] = []
        self.images: list[str] = []
        self.feed(document.decode())
        assert "/login" in self.actions
        assert {"username", "password", "csrfmiddlewaretoken"} <= self.fields.keys()
        assert self.fields["csrfmiddlewaretoken"] and not self.scripts
        assert set(self.styles) == {
            "/static/standalone/care-tokens.css",
            "/static/standalone/console.css",
        }
        assert "/static/standalone/care-logo.svg" in self.images

    def handle_starttag(self, tag, attributes):
        values = {key: value or "" for key, value in attributes}
        if tag == "form" and values.get("method", "").lower() == "post":
            self.actions.append(values.get("action", ""))
        elif tag == "input":
            self.fields[values.get("name", "")] = values.get("value", "")
        elif tag == "script":
            self.scripts.append(values.get("src", ""))
        elif tag == "img":
            self.images.append(values.get("src", ""))
        elif tag == "link" and "stylesheet" in values.get("rel", "").split():
            self.styles.append(values["href"])
