"""Exercise server-rendered setup approvals and the real Go gateway enrollment path."""

import contextlib
import re
import tempfile
import time
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import expect

from tests.acceptance.transport import Agent, Relay
from tests.standalone_acceptance.client import Operator, load


def machine_setup(page, seed, shot):
    fixture = seed["setup_devices"]["cbc"]
    page.get_by_label("Machine", exact=True).select_option(fixture["id"])
    page.get_by_role("button", name="Open machine", exact=True).click()
    search = page.get_by_label("Find CARE activities", exact=True)
    search.fill("Synthetic CBC panel")
    page.get_by_role("button", name="Search activities", exact=True).click()
    activity = page.get_by_role("checkbox", name=re.compile(r"Synthetic CBC panel"))
    expect(activity).to_be_checked()
    shot("machine-selected", page)
    page.get_by_role("button", name="Review requirements", exact=True).click()
    expect(
        page.get_by_text("Synthetic EDTA specimen", exact=False).first
    ).to_be_visible()
    wbc = page.locator('select[name="assay_' + seed["definitions"]["WBC"]["id"] + '"]')
    for name in ("WBC", "HGB", "PLT"):
        field = page.locator(
            'select[name="assay_' + seed["definitions"][name]["id"] + '"]'
        )
        expect(field).to_have_value(name)
    shot("machine-requirements", page)
    wbc.select_option("PLT")
    page.get_by_role("button", name="Review changes", exact=True).click()
    expect(
        page.get_by_text(re.compile("assigned to more than one observation")).first
    ).to_be_visible()
    assert (
        not page.get_by_role("button", name="Save machine setup", exact=True).count()
        or page.get_by_role(
            "button", name="Save machine setup", exact=True
        ).is_disabled()
    )
    shot("machine-validation", page)
    wbc.select_option("WBC")
    page.get_by_role("button", name="Review changes", exact=True).click()
    page.get_by_role("button", name="Save machine setup", exact=True).click()
    expect(page.get_by_text("Machine setup saved.", exact=True)).to_be_visible()
    shot("machine-saved", page)
    page.reload()
    expect(
        page.get_by_role("checkbox", name=re.compile("Synthetic CBC panel"))
    ).to_be_checked()


def native_gateway(page, app):
    name = "Synthetic browser enrollment " + uuid4().hex[:8]
    page.get_by_label("New gateway name", exact=True).fill(name)
    with page.expect_navigation() as issued:
        page.get_by_role("button", name="Issue credential", exact=True).click()
    assert (
        issued.value
        and issued.value.ok
        and "no-store" in issued.value.headers.get("cache-control", "")
    )
    credentials = page.get_by_role(
        "region", name="Single-use gateway credential"
    ).locator("code")
    code = credentials.inner_text()
    assert len(code) >= 20, "The enrollment form did not issue a usable credential"
    page.get_by_role("link", name="Hide credential", exact=True).click()
    assert code not in page.content()
    observer = Operator(load("operator.json"))

    def record():
        return next(
            g
            for g in observer.get(observer.lab + "dashboard/")["gateways"]
            if g["name"] == name
        )

    try:
        with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as stack:
            folder = Path(tmp)
            relay = Relay(folder, backend_url=app)
            stack.callback(relay.close)
            edge = Agent(folder, relay, code)
            stack.callback(edge.close)
            edge.start()
            end = time.monotonic() + 20
            while not record()["last_seen"]:
                if edge.process.poll() is not None or time.monotonic() >= end:
                    raise RuntimeError(
                        "Native gateway did not authenticate with the browser-issued credential"
                    )
                time.sleep(0.2)
        page.reload()
        row = page.get_by_role("row").filter(has_text=name)
        row.get_by_role("button", name="Revoke", exact=True).click()
        page.get_by_role("button", name="Confirm revoke", exact=True).click()
        expect(page.get_by_text("Gateway access revoked.", exact=True)).to_be_visible()
        assert record()["revoked"]
    finally:
        row_data = record()
        if not row_data["revoked"]:
            observer.post(observer.lab + f"gateways/{row_data['id']}/revoke/", {})
