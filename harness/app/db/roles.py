import asyncio
import os

import asyncpg

RUNTIME_ROLES = ("tyr_app", "tyr_api")

ROLE_PRIVILEGE_STATEMENTS = (
    "REVOKE ALL ON SCHEMA tyr FROM PUBLIC",
    "REVOKE ALL ON ALL TABLES IN SCHEMA tyr FROM PUBLIC",
    "REVOKE ALL ON ALL SEQUENCES IN SCHEMA tyr FROM PUBLIC",
    "GRANT USAGE ON SCHEMA tyr TO tyr_app",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA tyr TO tyr_app",
    "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA tyr TO tyr_app",
    "ALTER DEFAULT PRIVILEGES IN SCHEMA tyr "
    "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO tyr_app",
    "ALTER DEFAULT PRIVILEGES IN SCHEMA tyr GRANT USAGE, SELECT ON SEQUENCES TO tyr_app",
    "GRANT USAGE ON SCHEMA tyr TO tyr_api",
    "GRANT SELECT ON ALL TABLES IN SCHEMA tyr TO tyr_api",
    "GRANT INSERT, UPDATE ON tyr.visitors TO tyr_api",
    "ALTER DEFAULT PRIVILEGES IN SCHEMA tyr GRANT SELECT ON TABLES TO tyr_api",
)


def validate_role_name(role_name: str) -> str:
    if role_name not in RUNTIME_ROLES:
        raise ValueError(f"Unsupported runtime role: {role_name}")
    return role_name


def validate_role_password(password: str | None) -> str:
    if not isinstance(password, str) or not password.strip():
        raise ValueError("Role password must be a non-empty string")
    if "\x00" in password:
        raise ValueError("Role password must not contain NUL bytes")
    return password


def quote_pg_literal(value: str) -> str:
    validate_role_password(value)
    return "'" + value.replace("'", "''") + "'"


def build_role_login_sql(role_name: str, password: str) -> str:
    role = validate_role_name(role_name)
    literal = quote_pg_literal(password)
    return (
        f"DO $$ BEGIN "
        f"IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN "
        f"CREATE ROLE {role} WITH LOGIN PASSWORD {literal}; "
        f"ELSE "
        f"ALTER ROLE {role} WITH LOGIN PASSWORD {literal}; "
        f"END IF; "
        f"END $$"
    )


async def provision_roles_connection(
    conn: asyncpg.Connection,
    *,
    app_password: str | None = None,
    api_password: str | None = None,
    apply_grants: bool = True,
) -> dict[str, list[str]]:
    updated: list[str] = []
    async with conn.transaction():
        for role_name, password in (("tyr_app", app_password), ("tyr_api", api_password)):
            if password is not None:
                validate_role_password(password)
                role = validate_role_name(role_name)
                exists = await conn.fetchval(
                    "SELECT EXISTS(SELECT 1 FROM pg_roles WHERE rolname=$1)", role
                )
                action = "ALTER" if exists else "CREATE"
                sql = await conn.fetchval(
                    f"SELECT format('{action} ROLE %I WITH LOGIN PASSWORD %L', $1::text, $2::text)",
                    role,
                    password,
                )
                await conn.execute(sql)
                updated.append(role)
        if apply_grants:
            for stmt in ROLE_PRIVILEGE_STATEMENTS:
                await conn.execute(stmt)
    return {"updatedRoles": updated}


async def provision_roles(
    db_url: str,
    *,
    app_password: str | None = None,
    api_password: str | None = None,
    apply_grants: bool = True,
) -> dict[str, list[str]]:
    if app_password is None and api_password is None:
        raise ValueError("Supply at least one of app_password or api_password")
    conn = await asyncpg.connect(db_url)
    try:
        return await provision_roles_connection(
            conn,
            app_password=app_password,
            api_password=api_password,
            apply_grants=apply_grants,
        )
    finally:
        await conn.close()


if __name__ == "__main__":
    admin_url = os.environ.get("DB_ADMIN_URL") or os.environ["DB_URL"]
    asyncio.run(
        provision_roles(
            admin_url,
            app_password=os.environ.get("TYR_APP_PASSWORD"),
            api_password=os.environ.get("TYR_API_PASSWORD"),
        )
    )
