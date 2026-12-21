### Role Permissions Builder

Build a role's permissions from other roles, step by step, and see exactly what changes before applying it.

#### Start from a goal

A new builder opens with five goals: **Clone a role**, **Combine roles**, **Find what roles share**, **Restrict a role** and **Compare roles**. Each one fills in the steps for you.

#### Steps

The first step is always the role you start from. Each later step combines the result so far with another role:

| Step | What it does |
|---|---|
| Add | Brings in every rule the role grants. When both define the same rule: *Combine Actions*, *Keep Current* or *Take New*. |
| Keep Only Common | Keeps only the rules, and the actions, both have. |
| Remove Actions | Takes away the actions the role grants, plus the actions that depend on them (no Read means nothing but Select; no Write means no Submit, Cancel or Amend; no Submit means no Cancel; no Create means no Import). |
| Remove Doctypes | Drops every rule, at every level, on any doctype the role covers. |

Each step can be narrowed under **Refine** (levels, own-documents rules, standard or custom rules, one doctype). **Both** reads the permissions the role actually has: Custom DocPerm rows on customized doctypes and standard DocPerm rows everywhere else, the way Frappe resolves them.

#### Applying

Pick a preset, or set the two options yourself:

| Preset | Role already has the rule | Rules the build doesn't produce |
|---|---|---|
| Replace completely | Take New | Delete |
| Update, built rules win | Take New | Keep |
| Only add what's missing | Keep Current | Keep |
| Add to it | Combine Actions | Keep |

The preview under the recipe shows every rule that would be added, removed or changed, and how many users have the role. **Apply to Role** lists the changes in plain words before anything is written.

Only Custom DocPerm rows are written. A doctype that still uses its standard permissions is first customized with Frappe's own `setup_custom_perms`, as Role Permission Manager does, so other roles keep their permissions. Standard DocPerm rows are never deleted.

Every apply saves a **Role Permissions Snapshot** of the role first. Open it (or use **Snapshots → Undo Last Apply**) and click **Restore This Snapshot** to undo. Restoring takes a snapshot too.

#### Copying a role to another site

1. On the source site, click **Copy Permissions** on the Role form (or in a builder's **Copy / Paste** menu). You can limit the copy to some modules. Copy it to the clipboard, or download it as a file.
2. On the target site, choose **Clone from another site** when you start a new builder, or **Copy / Paste → Paste Permissions** in an existing builder to add it as a step.
3. The paste is checked against this site first:
   - **Doctypes that don't exist here**, with the reason (app not installed, custom doctype). These block the build until you tick **Skip Doctypes That Don't Exist Here**.
   - **Actions a doctype doesn't support here**, for example Submit on a doctype that isn't submittable. These block the build until you tick **Skip Actions This Site Doesn't Support**, which drops only those actions and keeps the rest of each rule.
   - **Permission levels**, which may protect different fields on each site, and **app version differences** are shown as warnings.
4. Continue to the builder, review the preview, and apply as usual. A snapshot is taken first.

A paste is never written to a role directly. It is kept as an imported **Role Permissions Snapshot**, so it can be reused in other builders. The copy carries a checksum, so a copy that was cut short or edited is rejected.

### Installation

You can install this app using the [bench](https://github.com/frappe/bench) CLI:

```bash
cd $PATH_TO_YOUR_BENCH
bench get-app $URL_OF_THIS_REPO --branch main
bench install-app perm_builder
```

### Contributing

This app uses `pre-commit` for code formatting and linting. Please [install pre-commit](https://pre-commit.com/#installation) and enable it for this repository:

```bash
cd apps/perm_builder
pre-commit install
```

Pre-commit is configured to use the following tools for checking and formatting your code:

- ruff
- eslint
- prettier
- pyupgrade
### CI

This app can use GitHub Actions for CI. The following workflows are configured:

- CI: Installs this app and runs unit tests on every push to `develop` branch.
- Linters: Runs [Frappe Semgrep Rules](https://github.com/frappe/semgrep-rules) and [pip-audit](https://pypi.org/project/pip-audit/) on every pull request.


### License

MIT. See [license.txt](license.txt).
