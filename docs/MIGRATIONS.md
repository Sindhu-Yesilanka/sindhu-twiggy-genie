# Database migration safeguards

Run from the repository root with the project Python 3.12 environment active. The application and integration database use different Neon projects and direct endpoints. Alembic never runs on server startup. Current head is 0004. The new checks require no data migration.

## Set the intended identity before running Alembic

1. Independently select the approved project, branch and database in the Neon console for each environment. Check the project owner and intended role. Do not derive the expected identity from an unverified connection URL.
2. In the selected console SQL editor inspect the result privately. This query reads only metadata.

```sql
SELECT current_setting('neon.project_id', true),
       current_setting('neon.tenant_id', true),
       current_database();
```

3. Keep the three fields in order, joined by slashes without spaces. Set APP_MIGRATION_IDENTITY or TEST_MIGRATION_IDENTITY in the ignored root environment file or private process environment. Keep DATABASE_URL and TEST_DATABASE_URL separate. Never store actual values in the template, command history, screenshots or logs. Leave a missing identity unset until independently verified. Check for stale shell overrides.
4. The selected identity is required even for Alembic current. A test migration also requires read access to the application identity for the existing isolation guard. An application migration does not need test credentials. Prefer keeping each pin in a protected deployment setting separate from credentials.

## Check the revision

```powershell
python -m alembic -c backend/alembic.ini -x target=test current
python -m alembic -c backend/alembic.ini -x target=app current
```

Use exactly one selector. If checks fail, stop and verify both the target and the independent identity. Never copy a mismatched value into a pin just to pass the check. On an approved fresh database, after backup and review, use the corresponding command with `upgrade head` in place of `current`. Validate the isolated project first. Skip upgrades on a database already at head. Revision checks cannot detect every schema difference.

The guard verifies the actual connection in a read-only transaction before configuring Alembic. It checks project, tenant and database name. It does not authenticate the operator, pin a particular database role, or protect against someone changing credentials and pins together. It applies to Alembic, not arbitrary SQL or every runtime connection. Existing populated-data downgrade checks remain in force. Never use a downgrade to test isolation.

## Credential response

If exposure is suspected, restrict access and review usage immediately. Keep replacement values out of Git and chat.

* For a [Gemini key](https://aistudio.google.com/docs/api-key), create a restricted replacement in the intended project, update server secrets, verify the consumer and revoke the old key. Disable a known compromised key immediately. Never put it in frontend variables.
* For [Neon credentials](https://neon.com/docs/security/security-overview), rotate only the affected role in the correct project. Update every consumer of that connection string and recycle pools. Existing authenticated sessions can survive a password reset. Coordinate session termination with the owner if needed. Verify fresh connections and isolation separately.
* For leaked application bearer tokens, revoke the affected sessions and authenticate again. Discard exposed checkout challenges and invalidate the associated cart version before requesting another preview. Review history for unexpected actions.
