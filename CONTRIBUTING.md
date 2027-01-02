# Contributing

## Where a change belongs

This repository installs ModelSphere; it is not where most of it lives. A change
to how the router picks a backend, how the scaler decides, or what the engine
charts render belongs in that component's own repository under
[github.com/modelsphere](https://github.com/modelsphere) — the
[Components table](README.md#components) says which is which. What belongs here:
the Ansible playbooks, the kubeadm path, the helmfile and its environments, the
offline bundle, and the documentation for all of it.

## Before you open a pull request

Run what the change touches:

| Changed | Run |
|---|---|
| anything under `helmfile.yaml.gotmpl`, `environments/`, or a release's values | `helmfile -e default build` — it must render. `helmfile -e default write-values` shows what a release actually receives, which is the thing to check when a value moves |
| a playbook or a role | `ansible-playbook --syntax-check`, and `ansible -i inventory.ini.example --list-hosts all` if you touched the inventory contract |
| `script/*.sh` | `bash -n`, and the script's own test if it has one (`script/test_node_prep_rdma.sh` is the pattern: a fake sysfs tree, no hardware) |
| the stack's serving path (releases `environments/kind.yaml` installs) | `make test-e2e-kind` — kind, `helmfile -e kind apply` and the specs in [`test/e2e/kind`](test/e2e/kind/README.md); `KIND_PROFILE=cilium` runs them on cilium without kube-proxy. The `e2e-kind` workflow runs both profiles on every pull request |
| `observability/prom-stack/alerts/`, the channel check, or its tests | `make -C observability/prom-stack rules-channels`. The `alert-channels` workflow runs it on pull requests that change those paths or the workflow |
| anything a user of the stack would notice | an entry under `## [Unreleased]` in [`CHANGELOG.md`](CHANGELOG.md), in the [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) sections. A change that needs action on upgrade gets that step in [`docs/upgrading.md`](docs/upgrading.md); mark it **BREAKING** only if skipping the step loses data or interrupts service |
| documentation | check that every relative link still resolves, including `#anchors` — moving a section breaks links pointing into it, silently |

A change that cannot be checked by any of these is worth saying so in the pull
request, along with how you did convince yourself it works.

## Two things that make a change easy to review

**Say why, not what.** The diff says what changed. The message and the pull
request should say what was wrong with the old behaviour, and how you know the
new one is right — the command you ran, the output you got. "Measured on a
3-node cluster: before X, after Y" is worth more than any amount of description.

**A check that cannot fail is not a check.** If you add one — a test, a guard, a
validation — make it fail on the broken input as well as pass on the good one,
and say in the pull request that you saw both. Several bugs in this repository
were checks that reported success on a tree they were not actually reading.

Commit messages and code comments are in English: the repository is public, and
a comment nobody can read is a comment nobody maintains.

## Releasing

Versions follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html); the
current one is in [`VERSION`](VERSION).

1. Open a pull request that sets `VERSION` to the new version, renames
   `## [Unreleased]` in `CHANGELOG.md` to `## [X.Y.Z] - YYYY-MM-DD` with a fresh
   empty `## [Unreleased]` above it, and updates the link references at the end
   of the file. If any change needs action on upgrade, `docs/upgrading.md` gets a
   section for this version.
2. After it merges, tag the merge commit and push the tag:
   `git tag vX.Y.Z <commit> && git push origin vX.Y.Z`.
   A prerelease (`vX.Y.Z-rc1`) works the same way: `VERSION` and the
   changelog heading carry the full `X.Y.Z-rc1`, and the release is marked as a
   prerelease.
3. The `release` workflow publishes the GitHub release with that version's
   changelog section as its notes. It refuses a tag that `VERSION` or
   `CHANGELOG.md` does not carry; `sh script/release_notes.sh vX.Y.Z VERSION
   CHANGELOG.md` runs the same check locally.

## License

By contributing you agree that your contribution is licensed under the
[Apache License 2.0](LICENSE), the same as the rest of the repository.
