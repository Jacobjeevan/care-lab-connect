"""Loopback FHIR ValueSet/$validate-code for the synthetic site's explicit concepts."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOCAL = "urn:ohc:labconnect:reference"
UCUM = "http://unitsofmeasure.org"
LOINC = "http://loinc.org"
SECTION = "http://terminology.hl7.org/CodeSystem/v2-0074"

# Local identifiers for synthetic tube types and synthetic ordering panels.
# Titles and identifiers are also used when creating the CARE catalogue.
ASSAYS = {
    "WBC": ("6690-2", "White blood cell count", "10*3/uL"),
    "HGB": ("718-7", "Haemoglobin", "g/dL"),
    "PLT": ("777-3", "Platelet count", "10*3/uL"),
    "GLU": ("2345-7", "Glucose", "mg/dL"),
    "CREA": ("2160-0", "Creatinine", "mg/dL"),
}
PANELS = {"cbc": ("EDTA", ["WBC", "HGB", "PLT"]), "chem": ("SERUM", ["GLU", "CREA"])}
VALUESETS = {
    "system-specimen_type-code": (LOCAL, {"EDTA", "SERUM"}),
    "activity-definition-procedure-code": (LOCAL, {"cbc", "chem"}),
    "system-ucum-units": (UCUM, {unit for _, _, unit in ASSAYS.values()}),
    "system-observation": (LOINC, {loinc for loinc, _, _ in ASSAYS.values()}),
    "system-diagnostic-service-sections-code": (SECTION, {"LAB"}),
}
CATALOGUE = {(system, c) for system, codes in VALUESETS.values() for c in codes}


def contains(entries, coding):
    for entry in entries:
        if set(entry) - {"system", "concept", "version"} or entry.get("version"):
            raise ValueError(
                "The reference catalogue supports unversioned explicit concepts"
            )
        if entry["system"] == coding["system"] and (
            not entry.get("concept")
            or any(item["code"] == coding["code"] for item in entry["concept"])
        ):
            return True
    return False


def validate(parameters):
    items = {p["name"]: p for p in parameters["parameter"]}
    compose = items["valueSet"]["resource"]["compose"]
    coding = items["coding"]["valueCoding"]
    match = (coding["system"], coding["code"]) in CATALOGUE
    result = (
        contains(compose["include"], coding)
        and not contains(compose.get("exclude", []), coding)
        and match
    )
    return {
        "resourceType": "Parameters",
        "parameter": [{"name": "result", "valueBoolean": result}],
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        if self.path != "/fhir/ValueSet/$validate-code":
            self.send_error(404)
            return
        try:
            size = int(self.headers["Content-Length"])
            if not 0 < size <= 65536:
                raise ValueError("invalid length")
            response = validate(json.loads(self.rfile.read(size)))
        except (TypeError, KeyError, ValueError):
            self.send_error(422, "Unsupported terminology request")
            return
        body = json.dumps(response).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/fhir+json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 9015), Handler).serve_forever()
