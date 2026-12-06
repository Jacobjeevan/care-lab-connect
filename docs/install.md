# Legacy embedded plugin installation

For the default independent service, follow the [standalone installation](standalone.md). The following procedure applies only to the earlier CARE plugin deployment.

The repository is a CARE plugin, frontend remote and local instrument service. The synthetic demo is the runnable reference installation. Hardware qualification belongs to the facility and the profile maintainer. [Bench form](bench-signoff.md)

## CARE backend and worker

Build the Python wheel with `uv build --wheel --out-dir dist`. Install the same `care_labconnect-0.3.0-py3-none-any.whl` into the pinned CARE web, Celery worker and beat environments. Set the CARE plugin registration in its deployment environment.

```sh
export ADDITIONAL_PLUGS='[{"name":"labconnect","package_name":"care-labconnect","version":"==0.3.0"}]'
```

When other CARE plugins are present, include the entry in the existing array. In the deployment's Django settings, give `LABCONNECT_TENANT` the stable deployment identifier and set `LABCONNECT_DEMO = False` for a bench deployment. Configure one beat schedule for `labconnect.reconcile` with a five-second interval. Keep one scheduler for the deployment. The worker also receives an on-commit notification when a new receipt arrives.

```python
CELERY_BEAT_SCHEDULE = {
    **globals().get("CELERY_BEAT_SCHEDULE", {}),
    "labconnect-reconcile": {"task": "labconnect.reconcile", "schedule": 5.0},
}
```

Back up the database, run `python manage.py migrate`, then run `python manage.py check`. Restart the CARE web, worker and beat processes with the same settings. Grant staff roles in CARE's facility organization. Source clinical reads and writes also require the activating identity's permissions on the underlying order. The only profiles in the release catalog qualify synthetic reference instruments. [CARE integration](clinical-integration.md) · [API and permissions](gateway-contract.md)

## CARE frontend

Build the remote with `cd frontend && npm ci && npm run build`. Serve its `dist/` directory as one versioned unit. Register the remote entry through the pinned host's `REACT_ENABLED_APPS` configuration at host build time. The demo serves the remote at `/plugs/labconnect/assets/remoteEntry.js` alongside the CARE host and proxies the existing API at the same origin. Keep versioned chunks available to active sessions during a rollout. [Host setup script](../frontend/setup-host.sh) · [Plugin manifest](../frontend/src/manifest.tsx)

## Edge service

Install the appropriate architecture-specific archive. Its bundle contains the native service installer, executable and license notices. Configure the gateway's HTTPS endpoint and CA before connecting a simulator. Use an enrollment file restricted to the OS service account and administrators, and inspect the assigned device and profile in the facility UI. The outbound connection carries the actual wire envelope, receipt and outcome. The local port and peer binding identify the instrument. [Native installation, rotation and recovery](edge-agent.md)

## API compatibility and evidence

`/api/labconnect/v1/` fixes the contract major version. The generated schema contains concrete input, output and error examples. Run `make schema` to verify route resolution, request example validation, the OpenAPI 3.0 meta-schema and reproducibility. The immutable profile ID includes a revision. The edge rejects unsupported configurations. Upgrade the server, exercise a reference device, then roll out compatible edge packages with a rollback copy of the protected local state. [OpenAPI document](../contracts/openapi-v1.json) · [Profiles and deadlines](profiles.md) · [Operations](operations.md)
