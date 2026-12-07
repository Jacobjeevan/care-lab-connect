# Publish a stable release

The stable update feed is the GitHub Releases page for `ohcnetwork/care-lab-connect`. Publishing a release requires permission to create a version tag. The GitHub Actions job uses the repository token to upload and verify the assets. Restrict changes to release tags to the maintainers authorized to publish, and enable GitHub release immutability to protect published assets and tags from manual changes. [Publisher workflow](../.github/workflows/release.yml) · [GitHub immutable releases](https://docs.github.com/en/code-security/supply-chain-security/understanding-your-software-supply-chain/immutable-releases)

1. Set the same numeric version in `pyproject.toml` and `deploy/updates/VERSION`. Merge the tested commit into `main`. Verify that the existing standalone and native service checks pass.
2. Create an annotated tag such as `v0.4.1` on that commit and push that exact tag to `origin`. The publisher checks the three decimal version components, the Python version declaration, the tagged commit and its ancestry on `origin/main`.
3. Follow **Publish stable release** in GitHub Actions. It runs the native Linux and Windows service checks and the standalone application and Compose checks. It builds the Linux amd64 server image and both amd64 gateways, verifies the Linux binary’s stamped release version and transfers the artifacts to the publishing job.
4. Open the resulting GitHub Release. A fresh server installation uses the tagged source archive or checkout for the Compose files, and the server-image download for the runtime. The installation guide is linked from the release. [Server installation](standalone.md) · [Gateway installation](edge-agent.md)

| Release asset | Contents |
| --- | --- |
| `care-labconnect-server-linux-amd64.tar.gz` | Gzipped Docker archive containing `care-labconnect-server:<version>`. |
| `labconnect-agent-linux-amd64` | Standalone Linux amd64 gateway executable. |
| `labconnect-agent-windows-amd64.exe` | Standalone Windows amd64 gateway executable. |
| `labconnect-agent-linux-amd64.zip` | Linux executable, native installer, enrollment helper, operating guide and notices. |
| `labconnect-agent-windows-amd64.zip` | Windows executable, native installer, enrollment helper, operating guide and notices. |

For a fresh installation, extract the tag’s source archive or check it out, configure the private environment file as described in the installation guide, and run the commands below on the Linux amd64 server from the source directory. Set `LABCONNECT_ENV_FILE` to its absolute path first.

```sh
docker load -i care-labconnect-server-linux-amd64.tar.gz
docker compose --env-file "$LABCONNECT_ENV_FILE" -f deploy/standalone/compose.yaml up -d --no-build
```

The publishing job creates a draft for the tagged commit. It compares the byte length and SHA-256 of each local asset with the digest returned by GitHub over authenticated HTTPS. It publishes only when all five match. GitHub also supplies source archives for the tag. [Release API](https://docs.github.com/en/rest/releases/assets#get-a-release-asset)

If a job fails before publication, rerun it on the same tag. The publisher resumes its own draft, preserves matching uploads and replaces interrupted or mismatched uploads. A conflicting draft requires a maintainer to review its metadata or unexpected files. A repeat run against a complete published release verifies its inventory and exits. Ship a corrected artifact under the next patch version. [Publisher implementation](../scripts/publish_stable.py) · [Retry and integrity tests](../tests/test_release_publisher.py)
