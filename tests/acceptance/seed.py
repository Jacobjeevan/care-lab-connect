"""Provision a synthetic facility and place real orders through CARE's HTTP API."""

import argparse
import json
import secrets
from datetime import UTC, datetime

import django

from deploy.demo.terminology import ASSAYS, LOCAL, LOINC, PANELS, UCUM, VALUESETS
from tests.acceptance.client import OPERATOR, SEED, Care, guard_demo, private_json


def bootstrap():
    from care.emr.models import Encounter, EncounterOrganization, Organization, Patient
    from care.emr.models.valueset import ValueSet
    from care.facility.models import Facility
    from care.users.models import User

    # Only the demo settings and its own loopback DB may change instance catalogues.
    from django.conf import settings
    from django.db import transaction

    db = settings.DATABASES["default"]
    if db["HOST"] != "127.0.0.1" or db["NAME"] != "labconnect":
        raise RuntimeError("Expected the isolated labconnect database")
    with transaction.atomic():
        for slug, (system, codes) in VALUESETS.items():
            include = {
                "system": system,
                "concept": [{"code": c} for c in sorted(codes)],
            }
            ValueSet.objects.update_or_create(
                slug=slug,
                auth_context="instance",
                defaults={
                    "name": slug,
                    "status": "active",
                    "compose": {"include": [include], "exclude": []},
                },
            )
        site = secrets.token_hex(3)
        username = f"syntheticlab{site}"
        password = secrets.token_urlsafe(28)
        region, _ = Organization.objects.get_or_create(
            org_type="govt", name="Synthetic demonstration district"
        )
        user = User.objects.create_user(
            username=username,
            password=password,
            first_name="Synthetic",
            last_name="Operator",
            geo_organization=region,
            user_type="doctor",
            gender="non_binary",
        )
        facility = Facility.objects.create(
            name=f"Synthetic reference lab {site}",
            facility_type=10,
            address="Synthetic site",
            created_by=user,
            geo_organization=region,
            verified=True,
        )
        patient = Patient.objects.create(
            name=f"Synthetic reference specimen {site}",
            gender="non_binary",
            year_of_birth=1990,
            blood_group="unknown",
            geo_organization=region,
            created_by=user,
        )
        encounter = Encounter.objects.create(
            patient=patient,
            facility=facility,
            status="in_progress",
            encounter_class="amb",
            priority="routine",
            created_by=user,
        )
        EncounterOrganization.objects.create(
            encounter=encounter, organization=facility.default_internal_organization
        )
    return {
        "username": username,
        "password": password,
        "facility_id": str(facility.external_id),
    }, {
        "facility_id": str(facility.external_id),
        "user": str(user.external_id),
        "patient": str(patient.external_id),
        "encounter": str(encounter.external_id),
        "site": site,
        "definitions": {},
        "panels": {},
        "orders": {},
    }


def catalogue(api, seed, seed_path, *, extra_panels=None):
    for code, (loinc, title, unit) in ASSAYS.items():
        if code in seed["definitions"]:
            continue
        definition = api.post(
            "/api/v1/observation_definition/",
            {
                "facility": api.facility,
                "slug_value": f"synthetic-{code.lower()}",
                "title": title,
                "status": "active",
                "category": "laboratory",
                "description": "Synthetic demonstration",
                "code": {"system": LOINC, "code": loinc, "display": title},
                "permitted_data_type": "quantity",
                "permitted_unit": {"system": UCUM, "code": unit, "display": unit},
                "qualified_ranges": [],
            },
        )
        seed["definitions"][code] = {"id": definition["id"], "slug": definition["slug"]}
        private_json(seed_path, seed)
    panels = {name: (name, f"Synthetic {name.upper()} panel") for name in PANELS}
    panels.update(extra_panels or {})
    for key, (name, title) in panels.items():
        kind, codes = PANELS[name]
        specimen = seed.get("specimen_definitions", {}).get(kind)
        if key in seed["panels"] and not specimen:
            continue
        payload = {
            "title": title,
            "slug_value": "synthetic-" + key.replace("_", "-"),
            "status": "active",
            "classification": "laboratory",
            "kind": "service_request",
            "code": {"system": LOCAL, "code": name, "display": f"Synthetic {name}"},
            "specimen_requirements": [specimen["slug"]] if specimen else [],
            "observation_result_requirements": [
                seed["definitions"][c]["slug"] for c in codes
            ],
            "charge_item_definitions": [],
            "healthcare_service": None,
            "locations": [seed["location"]] if specimen else [],
            "category": None,
        }
        path = api.core + "activity_definition/"
        if key in seed["panels"]:
            path += seed["panels"][key] + "/"
            old = api.get(path)
            if [x["slug"] for x in old["specimen_requirements"]] == payload[
                "specimen_requirements"
            ] and [x["id"] for x in old["locations"]] == payload["locations"]:
                continue
            panel = api.request("PUT", path, payload)
        else:
            panel = api.post(path, payload)
        seed["panels"][key] = panel["slug"]
        private_json(seed_path, seed)


def order(api, seed, name, label, accession=None, *, activity_key=None, locations=None):
    panel = api.post(
        api.core + "service_request/apply_activity_definition/",
        {
            "activity_definition": seed["panels"][activity_key or name],
            "encounter": seed["encounter"],
            "service_request": {
                "status": "active",
                "priority": "routine",
                "intent": "order",
                "category": "laboratory",
                "requester": seed["user"],
                "locations": locations
                if locations is not None
                else ([seed["location"]] if "location" in seed else []),
                "do_not_perform": False,
            },
        },
    )
    accession = accession or f"LC{seed['site'].upper()}{label.upper()}"
    kind = PANELS[name][0]
    collection = {
        "accession_identifier": accession,
        "status": "available",
        "specimen_type": {"system": LOCAL, "code": kind, "display": kind},
        "collection": {"collected_date_time": datetime.now(UTC).isoformat()},
    }
    path = api.core + f"service_request/{panel['id']}/"
    template = seed.get("specimen_definitions", {}).get(kind)
    if template:
        specimen = api.post(
            path + "create_specimen_from_definition/",
            {
                "specimen_definition": template["id"],
                "specimen": collection,
            },
        )
        if (specimen.get("specimen_definition") or {}).get("id") != template["id"]:
            raise RuntimeError("Collected tube lost its CARE specimen definition")
    else:
        specimen = api.post(path + "create_specimen/", collection)
    return {
        "service_request": panel["id"],
        "specimen": specimen["id"],
        "accession": accession,
        "panel": name,
    }


def seed_site(fresh=False, directory=None):
    guard_demo()
    django.setup()
    operator_path = OPERATOR if directory is None else directory / "operator.json"
    seed_path = SEED if directory is None else directory / "seed.json"
    if not fresh and operator_path.is_file() and seed_path.is_file():
        operator, seed = (
            json.loads(operator_path.read_text()),
            json.loads(seed_path.read_text()),
        )
    else:
        operator, seed = bootstrap()
        private_json(operator_path, operator)
        private_json(seed_path, seed)
    api = Care(operator)
    catalogue(api, seed, seed_path)
    for label, name in (("scan", "cbc"), ("send", "cbc"), ("chem", "chem")):
        if label not in seed["orders"]:
            seed["orders"][label] = order(api, seed, name, label)
            private_json(seed_path, seed)
    return api, seed


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="Create another isolated synthetic reference facility",
    )
    args = parser.parse_args()
    _, seeded = seed_site(args.fresh)
    print(
        f"Seeded {len(seeded['orders'])} CARE orders in synthetic facility {seeded['facility_id']}."
    )
