"""Create synthetic CARE fixtures before starting Lab Connect with separate DB credentials."""

import os
import secrets
import shlex

from deploy.demo.terminology import VALUESETS
from tests.acceptance.client import private_json
from tests.acceptance.seed import catalogue, order
from tests.standalone_acceptance.client import STATE, Stock, load, private_text

PERMISSIONS = (
    "can_read_specimen",
    "can_read_service_request",
    "can_read_activity_definition",
    "can_read_observation_definition",
    "can_read_diagnostic_report",
    "can_write_diagnostic_report",
    "can_view_clinical_data",
)


def bootstrap(*, existing_terminology=False):
    # These imports and DB grants are exclusively for provisioning the stock CARE lab.
    from care.emr.models import Encounter, EncounterOrganization, Organization, Patient
    from care.emr.models.location import FacilityLocation, FacilityLocationOrganization
    from care.emr.models.organization import FacilityOrganizationUser
    from care.emr.models.valueset import ValueSet
    from care.facility.models import Facility
    from care.security.models import PermissionModel, RoleModel, RolePermission
    from care.users.models import User
    from django.apps import apps
    from django.conf import settings
    from django.db import transaction

    db = settings.DATABASES["default"]
    if (
        os.environ.get("DJANGO_SETTINGS_MODULE") != "stock_settings"
        or apps.is_installed("labconnect")
        or db["HOST"] not in {"127.0.0.1", "localhost"}
    ):
        raise RuntimeError("Use the dedicated loopback stock CARE fixture deployment")
    site = secrets.token_hex(3)

    def account(label):
        return {
            "username": f"synthetic{label}{site}",
            "password": "aA9!" + secrets.token_urlsafe(25),
        }

    admin_auth, human, integration = (
        account(label) for label in ("setup", "lab", "integration")
    )
    with transaction.atomic():
        for slug, (system, codes) in VALUESETS.items():
            if existing_terminology:
                ValueSet.objects.get(
                    slug=slug, auth_context="instance", status="active"
                )
                continue
            ValueSet.objects.update_or_create(
                slug=slug,
                auth_context="instance",
                defaults={
                    "name": slug,
                    "status": "active",
                    "compose": {
                        "include": [
                            {
                                "system": system,
                                "concept": [{"code": c} for c in sorted(codes)],
                            }
                        ],
                        "exclude": [],
                    },
                },
            )
        org = Organization.objects.create(
            org_type="govt", name=f"Synthetic district {site}"
        )
        admin = User.objects.create_superuser(
            **admin_auth,
            email=f"{site}@example.com",
            first_name="Synthetic",
            last_name="Provisioner",
            gender="non_binary",
            geo_organization=org,
        )
        actor = User.objects.create_user(
            **human,
            first_name="Synthetic",
            last_name="Lab lead",
            gender="non_binary",
            user_type="doctor",
            geo_organization=org,
        )
        facility = Facility.objects.create(
            name=f"Synthetic standalone lab {site}",
            facility_type=10,
            address="Synthetic site",
            created_by=actor,
            geo_organization=org,
            verified=True,
        )
        unit = facility.default_internal_organization
        patient = Patient.objects.create(
            name=f"Synthetic lab specimen {site}",
            gender="non_binary",
            year_of_birth=1990,
            blood_group="unknown",
            geo_organization=org,
            created_by=actor,
        )
        encounter = Encounter.objects.create(
            patient=patient,
            facility=facility,
            status="in_progress",
            encounter_class="amb",
            priority="routine",
            created_by=actor,
        )
        EncounterOrganization.objects.create(encounter=encounter, organization=unit)
        location = FacilityLocation.objects.create(
            name=f"Synthetic bench {site}",
            facility=facility,
            status="active",
            form="ro",
        )
        FacilityLocationOrganization.objects.create(
            location=location, organization=unit
        )
    fid = str(facility.external_id)
    actor_api = Stock({**admin_auth, "facility_id": fid})
    actor_api.post(
        "/api/v1/users/",
        {
            **integration,
            "first_name": "Synthetic",
            "last_name": "Analyzer",
            "email": f"{integration['username']}@example.com",
            "gender": "non_binary",
            "geo_organization": str(org.external_id),
            "phone_number": "9" + str(secrets.randbelow(1000000000)).zfill(9),
            "role_orgs": [],
            "is_service_account": True,
        },
    )
    with transaction.atomic():
        service = User.objects.get(username=integration["username"])
        if not service.is_service_account or service.is_superuser:
            raise RuntimeError("Expected a scoped CARE service account")
        role = RoleModel.objects.create(
            name="Standalone integration " + site, contexts=["facility"]
        )
        for name in PERMISSIONS:
            RolePermission.objects.create(
                role=role, permission=PermissionModel.objects.get(slug=name)
            )
        FacilityOrganizationUser.objects.create(
            user=service, role=role, organization=unit
        )
        admin.is_active = False
        admin.set_unusable_password()
        admin.save(update_fields=["is_active", "password"])
    dataset = {
        "facility_id": fid,
        "site": site,
        "user": str(actor.external_id),
        "service_account_id": str(service.external_id),
        "patient": str(patient.external_id),
        "encounter": str(encounter.external_id),
        "location": str(location.external_id),
        "definitions": {},
        "panels": {},
        "orders": {},
    }
    private_json(STATE / "care-actor.json", {**human, "facility_id": fid})
    private_text(STATE / "care-service.password", integration["password"] + "\n")
    environment = {
        "CARE_FACILITY_ID": fid,
        "LABCONNECT_FACILITY_ID": fid,
        "CARE_SERVICE_USERNAME": integration["username"],
        "CARE_SERVICE_PASSWORD_FILE": str((STATE / "care-service.password").resolve()),
        "CARE_LOCATION_IDS": dataset["location"],
        "CARE_ENCOUNTER_IDS": dataset["encounter"],
    }
    private_text(
        STATE / "care-connection.env",
        "".join(
            f"export {key}={shlex.quote(value)}\n" for key, value in environment.items()
        ),
    )
    private_json(STATE / "seed.json", dataset)
    return dataset


def main(*, existing_terminology=False):
    import django

    django.setup()
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    site = (
        load("seed.json")
        if (STATE / "seed.json").exists()
        else bootstrap(existing_terminology=existing_terminology)
    )
    care = Stock(load("care-actor.json"))
    catalogue(care, site, STATE / "seed.json")
    for key, panel in (("scan", "cbc"), ("send", "cbc"), ("chem", "chem")):
        if key not in site["orders"]:
            site["orders"][key] = order(care, site, panel, key)
            private_json(STATE / "seed.json", site)
    print(
        f"Provisioned {len(site['orders'])} stock CARE orders and {len(site['definitions'])} assay definitions."
    )


if __name__ == "__main__":
    main()
