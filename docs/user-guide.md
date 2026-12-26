# Role Permissions Builder: User Guide

Role Permissions Builder gives a role its permissions by building them from other roles, for example "everything Sales User can do, without deleting". You always see exactly what will change before anything is saved, and every change can be undone.

This guide walks through each option of **Start from a Goal**, then explains the builder screen, the step types and how to undo a change.

## Contents

- [Before you start](#before-you-start)
- **Goals**
  - [Clone a role](#clone-a-role)
  - [Combine roles](#combine-roles)
  - [Find what roles share](#find-what-roles-share)
  - [Restrict a role](#restrict-a-role)
  - [Compare roles](#compare-roles)
  - [Clone from another site](#clone-from-another-site)
- [Review and apply](#review-and-apply)
  - [1. Recipe](#1-recipe)
  - [2. Apply to the target role](#2-apply-to-the-target-role)
  - [3. Preview](#3-preview)
  - [Apply](#apply)
- [Building your own recipe](#building-your-own-recipe)
  - [Step types](#step-types)
  - [Refine a step](#refine-a-step)
- [Undoing a change](#undoing-a-change)

## Before you start

- You need the **System Manager** role.
- To open the tool, type **Role Permissions Builder** in the search bar and click **New**. A window asks **What do you want to do?** and offers six goals. Each one asks only what it needs and fills in the steps for you:

| Goal | Use it to |
|---|---|
| [Clone a role](#clone-a-role) | Give a role exactly the permissions of another role. |
| [Combine roles](#combine-roles) | Make one role that can do everything several roles can do. |
| [Find what roles share](#find-what-roles-share) | Make a base role with only what several roles have in common. |
| [Restrict a role](#restrict-a-role) | Take actions, or whole document types, away from a role. |
| [Compare roles](#compare-roles) | See what each of two roles can do that the other can't. |
| [Clone from another site](#clone-from-another-site) | Copy a role's permissions from another site to this one. |

If you'd rather set up the steps yourself, click **Start from scratch** and see [Building your own recipe](#building-your-own-recipe). You can reopen the goals any time with the **Start From a Goal** button on a new builder.

Every goal except Compare ends on the same screen, where you check the result and apply it. That screen is explained once, in [Review and apply](#review-and-apply).

---

## Clone a role

Give a role exactly the same permissions as another role. For example, you could set up a new "Branch Accountant" role with the same permissions as "Accounts User".

1. Choose **Clone a role**.
2. In **Copy permissions from**, pick the role to copy.
3. In **Role to update**, pick the role that should receive the permissions. To make a new role, type its name and choose **Create a new Role** in the list.
4. Click **Build preview**.
5. Continue with [Review and apply](#review-and-apply).

**Result:** the role you updated ends up with exactly the permissions of the role you copied. Anything it had before that the other role doesn't have is removed.

---

## Combine roles

Make one role that can do everything several roles can do. For example, give someone who handles both sales and stock a single "Sales & Stock" role instead of two.

1. Choose **Combine roles**.
2. In **Roles to combine**, pick two or more roles.
3. In **When two roles define the same rule**, choose what happens when two of the roles have permissions on the same document type:
   - **Combine their actions** (usual choice): keep every action any of the roles allows.
   - **The later role in the list wins**: use the rule of the role picked later.
   - **The earlier role in the list wins**: use the rule of the role picked first.
4. In **Role to update**, pick the role that should receive the result, or create a new one.
5. Click **Build preview**.
6. Continue with [Review and apply](#review-and-apply).

**Result:** the role can do everything the combined roles can do.

---

## Find what roles share

Make a role with only what several roles have in common. For example, find the base permissions every department role shares and turn them into an "Employee Base" role.

1. Choose **Find what roles share**.
2. In **Roles**, pick two or more roles.
3. In **Role to update**, pick the role that should receive the result, or create a new one.
4. Click **Build preview**.
5. Continue with [Review and apply](#review-and-apply).

**Result:** the role gets only the document types that *every* picked role has, and on each one only the actions *every* picked role allows. A document type that just one of the roles has is left out.

---

## Restrict a role

Take some powers away from a role. For example, give a team lead "Accounts Manager" without permission to delete or cancel.

1. Choose **Restrict a role**.
2. In **Start from**, pick the role whose permissions you want to start with.
3. In **Take away what these roles grant**, pick one or more roles that hold what you want to remove.
4. In **Take away**, choose:
   - **Only the actions they grant**: for example, if the picked role allows Delete on Sales Invoice, the result loses Delete on Sales Invoice but keeps its other actions there.
   - **Every doctype they cover, completely**: every document type the picked role touches is removed entirely, at every permission level.
5. In **Role to update**, pick the role to receive the result. To restrict a role in place, pick the same role you chose in **Start from**.
6. Click **Build preview**.
7. Continue with [Review and apply](#review-and-apply).

**Result:** the starting role's permissions, minus what the picked roles grant.

**Tips:**
- Keep a small helper role that holds only the risky actions, for example Delete and Cancel on your important document types. You can then use it to restrict any role.
- When an action is removed, the actions that depend on it go too. For example, without Write there can be no Submit, Cancel or Amend, and without Read only Select is kept. The preview lists every extra action removed this way.

---

## Compare roles

See the differences between two roles. Nothing is changed.

1. Choose **Compare roles**. You can also open it later with the **Compare Roles** button on any builder.
2. Pick **Role A** and **Role B**.
3. Read the result:
   - The summary at the top counts the rules only in A, only in B, shared with different actions, and identical.
   - In the table, **A** means only Role A has that action, **B** means only Role B has it, and **✓** means both have it.
   - **Differences only** is on by default. Click **All rules** to see everything, and use the search box to find a document type.

---

## Clone from another site

Copy a role's permissions from one site, for example staging, and paste them on another, for example production.

**On the site you're copying from:**

1. Open the role, for example at *Role > Accounts User*, and click **Copy Permissions**. The button is also in any builder, under **Copy / Paste**.
2. Optionally, under **Only these modules**, pick the modules to copy. Leave it empty to copy everything.
3. Click **Copy to clipboard**. Alternatively, click **Download file** to save the copy as a file.

**On the site you're copying to:**

1. Open a new builder and choose **Clone from another site**.
2. Paste the copy into the box, or click **choose a downloaded file**.
3. Read the checks that appear:
   - ✓ **The copy is complete and unchanged.** If the copy was cut short or edited, it is rejected; copy it again.
   - ✕ **Doctypes that don't exist on this site**, with the reason, for example an app that isn't installed here. To leave them out, tick **Skip them and copy the rest**.
   - ✕ **Actions a doctype doesn't support here**, for example Submit on a document type that isn't submittable on this site. To leave out only those actions, tick **Drop only those actions and keep the rest of each rule**.
   - ! **Permission levels** and **app versions** that differ. These are warnings only; check them, but they don't stop you.
4. In **Role to update on this site**, pick the role to receive the permissions, or create a new one.
5. Click **Continue to preview**.
6. Continue with [Review and apply](#review-and-apply).

**Good to know:**
- Problems marked ✕ stop you from applying until you choose to skip them. You don't have to decide in the paste window: both choices are also on the step in the builder.
- A paste is never applied straight away. It always goes through the preview, like any other build.
- Every paste is kept under **Role Permissions Snapshot**, marked *Imported*, so you can use it again later with **Use in New Builder**.
- To add a paste to a builder you already have, open the builder and choose **Copy / Paste > Paste Permissions**. It is added as a new step.

---

## Review and apply

After any goal (except Compare), you land on the builder. It has three parts.

### 1. Recipe

The steps read as sentences, for example:

> Start from **Accounts User**
> Remove actions granted by **Restricted Actions**
> Apply to **Team Lead** · Replace completely

Click a line to open that step and change it. The table under the sentences lets you add, remove or reorder steps.

### 2. Apply to the target role

Choose how the result is applied to the role you're updating. The goals pick **Replace completely**, but you can click another card:

| Choice | What happens |
|---|---|
| **Replace completely** | The role ends up with exactly the built permissions. |
| **Update, built rules win** | Built rules replace matching ones; everything else the role has stays. |
| **Only add what's missing** | The role's existing rules stay untouched; only new ones are added. |
| **Add to it** | Built actions are added; nothing is taken away. |

Each card is a combination of the two options under the cards, which you can also set yourself:

| Choice | When the Role Already Has the Rule | Rules the Build Doesn't Produce |
|---|---|---|
| Replace completely | Take New | Delete |
| Update, built rules win | Take New | Keep |
| Only add what's missing | Keep Current | Keep |
| Add to it | Combine Actions | Keep |

### 3. Preview

The preview shows what will happen to the role **before** you apply anything:

- The summary at the top counts new, removed, changed and unchanged rules, and shows how many users have this role.
- In the table, **+** marks an action the role gains, **−** an action it loses, and **✓** one it keeps.
- Anything worth checking is listed above the table. Red items stop you from applying until you resolve them, and each one says how.

### Apply

1. Click **Apply to Role**. Unsaved changes are saved first.
2. Read the confirmation. It lists the changes in plain words, losses first, and how many users are affected.
3. Click **Apply changes**.

Before anything is written, the role's current permissions are saved as a snapshot, so you can always go back. See [Undoing a change](#undoing-a-change).

**How permissions are written:** only Custom DocPerm rows are changed, and standard DocPerm rows are never deleted. If a document type still uses its standard permissions, they are first copied to Custom DocPerm, the same way Role Permission Manager does, so other roles keep their permissions on it.

---

## Building your own recipe

A recipe is a list of steps. The **first step is always the role you start from**, whatever its action says. Each later step combines the result so far with its own role. Add steps in the table under the recipe sentences; drag rows to reorder them.

### Step types

| Step Action | What it does |
|---|---|
| **Add** | Brings in every rule the step's role grants. For rules both already have, **When Both Have the Rule** decides: **Combine Actions** keeps the actions of both, **Keep Current** keeps the rule as built so far, **Take New** uses this role's rule. |
| **Keep Only Common** | Keeps only the rules both have, and on each only the actions both allow. |
| **Remove Actions** | Takes away the actions the step's role grants, plus the actions that depend on them: without Read only Select is kept; without Write there's no Submit, Cancel or Amend; without Submit there's no Cancel; without Create there's no Import. The preview lists every extra action removed this way. |
| **Remove Doctypes** | Drops every rule, at every permission level, on any document type the step's role covers. |

A step's **Source** is usually a **Role**. It can also be **Pasted Permissions**: a set pasted from another site, or any snapshot taken here (see [Clone from another site](#clone-from-another-site)).

### Refine a step

Open a step and expand **Refine** to narrow what it reads from its role:

- **Selected Levels**: only some permission levels, for example `0 1`. Leave it empty for all levels.
- **If Owner Status**: only rules for the user's own documents (**If Owner**), only rules for all documents (**If Not Owner**), or **Both**.
- **Included Permissions Type**: **Standard** rules, **Custom** rules, or **Both**. Both reads the permissions the role actually has: custom rules on document types that have been customized, standard rules everywhere else, the same way Frappe decides.
- **Included Doctype** / **Excluded Doctype**: only one document type, or every document type except one.

The values under **Defaults for New Steps**, at the bottom of the builder, are filled into each new step you add.

---

## Undoing a change

1. Open the builder you applied and choose **Snapshots > Undo Last Apply**. You can also find every snapshot of a role under **Snapshots > All Snapshots of This Role**.
2. Click **Restore This Snapshot**.
3. Check the changes in the confirmation and click **Restore**.

Restoring takes a snapshot too, so you can undo the undo.
